"""近一年現金股利：證交所與櫃買中心除權除息計算結果 → data/dividends.json

dividends.json 格式：{"updated", "from", "to", "d": {代號: [近一年每股現金股利, 次數, 最近除息日]}}
每股現金股利 = 除權息前收盤價 − 減除股利參考價（只算現金部分，不含股票股利）。
"""
import json, time, urllib.request, datetime as dt
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data/dividends.json"
NOW = dt.datetime.utcnow() + dt.timedelta(hours=8)
UA = {"User-Agent": "Mozilla/5.0 (personal finance site; dividends)"}


def get(url):
    req = urllib.request.Request(url, headers=UA)
    return json.loads(urllib.request.urlopen(req, timeout=60).read().decode("utf-8-sig"))


def num(s):
    try:
        return float(str(s).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def roc(s):
    """115年07月21日 或 115/07/21 → 2026-07-21"""
    t = str(s).replace("年", "/").replace("月", "/").replace("日", "").strip()
    try:
        y, m, d = (int(x) for x in t.split("/"))
        return dt.date(y + 1911, m, d).isoformat()
    except ValueError:
        return None


def main():
    end = NOW.date()
    start = end - dt.timedelta(days=365)
    acc = {}

    def add(code, cash, date):
        code = str(code).strip()
        if not code or not cash or cash <= 0:
            return
        a = acc.setdefault(code, [0.0, 0, ""])
        a[0] += cash
        a[1] += 1
        a[2] = max(a[2], date or "")

    j = get(f"https://www.twse.com.tw/rwd/zh/exRight/TWT49U?startDate={start:%Y%m%d}&endDate={end:%Y%m%d}&response=json")
    f = j.get("fields") or []
    i_code, i_prev, i_ded, i_date = f.index("股票代號"), f.index("除權息前收盤價"), f.index("減除股利參考價"), f.index("資料日期")
    n1 = 0
    for r in j.get("data") or []:
        p, d = num(r[i_prev]), num(r[i_ded])
        if p and d is not None:
            add(r[i_code], round(p - d, 6), roc(r[i_date]))
            n1 += 1
    time.sleep(3)
    n2 = 0
    try:
        j = get(f"https://www.tpex.org.tw/www/zh-tw/bulletin/exDailyQ?startDate={start:%Y/%m/%d}&endDate={end:%Y/%m/%d}&response=json")
        t = (j.get("tables") or [j])[0]
        f = t.get("fields") or []
        i_code, i_cash, i_date = f.index("代號"), f.index("息值"), f.index("除權息日期")
        for r in t.get("data") or []:
            add(r[i_code], num(r[i_cash]), roc(r[i_date]))
            n2 += 1
    except Exception as e:
        print("櫃買除權息資料讀取失敗：", e)

    d = {k: [round(v[0], 4), v[1], v[2]] for k, v in acc.items()}
    OUT.write_text(json.dumps({"updated": NOW.strftime("%Y-%m-%d %H:%M"), "from": start.isoformat(), "to": end.isoformat(), "d": d},
                              ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"除權息：上市 {n1} 筆、上櫃 {n2} 筆，有現金股利 {len(d)} 檔")


if __name__ == "__main__":
    main()
