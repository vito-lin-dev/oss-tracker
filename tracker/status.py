"""把指標對照 plan.yaml：季度關卡、pace、紅黃綠、週目標判定。

輸出 data/summary.json，網頁與週 Issue 都只讀這份結果。
"""

import math
from datetime import date, timedelta

from . import metrics as m
from .plan import find_quarter, find_week

ON_TRACK, BEHIND, OFF_TRACK, DONE, OPEN, UNKNOWN = "on_track", "behind", "off_track", "done", "open", "unknown"
UPCOMING = "upcoming"
STATUS_LABEL = {
    ON_TRACK: "達標", BEHIND: "稍落後", OFF_TRACK: "落後",
    DONE: "完成", OPEN: "未完成", UNKNOWN: "無法判定",
}


# ---- 週次 ----

def week_id(day):
    year, week, _ = day.isocalendar()
    return f"{year}-W{week:02d}"


def week_range(week_id_text):
    year, week = week_id_text.split("-W")
    monday = date.fromisocalendar(int(year), int(week), 1)
    return monday, monday + timedelta(days=6)


def first_monday(quarter):
    """季度第一週的週一。第一天是週一到週四時，含第一天的那週算第一週；
    週五到週日開始的季度，那週大半在上一季，從下一個週一算起。"""
    start = quarter["start"]
    monday = start - timedelta(days=start.weekday())
    return monday if start.weekday() <= 3 else monday + timedelta(days=7)


def week_weight(plan, monday):
    week = find_week(plan, week_id(monday))
    return 0.5 if week and week.get("reduced") else 1.0


def elapsed_fraction(plan, quarter, today):
    """季度已過的比例，以週計，降載週權重 0.5。當週算一半，避免週一就要求整週的量。"""
    total = elapsed = 0.0
    monday = first_monday(quarter)
    while monday <= quarter["end"]:
        weight = week_weight(plan, monday)
        total += weight
        sunday = monday + timedelta(days=6)
        if sunday < today:
            elapsed += weight
        elif monday <= today:
            elapsed += weight / 2
        monday += timedelta(days=7)
    return min(elapsed / total, 1.0) if total else 1.0


# ---- 指標值 ----

def metric_value(target, plan, data, confirmed, until=None):
    """回傳 (數值或布林, 明細清單)。"""
    key = target["project"]
    project_plan = plan["projects"][key]
    project_data = data["projects"][key]
    metric = target["metric"]
    period_start = plan["period"]["start"]

    if metric == "merged":
        prs = m.merged_prs(project_data, until=until)
        return len(prs), [pr["number"] for pr in prs]
    if metric == "reviews":
        reviews = m.counted_reviews(project_data, confirmed, start=period_start, until=until)
        return len(reviews), [pr["number"] for pr, _ in reviews]
    if metric == "reviews_resolved":
        reviews = m.resolved_reviews(project_data, confirmed, until=until)
        return len(reviews), [pr["number"] for pr, _ in reviews]
    if metric == "merged_in_target":
        by_dir = m.merged_in_target(project_data, project_plan, until=until)
        if target.get("dir"):
            code, _ = by_dir[target["dir"]]
            return len(code), [pr["number"] for pr in code]
        best = max(by_dir, key=lambda d: len(by_dir[d][0]), default=None)
        if best is None:
            return 0, []
        return len(by_dir[best][0]), [f"{best}:{pr['number']}" for pr in by_dir[best][0]]
    if metric == "features":
        prs = m.features_merged(project_data, project_plan, until=until)
        return len(prs), [pr["number"] for pr in prs]
    if metric == "prs_resolved":
        unresolved = []
        for number in target["prs"]:
            pr = m.find_pr(project_data, number)
            if pr is None or pr["state"] == "OPEN":
                unresolved.append(number)
        return not unresolved, unresolved
    if metric == "manual":
        return bool(target.get("done")), []
    if metric == "owner_listed":
        return m.owner_status(project_data), list(m.owner_hits(project_data))
    raise ValueError(f"未知的 metric {metric}")


def pace_status(actual, start_value, target_value, fraction):
    """PR 與 review 都是整數，門檻取整數部分：季初應到 0.1 個時，0 個不算落後。"""
    expected = start_value + (target_value - start_value) * fraction
    if actual >= math.floor(expected):
        return ON_TRACK, expected
    if actual >= math.floor(start_value + 0.7 * (expected - start_value)):
        return BEHIND, expected
    return OFF_TRACK, expected


def evaluate_target(target, plan, quarter, data, confirmed, today):
    value, detail = metric_value(target, plan, data, confirmed)
    quarter_over = today >= quarter["end"]  # 季末最後一天就做最終判定
    result = {
        "project": target["project"],
        "metric": target["metric"],
        "label": target.get("label", f"{target['project']} {target['metric']}"),
        "value": value,
        "detail": detail,
        "on_fail": target.get("on_fail"),
    }
    if isinstance(value, bool) or value is None:
        if value is None:
            result["status"] = UNKNOWN
        elif value:
            result["status"] = DONE
        else:
            result["status"] = OFF_TRACK if quarter_over else OPEN
        return result

    start_value, _ = metric_value(target, plan, data, confirmed, until=quarter["start"] - timedelta(days=1))
    fraction = elapsed_fraction(plan, quarter, today)
    status, expected = pace_status(value, start_value, target["min"], fraction)
    if value >= target["min"]:
        status = DONE
    elif quarter_over:
        status = OFF_TRACK
    result.update({
        "start": start_value,
        "target": target["min"],
        "expected": round(expected, 1),
        "status": status,
    })
    return result


def evaluate_quarter(plan, data, confirmed, today):
    quarter = find_quarter(plan, today)
    if quarter is None:
        return None
    gates = [evaluate_target(t, plan, quarter, data, confirmed, today) for t in quarter.get("gates", [])]
    milestones = [evaluate_target(t, plan, quarter, data, confirmed, today) for t in quarter.get("milestones", [])]
    this_monday = today - timedelta(days=today.weekday())
    week_number = max(1, (this_monday - first_monday(quarter)).days // 7 + 1)
    return {
        "id": quarter["id"],
        "start": quarter["start"].isoformat(),
        "end": quarter["end"].isoformat(),
        "week_number": week_number,
        "fraction": round(elapsed_fraction(plan, quarter, today), 3),
        "is_last_day": today == quarter["end"],
        "gates_passed": all(g["status"] == DONE for g in gates),
        "gates": gates,
        "milestones": milestones,
    }


def evaluate_annual(plan, data, confirmed, today):
    """年目標：把整個計畫期間當成一個大季度來算進度。"""
    period = {"start": plan["period"]["start"], "end": plan["period"]["end"]}
    return [evaluate_target(t, plan, period, data, confirmed, today) for t in plan.get("annual", [])]


def evaluate_roadmap(plan, data, confirmed, today):
    """每一季的目標清單。還沒開始的季度只列目標與目前數字，狀態是「未開始」。"""
    roadmap = []
    for quarter in plan["quarters"]:
        state = "future" if today < quarter["start"] else "past" if today > quarter["end"] else "current"
        targets = []
        for required, group in ((True, quarter.get("gates", [])), (False, quarter.get("milestones", []))):
            for target in group:
                result = evaluate_target(target, plan, quarter, data, confirmed, today)
                result["required"] = required
                if state == "future" and result["status"] != DONE:
                    result["status"] = UPCOMING
                targets.append(result)
        roadmap.append({
            "id": quarter["id"], "start": quarter["start"].isoformat(), "end": quarter["end"].isoformat(),
            "state": state, "targets": targets,
        })
    return roadmap


def upcoming_weeks(plan, today, count=3):
    """本週之後已經排好的幾週，只列項目文字。"""
    current = week_id(today)
    later = [w for w in plan["weeks"] if w["id"] > current][:count]
    result = []
    for week in later:
        monday, sunday = week_range(week["id"])
        result.append({
            "id": week["id"], "label": week.get("label"), "start": monday.isoformat(), "end": sunday.isoformat(),
            "reduced": bool(week.get("reduced")), "items": [item["text"] for item in week["items"]],
        })
    return result


# ---- 週目標 ----

def evaluate_check(item, plan, data, confirmed, monday, sunday):
    """回傳 (是否成立, 顯示用的說明)。"""
    check = item["check"]
    key = item.get("project")
    project_data = data["projects"].get(key) if key else None
    project_plan = plan["projects"].get(key, {}) if key else {}

    def count_result(found, minimum):
        numbers = ", ".join(f"#{n}" for n in found)
        return len(found) >= minimum, f"{len(found)}/{minimum}" + (f"（{numbers}）" if numbers else "")

    if check == "reviews":
        found = [pr["number"] for pr, _ in m.counted_reviews(project_data, confirmed, monday, sunday)]
        return count_result(found, item["min"])
    if check == "merged":
        return count_result([pr["number"] for pr in m.merged_prs(project_data, monday, sunday)], item["min"])
    if check == "pr_opened":
        return count_result([pr["number"] for pr in m.opened_prs(project_data, monday, sunday)], item["min"])
    if check == "opened_in_target":
        opened = m.opened_prs(project_data, monday, sunday)
        code, docs = m.prs_in_target(opened, project_plan["target_dirs"][item["dir"]])
        return count_result([pr["number"] for pr in code + docs], item["min"])
    if check == "issue_opened":
        return count_result([i["number"] for i in m.issues_opened(project_data, monday, sunday)], item["min"])
    if check == "pr_activity":
        pr = m.find_pr(project_data, item["pr"])
        if pr is None:
            return False, "找不到這個 PR"
        if pr["state"] != "OPEN":
            return True, f"已{'merge' if pr['state'] == 'MERGED' else '關閉'}"
        active = pr["my_last_at"] and monday <= m.local_date(pr["my_last_at"]) <= sunday
        return bool(active), "本週有動作" if active else "本週尚無 commit 或留言"
    if check == "pr_merged":
        pr = m.find_pr(project_data, item["pr"])
        merged = pr is not None and pr["state"] == "MERGED"
        return merged, "已 merge" if merged else "尚未 merge"
    if check in ("draft_for_issue", "ready_for_issue"):
        prs = m.prs_for_issue(project_data, item["issue"])
        if not prs:
            return False, "尚無關聯的 PR"
        if check == "draft_for_issue":
            return True, ", ".join(f"#{pr['number']}" for pr in prs)
        ready = [pr for pr in prs if not pr["is_draft"]]
        return bool(ready), ", ".join(f"#{pr['number']}{'' if not pr['is_draft'] else '（draft）'}" for pr in prs)
    if check == "no_waiting":
        keys = [key] if key else list(data["projects"])
        waiting = [w for k in keys for w in m.waiting_for_me(data["projects"][k])]
        return not waiting, "沒有待回覆" if not waiting else f"還有 {len(waiting)} 個待回覆"
    if check == "feature_count":
        found = [pr["number"] for pr in m.features_merged(project_data, project_plan)]
        return count_result(found, item["min"])
    raise ValueError(f"未知的 check {check}")


def evaluate_week(plan, data, confirmed, week_id_text):
    week = find_week(plan, week_id_text)
    monday, sunday = week_range(week_id_text)
    auto = []
    for item in (week or {}).get("items", []):
        if item["type"] != "auto":
            continue
        ok, note = evaluate_check(item, plan, data, confirmed, monday, sunday)
        auto.append({"text": item["text"], "ok": ok, "note": note})
    return {
        "id": week_id_text,
        "label": (week or {}).get("label"),
        "start": monday.isoformat(),
        "end": sunday.isoformat(),
        "reduced": bool((week or {}).get("reduced")),
        "planned": week is not None,
        "auto": auto,
        "manual": [item["text"] for item in (week or {}).get("items", []) if item["type"] == "manual"],
    }


# ---- 每月與專案總覽 ----

def pr_rows(project_data, project_plan):
    """網頁 PR 清單用：每個 PR 落在哪些候選目錄、是否只改文件。"""
    rows = []
    for pr in project_data["authored_prs"]:
        dirs, docs_dirs = [], []
        for key, target in project_plan.get("target_dirs", {}).items():
            hits = m.target_paths(pr["files"], target)
            if hits:
                (docs_dirs if m.is_docs_only(hits) else dirs).append(key)
        rows.append({
            "number": pr["number"], "title": pr["title"], "url": pr["url"],
            "state": "DRAFT" if pr["state"] == "OPEN" and pr["is_draft"] else pr["state"],
            "created": m.local_date(pr["created_at"]).isoformat(),
            "merged": m.local_date(pr["merged_at"]).isoformat() if pr["merged_at"] else None,
            "dirs": dirs, "docs_dirs": docs_dirs,
        })
    return sorted(rows, key=lambda r: r["created"], reverse=True)


def project_overview(plan, data, confirmed, today):
    period_start = plan["period"]["start"]
    month_start = today.replace(day=1)
    overview = {}
    for key, project_plan in plan["projects"].items():
        project_data = data["projects"][key]
        reviews = m.counted_reviews(project_data, confirmed, start=period_start)
        row = {
            "name": project_plan.get("name", key),
            "repo": project_plan["repo"],
            "role": project_plan.get("role"),
            "goal": project_plan.get("goal"),
            "merged": len(m.merged_prs(project_data)),
            "open": len(m.open_prs(project_data)),
            "reviews": len(reviews),
            "reviews_resolved": len(m.resolved_reviews(project_data, confirmed)),
            "has_focus": bool(project_plan.get("focus_paths")),
            "pending_reviews": [
                {"number": pr["number"], "title": pr["title"], "url": pr["url"], "date": day.isoformat()}
                for pr, day in m.pending_reviews(project_data, confirmed, start=period_start)
            ],
            "owner": m.owner_status(project_data) if project_plan.get("owner_files") else None,
            "owner_hits": m.owner_hits(project_data),
            "month": {
                "merged": len(m.merged_prs(project_data, start=month_start)),
                "reviews": len(m.counted_reviews(project_data, confirmed, start=month_start)),
                "targets": plan.get("monthly", {}).get(key, {}),
            },
            "waiting": m.waiting_for_me(project_data),
            "stale_claims": m.stale_claims(project_data, today),
            "issues_commented": project_data.get("issues_commented", 0),
        }
        row["prs"] = pr_rows(project_data, project_plan)
        row["review_list"] = [
            {"number": pr["number"], "title": pr["title"], "url": pr["url"], "author": pr["author"],
             "date": day.isoformat(), "pending": pending,
             "resolved": pr["state"] != "OPEN", "focus": m.in_focus(pr, project_plan)}
            for pr, day, pending in m.review_entries(project_data, confirmed)
            if day >= period_start
        ]
        if project_plan.get("target_dirs"):
            row["target_dirs"] = {
                dir_key: {
                    "label": project_plan["target_dirs"][dir_key].get("label", dir_key),
                    "code": [pr["number"] for pr in code],
                    "docs": [pr["number"] for pr in docs],
                }
                for dir_key, (code, docs) in m.merged_in_target(project_data, project_plan).items()
            }
        if "features" in project_plan:
            row["features"] = [pr["number"] for pr in m.features_merged(project_data, project_plan)]
            row["unclassified"] = [
                {"number": pr["number"], "title": pr["title"], "url": pr["url"]}
                for pr in m.unclassified_merged(project_data, project_plan, period_start)
            ]
        overview[key] = row
    return overview


def build_summary(plan, data, confirmed, today):
    return {
        "generated_at": data["generated_at"],
        "today": today.isoformat(),
        "period": {"start": plan["period"]["start"].isoformat(), "end": plan["period"]["end"].isoformat()},
        "annual": evaluate_annual(plan, data, confirmed, today),
        "roadmap": evaluate_roadmap(plan, data, confirmed, today),
        "upcoming_weeks": upcoming_weeks(plan, today),
        "quarter": evaluate_quarter(plan, data, confirmed, today),
        "week": evaluate_week(plan, data, confirmed, week_id(today)),
        "projects": project_overview(plan, data, confirmed, today),
        "token_expiration": data.get("token_expiration"),
    }


def history_rows(plan, data, confirmed, today):
    """從計畫開始到今天，每天一列的累計數字，畫趨勢用。

    latest.json 每筆資料都有時間戳，所以每天都從原始資料重算，不必一天天累積；
    tracker 晚一天才開始跑、或中間停過，趨勢線一樣完整。
    """
    start = plan["period"]["start"]
    rows = []
    day = start
    while day <= today:
        row = {"date": day.isoformat()}
        for key, project_data in data["projects"].items():
            row[key] = {
                "merged": len(m.merged_prs(project_data, until=day)),
                "reviews": len(m.counted_reviews(project_data, confirmed, start=start, until=day)),
                "open": len(m.open_prs_at(project_data, day)),
            }
        rows.append(row)
        day += timedelta(days=1)
    return rows
