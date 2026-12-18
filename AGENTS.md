# 給導入 Agent 的操作流程

任務是讓一所醫院在自己的 GitHub 帳號或組織下獨立運作。請用繁體中文說明，先完成安全的本機試算。不可修改上游範本或其他院所的庫。若只能閱讀文字，請說明需要能執行 Git、Python 與 GitHub CLI 的環境，不宣稱已部署。

## 1. 確認需求

一次詢問公開顯示院名、GitHub owner、小寫英文短名和 Excel 來源（私人 GitHub 或指定 Google Drive 檔）。已有答案不要再問。說明公開資料與院內資料的界線。禁止索取病人資料、密碼、私鑰或完整清單。只接受院方自行在指定私人位置填入機密。

## 2. 本機產生及驗證

1. 記錄範本來源和 commit。核對 Python 3.12、Node.js 22、Git、gh；安裝套件前說明用途與範圍。使用獨立的 Python 虛擬環境。請勿修改全域設定。
2. 在範本根目錄安裝 `python -m pip install -r blueprints/formulary/requirements.txt`。執行 `python -B verify_template.py`。這會用兩組虛構資料驗證隔離、變更與拒絕條件。
3. 在其他 Git 專案以外選不存在的新目錄。以院方實際值執行 `python init_hospital.py --owner OWNER --slug SLUG --name "院方名稱" --out ../new-hospital`。檢查產生的 public、private 及預期網址。名稱僅為參數，禁止直接拼接為未轉義的 shell。
4. 公開目錄執行 `npm ci`、`npm test`、`npx playwright install chromium`、`npm run prepare:e2e`、`npm run test:e2e`。必要時以 `python scripts/serve_static.py --directory output/e2e/site --port 4173` 在 localhost 預覽。讓主管看桌機與手機範例，標明虛構資料。確認查詢、Enter、官方入口及頁尾署名。
5. 私人目錄執行 `python -B -m unittest discover -s tests`。用 `python formulary.py --sample ../院內清單範例.xlsx` 產生範例，提醒刪除示範列。絕不把正式清單放在模板或公開目錄。測試失敗要修正後重跑。
6. 提供兩個目標全名、公開可見範圍、Actions 用量及可能費用。若院方不允許任何院內資料上 GitHub，僅在核准電腦做本機比對，勿建立有實際清單的雲端流程。

## 3. 建立兩個空白庫

取得新院授權後再建立。確認 `gh auth status` 和使用者的 owner 權限。兩個目標名稱須未被使用，連線或權限錯誤不能當成可用。先建立私人庫並回讀 private=true，再建立公開庫。兩者都不可沿用範本 Git 歷史、上游的 data-state、核准紀錄、Secrets 或部署金鑰。

下列示意中先以實際值取代大寫變數。分別在各自產生的目錄執行。用院方認可的 Git 作者身分和分支規則。先檢查 .gitignore、機密和預計提交的路徑。只提交產生的原始碼、文件、必要測試與工作流程。不要提交預覽、Excel、.venv、node_modules、執行結果或憑證。禁止強推，失敗時先查遠端現況。

```sh
gh repo create OWNER/SLUG-formulary --private
gh repo view OWNER/SLUG-formulary --json nameWithOwner,visibility
gh repo create OWNER/SLUG-drug-site --public
gh repo view OWNER/SLUG-drug-site --json nameWithOwner,visibility
```

各自初始化新的 Git 歷史。覆核後依院方許可推送至對應的 main，確認預設分支、兩邊的可見性和 Actions。不要用範本根目錄當作推送來源。若因權限失敗，保留本機進度，不可用公開庫替代私人庫。

## 4. 啟用、驗收與交付

- 逐項依產生後的公開庫 docs/operations.md 設定。實際確認 Pages、環境 reviewer 及權限，再設定對應變數。主管另行核准後才下載九來源和五張初次試跑。禁止以測試 fixture、其他院的資料或空白資料代替。建庫需要多輪，公開資料請按授權與流量限制更新。
- 正式發布前說明公開範圍並取得核准。確認實際網址、release.json、兩個 SHA、審核、部署和 smoke 全部通過。首次自動更新需再核對 GitHub run。不要把預期網址當作已上線。
- 再依私人庫 docs/operations.md 選清單來源，讓院方自行設定 Secrets 或上傳。檢查私人報告，不要在對話或外部公開日誌貼逐筆內容。藥師確認後再啟用自動寫入。獨立的公告監測先手動測一次，未授權不得開每小時排程。遇 403 或日期不明須揭露。
- 交付兩個庫、網站、上傳位置、更新時程、停止及復原方法、實測結果、尚待人工處理事項與負責人。區分已驗證、待核准及受阻。不要替使用者宣稱通過臨床、資安或法遵驗收。
