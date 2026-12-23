# 主管操作手冊

1. 先確認本庫有 Private 標記，且公開庫已成功建立 data-state。第一次只試算，暫不開啟 FORMULARY_LIVE。請勿把正式 Excel 上傳到對話、公開站、範本或 GitHub Issue。
2. 由院方選擇一種來源。請依院方資安規定決定是否可將院內資料交給 GitHub 私人庫及 Actions 處理。兩種方案的結果都會寫進私人庫歷史。不同意時只在核准的院內電腦執行本機比對。
3. 在私人庫 Actions 選 Private formulary → Run workflow，先不勾 apply。開啟本次 private-result，在院內核對筆數、例外、藥證與健保條文。確認後才設 FORMULARY_LIVE=true，再手動勾 apply 執行。請確認兩次來源版本相同。正式結果見 active/mapping.csv 及 active/summary.json。
4. 之後每日台灣時間 05:37 檢查。變更 Excel、官方對照或跨效期才重建。清單日期倒退、減少逾一成、來源破損或過期時中止。不要竄改舊摘要。請核對輸入，仍有疑義則停用 FORMULARY_LIVE，另案人工覆核。
5. 報告中的查詢網址只帶健保碼。點擊後該碼會出現在網站網址及瀏覽紀錄。自動比對只讀整批公開資料，不把院內清單傳給公開網站。私人 Actions 附件保留七天。

## 私人 GitHub 上傳

設 repository variable INPUT_SOURCE=repository。從私人庫 Add file → Upload files，在 inbox 目錄上傳並取代 formulary.xlsx，提交至 main。啟用後該檔的 push 也會觸發比對。檔案會保留在 Git 歷史內。若不能保留原始 Excel，請使用下方 Drive 方式。

## 限定存取的 Google Drive

由院方啟用 Drive API，建立專用服務帳號，只授予指定 Excel 檔的檢視權。不得開放知道連結的任何人。限原始 .xlsx，不轉成 Google 試算表。在私人庫的 GitHub Actions Secrets 設 DRIVE_READER_JSON（由授權人直接填入服務帳號 JSON）及 DRIVE_XLSX_ID（檔案 ID），變數 INPUT_SOURCE=drive。不要將憑證交給 Agent。若政策不允許服務帳號金鑰，請另選經核准的方式。

更新時以「管理版本」上傳新版，保留檔案 ID。換檔案才要更新 ID。讀取失敗不會改用另一來源。[Drive 下載文件](https://developers.google.com/workspace/drive/api/guides/manage-downloads)

## 監測與停用

在自家公開庫選一個已核對的 data-state 完整 commit SHA 設為 NHI_BASELINE_SHA。先手動執行 NHI notice review。只有確認可用、費用及院方授權後，才把 NHI_MONITOR_ENABLED 設為 true，每小時第 17 分鐘執行。還原 false 即停用。預設關閉。此流程不寄信、不改正式條文。

優先檢查 RSS，失敗時讀法規公告首頁。公告日、發文日分欄，生效日僅取修訂對照表明文。新發現仍為待核對。核准的公告索引初始為空陣列，藥師確認後才加入 nhi_notices.json，各項欄位為 number、topic、posted、issued、chapters（章號陣列）、url、pdf、sha256。日期格式 YYYY-MM-DD。更正、延後或廢止須檢視取代關係。403 時仍保留部分結果，不能推論沒有異動。未列章節的品項需人工核對。

本機由私人庫執行以下指令，路徑指向已核對的自家公開資料副本。監測另需 Poppler 及已確認的 active 結果。輸出一律用新目錄。HTML 另存檔請保留官方連結，單篇沿用 cp-…-3258-1.html。
```sh
python formulary.py --xlsx /path/to/list.xlsx --data /path/to/data-state --out local/review-01
python nhi_monitor.py --baseline /path/to/data-state/nhi/rules.json --out local/notices-01 --bulletin /path/to/index.html --pages /path/to/details
```

## 院內章節異動清單

公開站須先成功建立 `nhi/word-history.json` 和 `nhi/versions/`。私人流程會驗證文字指紋、歷史順序、章節差異和末版 Word 指紋，失敗時不取代正式報告。歷史有變更也會重建。試算附件內的 `word-impact.csv` 經核准寫入後可在 `active/` 查看。摘要的 `word_versions` 是歷史版本數。

每組相鄰版本使用本次院內品項回查，並參考上次對照。清單區分章號相符、上下層、僅舊對照及須另查的通則與附表。無章號筆數見 `without_chapter`。第一版只有欄名。未列入不代表不受影響，列入也不代表給付資格有變。公告日和生效日均待藥師核對，勿以版本日期代替。
