# 我的財務體檢（含 ETF 持股自動更新）

- `index.html`：網站本體。個人財務資料只存在使用者自己的瀏覽器，不會上傳到這個專案。
- `scraper/`：每天抓 ETF 持股的程式與清單（`config.json`，54 檔：台股 50 檔＋國外 4 檔）。
- `.github/workflows/update.yml`：每個交易日台灣時間 18:30 自動執行。
- `data/etf.json`：抓下來的持股；`data/changes/`：主動式 ETF 每日加減碼紀錄；`data/report.md`：每次執行的成功／失敗報告。

## 第一次設定（約 15 分鐘，不需要寫程式）

1. 到 github.com 註冊帳號。
2. 右上角「＋」→「New repository」，名稱例如 `my-finance`，選 **Public**（公開專案的排程與網站都免費；裡面只有程式和 ETF 公開資料，沒有你的個人財務數字）→ 建立。
3. 在新專案頁按「uploading an existing file」，把這個資料夾裡的 `index.html`、`README.md`、`scraper` 資料夾、`data` 資料夾拖進去 →「Commit changes」。
4. 排程檔要另外建立（以點開頭的資料夾常被電腦隱藏，拖曳時會漏掉）：按「Add file」→「Create new file」，檔名輸入 `.github/workflows/update.yml`，把本資料夾同名檔案的內容整段貼上 →「Commit changes」。
5. 到「Actions」分頁，若出現提示就按啟用，點左邊「更新 ETF 持股」→「Run workflow」。大約 10–20 分鐘跑完。
6. 跑完後打開 `data/report.md`，把失敗的那幾行貼給 Claude 修正。
7. 網站上線：「Settings」→「Pages」→ Source 選「Deploy from a branch」，Branch 選 `main`、資料夾 `/ (root)` → Save。幾分鐘後會出現網址。

## 資料來源與限制

- 以各投信官網公開的每日持股為主；官網抓不到時改用 MoneyDJ 備援，網站上會標示「備援」。要收費營運前，請把備援來源換成官方或取得授權。
- 大華銀、永豐、台新、第一信託、安聯 5 家投信（7 檔）尚未找到官方持股頁，目前走備援。
- 投信網站改版時，該檔會抓取失敗：會保留上一次成功的資料，報告與 Actions 會顯示失敗，GitHub 也會寄信通知。

## 即時跳動的損益

已設定完成：轉接程式 `twse-quote` 部署在 Cloudflare（`https://twse-quote.andy5965378.workers.dev`，程式碼在 `worker/twse-quote.js`）。網站預設開啟，交易時間（週一至週五 9:00–13:30）每秒查詢一次；轉接程式對同一組代號有 2 秒暫存，避免太頻繁查詢證交所。可在「庫存股」→「即時報價設定」關閉。

轉接程式只允許 `andy5965378-web.github.io` 這個網站使用。證交所即時行情僅供個人查看，若網站要公開或收費，必須另向證交所申請行情授權。

## 海外帳戶（IB、Firstrade、複委託）

在「庫存股」分頁下方匯入對帳單，檔案只在瀏覽器裡處理：

- IB：Activity Statement（CSV），可一次匯入多年度，重複的交易會自動略過。
- Firstrade：Tax Center → Download Account Information → Excel CSV Files。
- 國內複委託：交易明細 CSV／Excel（需有成交日、代號、買賣別、股數、金額），或直接手動輸入券商的年度海外所得明細。

計算規則：交易以交割日、配息以給付日的匯率換算台幣（匯率資料 `data/fx.json` 來自中央銀行銀行間即期匯率，每天更新）；股票交易所得算在交割日所屬年度；成本可選移動平均或先進先出；海外財產交易損失只能抵同年度、同申報戶的財產交易所得。結果會自動帶入「稅務規劃」的海外所得與國外已扣稅，並在規劃建議列出年底前賣出虧損部位可省的最低稅負。

## 顧問模式

按網頁上方的「顧問模式」，可以新增多位客戶（每位客戶的資料分開存放，仍只在這台電腦的瀏覽器裡），並填入顧問姓名、單位與聯絡方式，產生的規劃報告會以客戶名稱為標題、附上顧問資訊。
