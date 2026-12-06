"""每日執行的進入點：python -m tracker run

步驟：
1. 抓資料（全部成功才往下走，失敗就保留前一天的資料）
2. 讀週 Issue 的勾選，結算已經過去的週次並關閉 Issue
3. 計算進度，更新本週 Issue 的自動區塊（沒有就建立）
4. 寫出 data/（GitHub Pages 的網頁只讀這些 JSON）
"""

import argparse
import json
import os
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from . import denylist, metrics, status, weekly
from .collect import collect_all
from .github import GitHub
from .plan import find_week, load_plan

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"


def read_json(path, default):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")


def previous_week_records(limit=2):
    files = sorted((DATA / "weeks").glob("*.json"))
    return [read_json(f, {}) for f in files[-limit:]]


def check_against_baseline(plan, data):
    """merged 是全期數量，不可能比計畫基準少。少了代表搜尋沒拿到資料（例如 token 權限），
    這時寧可讓 job 失敗，也不要把錯的數字 commit 進去。"""
    errors = []
    for key, base in plan.get("baseline", {}).items():
        merged = len(metrics.merged_prs(data["projects"][key]))
        if merged < base["merged"]:
            errors.append(f"{key}: merged {merged} < 基準 {base['merged']}")
    return errors


def manual_items(planned, issue_body):
    """人工項目加上勾選狀態。有週 Issue 時以 Issue 上的 checkbox 為準（含延續的項目）。"""
    ticks = weekly.parse_issue(issue_body)["manual"] if issue_body else {}
    if ticks:
        return [{"text": text, "done": done} for text, done in ticks.items()]
    return [{"text": text, "done": False} for text in planned]


def week_of_title(title):
    return title.split(" ", 1)[0]


def handle_issues(gh, repo, plan, data, confirmed, today, dry_run):
    """結算過去週次、確保本週 Issue 存在並更新。回傳 (本週 Issue URL, 更新後的 confirmed)。"""
    current = status.week_id(today)
    open_issues = gh.list_issues(repo, weekly.LABEL) if gh else []

    # 先把所有 Issue 裡勾選的 review 收進來，結算與本週計算都要用。
    for issue in open_issues:
        confirmed |= weekly.parse_issue(issue["body"])["confirmed_reviews"]

    current_issue = None
    for issue in sorted(open_issues, key=lambda i: week_of_title(i["title"])):
        week_text = week_of_title(issue["title"])
        if week_text == current:
            current_issue = issue
            continue
        if week_text > current:
            continue
        past = dict(status.build_summary(plan, data, confirmed, today))
        past["week"] = status.evaluate_week(plan, data, confirmed, week_text)
        record = weekly.settle(issue["body"], past)
        record["settled_on"] = today.isoformat()
        record["settled_late"] = today > date.fromisoformat(record["end"]) + timedelta(days=1)
        if dry_run:
            print(f"[dry-run] 結算 {week_text}：{record['done']}/{record['total']}")
            continue
        write_json(DATA / "weeks" / f"{week_text}.json", record)
        gh.comment_issue(repo, issue["number"], weekly.settle_comment(record))
        gh.update_issue(repo, issue["number"], state="closed")

    summary = status.build_summary(plan, data, confirmed, today)
    if current_issue is None:
        records = previous_week_records()
        reminders = weekly.reminders_from_history(records)
        carry = records[-1].get("unfinished_manual", []) if records else []
        body = weekly.render_new_body(summary, find_week(plan, current), reminders, carry)
        title = weekly.issue_title(current, summary["week"]["label"])
        if dry_run or gh is None:
            print(f"[dry-run] 建立 Issue：{title}\n{body}")
            return None, confirmed, body
        current_issue = gh.create_issue(repo, title, body, [weekly.LABEL])
    else:
        body = weekly.replace_auto_block(current_issue["body"], summary)
        if body != current_issue["body"] and not dry_run:
            gh.update_issue(repo, current_issue["number"], body=body)
    return current_issue["html_url"], confirmed, body


def run(args):
    plan = load_plan()
    tz = ZoneInfo(plan["timezone"])
    today = date.fromisoformat(args.today) if args.today else datetime.now(tz).date()

    # 兩個 token 分工：
    #   TRACKER_TOKEN：個人 token，用來搜尋上游 repo。Actions 內建的 GITHUB_TOKEN 是 GitHub App
    #                  的 installation token，搜尋結果只涵蓋這個 repo，查不到上游的 PR。
    #   GITHUB_TOKEN： 操作本 repo 的週 Issue。
    issue_token = os.environ.get("GITHUB_TOKEN")
    collect_token = os.environ.get("TRACKER_TOKEN") or issue_token
    gh = GitHub(issue_token) if issue_token else None

    if args.offline:
        data = read_json(DATA / "latest.json", None)
        if data is None:
            sys.exit("--offline 需要現有的 data/latest.json")
    else:
        if not collect_token:
            sys.exit("需要環境變數 TRACKER_TOKEN（或本機測試時的 GITHUB_TOKEN）")
        data = collect_all(GitHub(collect_token), plan)
        errors = check_against_baseline(plan, data)
        if errors:
            sys.exit("抓到的資料少於計畫基準，不寫入：\n" + "\n".join(errors)
                     + "\n請確認 secret TRACKER_TOKEN 已設定且未過期。")

    confirmed = set(read_json(DATA / "confirmed_reviews.json", []))
    repo = os.environ.get("GITHUB_REPOSITORY")
    issue_url, issue_body = None, ""
    # --offline 只代表不重新抓上游資料；週 Issue 照樣讀寫（勾選 Issue 時就是用這個模式即時同步）。
    if repo and gh:
        issue_url, confirmed, issue_body = handle_issues(gh, repo, plan, data, confirmed, today, args.dry_run)

    summary = status.build_summary(plan, data, confirmed, today)
    summary["week"]["issue_url"] = issue_url
    summary["week"]["manual"] = manual_items(summary["week"]["manual"], issue_body)

    history = status.history_rows(plan, data, confirmed, today)
    weeks = [read_json(f, {}) for f in sorted((DATA / "weeks").glob("*.json"))]

    if args.dry_run:
        print(json.dumps(
            {k: {"merged": v["merged"], "open": v["open"], "reviews": v["reviews"]} for k, v in summary["projects"].items()},
            ensure_ascii=False, indent=2,
        ))
        return

    write_json(DATA / "latest.json", data)
    write_json(DATA / "summary.json", summary)
    write_json(DATA / "history.json", history)
    write_json(DATA / "weeks.json", weeks)
    write_json(DATA / "confirmed_reviews.json", sorted(confirmed))

    # 週 Issue 是公開的，最後檢查一次有沒有公司資訊；命中就讓 job 失敗。
    terms = denylist.load_terms()
    if terms and issue_body and not denylist.check_text("週 Issue", issue_body, terms):
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(prog="tracker")
    sub = parser.add_subparsers(dest="command", required=True)
    run_parser = sub.add_parser("run", help="抓資料、更新週 Issue、寫出 data/")
    run_parser.add_argument("--today", help="以指定日期計算（YYYY-MM-DD），測試用")
    run_parser.add_argument("--offline", action="store_true", help="不抓資料，用現有的 data/latest.json")
    run_parser.add_argument("--dry-run", action="store_true", help="不寫檔、不改 Issue，只印出各專案數字")
    args = parser.parse_args()
    if args.command == "run":
        run(args)


if __name__ == "__main__":
    main()
