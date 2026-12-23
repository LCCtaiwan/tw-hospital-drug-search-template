# 健保給付與電子仿單查詢站

公開網站只收官方資料。本院清單、雲端硬碟、內碼、私人報告與金鑰一律不得放在此處。藥證查不到結構化仿單時保留官方入口。網站僅供核對，不可據以直接認定給付。

先讀 [建置與復原手冊](docs/operations.md)。使用 Node.js 22、Python 3.12、Poppler。執行 `npm ci`、`npm test`、`npx playwright install chromium`、`npm run prepare:e2e`、`npm run test:e2e`。測試資料不得部署為正式站。

官方試跑、排程與公開發布分別取得院方同意。九來源及健保條文都由本院下載與驗證。授權與署名依據見 [資料使用範圍](docs/publication-rights.md)。原始碼採 [MIT](LICENSE)，資料與相依套件另依各自條款。

「健保給付異動」分頁可由 `?tab=changes` 開啟。首次下載會建立 Word 文字基準，日後列出相鄰版本異動。人工核對的公開公告與 Word 比對分開呈現，日期及來源請各自核對。
