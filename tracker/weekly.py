"""週 Issue：產生內容、解析你的勾選與時數、週一結算。

Issue body 分兩部分：
- <!-- auto:start --> 到 <!-- auto:end --> 之間由程式每天改寫；
  其中「待確認的 review」checkbox 的勾選狀態會在改寫前讀出並保留。
- 之外的部分（人工項目、本週紀錄）程式只讀不寫。
"""

import re

from .status import week_range

LABEL = "weekly"
AUTO_START, AUTO_END = "<!-- auto:start -->", "<!-- auto:end -->"
CHECKBOX = re.compile(r"^\s*- \[([ xX])\] (.+?)\s*$")
CONFIRM = re.compile(r"`?([^\s`]+/[^\s`]+#\d+)`? 已讀完 diff")
HOURS = re.compile(r"投入時數[:：]\s*([0-9]+(?:\.[0-9]+)?)")
LOW_HOURS = 10


def ref(repo, number):
    """上游 PR / issue 的寫法：放在 code span 裡。

    GitHub 會把 Issue 內文的 owner/repo#123 自動連結，並在對方 PR 的時間軸留下
    「mentioned this pull request」，維護者點進來就會看到這份週檢核。
    code span 裡的文字不會被連結，也不會留下引用；要點開請用網站上的連結。
    """
    return f"`{repo}#{number}`"


def issue_title(week_id_text, label=None):
    monday, sunday = week_range(week_id_text)
    span = f"{monday:%m/%d}–{sunday:%m/%d}"
    return f"{week_id_text} 週檢核（{label + '，' if label else ''}{span}）"


def parse_checkboxes(text):
    """回傳 {項目文字: 是否勾選}。"""
    result = {}
    for line in text.splitlines():
        match = CHECKBOX.match(line)
        if match:
            result[match.group(2)] = match.group(1).lower() == "x"
    return result


def split_body(body):
    """回傳 (auto 區塊之前, auto 區塊內容, auto 區塊之後)。找不到標記時 auto 為空。"""
    body = body or ""
    if AUTO_START not in body or AUTO_END not in body:
        return body, "", ""
    before, rest = body.split(AUTO_START, 1)
    auto, after = rest.split(AUTO_END, 1)
    return before, auto, after


def parse_issue(body):
    """從 Issue 讀出：人工項目勾選、已確認的 review、投入時數。"""
    _, auto, after = split_body(body)
    confirmed = set()
    for text, checked in parse_checkboxes(auto).items():
        match = CONFIRM.search(text)
        if match and checked:
            confirmed.add(match.group(1))
    hours_match = HOURS.search(after)
    return {
        "manual": parse_checkboxes(after),
        "confirmed_reviews": confirmed,
        "hours": float(hours_match.group(1)) if hours_match else None,
    }


def render_auto_block(summary, confirmed):
    week = summary["week"]
    lines = [AUTO_START, f"### 自動判定（更新於 {summary['generated_at'][:16].replace('T', ' ')} UTC）"]
    if week["auto"]:
        lines += [f"- [{'x' if i['ok'] else ' '}] {i['text']}：{i['note']}" for i in week["auto"]]
    else:
        lines.append("- 本週沒有自動判定的項目")

    waiting, stale, pending = [], [], []
    for project in summary["projects"].values():
        repo = project["repo"]
        for w in project["waiting"]:
            what = "請你 review" if w["kind"] == "review_request" else f"{w['who']} 留言"
            waiting.append(f"- {ref(repo, w['number'])} {w['title']}：{what}（{w['since'][:10]}）")
        for issue in project["stale_claims"]:
            stale.append(f"- {ref(repo, issue['number'])} {issue['title']}：認領 {issue['days']} 天")
        for review in project["pending_reviews"]:
            key = f"{repo}#{review['number']}"
            mark = "x" if key in confirmed else " "
            pending.append(f"- [{mark}] {ref(repo, review['number'])} 已讀完 diff")

    lines += ["", "### 等待我回覆"] + (waiting or ["- 無"])
    lines += ["", "### 認領超過 5 天未開 PR"] + (stale or ["- 無"])
    lines += ["", "### 待確認的 review（只有空白 approve）", "讀過 diff 才勾選；沒勾的不計入 review 數。"]
    lines += pending or ["- 無"]
    lines.append(AUTO_END)
    return "\n".join(lines)


def render_new_body(summary, plan_week, reminders, carry_over):
    week = summary["week"]
    parts = []
    if reminders:
        parts += [f"> {r}" for r in reminders] + [""]
    parts.append(render_auto_block(summary, set()))
    parts += ["", "### 人工項目"]
    manual = [i["text"] for i in (plan_week or {}).get("items", []) if i["type"] == "manual"]
    parts += [f"- [ ] {text}" for text in manual] or ["- 無"]
    if carry_over:
        parts += ["", "### 延續（上週未完成）"] + [f"- [ ] {text}" for text in carry_over]
    parts += ["", "### 本週紀錄", "投入時數：", "備註：", ""]
    if not week["planned"]:
        parts.insert(0, "> 這一週還沒有在 plan.yaml 排目標。\n")
    return "\n".join(parts)


def replace_auto_block(body, summary):
    """改寫 auto 區塊，保留你在「待確認的 review」打的勾。"""
    before, auto, after = split_body(body)
    if not auto:
        return body
    already = parse_issue(body)["confirmed_reviews"]
    return before + render_auto_block(summary, already) + after


def reminders_from_history(previous_weeks):
    """依前幾週的結算紀錄產生提醒。previous_weeks：由舊到新。"""
    reminders = []
    if not previous_weeks:
        return reminders
    last = previous_weeks[-1]
    if last.get("hours") is None:
        reminders.append(f"上週（{last['id']}）沒有填投入時數。")
        return reminders
    if last["hours"] < LOW_HOURS:
        reminders.append(
            f"上週投入 {last['hours']:g} 小時，低於 {LOW_HOURS}：本週只做 llm-d-router 的 2 則 review 與 LMCache 進行中 PR 的回覆，其餘暫停（調整規則第 1 條）。"
        )
        if len(previous_weeks) >= 2:
            before = previous_weeks[-2]
            if before.get("hours") is not None and before["hours"] < LOW_HOURS:
                reminders.append("已連續兩週低於 10 小時：請在備註寫原因，季度更新時重排比例（調整規則第 2 條）。")
    return reminders


def settle(issue_body, summary_at_week_end):
    """週結算紀錄：自動判定在週末的結果、人工勾選、時數。"""
    parsed = parse_issue(issue_body)
    week = summary_at_week_end["week"]
    manual = parsed["manual"]
    auto_ok = sum(1 for i in week["auto"] if i["ok"])
    manual_ok = sum(1 for checked in manual.values() if checked)
    total = len(week["auto"]) + len(manual)
    return {
        "id": week["id"],
        "label": week["label"],
        "start": week["start"],
        "end": week["end"],
        "reduced": week["reduced"],
        "auto": week["auto"],
        "manual": manual,
        "hours": parsed["hours"],
        "done": auto_ok + manual_ok,
        "total": total,
        "completion": round((auto_ok + manual_ok) / total, 3) if total else None,
        "unfinished_manual": [text for text, checked in manual.items() if not checked],
    }


def settle_comment(record):
    lines = [f"**{record['id']} 結算**：完成 {record['done']}/{record['total']}。"]
    if record["hours"] is not None:
        lines.append(f"投入 {record['hours']:g} 小時。")
    missed = [i["text"] for i in record["auto"] if not i["ok"]] + record["unfinished_manual"]
    if missed:
        lines += ["", "未完成："] + [f"- {text}" for text in missed]
    return "\n".join(lines)
