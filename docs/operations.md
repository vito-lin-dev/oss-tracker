# 操作說明

data/ 由 GitHub Actions 產生，不要手動修改。dashboard 在 https://vito-lin-dev.github.io/oss-tracker/ ，由 site/ 讀 data/*.json 呈現。你會動到的只有 `plan.yaml` 與週 Issue。

## 第一次設定

1. 把這個 repo 推上 GitHub（main 分支）。
2. 建立 fine-grained personal access token：Settings → Developer settings → Fine-grained tokens → Generate new token。Repository access 選 **Public repositories**，不需要任何權限，到期日設一年。到這個 repo 的 Settings → Secrets and variables → Actions 新增 secret `TRACKER_TOKEN`，值填這個 token。Actions 內建的 `GITHUB_TOKEN` 搜尋不到其他 repo 的 PR，所以需要它。
3. （建議）Settings → Secrets and variables → Actions 新增 secret `DENYLIST`：一行一個不能出現在公開內容的字串（公司名稱、內部主機名稱、內部網域）。沒設定就略過檢查。
4. Settings → Pages → Build and deployment 的 Source 選 **GitHub Actions**。
5. Actions → tracker → Run workflow，手動跑第一次；跑完會自動觸發 pages 部署。
6. 對帳：網頁 PR 區塊或 `data/summary.json` 的 merged 應該是 LMCache 0、llm-d-router 6、vLLM 1、NVSentinel 5，再加上 12/01 之後新 merge 的數量。數字不同時先檢查規則，不要改基準。

## 每週

- 每週一台北 00:07 結算上週 Issue 並關閉，同時開本週 Issue。
- 每天台北 06:17 更新本週 Issue 的「自動判定」區塊。
- 週日檢核：回覆「等待我回覆」的 PR、勾選人工項目、確認空白 approve 是否讀過 diff、填「投入時數：」後面的數字。
- 「自動判定」區塊每天會被改寫，只有「待確認的 review」的勾選會保留；其他筆記寫在區塊外面。

## 每季（W13）

1. 看網頁「本季」的季末判定；未通過時依顯示的處置調整。
2. 在 `plan.yaml` 的 `quarters` 加上下一季的 `gates` 與 `milestones`，`weeks` 加上下一季 13 週的項目。舊的週次保留。
3. 開 PR 讓 check workflow 驗證 `plan.yaml`，通過後 merge，再手動跑一次 tracker。

## 常改的欄位

- LMCache 的 feature 被維護者確認後，把 PR 編號加進 `projects.lmcache.features`。
- 進入硬體 bring-up 期間，把 `hardware_bringup` 改成 `true`。

## 本機執行

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest -q
GITHUB_TOKEN=$(gh auth token) .venv/bin/python -m tracker run --dry-run   # 抓真實資料，只印出各專案數字，不寫檔、不改 Issue
# 預覽網頁：把 site/ 與 data/*.json 放在一起再開本機 server
mkdir -p /tmp/site/data && cp site/* /tmp/site/ && cp data/*.json /tmp/site/data/ && python3 -m http.server -d /tmp/site 8000
```

## 停用

Actions 頁面停用 tracker workflow 即可，資料與 Issue 都會保留。
