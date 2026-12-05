"""data/summary.json → README.md。"""

from datetime import date, datetime, timezone

from .status import STATUS_LABEL

STALE_HOURS = 36


def _link(repo, number, url=None):
    return f"[{repo.split('/')[-1]}#{number}]({url or f'https://github.com/{repo}/pull/{number}'})"


def _value_text(target):
    if "target" not in target:
        if target["status"] == "unknown":
            return "無法判定"
        if target["value"]:
            return "是"
        pending = ", ".join(f"#{n}" for n in target["detail"])
        return f"否（尚未有結論：{pending}）" if pending else "否"
    return f"{target['value']} / {target['target']}"


def _expected_text(target):
    return f"{target['expected']:g}" if "expected" in target else ""


def _health(summary, now):
    generated = datetime.fromisoformat(summary["generated_at"])
    age_hours = (now - generated).total_seconds() / 3600
    lines = []
    if age_hours > STALE_HOURS:
        lines.append(f"> **資料已超過 {age_hours:.0f} 小時沒有更新**，請檢查 Actions 的 daily workflow 是否失敗或被停用。")
    expiration = summary.get("token_expiration")
    if expiration:
        expires = datetime.strptime(expiration[:10], "%Y-%m-%d").date()
        days_left = (expires - now.date()).days
        if days_left <= 30:
            lines.append(f"> **TRACKER_TOKEN 將在 {days_left} 天後到期**（{expires}），到期後每日更新會失敗，請換新 token。")
    return lines


def render(summary, plan, now=None):
    now = now or datetime.now(timezone.utc)
    quarter = summary["quarter"]
    week = summary["week"]
    projects = summary["projects"]
    out = []

    out.append("# OSS roadmap 2026-12 至 2027-11")
    out.append("")
    out.append(
        f"[@{plan['user']}](https://github.com/{plan['user']}) 的開源貢獻進度，每天自動更新。"
        f"資料時間 {summary['generated_at'].replace('T', ' ')[:16]} UTC。"
    )
    out.append("")
    out.extend(_health(summary, now))
    if out[-1] != "":
        out.append("")

    # 長期目標
    out.append("## 年度目標")
    out.append("")
    out.append("| 專案 | 定位 | 目標 | 現況 |")
    out.append("| --- | --- | --- | --- |")
    for key, project in projects.items():
        if project["role"] == "auxiliary":
            continue
        if project["owner"] is True:
            state = "已列入 " + ", ".join(f"{path} 第 {', '.join(map(str, lines))} 行" for path, lines in project["owner_hits"].items())
        elif project["owner"] is False:
            state = "尚未列入"
        elif plan["projects"][key].get("owner_files"):
            state = "無法判定（owner 檔讀不到）"
        else:
            state = f"merged {project['merged']}，review {project['reviews']}"
        role = {"maintainer": "maintainer 目標", "depth": "深度目標"}.get(project["role"], project["role"])
        out.append(f"| [{project['name']}](https://github.com/{project['repo']}) | {role} | {project['goal']} | {state} |")
    out.append("")

    # 季度
    if quarter:
        out.append(f"## {quarter['id']}（{quarter['start']} 至 {quarter['end']}），第 {quarter['week_number']} 週")
        out.append("")
        out.append(f"季度已過 {quarter['fraction'] * 100:.0f}%。「應到」是照時間比例推算現在應該累積到的數量，降載週以半週計。")
        out.append("")
        out.append("| 類型 | 項目 | 現在 | 應到 | 狀態 |")
        out.append("| --- | --- | --- | --- | --- |")
        for kind, targets in (("關卡", quarter["gates"]), ("里程碑", quarter["milestones"])):
            for target in targets:
                out.append(
                    f"| {kind} | {target['label']} | {_value_text(target)} | {_expected_text(target)} "
                    f"| {STATUS_LABEL[target['status']]} |"
                )
        out.append("")
        failed = [g for g in quarter["gates"] if g["status"] != "done" and g.get("on_fail")]
        if quarter["is_last_day"] or date.fromisoformat(summary["today"]) > date.fromisoformat(quarter["end"]):
            if quarter["gates_passed"]:
                out.append("**季末判定：通過。**")
            else:
                out.append("**季末判定：未通過。** 依計畫的處置：")
                out.append("")
                out.extend(f"- {g['label']}：{g['on_fail']}" for g in failed)
            out.append("")

    # 本週
    out.append(f"## 本週 {week['id']}{'（' + week['label'] + '）' if week['label'] else ''}，{week['start']} 至 {week['end']}")
    out.append("")
    if week.get("issue_url"):
        out.append(f"週檢核 Issue：{week['issue_url']}")
        out.append("")
    if not week["planned"]:
        out.append("這一週還沒有排目標。季度結算時在 plan.yaml 的 weeks 加上。")
        out.append("")
    for item in week["auto"]:
        out.append(f"- [{'x' if item['ok'] else ' '}] {item['text']}：{item['note']}")
    for text in week["manual"]:
        out.append(f"- {text}（人工，在週 Issue 勾選）")
    out.append("")

    # 各專案
    out.append("## 各專案")
    out.append("")
    out.append("merged 含計畫開始前的數量；review 從 2026-12-01 起算，只計入有具體意見的 review（空白 approve 需在週 Issue 確認讀過 diff）。")
    out.append("")
    out.append("| 專案 | merged | open | review | 本月 merged | 本月 review |")
    out.append("| --- | --- | --- | --- | --- | --- |")
    for project in projects.values():
        targets = project["month"]["targets"]
        month_merged = f"{project['month']['merged']}" + (f" / {targets['merged']}" if "merged" in targets else "")
        month_reviews = f"{project['month']['reviews']}" + (f" / {targets['reviews']}" if "reviews" in targets else "")
        out.append(
            f"| {project['name']} | {project['merged']} | {project['open']} | {project['reviews']} "
            f"| {month_merged} | {month_reviews} |"
        )
    out.append("")

    for key, project in projects.items():
        if "target_dirs" not in project:
            continue
        out.append(f"### {project['name']} 候選落點")
        out.append("")
        out.append("| 候選 | 範圍 | merged 程式 PR | 只改文件 |")
        out.append("| --- | --- | --- | --- |")
        for dir_key, info in project["target_dirs"].items():
            code = ", ".join(f"#{n}" for n in info["code"]) or "無"
            docs = ", ".join(f"#{n}" for n in info["docs"]) or "無"
            out.append(f"| {dir_key} | {info['label']} | {len(info['code'])}（{code}） | {docs} |")
        out.append("")

    # 待處理
    todo = []
    for project in projects.values():
        repo = project["repo"]
        for w in project["waiting"]:
            what = "請你 review" if w["kind"] == "review_request" else f"{w['who']} 留言等你回覆"
            todo.append(f"- {_link(repo, w['number'], w['url'])} {w['title']}：{what}（{w['since'][:10]}）")
        for issue in project["stale_claims"]:
            todo.append(f"- [{repo.split('/')[-1]}#{issue['number']}]({issue['url']}) 認領 {issue['days']} 天，還沒有 PR")
        for review in project["pending_reviews"]:
            todo.append(f"- {_link(repo, review['number'], review['url'])} 只有空白 approve，讀過 diff 的話在週 Issue 勾選")
        for pr in project.get("unclassified", []):
            todo.append(f"- {_link(repo, pr['number'], pr['url'])} 已 merge，確認是否算 important feature 後更新 plan.yaml")
    out.append("## 待處理")
    out.append("")
    out.extend(todo or ["目前沒有。"])
    out.append("")

    out.append("---")
    out.append("")
    out.append("目標定義在 [plan.yaml](plan.yaml)；此檔案由 GitHub Actions 自動產生，請不要手動修改。")
    out.append("")
    return "\n".join(out)
