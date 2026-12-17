from datetime import date

import pytest

from tracker import metrics as m
from tracker import status, weekly
from tracker.plan import PlanError, validate


# ---- plan.yaml ----

def test_plan_week_ids_match_plan_calendar(plan):
    # Q1 從 11/01（週日）開始，第 1 週是 11/02–11/08；11/30 那週是 W5，02/22 那週是 W17。
    quarter = plan["quarters"][0]
    assert status.first_monday(quarter) == date(2026, 11, 2)
    assert status.week_range(plan["weeks"][0]["id"])[0] == date(2026, 11, 30)
    assert status.week_range(plan["weeks"][-1]["id"]) == (date(2027, 2, 22), date(2027, 2, 28))
    assert [w["label"] for w in plan["weeks"]] == [f"W{i}" for i in range(5, 18)]
    for week in plan["weeks"]:
        monday = status.week_range(week["id"])[0]
        assert f"W{(monday - status.first_monday(quarter)).days // 7 + 1}" == week["label"]


def test_validate_rejects_unknown_check(plan):
    plan["weeks"][0]["items"].append({"type": "auto", "check": "typo", "project": "vllm", "text": "x"})
    with pytest.raises(PlanError):
        validate(plan)


# ---- metrics ----

def test_blank_approve_is_pending_until_confirmed(data):
    router = data["projects"]["llm-d-router"]
    counted = m.counted_reviews(router, start=date(2026, 12, 1))
    assert [pr["number"] for pr, _ in counted] == [4801]
    assert [pr["number"] for pr, _ in m.pending_reviews(router)] == [4823]

    confirmed = {"llm-d/llm-d-router#4823"}
    counted = m.counted_reviews(router, confirmed, start=date(2026, 12, 1))
    assert [pr["number"] for pr, _ in counted] == [4801, 4823]


def test_reviews_before_plan_start_are_not_counted(plan, data):
    router = data["projects"]["llm-d-router"]
    start = plan["period"]["start"]
    assert start == date(2026, 11, 1)
    assert 4500 not in [pr["number"] for pr, _ in m.counted_reviews(router, start=start)]


def test_docs_only_pr_is_separated(plan, data):
    by_dir = m.merged_in_target(data["projects"]["llm-d-router"], plan["projects"]["llm-d-router"])
    code_a, docs_a = by_dir["A"]
    assert code_a == [] and [pr["number"] for pr in docs_a] == [4335]
    assert [pr["number"] for pr in by_dir["B"][0]] == [4711]
    assert [pr["number"] for pr in by_dir["C"][0]] == [4293]


def test_waiting_for_me(data):
    waiting = m.waiting_for_me(data["projects"]["llm-d-router"])
    assert [(w["number"], w["who"]) for w in waiting] == [(4765, "elevran")]


def test_stale_claim_disappears_once_pr_is_linked(data):
    lmcache = data["projects"]["lmcache"]
    assert m.stale_claims(lmcache, date(2026, 12, 9)) == []
    lmcache["authored_prs"][0]["closes_issues"] = []
    assert [i["number"] for i in m.stale_claims(lmcache, date(2026, 12, 9))] == [4698]


def test_owner_status():
    assert m.owner_status({"owner_files": {"A": None, "B": None}}) is None
    assert m.owner_status({"owner_files": {"A": {"lines": []}, "B": None}}) is False
    assert m.owner_status({"owner_files": {"A": {"lines": [12]}}}) is True


def test_local_date_uses_taipei():
    # UTC 12/07 17:00 = 台北 12/08 01:00
    assert m.local_date("2026-12-07T17:00:00Z") == date(2026, 12, 8)


# ---- status ----

def test_pace_status():
    assert status.pace_status(5, 0, 20, 0.25)[0] == status.ON_TRACK
    assert status.pace_status(4, 0, 20, 0.25)[0] == status.BEHIND
    assert status.pace_status(2, 0, 20, 0.25)[0] == status.OFF_TRACK


def test_reduced_weeks_count_half(plan):
    quarter = plan["quarters"][0]
    assert status.week_weight(plan, date(2026, 12, 28)) == 0.5  # W5
    assert status.week_weight(plan, date(2026, 12, 7)) == 1.0
    assert status.elapsed_fraction(plan, quarter, date(2027, 3, 1)) == 1.0


def test_quarter_evaluation(plan, data):
    quarter = status.evaluate_quarter(plan, data, set(), date(2026, 12, 9))
    assert quarter["week_number"] == 6
    gates = {g["label"]: g for g in quarter["gates"]}
    reviews = gates["llm-d-router review 累計 20 則"]
    assert reviews["value"] == 1 and reviews["start"] == 0
    assert reviews["status"] == status.OFF_TRACK  # 11 月也算進季度時間，應到約 7，只有 1
    lmcache = gates["LMCache 第一個 merged PR（年資起算日）"]
    assert lmcache["value"] == 0 and lmcache["status"] == status.ON_TRACK  # 第 2 週還不要求
    milestones = {t["label"]: t for t in quarter["milestones"]}
    assert milestones["#4765 有結論"]["status"] == status.OPEN
    assert milestones["vLLM merged 累計 4 個"]["value"] == 1
    assert quarter["gates_passed"] is False


def test_quarter_end_marks_unmet_gate_off_track(plan, data):
    quarter = status.evaluate_quarter(plan, data, set(), date(2027, 2, 28))
    assert quarter["is_last_day"]
    assert all(g["status"] == status.OFF_TRACK for g in quarter["gates"])


def test_week_checks(plan, data):
    week = status.evaluate_week(plan, data, set(), "2026-W50")
    results = {item["text"]: item["ok"] for item in week["auto"]}
    assert results["LMCache 新題目開出 draft PR"] is True
    assert results["llm-d-router review 2 則"] is False  # 4823 是空白 approve
    week = status.evaluate_week(plan, data, {"llm-d/llm-d-router#4823"}, "2026-W50")
    assert {i["text"]: i["ok"] for i in week["auto"]}["llm-d-router review 2 則"] is True


# ---- 週 Issue ----

def test_auto_block_rewrite_keeps_manual_ticks_and_confirmations(plan, data):
    summary = status.build_summary(plan, data, set(), date(2026, 12, 9))
    body = weekly.render_new_body(summary, plan["weeks"][1], [], [])
    body = body.replace("- [ ] `llm-d/llm-d-router#4823` 已讀完 diff", "- [x] `llm-d/llm-d-router#4823` 已讀完 diff")
    body = body.replace("- [ ] 讀 LMCache 新題目相關的程式碼", "- [x] 讀 LMCache 新題目相關的程式碼")
    body = body.replace("投入時數：", "投入時數：18.5")

    rewritten = weekly.replace_auto_block(body, summary)
    parsed = weekly.parse_issue(rewritten)
    assert parsed["confirmed_reviews"] == {"llm-d/llm-d-router#4823"}
    assert parsed["manual"]["讀 LMCache 新題目相關的程式碼"] is True
    assert parsed["hours"] == 18.5


def test_settle_and_reminders(plan, data):
    summary = status.build_summary(plan, data, set(), date(2026, 12, 13))
    summary["week"] = status.evaluate_week(plan, data, set(), "2026-W50")
    body = weekly.render_new_body(summary, plan["weeks"][1], [], []).replace("投入時數：", "投入時數：8")
    record = weekly.settle(body, summary)
    assert record["hours"] == 8 and record["total"] == 6
    assert "讀完 pkg/epp/datalayer 並整理架構筆記" in record["unfinished_manual"]

    reminders = weekly.reminders_from_history([{"id": "2026-W49", "hours": 9}, record])
    assert len(reminders) == 2
    assert weekly.reminders_from_history([{"id": "2026-W50", "hours": None}])[0].startswith("上週")


def test_issue_title():
    assert weekly.issue_title("2026-W50", "W6") == "2026-W50 週檢核（W6，12/07–12/13）"


# ---- 網頁資料 ----

def test_history_is_backfilled_from_period_start(plan, data):
    rows = status.history_rows(plan, data, set(), date(2026, 12, 9))
    assert rows[0]["date"] == "2026-11-01" and rows[-1]["date"] == "2026-12-09"
    by_date = {r["date"]: r for r in rows}
    assert by_date["2026-11-16"]["llm-d-router"]["merged"] == 0
    assert by_date["2026-11-17"]["llm-d-router"]["merged"] == 1   # 4293 在 11/17 merge
    assert by_date["2026-11-28"]["llm-d-router"]["merged"] == 3
    assert by_date["2026-12-07"]["llm-d-router"]["reviews"] == 0
    assert by_date["2026-12-08"]["llm-d-router"]["reviews"] == 1   # 4801；4823 是空白 approve
    assert by_date["2026-11-28"]["llm-d-router"]["open"] == 0
    assert by_date["2026-11-29"]["llm-d-router"]["open"] == 1      # 4765 在 11/29 開



def test_summary_lists_for_site(plan, data):
    summary = status.build_summary(plan, data, set(), date(2026, 12, 9))
    router = summary["projects"]["llm-d-router"]
    prs = {pr["number"]: pr for pr in router["prs"]}
    assert prs[4335]["dirs"] == [] and prs[4335]["docs_dirs"] == ["A"]
    assert prs[4765]["state"] == "OPEN" and prs[4765]["dirs"] == ["A"]
    assert [r["number"] for r in router["review_list"]] == [4801, 4823]  # 4500 在計畫開始前
    assert [r["pending"] for r in router["review_list"]] == [False, True]
    assert summary["projects"]["lmcache"]["prs"][0]["state"] == "DRAFT"


def test_baseline_guard(plan, data):
    from tracker.__main__ import check_against_baseline
    assert check_against_baseline(plan, data) == ["llm-d-router: merged 3 < 基準 6"]
    for project in data["projects"].values():
        project["authored_prs"] = []
    assert len(check_against_baseline(plan, data)) == 3  # lmcache 基準是 0，不會報


def test_annual_roadmap_and_upcoming(plan, data):
    summary = status.build_summary(plan, data, set(), date(2026, 12, 9))
    annual = {(t["project"], t["metric"]): t for t in summary["annual"]}
    assert annual[("vllm", "merged")]["value"] == 1 and annual[("vllm", "merged")]["target"] == 10
    assert annual[("lmcache", "owner_listed")]["status"] == status.OPEN
    roadmap = {q["id"]: q for q in summary["roadmap"]}
    assert [q["state"] for q in summary["roadmap"]] == ["current", "future", "future", "future"]
    assert all(t["status"] == status.UPCOMING for t in roadmap["Q3"]["targets"])
    assert roadmap["Q1"]["targets"][0]["required"] is True
    assert [w["label"] for w in summary["upcoming_weeks"]] == ["W7", "W8", "W9"]


def test_issue_body_never_links_upstream(plan, data):
    """週 Issue 不可出現會被 GitHub 自動連結的上游引用。"""
    import re
    summary = status.build_summary(plan, data, set(), date(2026, 12, 9))
    body = weekly.render_new_body(summary, plan["weeks"][1], [], [])
    outside_code = re.sub(r"`[^`]*`", "", body)
    assert not re.search(r"[\w.-]+/[\w.-]+#\d+", outside_code)
    assert "github.com/" not in body
    # 舊格式（沒有反引號）的勾選也還認得
    assert weekly.parse_issue("<!-- auto:start -->\n- [x] a/b#1 已讀完 diff\n<!-- auto:end -->")["confirmed_reviews"] == {"a/b#1"}


def test_resolved_reviews_and_focus(plan, data):
    vllm = data["projects"]["vllm"]
    vllm["reviewed_prs"] = [
        # 有實質 review，PR 在 12/12 merge：12/12 起計入
        {**conftest_reviewed(70001, "MERGED", "2026-12-10T01:00:00Z", True), "merged_at": "2026-12-12T01:00:00Z",
         "files": ["rust/src/server/src/lib.rs"]},
        # 有實質 review，PR 還開著：不計入
        {**conftest_reviewed(70002, "OPEN", "2026-12-10T01:00:00Z", True), "files": ["vllm/v1/engine/core.py"]},
        # 只有空白 approve：不計入
        {**conftest_reviewed(70003, "CLOSED", "2026-12-10T01:00:00Z", False), "closed_at": "2026-12-11T01:00:00Z"},
    ]
    assert [pr["number"] for pr, _ in m.resolved_reviews(vllm)] == [70001]
    assert m.resolved_reviews(vllm, until=date(2026, 12, 11)) == []
    vllm_plan = plan["projects"]["vllm"]
    assert m.in_focus(vllm["reviewed_prs"][0], vllm_plan) and m.in_focus(vllm["reviewed_prs"][1], vllm_plan)
    assert not m.in_focus(vllm["reviewed_prs"][2], vllm_plan)

    summary = status.build_summary(plan, data, set(), date(2026, 12, 17))
    annual = {(t["project"], t["metric"]): t for t in summary["annual"]}
    assert annual[("vllm", "reviews_resolved")]["value"] == 1 and annual[("vllm", "reviews_resolved")]["target"] == 45
    assert annual[("vllm", "owner_listed")]["status"] == status.UNKNOWN  # 假資料沒有名單檔
    assert not any(t["project"] == "nvsentinel" for t in summary["annual"])
    assert summary["projects"]["nvsentinel"]["role"] == "auxiliary"
    assert summary["projects"]["vllm"]["reviews_resolved"] == 1
    # 本週（W7）的自動項目有 vLLM review，沒有 NVSentinel
    texts = [i["text"] for i in summary["week"]["auto"]]
    assert "vLLM review 2 則" in texts and not any("NVSentinel" in t for t in texts)


def conftest_reviewed(number, state, when, substantive):
    return {
        "number": number, "title": f"PR {number}", "url": f"https://example.com/pull/{number}", "state": state,
        "author": "someone",
        "reviews": [{"state": "COMMENTED", "submitted_at": when, "has_body": substantive, "inline_comments": 0}],
    }
