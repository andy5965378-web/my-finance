"""每日外幣對新臺幣匯率（2010 年起）→ data/fx.json

來源：中央銀行「我國與主要貿易對手通貨之匯率日資料」（台灣時間 16:00 銀行間即期匯率）。
稅法規定海外所得以臺灣銀行即期買入、賣出收盤價的平均數換算；臺灣銀行禁止程式下載，
這裡用央行公布的銀行間匯率估算，兩者通常相差不到 0.1%。

fx.json 格式：{"updated", "src", "dates": [YYYYMMDD...], "r": {幣別: [每 1 單位外幣折合新臺幣, ...]}}
"""
import json, datetime as dt, urllib.request, urllib.parse
from pathlib import Path
import xlrd

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data/fx.json"
NOW = dt.datetime.utcnow() + dt.timedelta(hours=8)
UA = {"User-Agent": "Mozilla/5.0 (personal finance site; fx)"}
XLS = "https://www.cbc.gov.tw/Public/Data/economic/statistic/fx/" + urllib.parse.quote("日資料 (2002年迄今).xls")
API = "https://cpx.cbc.gov.tw/api/OpenData/FTDOpenData_Day"
START = 20100101


def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=90).read()


def main():
    book = xlrd.open_workbook(file_contents=get(XLS))
    sh = book.sheet_by_index(0)
    hdr = None
    for r in range(min(sh.nrows, 20)):
        row = [str(sh.cell_value(r, c)).strip() for c in range(sh.ncols)]
        if "NTD/USD" in row:
            hdr = r
            codes = row
            break
    if hdr is None:
        raise SystemExit("找不到欄位列")
    col = {c: i for i, c in enumerate(codes) if "/" in c}
    # 每 1 單位外幣折合新臺幣：XXX/USD 表示 1 美元可換多少 XXX；USD/XXX 表示 1 單位 XXX 可換多少美元
    conv = {}
    for k, i in col.items():
        a, b = k.split("/")
        if k == "NTD/USD":
            continue
        if b == "USD":
            conv[a] = (i, "div")
        elif a == "USD":
            conv[b] = (i, "mul")
    dates, usd, other = [], [], {c: [] for c in conv}
    for r in range(hdr + 1, sh.nrows):
        v = sh.cell_value(r, 1)
        if not isinstance(v, float):
            continue
        d = xlrd.xldate_as_datetime(v, book.datemode).date()
        key = int(d.strftime("%Y%m%d"))
        ntd = sh.cell_value(r, col["NTD/USD"])
        if key < START or not isinstance(ntd, float) or ntd <= 0:
            continue
        dates.append(key)
        usd.append(round(ntd, 4))
        for c, (i, how) in conv.items():
            x = sh.cell_value(r, i)
            if isinstance(x, float) and x > 0:
                other[c].append(round(ntd / x if how == "div" else ntd * x, 6))
            else:
                other[c].append(None)
    # 最近幾天以央行 API 的美元匯率補上
    try:
        last = dates[-1] if dates else 0
        for x in json.loads(get(API).decode("utf-8-sig")):
            k, v = int(x["日期"]), float(x["NTD_USD"])
            if k > last:
                dates.append(k)
                usd.append(round(v, 4))
                for c in other:
                    other[c].append(None)
    except Exception as e:
        print("央行 API 讀取失敗：", e)
    rates = {"USD": usd}
    for c, arr in other.items():
        if sum(1 for x in arr if x) > len(arr) * 0.5:
            rates[c] = arr
    OUT.write_text(json.dumps({"updated": NOW.strftime("%Y-%m-%d %H:%M"), "src": "中央銀行銀行間即期匯率（16:00）",
                               "dates": dates, "r": rates}, separators=(",", ":")), encoding="utf-8")
    print(f"匯率 {len(dates)} 天（{dates[0]}～{dates[-1]}），幣別：{', '.join(rates)}")


if __name__ == "__main__":
    main()
