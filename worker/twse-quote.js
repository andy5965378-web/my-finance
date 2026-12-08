// 即時報價轉接（Cloudflare Worker）
// 作用：瀏覽器不能直接讀證交所的即時報價（跨網域限制），由這支程式代為讀取再轉給你的網站。
// 只允許你的網站使用；僅供個人查看，不可公開轉發即時行情。
// 使用方式：/?codes=0050,2330,00662（網站每秒查詢一次）

const ALLOW_ORIGIN = 'https://andy5965378-web.github.io';
// 同一組代號 2 秒內重複查詢時直接回傳上次結果，避免太頻繁查詢證交所而被封鎖
const TTL_MS = 2000;
const CACHE = new Map();

export default {
  async fetch(request) {
    const cors = {
      'access-control-allow-origin': ALLOW_ORIGIN,
      'access-control-allow-methods': 'GET',
      'cache-control': 'no-store',
      'content-type': 'application/json; charset=utf-8',
    };
    if (request.method === 'OPTIONS') return new Response(null, { headers: cors });

    const url = new URL(request.url);
    const codes = [...new Set((url.searchParams.get('codes') || '')
      .split(',').map(s => s.trim().toUpperCase())
      .filter(s => /^[0-9]{4,6}[A-Z]?$/.test(s)))].slice(0, 60);
    if (!codes.length) return new Response('[]', { headers: cors });
    const key = codes.slice().sort().join(',');
    const hit = CACHE.get(key);
    if (hit && Date.now() - hit.at < TTL_MS) return new Response(hit.body, { headers: cors });

    // 同一個代號同時查上市(tse)與上櫃(otc)，沒有的那邊證交所會自動略過
    const exCh = codes.flatMap(c => [`tse_${c}.tw`, `otc_${c}.tw`]).join('|');
    const api = `https://mis.twse.com.tw/stock/api/getStockInfo.jsp?ex_ch=${encodeURIComponent(exCh)}&json=1&delay=0&_=${Date.now()}`;

    const num = v => { const x = parseFloat(String(v ?? '').split('_')[0]); return isFinite(x) && x > 0 ? x : null; };
    for (let attempt = 0; attempt < 2; attempt++) {
      try {
        const r = await fetch(attempt ? api + '1' : api, {
          headers: {
            'user-agent': 'Mozilla/5.0',
            'referer': 'https://mis.twse.com.tw/stock/fibest.jsp',
            'accept': 'application/json',
          },
        });
        const d = await r.json();
        if (!Array.isArray(d.msgArray)) throw new Error('no data');
        const out = d.msgArray.filter(m => m.c).map(m => {
          // z = 最近成交價；尚未成交時為 '-'，改用最佳買價/賣價的中間值
          let z = num(m.z);
          if (z == null) {
            const b = num(m.b), a = num(m.a);
            z = b && a ? Math.round((a + b) / 2 * 100) / 100 : (b || a);
          }
          return { c: m.c, n: m.n, z, y: num(m.y), t: m.t || '' };
        });
        const body = JSON.stringify(out);
        CACHE.set(key, { at: Date.now(), body });
        if (CACHE.size > 200) CACHE.delete(CACHE.keys().next().value);
        return new Response(body, { headers: cors });
      } catch (e) { /* 重試一次 */ }
    }
    // 證交所暫時沒回應：30 秒內有舊資料就先回傳舊資料
    if (hit && Date.now() - hit.at < 30000) return new Response(hit.body, { headers: cors });
    return new Response(JSON.stringify({ error: 'upstream' }), { status: 502, headers: cors });
  },
};
