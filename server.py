"""BIST Takip - Borsa İstanbul hisselerini izlemek için MCP sunucusu.

Araçlar: get_quote, get_quotes, get_history, get_technical_analysis, get_fundamentals,
        get_analyst_views, add_analyst_view, get_kap_news
Çalıştırma:
    python server.py                      # yerel (stdio) - Claude Code için
    python server.py --http --port 8000   # streamable HTTP - uzak sunucu için
Test modu (internetsiz, sahte veri):  BIST_MCP_FAKE_DATA=1 python server.py

Yalnızca takip içindir; alım-satım yapmaz. Veriler gecikmeli olabilir.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import sys
from pathlib import Path
from datetime import date, datetime, timedelta, timezone
from typing import Any

from mcp.server.mcpserver import MCPServer

sys.path.insert(0, str(Path(__file__).resolve().parent))  # teknik.py

FAKE = os.environ.get("BIST_MCP_FAKE_DATA") == "1"
IST = timezone(timedelta(hours=3))

mcp = MCPServer(
    "bist-takip",
    instructions=(
        "Borsa İstanbul (BIST) hisse fiyatları ve KAP bildirimleri. "
        "Ticker'ı 'TUPRS' gibi yazın; '.IS' eki otomatik eklenir. "
        "Fiyatlar Yahoo Finance üzerinden gelir ve genelde ~15 dk gecikmelidir. "
        "Sadece takip içindir, yatırım tavsiyesi değildir."
    ),
)


def _yahoo_symbol(ticker: str) -> str:
    t = ticker.strip().upper().replace(" ", "")
    if t.endswith(".IS"):
        return t
    return f"{t}.IS"


def _base(ticker: str) -> str:
    return _yahoo_symbol(ticker)[:-3]


def _num(x: Any, nd: int = 2) -> float | None:
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) else round(f, nd)


# ---------------------------------------------------------------- veri katmanı
def _fake_quote(sym: str) -> dict:
    rnd = random.Random(sym)
    prev = round(rnd.uniform(20, 400), 2)
    last = round(prev * (1 + rnd.uniform(-0.04, 0.04)), 2)
    return {"last": last, "prev": prev, "high": max(last, prev), "low": min(last, prev),
            "volume": rnd.randint(100_000, 9_000_000), "currency": "TRY",
            "as_of": datetime.now(IST).replace(microsecond=0).isoformat()}


def _live_quote(sym: str) -> dict:
    import yfinance as yf

    tk = yf.Ticker(sym)
    fi = tk.fast_info
    last = fi.last_price
    prev = fi.previous_close
    as_of = None
    try:
        intraday = tk.history(period="1d", interval="1m")
        if len(intraday):
            as_of = intraday.index[-1].to_pydatetime().astimezone(IST).isoformat()
            last = float(intraday["Close"].iloc[-1])
    except Exception:
        pass
    if last is None or (isinstance(last, float) and math.isnan(last)):
        raise ValueError("fiyat bulunamadı")
    return {"last": last, "prev": prev, "high": fi.day_high, "low": fi.day_low,
            "volume": fi.last_volume, "currency": fi.currency or "TRY", "as_of": as_of}


def _quote(ticker: str) -> dict:
    sym = _yahoo_symbol(ticker)
    try:
        raw = _fake_quote(sym) if FAKE else _live_quote(sym)
    except Exception as e:  # ağ hatası, yanlış ticker vb.
        return {"ticker": _base(ticker), "error": f"{sym} için fiyat alınamadı: {e}"}
    last, prev = _num(raw["last"]), _num(raw["prev"])
    change = _num(last - prev) if last is not None and prev else None
    pct = _num((last - prev) / prev * 100) if last is not None and prev else None
    return {
        "ticker": _base(ticker), "symbol": sym, "price": last, "previous_close": prev,
        "change": change, "change_pct": pct, "day_high": _num(raw["high"]),
        "day_low": _num(raw["low"]), "volume": raw["volume"], "currency": raw["currency"],
        "as_of": raw["as_of"], "source": "test verisi" if FAKE else "Yahoo Finance (~15 dk gecikmeli)",
    }


# ---------------------------------------------------------------- araçlar
@mcp.tool()
def get_quote(ticker: str) -> dict:
    """Bir BIST hissesinin son fiyatı, günlük değişimi (%) ve hacmi. Örnek: ticker='TUPRS'."""
    return _quote(ticker)


@mcp.tool()
def get_quotes(tickers: list[str]) -> list[dict]:
    """Birden fazla BIST hissesi için son fiyat ve günlük değişim. Örnek: ['TUPRS','ASELS']."""
    return [_quote(t) for t in tickers[:30]]


_PERIOD_BARS = {"5d": 5, "1mo": 21, "3mo": 63, "6mo": 126, "1y": 252, "2y": 504, "5y": 1260, "ytd": 240, "max": 1500}


def _history_df(sym: str, period: str, interval: str = "1d"):
    """Open/High/Low/Close/Volume sütunlu DataFrame (eskiden yeniye)."""
    import pandas as pd

    if FAKE:
        rnd = random.Random(sym)
        n = _PERIOD_BARS.get(period, 252)
        days = pd.bdate_range(end=pd.Timestamp.today().normalize(), periods=n)
        px, rows = 100.0, []
        for i in range(n):
            o = px
            px = max(1.0, px * (1 + rnd.gauss(0.0008, 0.02)))
            rows.append((o, max(o, px) * (1 + rnd.uniform(0, 0.01)), min(o, px) * (1 - rnd.uniform(0, 0.01)),
                         px, rnd.randint(100_000, 5_000_000)))
        return pd.DataFrame(rows, index=days, columns=["Open", "High", "Low", "Close", "Volume"])
    import yfinance as yf

    df = yf.Ticker(sym).history(period=period, interval=interval)
    return df[["Open", "High", "Low", "Close", "Volume"]].dropna()


@mcp.tool()
def get_history(ticker: str, period: str = "1mo", interval: str = "1d") -> dict:
    """Geçmiş fiyatlar (OHLCV).
    period: 5d, 1mo, 3mo, 6mo, 1y, 2y, 5y, ytd, max
    interval: 1d, 1wk, 1mo (gün içi için 15m/1h, en fazla 60 gün)."""
    sym = _yahoo_symbol(ticker)
    try:
        df = _history_df(sym, period, interval)
    except Exception as e:
        return {"ticker": _base(ticker), "error": f"{sym} geçmişi alınamadı: {e}"}
    if df.empty:
        return {"ticker": _base(ticker), "error": f"{sym} için veri yok (ticker doğru mu?)"}
    rows = [{"date": idx.isoformat(), "open": _num(r["Open"]), "high": _num(r["High"]), "low": _num(r["Low"]),
             "close": _num(r["Close"]), "volume": int(r["Volume"])} for idx, r in df.iterrows()]
    first, last = rows[0]["close"], rows[-1]["close"]
    return {"ticker": _base(ticker), "period": period, "interval": interval, "bars": len(rows),
            "change_pct": _num((last - first) / first * 100) if first else None,
            "high": max(r["high"] for r in rows), "low": min(r["low"] for r in rows),
            "rows": rows[-250:], "source": "test verisi" if FAKE else "Yahoo Finance"}


@mcp.tool()
def get_technical_analysis(ticker: str, period: str = "1y") -> dict:
    """Eklentinin KENDİ teknik analizi (günlük veri): SMA 20/50/200, EMA 20/50, RSI(14), MACD(12,26,9),
    Bollinger(20,2), destek/direnç seviyeleri, hacim ve gerekçeli özet sinyal (olumlu / nötr / olumsuz).
    200 günlük ortalama için period en az '1y' olmalı. Bilgi amaçlıdır, yatırım tavsiyesi değildir.
    Analist ve aracı kurum görüşleri burada YOKTUR; onlar için get_analyst_views kullanın."""
    import teknik

    sym = _yahoo_symbol(ticker)
    try:
        df = _history_df(sym, period, "1d")
    except Exception as e:
        return {"ticker": _base(ticker), "error": f"{sym} verisi alınamadı: {e}"}
    if len(df) < 30:
        return {"ticker": _base(ticker), "error": f"{sym} için analiz yapacak kadar veri yok ({len(df)} gün)"}
    out = teknik.analyze(df)
    return {"ticker": _base(ticker), "period": period, "source": "test verisi" if FAKE else "Yahoo Finance",
            "kind": "eklentinin kendi hesapladığı teknik görünüm", **out}


@mcp.tool()
def get_fundamentals(ticker: str, peers: list[str] | None = None) -> dict:
    """TEMEL ANALİZ verisi: F/K, PD/DD, FD/FAVÖK, FD/Satış, temettü verimi; net/FAVÖK/brüt kâr marjı,
    özsermaye kârlılığı; net borç, net borç/FAVÖK, borç/özsermaye, cari oran; çeyreklik büyüme;
    son 4 çeyrek toplamı (yıllık) gelir, FAVÖK, net kâr; son çeyrek ve yıl tabloları.
    Yahoo'nun hazır çarpanı boşsa finansal tablolardan hesaplanır (valuation.sources hangisi olduğunu söyler).
    peers: sektör karşılaştırması için en fazla 6 benzer hisse (ör. ['PETKM','AYGAZ']).
    Tutarlar TL, oranlar %. Teknik görünüm için get_technical_analysis kullanın.
    Bilgi amaçlıdır, yatırım tavsiyesi değildir."""
    import temel

    code = _base(ticker)
    if FAKE:
        f = temel.fake_fundamentals(code)
    else:
        import yfinance as yf
        try:
            f = temel.fundamentals(yf.Ticker(_yahoo_symbol(ticker)))
        except Exception as e:  # noqa: BLE001
            return {"ticker": code, "error": f"temel veriler alınamadı: {str(e)[:300]}"}
    out = {"ticker": code, "kind": "temel analiz verisi", **f,
           "source": "test verisi" if FAKE else "Yahoo Finance (finansal tablolar ve çarpanlar)"}
    if peers:
        comp = {}
        for p in [x for x in peers if x][:6]:
            pc = _base(p)
            try:
                pf = temel.fake_fundamentals(pc) if FAKE else temel.fundamentals(
                    __import__("yfinance").Ticker(_yahoo_symbol(p)))
                comp[pc] = temel.peer_multiples(pf)
            except Exception as e:  # noqa: BLE001
                comp[pc] = {"error": str(e)[:200]}
        vals = lambda k: [v[k] for v in comp.values() if isinstance(v.get(k), (int, float)) and v[k] > 0]
        med = {}
        for k in ("fk", "pd_dd", "fd_favok"):
            xs = sorted(vals(k))
            if xs:
                m = len(xs) // 2
                med[k] = xs[m] if len(xs) % 2 else round((xs[m - 1] + xs[m]) / 2, 2)
        out["peers"] = comp
        out["peer_median"] = med
    return out


# ------------------------------------------------- üçüncü taraf görüşleri
NOTES_PATH = Path(os.environ.get("BIST_MCP_NOTES", Path(__file__).with_name("analist_notlari.json")))
ALLOW_WRITE = True  # main() HTTP modunda --allow-write verilmezse kapatır


def _load_notes() -> list[dict]:
    try:
        return json.loads(NOTES_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except Exception as e:
        return [{"error": f"{NOTES_PATH.name} okunamadı: {e}"}]


def _yahoo_analysts(sym: str) -> dict:
    if FAKE:
        return {"price_targets": {"mean": 130.0, "median": 128.0, "low": 95.0, "high": 160.0, "analysts": 9},
                "recommendations": {"strong_buy": 3, "buy": 4, "hold": 2, "sell": 0, "strong_sell": 0},
                "recent_changes": [{"date": "2026-12-01", "firm": "Örnek Yatırım", "action": "up",
                                    "from": "Tut", "to": "Al"}]}
    import yfinance as yf

    tk, out = yf.Ticker(sym), {}
    try:
        pt = tk.analyst_price_targets or {}
        if pt:
            out["price_targets"] = {k: _num(v) for k, v in pt.items()}
    except Exception as e:
        out["price_targets_error"] = str(e)
    try:
        rs = tk.recommendations_summary
        if rs is not None and len(rs):
            r0 = rs.iloc[0]
            out["recommendations"] = {"strong_buy": int(r0.get("strongBuy", 0)), "buy": int(r0.get("buy", 0)),
                                      "hold": int(r0.get("hold", 0)), "sell": int(r0.get("sell", 0)),
                                      "strong_sell": int(r0.get("strongSell", 0))}
    except Exception as e:
        out["recommendations_error"] = str(e)
    try:
        ud = tk.upgrades_downgrades
        if ud is not None and len(ud):
            out["recent_changes"] = [{"date": str(idx)[:10], "firm": r.get("Firm"), "action": r.get("Action"),
                                      "from": r.get("FromGrade"), "to": r.get("ToGrade")}
                                     for idx, r in ud.head(10).iterrows()]
    except Exception as e:
        out["recent_changes_error"] = str(e)
    return out


def _news_headlines(code: str, limit: int) -> list[dict]:
    """Google Haberler RSS: sadece başlık, yayıncı, tarih ve link. Metin yayıncıya aittir."""
    if FAKE:
        return [{"date": "2026-12-10", "title": f"Örnek Yatırım {code} için hedef fiyatı yükseltti",
                 "publisher": "Örnek Haber", "url": "https://example.com/haber"}]
    import email.utils
    import urllib.parse
    import xml.etree.ElementTree as ET

    import httpx

    q = urllib.parse.quote(f'"{code}" (hedef fiyat OR "model portföy" OR "al tavsiyesi" OR "tut tavsiyesi")')
    url = f"https://news.google.com/rss/search?q={q}+when:30d&hl=tr&gl=TR&ceid=TR:tr"
    r = httpx.get(url, timeout=15, follow_redirects=True, headers={"User-Agent": "bist-takip-mcp/1.0"})
    r.raise_for_status()
    items = []
    for it in ET.fromstring(r.content).iter("item"):
        pub = it.findtext("pubDate")
        try:
            d = email.utils.parsedate_to_datetime(pub).astimezone(IST).date().isoformat() if pub else None
        except Exception:
            d = pub
        src = it.find("source")
        items.append({"date": d, "title": it.findtext("title"),
                      "publisher": src.text if src is not None else None, "url": it.findtext("link")})
        if len(items) >= limit:
            break
    return items


@mcp.tool()
def get_analyst_views(ticker: str, include_news: bool = True, news_limit: int = 10) -> dict:
    """ÜÇÜNCÜ TARAFLARIN görüşleri (eklentinin kendi sinyalinden ayrı): her kalemde kaynak ve tarih var.
    - yahoo_consensus: Yahoo Finance analist hedef fiyat ortalaması ve AL/TUT/SAT dağılımı (varsa)
    - my_notes: kullanıcının kendi kaydettiği aracı kurum / analist görüşleri (analist_notlari.json)
    - news_headlines: son 30 günde haberlerde geçen hedef fiyat / model portföy başlıkları (sadece başlık+link)
    Bilgi amaçlıdır, yatırım tavsiyesi değildir."""
    code, sym = _base(ticker), _yahoo_symbol(ticker)
    now = datetime.now(IST).replace(microsecond=0).isoformat()
    out: dict[str, Any] = {"ticker": code, "retrieved_at": now,
                           "kind": "üçüncü taraf görüşleri; eklentinin kendi teknik sinyali değildir"}
    try:
        out["yahoo_consensus"] = {"source": "Yahoo Finance analist verisi", **_yahoo_analysts(sym)}
    except Exception as e:
        out["yahoo_consensus"] = {"source": "Yahoo Finance", "error": str(e)}
    notes = [n for n in _load_notes() if "error" in n or str(n.get("ticker", "")).upper() == code]
    out["my_notes"] = sorted(notes, key=lambda n: str(n.get("date", "")), reverse=True)
    if include_news:
        try:
            out["news_headlines"] = {"source": "Google Haberler RSS (başlık ve link; içerik yayıncıya aittir)",
                                     "items": _news_headlines(code, max(1, min(news_limit, 30)))}
        except Exception as e:
            out["news_headlines"] = {"source": "Google Haberler RSS", "error": str(e)}
    out["disclaimer"] = "Bu görüşler ilgili kurumlara/kişilere aittir; doğruluğu garanti edilmez, yatırım tavsiyesi değildir."
    return out


@mcp.tool()
def add_analyst_view(ticker: str, source: str, date: str, rating: str = "", target_price: float | None = None,
                     analyst: str = "", url: str = "", note: str = "") -> dict:
    """Okuduğunuz bir aracı kurum / analist görüşünü kendi notlarınıza kaydeder (analist_notlari.json).
    source: kurum veya kişi adı (ör. 'İş Yatırım'), date: görüşün yayın tarihi (YYYY-AA-GG),
    rating: AL / TUT / SAT vb., target_price: TL. Sadece sizin notunuzdur."""
    if not ALLOW_WRITE:
        return {"error": "Bu sunucuda not yazma kapalı (HTTP modunda --allow-write ile açılır)."}
    try:
        datetime.strptime(date, "%Y-%m-%d")
    except ValueError:
        return {"error": "date YYYY-AA-GG biçiminde olmalı, ör. 2026-12-14"}
    notes = [n for n in _load_notes() if "error" not in n]
    item = {"ticker": _base(ticker), "source": source.strip(), "analyst": analyst.strip(), "date": date,
            "rating": rating.strip().upper(), "target_price": target_price, "url": url.strip(),
            "note": note.strip(), "added_at": datetime.now(IST).replace(microsecond=0).isoformat()}
    notes.append(item)
    NOTES_PATH.write_text(json.dumps(notes, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"saved": item, "total_notes": len(notes), "file": NOTES_PATH.name}


_KAP_OIDS: dict[str, str] = {}
# IGS = işlem gören şirketler (borsadaki hisseler); diğerleri kap-client'ın baktığı üye türleri
_KAP_MEMBER_TYPES = ["IGS", "YK", "HT", "PYS", "BDK", "DCS", "DDK", "DK", "KVH"]


def _kap_oid(kap, code: str) -> tuple[str | None, dict]:
    """Hisse kodunu KAP üye OID'sine çevirir. Bulamazsa üye türü başına ne olduğunu döner."""
    if code in _KAP_OIDS:
        return _KAP_OIDS[code], {}
    from kap_client._endpoints import COMPANY_ITEMS_URL

    http = kap._require_http()
    tried: dict[str, str] = {}
    for mtype in _KAP_MEMBER_TYPES:
        try:
            rows = http.get(f"{COMPANY_ITEMS_URL}/{mtype}/A")
        except Exception as e:  # noqa: BLE001
            tried[mtype] = f"hata: {str(e)[:150]}"
            continue
        tried[mtype] = f"{len(rows)} kayıt"
        for r in rows:
            oid = r.get("memberOid") or r.get("mkkMemberOid") or r.get("oid")
            codes = ",".join(str(v) for k, v in r.items()
                             if v and "code" in k.lower() and isinstance(v, str))
            for c in codes.replace(";", ",").replace(" ", ",").split(","):
                c = c.strip().upper()
                if c and oid:
                    _KAP_OIDS.setdefault(c, oid)
        if rows and mtype == "IGS":
            tried["IGS_ornek"] = {k: (str(v)[:40] if v is not None else None) for k, v in list(rows[0].items())[:12]}
        if code in _KAP_OIDS:
            return _KAP_OIDS[code], tried
    return None, tried


@mcp.tool()
def get_kap_news(ticker: str, days: int = 7, limit: int = 20) -> dict:
    """Bir şirketin son KAP bildirimleri (başlık, özet, tarih, link). Örnek: ticker='ASELS', days=7."""
    code = _base(ticker)
    days = max(1, min(days, 90))
    if FAKE:
        now = datetime.now(IST).replace(microsecond=0)
        items = [{"date": (now - timedelta(days=i)).isoformat(), "subject": f"Test bildirimi {i + 1}",
                  "summary": "Sahte veri", "url": "https://www.kap.org.tr/tr/Bildirim/0"} for i in range(3)]
        return {"ticker": code, "days": days, "count": len(items), "items": items, "source": "test verisi"}
    try:
        from kap_client import Kap  # pip install kap-client (MIT, üçüncü taraf)
    except ImportError:
        return {"ticker": code, "error": "kap-client kurulu değil: pip install kap-client"}
    end = date.today()
    try:
        with Kap() as kap:
            oid, tried = _kap_oid(kap, code)
            if not oid:
                return {"ticker": code, "error": "Şirket KAP üye listesinde bulunamadı.",
                        "kap_member_lists": tried}
            ds = kap.fetch_disclosures(oid, end - timedelta(days=days), end)
        items = [{"date": d.publish_datetime.isoformat() if d.publish_datetime else None,
                  "subject": d.subject, "summary": d.summary, "url": d.url} for d in ds[:limit]]
    except Exception as e:  # noqa: BLE001
        return {"ticker": code, "error": f"KAP bildirimleri alınamadı: {str(e)[:300]}"}
    return {"ticker": code, "days": days, "count": len(items), "items": items, "source": "KAP (kap.org.tr)"}


def main() -> None:
    p = argparse.ArgumentParser(description="BIST Takip MCP sunucusu")
    p.add_argument("--http", action="store_true", help="streamable HTTP ile çalıştır (uzak kullanım)")
    p.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    p.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    p.add_argument("--allow-write", action="store_true", help="HTTP modunda add_analyst_view'e izin ver")
    p.add_argument("--stateless", action="store_true",
                   help="oturumsuz HTTP (Cloud Run gibi sunucusuz ortamlar için önerilir)")
    a = p.parse_args()
    global ALLOW_WRITE
    if a.http:
        ALLOW_WRITE = a.allow_write
        extra = {"stateless_http": True, "json_response": True} if a.stateless else {}
        mcp.run("streamable-http", host=a.host, port=a.port, **extra)
    else:
        mcp.run("stdio")


if __name__ == "__main__":
    main()
