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

## 即時跳動的損益（選用，約 10 分鐘）

沒有設定時，「庫存股」用每個交易日收盤後自動更新的收盤價（`data/prices.json`）。想在盤中每 5 秒更新，需要一個免費的轉接程式：

1. 到 dash.cloudflare.com 註冊（免費方案即可，不需信用卡）。
2. 左側「Compute (Workers)」→「Workers & Pages」→「Create」→「Create Worker」，名稱例如 `twse-quote` →「Deploy」。
3. 按「Edit code」，把 `worker/twse-quote.js` 的內容整段貼上取代原本的程式 →「Deploy」。
4. 複製畫面上的網址（例如 `https://twse-quote.你的帳號.workers.dev`）。
5. 打開網站「庫存股」→「即時報價設定」，貼上網址，勾選「每 5 秒更新」。

注意：轉接程式只允許 `andy5965378-web.github.io` 這個網站使用。證交所即時行情僅供個人查看，若網站要公開或收費，必須另向證交所申請行情授權。
