"""用假的 GitHub 物件跑一次完整的週 Issue 流程：建立 → 勾選 → 隔週結算並開新 Issue。"""

from datetime import date

import tracker.__main__ as main


class FakeGitHub:
    def __init__(self):
        self.issues = {}
        self.comments = []

    def list_issues(self, repo, label, state="open"):
        return [i for i in self.issues.values() if i["state"] == "open"]

    def create_issue(self, repo, title, body, labels):
        number = len(self.issues) + 1
        issue = {"number": number, "title": title, "body": body, "state": "open",
                 "html_url": f"https://github.com/{repo}/issues/{number}"}
        self.issues[number] = issue
        return issue

    def update_issue(self, repo, number, **fields):
        self.issues[number].update(fields)

    def comment_issue(self, repo, number, body):
        self.comments.append((number, body))


def test_weekly_issue_lifecycle(plan, data, tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DATA", tmp_path)
    gh = FakeGitHub()

    # 週三：建立 W50 的 Issue
    url, confirmed, _ = main.handle_issues(gh, "me/oss-tracker", plan, data, set(), date(2026, 12, 9), False)
    assert url.endswith("/issues/1")
    issue = gh.issues[1]
    assert issue["title"].startswith("2026-W50 ")

    # 你在 Issue 上勾選並填時數
    issue["body"] = (issue["body"]
                     .replace("- [ ] `llm-d/llm-d-router#4823` 已讀完 diff", "- [x] `llm-d/llm-d-router#4823` 已讀完 diff")
                     .replace("- [ ] LMCache 新題目寫出會失敗的回歸測試", "- [x] LMCache 新題目寫出會失敗的回歸測試")
                     .replace("投入時數：", "投入時數：7"))

    # 週四：每日更新不會蓋掉人工勾選；確認過的 review 從待確認移到計數（run() 會存進 confirmed_reviews.json）
    _, confirmed, _ = main.handle_issues(gh, "me/oss-tracker", plan, data, confirmed, date(2026, 12, 10), False)
    assert "llm-d/llm-d-router#4823" in confirmed
    assert "#4823 已讀完 diff" not in gh.issues[1]["body"]
    assert "llm-d-router review 2 則：2/2（#4801, #4823）" in gh.issues[1]["body"]
    assert "- [x] LMCache 新題目寫出會失敗的回歸測試" in gh.issues[1]["body"]

    # 下週一：結算 W50、關閉，開 W51，並帶入低時數提醒與未完成項目
    url, confirmed, _ = main.handle_issues(gh, "me/oss-tracker", plan, data, confirmed, date(2026, 12, 14), False)
    assert gh.issues[1]["state"] == "closed"
    assert "llm-d/llm-d-router#4823" in confirmed
    record = main.read_json(tmp_path / "weeks" / "2026-W50.json", None)
    assert record["hours"] == 7
    review_item = next(i for i in record["auto"] if i["text"] == "llm-d-router review 2 則")
    assert review_item["ok"] is True  # 勾選確認後 4823 計入
    new = gh.issues[2]
    assert new["title"].startswith("2026-W51 ")
    assert "低於 10" in new["body"]
    assert "- [ ] 讀完 pkg/epp/datalayer 並整理架構筆記" in new["body"]  # 延續


def test_manual_items_follow_issue_ticks(plan, data):
    planned = ["讀 LMCache 新題目相關的程式碼", "寫測試"]
    assert main.manual_items(planned, "") == [{"text": t, "done": False} for t in planned]
    body = "<!-- auto:start -->\n- [x] 自動項目\n<!-- auto:end -->\n### 人工項目\n- [x] 讀 LMCache 新題目相關的程式碼\n- [ ] 寫測試\n"
    assert main.manual_items(planned, body) == [
        {"text": "讀 LMCache 新題目相關的程式碼", "done": True},
        {"text": "寫測試", "done": False},
    ]
