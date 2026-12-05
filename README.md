# OSS roadmap 2026-12 至 2027-11

[@vito-lin-dev](https://github.com/vito-lin-dev) 的開源貢獻進度，每天自動更新。資料時間 2026-12-05 01:12 UTC。

## 年度目標

| 專案 | 定位 | 目標 | 現況 |
| --- | --- | --- | --- |
| [LMCache](https://github.com/LMCache/LMCache) | maintainer 目標 | 名字列入 MAINTAINERS.md | 尚未列入 |
| [llm-d-router](https://github.com/llm-d/llm-d-router) | maintainer 目標 | CODEOWNERS 的一個目錄列入本人 | 尚未列入 |
| [vLLM](https://github.com/vllm-project/vllm) | 深度目標 | Rust frontend 與 engine lifecycle 區域 owner 認得的貢獻者 | merged 0，review 0 |
| [NVSentinel](https://github.com/NVIDIA/NVSentinel) | 深度目標 | 列入 OWNERS 或 OWNERS_ALIASES 的 reviewer | 尚未列入 |

## Q1（2026-12-01 至 2027-02-28），第 1 週

季度已過 4%。「應到」是照時間比例推算現在應該累積到的數量，降載週以半週計。

| 類型 | 項目 | 現在 | 應到 | 狀態 |
| --- | --- | --- | --- | --- |
| 關卡 | LMCache 第一個 merged PR（年資起算日） | 0 / 1 | 0 | 達標 |
| 關卡 | llm-d-router review 累計 20 則 | 0 / 20 | 0.8 | 達標 |
| 里程碑 | 目標目錄內 merged PR 2 個 | 0 / 2 | 0.1 | 達標 |
| 里程碑 | #4765 有結論 | 否（尚未有結論：#4765） |  | 未完成 |
| 里程碑 | 計畫開始時的 6 個 open PR 全部有結論 | 否（尚未有結論：#64069, #64768, #64991, #64995, #68709, #70611） |  | 未完成 |
| 里程碑 | vLLM merged 累計 4 個 | 0 / 4 | 0.2 | 達標 |
| 里程碑 | NVSentinel review 累計 3 則 | 0 / 3 | 0.1 | 達標 |

## 本週 2026-W49（W1），2026-11-30 至 2026-12-06

週檢核 Issue：https://github.com/vito-lin-dev/oss-tracker/issues/1

- [ ] 推進 llm-d-router #4765：找不到這個 PR
- [ ] llm-d-router review 2 則：0/2
- LMCache #4698 確認無人認領後留言認領（人工，在週 Issue 勾選）
- LMCache 建立開發環境（uv、pre-commit）（人工，在週 Issue 勾選）
- vLLM 6 個 open PR 逐一回覆未處理的意見（人工，在週 Issue 勾選）

## 各專案

merged 含計畫開始前的數量；review 從 2026-12-01 起算，只計入有具體意見的 review（空白 approve 需在週 Issue 確認讀過 diff）。

| 專案 | merged | open | review | 本月 merged | 本月 review |
| --- | --- | --- | --- | --- | --- |
| LMCache | 0 | 0 | 0 | 0 / 1 | 0 / 2 |
| llm-d-router | 0 | 0 | 0 | 0 / 1 | 0 / 8 |
| vLLM | 0 | 0 | 0 | 0 / 1 | 0 |
| NVSentinel | 0 | 0 | 0 | 0 | 0 / 1 |
| Agent Router | 0 | 0 | 0 | 0 | 0 |

### llm-d-router 候選落點

| 候選 | 範圍 | merged 程式 PR | 只改文件 |
| --- | --- | --- | --- |
| A | datalayer 與 metrics | 0（無） | 無 |
| B | kvevents 與 prefix cache | 0（無） | 無 |
| C | latency 與 SLO plugin | 0（無） | 無 |

## 待處理

目前沒有。

---

目標定義在 [plan.yaml](plan.yaml)；此檔案由 GitHub Actions 自動產生，請不要手動修改。
