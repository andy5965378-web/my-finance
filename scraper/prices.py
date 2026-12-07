"""每日收盤價：證交所與櫃買中心公開資料 → data/prices.json

prices.json 格式：{"updated", "date", "p": {代號: [名稱, 收盤, 昨收, 20個交易日前收盤, 去年底收盤]}}
歷史收盤存在 data/price_hist.json（最近 25 個交易日＋去年底），用來算近 20 日與今年以來漲幅。
"""
import json, time, urllib.request, datetime as dt
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HIST = ROOT / "data/price_hist.json"
OUT = ROOT / "data/prices.json"
NOW = dt.datetime.utcnow() + dt.timedelta(hours=8)
UA = {"User-Agent": "Mozilla/5.0 (personal finance site; daily close)"}


def get(url):
    req = urllib.request.Request(url, headers=UA)
    return json.loads(urllib.request.urlopen(req, timeout=60).read().decode("utf-8-sig"))


def num(s):
    try:
        return float(str(s).replace(",", "").replace("+", "").strip())
    except (TypeError, ValueError):
        return None


TRADE_DATE = []


def today_quotes():
    """上市：證交所每日收盤行情（當天收盤後約 14:30 即更新；openapi 會落後一天，不用）。上櫃：櫃買 openapi。"""
    names, close, prev = {}, {}, {}
    d = NOW.date() if NOW.hour >= 15 else NOW.date() - dt.timedelta(days=1)
    for _ in range(10):
        if d.weekday() < 5:
            try:
                n, c, pv = twse_day(d, full=True)
            except Exception as e:
                print("證交所收盤行情讀取失敗", d, e)
                n = {}
            if n:
                names, close, prev = n, c, pv
                TRADE_DATE.append(d.isoformat())
                break
            time.sleep(3)
        d -= dt.timedelta(days=1)
    try:
        for r in get("https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes"):
            c, cl, ch = r.get("SecuritiesCompanyCode"), num(r.get("Close")), num(r.get("Change"))
            if c and cl and c not in close:
                names[c], close[c] = r.get("CompanyName", ""), cl
                if ch is not None:
                    prev[c] = round(cl - ch, 4)
    except Exception as e:
        print("櫃買資料讀取失敗：", e)
    return names, close, prev


def twse_day(d, full=False):
    """證交所某一天全部收盤價。full=True 另回傳名稱與昨收（收盤價減漲跌價差）。"""
    j = get(f"https://www.twse.com.tw/exchangeReport/MI_INDEX?response=json&date={d:%Y%m%d}&type=ALLBUT0999")
    for t in j.get("tables", []) or []:
        f = t.get("fields") or []
        if "證券代號" in f and "收盤價" in f:
            i, k = f.index("證券代號"), f.index("收盤價")
            close = {row[i]: num(row[k]) for row in t.get("data", []) if num(row[k])}
            if not full:
                return close
            n = f.index("證券名稱")
            sgn = f.index("漲跌(+/-)") if "漲跌(+/-)" in f else None
            dif = f.index("漲跌價差") if "漲跌價差" in f else None
            names, prev = {}, {}
            for row in t.get("data", []):
                c = row[i]
                if c not in close:
                    continue
                names[c] = str(row[n]).strip()
                if sgn is not None and dif is not None and num(row[dif]) is not None:
                    sg = -1 if "-" in str(row[sgn]) else 1 if "+" in str(row[sgn]) else 0
                    prev[c] = round(close[c] - sg * num(row[dif]), 4)
            return names, close, prev
    return ({}, {}, {}) if full else {}


def main():
    names, close, prev = today_quotes()
    hist = json.loads(HIST.read_text(encoding="utf-8")) if HIST.exists() else {"days": [], "ys": None}
    today = TRADE_DATE[0] if TRADE_DATE else NOW.strftime("%Y-%m-%d")

    if not hist["days"]:  # 第一次：往前補 25 個交易日與去年底
        d, got = NOW.date() - dt.timedelta(days=1), []
        while len(got) < 25 and (NOW.date() - d).days < 50:
            if d.weekday() < 5:
                try:
                    cl = twse_day(d)
                    if cl:
                        got.append([d.isoformat(), cl])
                except Exception as e:
                    print("補歷史失敗", d, e)
                time.sleep(3)
            d -= dt.timedelta(days=1)
        hist["days"] = sorted(got)
    if not hist.get("ys") or hist["ys"]["year"] != NOW.year:
        ys = {}
        for back in range(0, 10):
            d = dt.date(NOW.year - 1, 12, 31) - dt.timedelta(days=back)
            if d.weekday() < 5:
                try:
                    ys = twse_day(d)
                except Exception as e:
                    print("去年底收盤讀取失敗", d, e)
                time.sleep(3)
                if ys:
                    break
        hist["ys"] = {"year": NOW.year, "closes": ys}

    # 今天的收盤加入歷史（休市日資料與前一天相同就不加）
    last = hist["days"][-1][1] if hist["days"] else {}
    if close and close != {k: last.get(k) for k in close}:
        hist["days"] = [x for x in hist["days"] if x[0] != today] + [[today, close]]
    # 日期晚於實際交易日的紀錄是誤記（午夜後執行時把前一交易日記成當天），移除
    hist["days"] = sorted(x for x in hist["days"] if x[0] <= today)[-25:]
    HIST.write_text(json.dumps(hist, separators=(",", ":")), encoding="utf-8")

    days = hist["days"]
    d20 = days[-21][1] if len(days) >= 21 else (days[0][1] if days else {})
    ysc = hist["ys"]["closes"] if hist.get("ys") else {}
    i20 = max(0, len(days) - 21)

    def split_factor(c):
        """相鄰兩日價格變動超過 ±40%（台股漲跌幅上限 10%）視為分割／反分割，回傳調整倍數。"""
        f, last = 1.0, None
        for _, cl in days[i20:]:
            v = cl.get(c)
            if v and last:
                r = v / last
                if r < 0.6:
                    f *= 1 / round(1 / r)
                elif r > 1.7:
                    f *= round(r)
            last = v or last
        return f

    def adj(c, base):
        if not base or not close.get(c):
            return None
        b = base * split_factor(c)
        r = close[c] / b
        return round(b, 4) if 0.4 <= r <= 3 else None  # 仍差太多：期間內有未偵測到的分割，不顯示

    p = {c: [names.get(c, ""), close[c], prev.get(c), adj(c, d20.get(c)), adj(c, ysc.get(c))] for c in close}
    OUT.write_text(json.dumps({"updated": NOW.strftime("%Y-%m-%d %H:%M"), "date": days[-1][0] if days else today,
                               "p": p}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"收盤價 {len(p)} 檔，歷史 {len(days)} 天，去年底 {len(ysc)} 檔")


if __name__ == "__main__":
    main()
