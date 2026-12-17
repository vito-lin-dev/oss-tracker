"""讀取並檢查 plan.yaml。

其他模組只透過這裡取得目標設定，不直接讀 YAML。
"""

from datetime import date
from pathlib import Path

import yaml

PLAN_PATH = Path(__file__).resolve().parent.parent / "plan.yaml"

METRICS = {"merged", "reviews", "reviews_resolved", "merged_in_target", "features", "prs_resolved", "owner_listed", "manual"}
NUMERIC_METRICS = {"merged", "reviews", "reviews_resolved", "merged_in_target", "features"}
CHECKS = {
    "reviews", "merged", "pr_opened", "opened_in_target", "issue_opened",
    "pr_activity", "pr_merged", "draft_for_issue", "ready_for_issue",
    "no_waiting", "feature_count",
}


class PlanError(ValueError):
    pass


def load_plan(path=PLAN_PATH):
    with open(path, encoding="utf-8") as f:
        plan = yaml.safe_load(f)
    validate(plan)
    return plan


def validate(plan):
    """寫錯的目標檔在這裡就擋下來，不要等到每日執行才失敗。"""
    errors = []
    projects = plan.get("projects") or {}

    for key in ("user", "timezone", "period", "projects", "quarters", "weeks"):
        if key not in plan:
            errors.append(f"缺少頂層欄位 {key}")

    for key, project in projects.items():
        if "repo" not in project:
            errors.append(f"projects.{key} 缺少 repo")

    groups = [("年目標", plan.get("annual", []))]
    for quarter in plan.get("quarters", []):
        if not isinstance(quarter.get("start"), date) or not isinstance(quarter.get("end"), date):
            errors.append(f"季度 {quarter.get('id')} 的 start/end 必須是日期")
        groups.append((f"季度 {quarter.get('id')}", quarter.get("gates", []) + quarter.get("milestones", [])))
    for group_name, targets in groups:
        for target in targets:
            where = f"{group_name} 的 {target.get('label', target)}"
            if target.get("metric") in NUMERIC_METRICS and not isinstance(target.get("min"), int):
                errors.append(f"{where}：需要整數 min")
            if target.get("project") not in projects:
                errors.append(f"{where}：未知的 project")
            if target.get("metric") not in METRICS:
                errors.append(f"{where}：未知的 metric {target.get('metric')}")
            if target.get("metric") == "prs_resolved" and not target.get("prs"):
                errors.append(f"{where}：prs_resolved 需要 prs")

    seen_weeks = set()
    for week in plan.get("weeks", []):
        week_id = week.get("id", "")
        if week_id in seen_weeks:
            errors.append(f"週次 {week_id} 重複")
        seen_weeks.add(week_id)
        for item in week.get("items", []):
            where = f"週次 {week_id} 的「{item.get('text', '')}」"
            if item.get("type") not in ("auto", "manual"):
                errors.append(f"{where}：type 必須是 auto 或 manual")
            if not item.get("text"):
                errors.append(f"{where}：缺少 text")
            if item.get("type") != "auto":
                continue
            check = item.get("check")
            if check not in CHECKS:
                errors.append(f"{where}：未知的 check {check}")
            project = item.get("project")
            if project is not None and project not in projects:
                errors.append(f"{where}：未知的 project {project}")
            if project is None and check != "no_waiting":
                errors.append(f"{where}：只有 no_waiting 可以省略 project")
            if check in ("pr_activity", "pr_merged") and "pr" not in item:
                errors.append(f"{where}：需要 pr")
            if check in ("draft_for_issue", "ready_for_issue") and "issue" not in item:
                errors.append(f"{where}：需要 issue")
            if check == "opened_in_target" and item.get("dir") not in projects.get(project, {}).get("target_dirs", {}):
                errors.append(f"{where}：dir 不在該專案的 target_dirs")

    if errors:
        raise PlanError("plan.yaml 有錯誤：\n- " + "\n- ".join(errors))


def find_week(plan, week_id):
    for week in plan["weeks"]:
        if week["id"] == week_id:
            return week
    return None


def find_quarter(plan, day):
    for quarter in plan["quarters"]:
        if quarter["start"] <= day <= quarter["end"]:
            return quarter
    return None


if __name__ == "__main__":
    load_plan()
    print("plan.yaml OK")
