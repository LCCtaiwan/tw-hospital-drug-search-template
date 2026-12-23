# 台灣醫院健保給付與電子仿單查詢範本

**把這個網址交給能操作終端機和 GitHub 的 Agent，就能開始建置院方自己的查詢站。** 每家醫院各有自己的程式、官方資料、排程和發布權。範本不提供中央服務，也不需要原作者的帳號。

[主管導入說明](docs/supervisor.md) · [Agent 執行步驟](AGENTS.md) · [私人 Excel 操作](blueprints/formulary/docs/operations.md) · [網站更新與復原](blueprints/site/docs/operations.md)

## 取得範本

可選 **Use this template** 建立院方副本、Fork 追蹤上游，或直接 Clone 到本機。

```sh
git clone https://github.com/LCCtaiwan/tw-hospital-drug-search-template.git
cd tw-hospital-drug-search-template
```

下載後先用下方的示範指令產生兩個專案。**不要把院內 Excel 放進範本或公開的 Fork。** 每家醫院須自行啟用正式資料、排程與發布。上游更新不會自動套用到已產生的專案。

## 複製這段給 Agent

```text
請從 https://github.com/LCCtaiwan/tw-hospital-drug-search-template
為本院建立獨立的健保給付與電子仿單查詢系統。先讀 README.md 和 AGENTS.md。
請用繁體中文，一次問我院方顯示名稱、GitHub 帳號或組織、希望使用的英文短名，
以及要用私人 GitHub 上傳還是限定存取的 Google Drive。
先產生兩個獨立專案，用示範資料跑完測試並展示預覽。
建立遠端、正式下載、發布、排程和費用請分階段告知並取得我同意。
不要索取密碼、金鑰或真實清單，不可將院內資料放到公開庫。
完成後交給我網址、更新 Excel 的方法、測試結果及如何停用排程。
```

## 會得到什麼

| 院方持有 | 處理內容 | 何時更新 |
|---|---|---|
| 公開查詢站 | 藥名、成分、健保碼、藥證、ATC 查詢，模糊建議、給付條文、分段仿單及歷史異動 | 台灣每日 10:23 檢查完整條文，週一另更新仿單 |
| 私人品項庫 | 主管提供 Excel，依有效健保碼找候選藥證、章節、自家網站查詢連結及異動覆核清單 | 上傳觸發或每日 05:37 檢查，資料或效期異動才重建 |
| 私人公告報告 | 分開記錄公告日、發文日和修訂附件的生效日 | 手動試跑，預設關閉每小時監測 |

公開查詢站收錄全國官方資料。院內碼與品項對照只放在私人庫，主管透過私人報告連到自家公開站。完整條文更新取決於健保署何時更新 Word 與 PDF。RSS 及公告頁可能回 403，無法保證新公告都能自動發現。判讀以官方原文及藥師覆核為準。

### 如何查核新版條文

自 C-003 起，查詢站採用 C-061 的日期判定。若 Word 和 PDF 頁首都寫 12/23 更新，兩份檔案同於 12/22 製作，條文版本採 12/23。保留檔案日期、指紋、版本順序和章節完整性檢查。Actions 綠燈仍須核對 `data/release.json` 的 `nhi_rules_status` 是否為 `ready`，以及 `nhi_rules_version_date` 是否正確。

「健保給付異動」可切換已留存的版本，第一版為基準。自第二版起提供相鄰兩版文字比對，院方可在私人庫 `active/word-impact.csv` 查看需核對的品項。條文版本日、公告日和生效日分開呈現。

以下是虛構院所於測試資料日（2026-09-15）的畫面。日後執行同一組測試資料，可能看見資料過期提醒。

![虛構院所的桌機畫面，使用測試資料](docs/example-desktop.png)

[查看手機畫面](docs/example-mobile.png) · 圖中院名、數字與資料僅供測試，請勿用於臨床。

## 本機試用

Python 3.12、Node.js 22、Git 與 GitHub CLI。請在範本根目錄執行。範例只會在相鄰的新資料夾建立檔案，不建立 GitHub 儲存庫、不下載官方資料。

```sh
python3 init_hospital.py --owner example-hospital --slug demo --name 示範醫院 --out ../clinic-demo
```

會產生 `demo-drug-site` 和 `demo-formulary`。實際使用請填院方擁有者、短名和顯示名稱。產生器依檔案清單比對 SHA-256，不會把範本內誤放的 Excel 或 Git 歷史複製出去。不能覆寫已存在的目錄。

即使使用 GitHub 的 **Use this template**，拿到的仍是產生器。請在本機執行上述指令，不要直接將範本發布成 Pages。發佈前請核對官方資料授權、GitHub 使用額度和院方資安規定。新院從空資料分支開始，需分批取得正式仿單。

## 授權

本專案自有程式採 [MIT](LICENSE)。散布時保留版權與授權聲明。官方資料、第三方相依套件和商標各有自己的使用條件，見 [來源與授權](docs/sources.md)。請勿在公開 Issue、範本或對話中上傳院內 Excel、病人資料、憑證或內部報告。
