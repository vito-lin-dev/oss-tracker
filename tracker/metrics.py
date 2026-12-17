"""從 data/latest.json 計算指標。全部是純函式，不打 API，方便測試。

每個函式都接受 `until`（含當天）：省略代表算到現在，給日期就能算出「那一天當時的值」，
季初基準與趨勢都靠這個重算。
"""

from datetime import date, datetime
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Taipei")


def local_date(timestamp):
    """GitHub 的 UTC 時間字串 → 台北日期。"""
    if not timestamp:
        return None
    return datetime.fromisoformat(timestamp.replace("Z", "+00:00")).astimezone(TZ).date()


def _in_range(timestamp, start=None, until=None):
    day = local_date(timestamp)
    if day is None:
        return False
    if start and day < start:
        return False
    if until and day > until:
        return False
    return True


# ---- PR ----

def merged_prs(project_data, start=None, until=None):
    return [
        pr for pr in project_data["authored_prs"]
        if pr["state"] == "MERGED" and _in_range(pr["merged_at"], start, until)
    ]


def opened_prs(project_data, start=None, until=None):
    return [pr for pr in project_data["authored_prs"] if _in_range(pr["created_at"], start, until)]


def open_prs(project_data):
    return [pr for pr in project_data["authored_prs"] if pr["state"] == "OPEN"]


def open_prs_at(project_data, day):
    """某一天結束時還開著的 PR：已建立，且當天還沒 merge 或關閉。"""
    result = []
    for pr in project_data["authored_prs"]:
        if local_date(pr["created_at"]) > day:
            continue
        ended = local_date(pr["merged_at"]) or local_date(pr["closed_at"])
        if ended is None or ended > day:
            result.append(pr)
    return result


def find_pr(project_data, number):
    for pr in project_data["authored_prs"]:
        if pr["number"] == number:
            return pr
    return None


def prs_for_issue(project_data, issue_number):
    """本人關聯到指定 issue 的 PR：PR 描述寫了 Fixes/Closes，或 issue 時間軸上有交叉引用。"""
    linked = set()
    for issue in project_data.get("assigned_issues", []):
        if issue["number"] == issue_number:
            linked.update(issue["linked_prs"])
    return [
        pr for pr in project_data["authored_prs"]
        if issue_number in pr["closes_issues"] or pr["number"] in linked
    ]


# ---- 目標目錄 ----

def is_docs_only(paths):
    return bool(paths) and all(path.lower().endswith(".md") for path in paths)


def touches_dir(paths, target):
    for path in paths:
        if any(path.startswith(prefix) for prefix in target.get("prefixes", [])):
            return True
        if any(word in path for word in target.get("contains", [])):
            return True
    return False


def target_paths(paths, target):
    return [p for p in paths if touches_dir([p], target)]


def prs_in_target(prs, target):
    """回傳 (程式 PR, 只改文件的 PR)。只改文件 = 落在範圍內的檔案全是 .md。"""
    code, docs = [], []
    for pr in prs:
        hits = target_paths(pr["files"], target)
        if not hits:
            continue
        (docs if is_docs_only(hits) else code).append(pr)
    return code, docs


def merged_in_target(project_data, project_plan, until=None):
    """每個候選目錄的 {key: (程式 PR, 文件 PR)}。"""
    merged = merged_prs(project_data, until=until)
    return {
        key: prs_in_target(merged, target)
        for key, target in project_plan.get("target_dirs", {}).items()
    }


# ---- review ----

def review_is_substantive(review):
    """有文字或 inline comment 才算實質 review；空白 approve 不算。"""
    return review["has_body"] or review["inline_comments"] > 0


def pr_key(repo, number):
    return f"{repo}#{number}"


def review_entries(project_data, confirmed=frozenset()):
    """每個被 review 的 PR 一筆：(pr, 計入日期 或 None, 是否待確認)。

    計入日期 = 第一則實質 review 的日期。只有空白 approve 的 PR，若已在週 Issue 勾選
    「已讀完 diff」（confirmed），以第一則 review 的日期計入；否則列為待確認。
    """
    entries = []
    for pr in project_data["reviewed_prs"]:
        reviews = sorted(pr["reviews"], key=lambda r: r["submitted_at"])
        if not reviews:
            continue
        substantive = [r for r in reviews if review_is_substantive(r)]
        if substantive:
            entries.append((pr, local_date(substantive[0]["submitted_at"]), False))
        elif pr_key(project_data["repo"], pr["number"]) in confirmed:
            entries.append((pr, local_date(reviews[0]["submitted_at"]), False))
        else:
            entries.append((pr, local_date(reviews[0]["submitted_at"]), True))
    return entries


def counted_reviews(project_data, confirmed=frozenset(), start=None, until=None):
    result = []
    for pr, day, pending in review_entries(project_data, confirmed):
        if pending:
            continue
        if start and day < start:
            continue
        if until and day > until:
            continue
        result.append((pr, day))
    return result


def resolved_reviews(project_data, confirmed=frozenset(), until=None):
    """有實質 review、且 PR 已經 merge 或關閉的 PR，全期計算。

    這是 vLLM reviewer 門檻的算法（docs/community/reviewers.md 的 reviewed PR）。
    計入日期取「review 日」與「PR 結案日」較晚的那一天。
    """
    result = []
    for pr, review_day, pending in review_entries(project_data, confirmed):
        if pending or pr["state"] == "OPEN":
            continue
        resolved_day = local_date(pr.get("merged_at") or pr.get("closed_at")) or review_day
        day = max(review_day, resolved_day)
        if until and day > until:
            continue
        result.append((pr, day))
    return result


def in_focus(pr, project_plan):
    """PR 有沒有動到專案設定的專注領域（focus_paths）。"""
    prefixes = project_plan.get("focus_paths", [])
    return any(path.startswith(prefix) for path in pr.get("files", []) for prefix in prefixes)


def pending_reviews(project_data, confirmed=frozenset(), start=None):
    return [
        (pr, day) for pr, day, pending in review_entries(project_data, confirmed)
        if pending and (start is None or day >= start)
    ]


# ---- 其他 ----

def owner_status(project_data):
    """True：已列入；False：檔案都讀得到但沒有本人；None：一個 owner 檔都讀不到（無法判定）。"""
    files = project_data.get("owner_files", {})
    if not files:
        return None
    readable = {path: info for path, info in files.items() if info is not None}
    if not readable:
        return None
    return any(info["lines"] for info in readable.values())


def owner_hits(project_data):
    return {
        path: info["lines"]
        for path, info in project_data.get("owner_files", {}).items()
        if info and info["lines"]
    }


def features_merged(project_data, project_plan, until=None):
    wanted = set(project_plan.get("features", []))
    return [pr for pr in merged_prs(project_data, until=until) if pr["number"] in wanted]


def unclassified_merged(project_data, project_plan, start):
    """計畫開始後 merge、但還沒標成 feature 的 PR，提醒去分類。"""
    wanted = set(project_plan.get("features", []))
    return [pr for pr in merged_prs(project_data, start=start) if pr["number"] not in wanted]


def issues_opened(project_data, start=None, until=None):
    return [i for i in project_data["authored_issues"] if _in_range(i["created_at"], start, until)]


def waiting_for_me(project_data):
    """等待本人回覆：別人最後發言晚於本人最後動作的 open PR，加上指派給本人的 review request。"""
    waiting = []
    for pr in open_prs(project_data):
        if pr["others_last_at"] and (not pr["my_last_at"] or pr["others_last_at"] > pr["my_last_at"]):
            waiting.append({
                "kind": "reply", "number": pr["number"], "title": pr["title"], "url": pr["url"],
                "since": pr["others_last_at"], "who": pr["others_last_login"],
            })
    for request in project_data.get("review_requests", []):
        waiting.append({
            "kind": "review_request", "number": request["number"], "title": request["title"],
            "url": request["url"], "since": request["created_at"], "who": request["author"],
        })
    return waiting


def stale_claims(project_data, today, days=5):
    """指派給本人超過 days 天、還沒有本人 PR 關聯的 issue。"""
    stale = []
    for issue in project_data.get("assigned_issues", []):
        assigned = local_date(issue["assigned_at"] or issue["created_at"])
        has_pr = bool(prs_for_issue(project_data, issue["number"]))
        if not has_pr and (today - assigned).days > days:
            stale.append({**issue, "days": (today - assigned).days})
    return stale


def parse_day(value):
    if isinstance(value, date):
        return value
    return date.fromisoformat(value)
