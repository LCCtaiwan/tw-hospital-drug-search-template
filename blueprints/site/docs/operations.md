# 設定、驗收與復原

## 開始前

用自己的 GitHub 帳號或組織、空白公開庫、預設 main，啟用 GitHub Actions。公開庫不能放院內碼、名單、清單網址或私鑰。部署會將官方資料寫至本院公開 data-state 分支，權利、額度與主管審核都須由院方確認。測試用資料不得作臨床查詢。

1. 在 Settings → Pages 選 GitHub Actions。確認組織允許 workflow 的 GITHUB_TOKEN 依宣告寫入 data-state，無須個人 token。保護 main，只允許信任的維護者修改工作流程。
2. 在 Environments 設定 github-pages，加入院方指定 required reviewer。另建 github-pages-auto，僅限 main，供同一已核准程式版本的成功排程發布。先確認方案與權限支援，沒有實際 reviewer 就停止。兩個環境都須允許 main。
3. 預設不設任何授權變數。以下均為本庫 Actions repository variables，除已授權項目外均維持 false。先執行離線測試，再由負責人分階段授權。不要複製別院核准紀錄。

| 變數 | 何時可設 true |
|---|---|
| TFDA_API_CALLS_AUTHORIZED | 核准九來源整批下載、健保完整 Word／PDF 及所選 TFDA 逐筆或日期查詢後 |
| SUPERVISOR_APPROVAL_CONFIGURED | 確認 github-pages 的 required reviewer 已生效後 |
| PUBLICATION_AUTHORIZED | 院方同意公開網站、確認官方資料與署名後 |
| TFDA_SCHEDULE_AUTHORIZED | 首次正式發布、線上驗收通過，另確認排程頻率、費用及官方流量後 |

## 首次建立

在 main 手動執行 Refresh TFDA data state。第一次選 per_license、refresh_all_nine、max_items=5、勾 authorization_ack。切勿把五張誤解為只下載五個小檔，另有完整九來源與 Word／PDF。不要勾增量授權。檢查 run、資料分支、九來源、條文章節、錯誤和實際涵蓋率，若不足請保持待確認。新增院所需分批補齊，請勿使用其他醫院的 data-state。未取到結構化文字時保留食藥署入口，不能保證官方頁面有檔案。

核准後可手動重跑 per_license、reuse_existing，按需選擇 5 至 500 張。快照過期才另行授權重抓。若需使用日期回補，另行確認範圍、官方流量與增量授權。尚未完成建庫時 allowed initial building 只允許有效的續傳狀態，不能發布失敗批次或竄改游標。首次逐張完成後若還沒有增量游標，請另外授權再跑一次建立游標。仿單可能需要多輪才能補齊。

## 首次發布與每日更新

在 main 手動執行 Build and approve TFDA Pages，app_ref 和 data_ref 用本院剛驗證的完整 SHA。核對 release-audit、來源、章節、大小、資料日期與例外，再由院方 reviewer 核准。驗證網站 /data/release.json 內兩個 SHA、健保規定、原文、官方入口、連續 Enter、桌機手機與 smoke。核准、部署及 smoke 成功後，確認 data-state 的 approved-app.json 是本庫與本次程式 SHA。手動刷新資料不會自動部署。

排程依台灣時間每天 10:23 檢查完整條文。週一另跑仿單，每輪最多 500 張及 8 個增量日窗；週一視資料年齡預先更新九來源。實際執行可能延後。非週一不查詢逐張 API。沿用原審核程式版本才可進自動環境，變更程式需重新審核。核對第一次自然執行和發布證據。給付條文檔案的修改日期不代表每條生效日。

## 復原

先關閉排程與發布變數，確認是否需要在 Actions 取消執行中工作。記錄最後正常的兩個 SHA。查明原因並重新取得院方發布授權後，以手動發布指定正常版本。若舊資料不符合時效或授權檢查，停止並重建，勿略過關卡。禁止強推 data-state。官方 Word 或 PDF 網址若已失效，先到健保署確認新連結後再審查 tools/nhi/rules_source.json。資料使用審查到期需重新核對依據，不能只改日期。

## 更新條文與核對版本

已有完整可用的資料批次且快照未逾期時，可在 Refresh TFDA data state 選 `rules_only`，勾選下載授權。僅下載健保 Word 和 PDF，不查仿單 API。手動執行後仍要另走發布流程。缺少初始資料請先完成首次建立。

Word 和 PDF 各自須有唯一且相符的頁首更新日。兩份檔案可同於前一天製作。若 PDF 檔案日期晚於 Word 修改日、頁首衝突、未來日期、版本倒退、同版換檔或資料完整性異常，請保留前版並查核。不可僅憑檔名修改版本。

核對 data-state 的 `nhi/status.json`、`data-state-manifest.json` 與正式站 `data/release.json`。檢查 `nhi_rules_status`、`nhi_rules_last_checked_at`、`nhi_rules_version_date` 和錯誤訊息。失敗時排程可能仍完成仿單工作。確認 `data/nhi/word-history.json` 末版符合條文版本。首次只有一版，後續才產生差異。從舊系統移轉且沒有歷史時，須先用原本同指紋的 Word 建立基準，不可偽造前版。

## 另行核對公開公告

公開公告由院方審閱後更新，與每日完整條文分開。初始索引核對至 2026-12-18，並非完整公告。確認公告、發文、生效日及後續更正。只將公開資料填入 `config/nhi-notices.json`。官方附件存於庫外，以十位文號數字加 .pdf 命名。人工覆核工具另需 pdfplumber，可在獨立環境使用。

```sh
python3 tools/nhi/prepare_revisions.py config/nhi-notices.json /path/to/pdfs --reviewed YYYY-MM-DD > ../nhi-candidate.json
```

逐份核對前後條文、頁碼、跨頁內容、生效日期及指紋。確認正確後才以候選檔替換 `web/nhi-revisions.json`，重新測試並申請發布。格式不合或日期不明時保留原檔。
