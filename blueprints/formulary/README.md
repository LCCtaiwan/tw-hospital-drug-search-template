# 院內清單與健保異動覆核

這個庫只可設為 Private。請先讀 [操作手冊](docs/operations.md)。限制有權限的院方人員，勿紀錄病人、處方、帳號密碼或金鑰。

在 Python 3.12 環境執行 `python -m pip install -r requirements.txt`，再用 `python formulary.py --sample blank.xlsx` 產生有欄位格式的 Excel，務必刪除示範列。表內只放院內碼、院內藥名、健保碼、清單日期。院內碼與健保碼用文字格式，日期請用 YYYY-MM-DD。只收一個工作表、同一日期、無公式及巨集的 .xlsx。重複健保碼可以對應不同院內碼。

原始碼採 [MIT](LICENSE)，不授權公開內部資料。所有藥證對照都是候選，藥師應另核實品名、規格、效期和給付條文。

私人庫另有 `active/word-impact.csv`，依院方公開站的 Word 歷史列出需要人工覆核的院內品項。首次僅有基準版時只有欄名。
