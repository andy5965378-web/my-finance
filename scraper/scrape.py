"""每日抓取 ETF 持股，輸出到 data/etf.json。

做法：用無頭瀏覽器打開投信官方持股頁面，
  1) 優先從頁面載入的 JSON 資料中找出持股清單；
  2) 找不到時改讀畫面上的文字（表格或卡片都可以）；
  3) 官方頁面失敗時改用備援來源（MoneyDJ，標示為 fallback）。
失敗的 ETF 會保留上一次成功的資料，並在報告中列出。
"""
import asyncio, json, re, sys, datetime as dt
from pathlib import Path
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
CFG = json.loads((ROOT / "scraper/config.json").read_text(encoding="utf-8"))
OUT = ROOT / "data/etf.json"
CHG = ROOT / "data/changes"
DBG = ROOT / "data/debug"
import os
DEBUG = os.environ.get("DEBUG") == "1"
TODAY = dt.datetime.utcnow() + dt.timedelta(hours=8)

TW_CODE = re.compile(r"^\d{4,6}[A-Z]?$")
US_CODE = re.compile(r"^([A-Z]{1,5}(?:\.[A-Z])?)(?:\s+(?:US|UW|UN|UQ|UR|UA|UP))?$")
NUM = re.compile(r"^-?[\d,]+(?:\.\d+)?%?$")
EXPAND = ["More", "更多", "顯示全部", "展開", "查看更多", "看更多", "全部"]


def tonum(s):
    try:
        return float(str(s).replace(",", "").replace("%", "").strip())
    except ValueError:
        return None


def code_of(s, region):
    s = str(s).strip()
    if TW_CODE.match(s):
        return s
    if region == "US":
        m = US_CODE.match(s)
        if m and m.group(1) not in {"ETF", "NAV", "TWD", "USD", "NTD", "US"}:
            return m.group(1)
    return None


def valid(h):
    s = sum(x["w"] for x in h)
    return len(h) >= 5 and 60 <= s <= 110


# ---------- 1) JSON ----------
DATE = re.compile(r"\d{2,4}[/-]\d{1,2}[/-]\d{1,2}")


def good_names(vals):
    vals = [str(v) for v in vals]
    ok = [v for v in vals if re.search(r"[A-Za-z\u4e00-\u9fff]", v) and not DATE.search(v)]
    return len(ok) >= 0.8 * len(vals) and len(set(ok)) >= 0.7 * len(vals)


def from_json(blobs, region):
    cands = []

    def walk(o):
        if isinstance(o, list) and len(o) >= 5 and all(isinstance(x, dict) for x in o[:5]):
            keys = set().union(*(x.keys() for x in o[:20]))
            ck = wk = nk = sk = None
            for k in keys:
                vals = [x.get(k) for x in o if x.get(k) not in (None, "")]
                if not vals:
                    continue
                if ck is None and sum(1 for v in vals if code_of(v, region)) >= 0.8 * len(o):
                    ck = k
                    continue
                nums = [tonum(v) for v in vals]
                if all(n is not None for n in nums):
                    if all(0 <= n <= 100 for n in nums) and 40 <= sum(nums) <= 110 and wk is None:
                        wk = k
                    elif max(nums) > 1000 and sk is None:
                        sk = k
                elif nk is None and all(isinstance(v, str) for v in vals) and good_names(vals):
                    nk = k
            if ck and wk:
                h = [{"c": code_of(x.get(ck), region), "n": str(x.get(nk) or "").strip(), "w": tonum(x.get(wk)) or 0,
                      "s": tonum(x.get(sk)) if sk else None} for x in o if code_of(x.get(ck), region)]
                cands.append(h)
        if isinstance(o, dict):
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    for b in blobs:
        walk(b)
    return cands


# ---------- 2) 畫面文字 ----------
def from_text(text, region):
    toks = [t.strip() for t in re.split(r"[\n\t]+", text) if t.strip()]
    segs, out, seen = [], [], set()
    for i, t in enumerate(toks):
        c = code_of(t, region)
        if not c or i + 1 >= len(toks) or NUM.match(toks[i + 1]):  # 代號後面必須接名稱
            continue
        if c in seen:  # 同一代號再出現，代表是另一張表
            segs.append(out)
            out, seen = [], set()
        name, nums = "", []
        for u in toks[i + 1:i + 7]:
            if code_of(u, region) and nums:
                break
            if NUM.match(u):
                nums.append((u, tonum(u)))
            elif not name:
                name = u
            if len(nums) >= 2 and ("%" in nums[-1][0] or "." in nums[-1][0]):
                break
        ws = [v for raw, v in nums if v is not None and 0 < v <= 100 and ("." in raw or "%" in raw)]
        if not ws:
            continue
        ints = [v for raw, v in nums if v and v > 100 and "." not in raw and "%" not in raw]
        out.append({"c": c, "n": name, "w": ws[-1], "s": ints[0] if ints else None})
        seen.add(c)
    segs.append(out)
    return segs


def from_names(text):
    """只有「名稱 + 權重%」的清單（國泰網頁）；中間被其他文字隔開就視為另一張表。"""
    toks = [t.strip() for t in re.split(r"[\n\t]+", text) if t.strip()]
    segs, out, i = [], [], 0
    while i < len(toks) - 1:
        n, w = toks[i], toks[i + 1]
        if re.fullmatch(r"\d+(?:\.\d+)?%", w) and not NUM.match(n) and re.search(r"[A-Za-z\u4e00-\u9fff]", n) and len(n) <= 40:
            out.append({"c": None, "n": n.replace("*", ""), "w": tonum(w), "s": None})
            i += 2
            continue
        if out:
            segs.append(out)
            out = []
        i += 1
    if out:
        segs.append(out)
    return segs


def choose(cands, etf):
    ok = []
    for h in cands:
        if not h:
            continue
        codes = [x["c"] for x in h if x["c"]]
        keys = [x["c"] or x["n"] for x in h]
        ws = [x["w"] for x in h]
        if (valid(h) and etf not in codes and len(set(keys)) >= 0.8 * len(h) and len(set(ws)) > 1
                and not any(c.startswith("9999") for c in codes)):
            ok.append(h)
    ok.sort(key=lambda h: (-len(h), -sum(1 for x in h if x["c"]), abs(sum(x["w"] for x in h) - 100)))
    return ok[0] if ok else None


def from_moneydj(text):
    rows = []
    for line in text.split("\n"):
        cells = [c.strip() for c in line.split("\t") if c.strip()]
        if len(cells) >= 2 and not NUM.match(cells[0]):
            ws = [tonum(c) for c in cells[1:] if NUM.match(c) and ("." in c or "%" in c)]
            ws = [w for w in ws if w is not None and 0 < w <= 100]
            if ws:
                rows.append({"c": None, "n": cells[0].replace("*", ""), "w": ws[0], "s": None})
    return rows if valid(rows) else None


# ---------- 瀏覽器 ----------
async def open_page(ctx, url, blobs):
    page = await ctx.new_page()

    async def on_resp(r):
        try:
            if "json" in (r.headers.get("content-type") or ""):
                blobs.append(await r.json())
        except Exception:
            pass

    page.on("response", lambda r: asyncio.ensure_future(on_resp(r)))
    await page.goto(url, wait_until="domcontentloaded", timeout=60000)
    try:
        await page.wait_for_load_state("networkidle", timeout=20000)
    except Exception:
        pass
    await page.wait_for_timeout(2500)
    return page


async def click_text(page, words):
    for w in words:
        loc = page.locator(f"text={w} >> visible=true")
        try:
            if await loc.count():
                await loc.first.click(timeout=3000)
                try:
                    await page.wait_for_load_state("networkidle", timeout=4000)
                except Exception:
                    pass
                await page.wait_for_timeout(700)
                return True
        except Exception:
            continue
    return False


async def discover(ctx, e):
    d = e["discover"]
    blobs = []
    page = await open_page(ctx, d["list"], blobs)
    href = await page.evaluate("""code=>{const ok=h=>h&&!h.startsWith('javascript')&&!h.toLowerCase().includes('.pdf');
        for(const a of document.querySelectorAll('a[href]')){if((a.textContent||'').includes(code)&&ok(a.href))return a.href}
        for(const el of document.querySelectorAll('*')){if(el.children.length===0&&(el.textContent||'').trim().startsWith(code)){
          const a=el.closest('a[href]')||el.parentElement?.closest('*')?.querySelector('a[href]');if(a&&ok(a.href))return a.href}}
        return null}""", e["code"])
    if not href:
        try:
            await page.locator(f"text={e['code']} >> visible=true").first.click(timeout=5000)
            await page.wait_for_timeout(3000)
            if page.url != d["list"]:
                href = page.url
        except Exception:
            pass
    await page.close()
    if not href:
        raise RuntimeError("清單頁找不到 " + e["code"])
    if d.get("rewrite"):
        href = re.sub(d["rewrite"][0], d["rewrite"][1], href)
    return href


async def cathay_excel(ctx, e):
    """國泰投信提供持股權重 Excel 下載；往前找最近 7 天有資料的那一天。"""
    import io, openpyxl
    for back in range(8):
        d = (TODAY - dt.timedelta(days=back)).strftime("%Y/%m/%d")
        url = f"https://cwapi.cathaysite.com.tw/api/ETF/DownloadETFWeightExcel?FundCode={e['cathay']}&SearchDate={d}"
        try:
            r = await ctx.request.get(url, timeout=30000)
            if not r.ok:
                continue
            wb = openpyxl.load_workbook(io.BytesIO(await r.body()), read_only=True, data_only=True)
        except Exception:
            continue
        toks = []
        for ws in wb.worksheets:
            for row in ws.iter_rows(values_only=True):
                toks += [str(v).strip() for v in row if v not in (None, "")]
        h = choose(from_text("\n".join(toks), e["region"]), e["code"])
        if h:
            return url, h
    return None


async def scrape_one(ctx, e):
    if e.get("cathay"):
        got = await cathay_excel(ctx, e)
        if got:
            return got
    url = e.get("url") or (await discover(ctx, e) if e.get("discover") else None)
    if not url:
        raise RuntimeError(e.get("todo", "沒有網址"))
    blobs = []
    page = await open_page(ctx, url, blobs)
    if e.get("wait"):
        await page.wait_for_timeout(e["wait"])
    cands = []

    async def collect():
        for _ in range(5):
            if not await click_text(page, EXPAND):
                break
        cands.extend(from_json(blobs, e["region"]))
        text = await page.evaluate("document.body.innerText")
        cands.extend(from_text(text, e["region"]))
        if e.get("names"):
            cands.extend(from_names(text))

    await collect()
    for t in e.get("tabs", []):
        if await click_text(page, [t]):
            await collect()
    h = choose(cands, e["code"])
    if not h and DEBUG:
        DBG.mkdir(parents=True, exist_ok=True)
        (DBG / f"{e['code']}.txt").write_text(page.url + "\n" + (await page.evaluate("document.body.innerText"))[:6000], encoding="utf-8")
        await page.screenshot(path=str(DBG / f"{e['code']}.png"), full_page=False)
    await page.close()
    if not h:
        raise RuntimeError("頁面上找不到持股表")
    return url, h


async def scrape_fallback(ctx, e):
    url = CFG["fallback"].format(code=e["code"])
    page = await ctx.new_page()
    await page.goto(url, wait_until="domcontentloaded", timeout=25000)
    text = await page.evaluate("""()=>[...document.querySelectorAll('tr')].map(r=>[...r.cells].map(c=>c.innerText.trim()).join('\\t')).join('\\n')""")
    await page.close()
    h = from_moneydj(text)
    if not h:
        raise RuntimeError("備援來源也讀不到")
    return url, h


def diff(old, new):
    o = {x["c"] or x["n"]: x for x in old}
    n = {x["c"] or x["n"]: x for x in new}
    ch = []
    for k in n.keys() | o.keys():
        a, b = o.get(k), n.get(k)
        if not a:
            ch.append({"k": k, "n": b["n"], "type": "新增", "w": b["w"]})
        elif not b:
            ch.append({"k": k, "n": a["n"], "type": "刪除", "w0": a["w"]})
        elif a.get("s") and b.get("s") and a["s"] != b["s"]:
            ch.append({"k": k, "n": b["n"], "type": "加碼" if b["s"] > a["s"] else "減碼",
                       "pct": round((b["s"] - a["s"]) / a["s"] * 100, 2), "w": b["w"]})
    return ch


async def main(only=None):
    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"etfs": {}}
    data = {"updated": TODAY.strftime("%Y-%m-%d %H:%M"), "etfs": dict(old.get("etfs", {}))}
    report = []
    for k, v in list(data["etfs"].items()):  # 清掉不合格的舊資料
        if not choose([v.get("h")], k):
            del data["etfs"][k]
    async with async_playwright() as p:
        br = await p.chromium.launch()
        ctx = await br.new_context(locale="zh-TW", user_agent="Mozilla/5.0 (etf-lookthrough bot; personal research)")
        sem = asyncio.Semaphore(6)

        async def run(e):
            async with sem:
                await asyncio.wait_for(one(e), timeout=180)

        async def one(e):
            if only and e["code"] not in only:
                return
            if e.get("proxy"):
                return
            src = "official"
            try:
                try:
                    url, h = await scrape_one(ctx, e)
                except Exception as err1:
                    try:
                        url, h = await scrape_fallback(ctx, e)
                    except Exception as err2:
                        raise RuntimeError(f"官方：{str(err1)[:90]}／備援：{str(err2)[:60]}")
                    src = "fallback"
                    report.append((e["code"], "備援", str(err1)[:80]))
                prev = data["etfs"].get(e["code"], {})
                if e.get("active") and prev.get("h"):
                    ch = diff(prev["h"], h)
                    if ch:
                        CHG.mkdir(parents=True, exist_ok=True)
                        f = CHG / f"{e['code']}.json"
                        hist = json.loads(f.read_text(encoding="utf-8")) if f.exists() else []
                        hist = [x for x in hist if x["date"] != TODAY.strftime("%Y-%m-%d")]
                        hist.insert(0, {"date": TODAY.strftime("%Y-%m-%d"), "changes": ch})
                        f.write_text(json.dumps(hist[:60], ensure_ascii=False), encoding="utf-8")
                data["etfs"][e["code"]] = {"name": e["name"], "region": e["region"], "lev": e.get("leverage", 1),
                                           "date": TODAY.strftime("%Y-%m-%d"), "src": src, "url": url, "h": h}
                if src == "official":
                    report.append((e["code"], "成功", f"{len(h)} 檔，權重合計 {sum(x['w'] for x in h):.1f}%"))
            except Exception as err:
                report.append((e["code"], "失敗", str(err)[:120]))
                if e["code"] in data["etfs"]:
                    data["etfs"][e["code"]]["stale"] = True

        todo = [e for e in CFG["etfs"] if not (only and e["code"] not in only) and not e.get("proxy")]
        res = await asyncio.gather(*(run(e) for e in todo), return_exceptions=True)
        for e, r in zip(todo, res):
            if isinstance(r, Exception):
                report.append((e["code"], "失敗", "逾時或錯誤：" + (str(r) or type(r).__name__)[:80]))
        await br.close()
    for e in CFG["etfs"]:  # 槓桿型以標的 ETF 權重估算
        base = data["etfs"].get(e.get("proxy", ""))
        if base:
            data["etfs"][e["code"]] = {"name": e["name"], "region": e["region"], "lev": e.get("leverage", 2),
                                       "date": base["date"], "src": "proxy", "proxy": e["proxy"], "h": base["h"]}
            report.append((e["code"], "成功", f"以 {e['proxy']} 權重 × {e.get('leverage', 2)} 估算"))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    lines = ["| ETF | 結果 | 說明 |", "|---|---|---|"] + [f"| {a} | {b} | {c} |" for a, b, c in report]
    (ROOT / "data/report.md").write_text(f"# 抓取報告 {data['updated']}\n\n" + "\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    fails = [r for r in report if r[1] == "失敗"]
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    asyncio.run(main(set(sys.argv[1:]) or None))
