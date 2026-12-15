"""Teknik göstergeler ve sade dilde özet. Sadece pandas kullanır.

Bilgi amaçlıdır, yatırım tavsiyesi değildir.
"""
from __future__ import annotations

import math

import pandas as pd


def _r(x, nd: int = 2):
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) else round(f, nd)


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    """Wilder RSI: ilk n değişimin basit ortalamasıyla başlar, sonra Wilder yumuşatması."""
    d = close.diff().to_numpy()
    out = [float("nan")] * len(close)
    if len(close) > n:
        gains = [max(x, 0.0) for x in d[1:]]
        losses = [max(-x, 0.0) for x in d[1:]]
        ag, al = sum(gains[:n]) / n, sum(losses[:n]) / n
        for i in range(n, len(gains) + 1):
            if i > n:
                ag = (ag * (n - 1) + gains[i - 1]) / n
                al = (al * (n - 1) + losses[i - 1]) / n
            out[i] = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    return pd.Series(out, index=close.index)


def macd(close: pd.Series, fast: int = 12, slow: int = 26, sig: int = 9):
    line = close.ewm(span=fast, adjust=False).mean() - close.ewm(span=slow, adjust=False).mean()
    signal = line.ewm(span=sig, adjust=False).mean()
    return line, signal, line - signal


def bollinger(close: pd.Series, n: int = 20, k: float = 2.0):
    mid = close.rolling(n).mean()
    sd = close.rolling(n).std(ddof=0)
    return mid - k * sd, mid, mid + k * sd


def support_resistance(df: pd.DataFrame, price: float, lookback: int = 120, w: int = 5, tol: float = 0.015):
    """Son `lookback` mumdaki dönüş noktalarından (pivot) destek ve direnç seviyeleri."""
    d = df.tail(lookback)
    hi, lo = d["High"], d["Low"]
    piv_hi = hi[(hi == hi.rolling(2 * w + 1, center=True).max())].tolist()
    piv_lo = lo[(lo == lo.rolling(2 * w + 1, center=True).min())].tolist()
    levels = sorted(piv_hi + piv_lo)
    clusters: list[list[float]] = []
    for lv in levels:  # birbirine %1,5'ten yakın seviyeleri birleştir
        if clusters and abs(lv - clusters[-1][-1]) / clusters[-1][-1] <= tol:
            clusters[-1].append(lv)
        else:
            clusters.append([lv])
    zones = [(sum(c) / len(c), len(c)) for c in clusters]
    sup = sorted([z for z in zones if z[0] < price], key=lambda z: -z[0])[:3]
    res = sorted([z for z in zones if z[0] > price], key=lambda z: z[0])[:3]
    fmt = lambda zs: [{"level": _r(z[0]), "touches": z[1]} for z in zs]
    out = {"support": fmt(sup), "resistance": fmt(res)}
    if not sup:
        out["support"] = [{"level": _r(d["Low"].min()), "touches": 1, "note": "dönem dibi"}]
    if not res:
        out["resistance"] = [{"level": _r(d["High"].max()), "touches": 1, "note": "dönem zirvesi"}]
    return out


def _crossed(a: pd.Series, b: pd.Series, bars: int) -> str | None:
    diff = (a - b).dropna().tail(bars + 1)
    if len(diff) < 2:
        return None
    s = diff.apply(lambda x: 1 if x > 0 else -1)
    if (s.diff().fillna(0) > 0).any():
        return "yukarı"
    if (s.diff().fillna(0) < 0).any():
        return "aşağı"
    return None


def analyze(df: pd.DataFrame) -> dict:
    """df: Open, High, Low, Close, Volume sütunlu günlük veri (eskiden yeniye)."""
    c = df["Close"].astype(float)
    price = float(c.iloc[-1])
    n = len(c)
    sma = {k: c.rolling(k).mean() for k in (20, 50, 200)}
    ema = {k: c.ewm(span=k, adjust=False).mean() for k in (20, 50)}
    r = rsi(c)
    m_line, m_sig, m_hist = macd(c)
    bb_lo, bb_mid, bb_up = bollinger(c)
    vol20 = df["Volume"].rolling(20).mean()

    ind = {
        "price": _r(price),
        "sma20": _r(sma[20].iloc[-1]), "sma50": _r(sma[50].iloc[-1]),
        "sma200": _r(sma[200].iloc[-1]) if n >= 200 else None,
        "ema20": _r(ema[20].iloc[-1]), "ema50": _r(ema[50].iloc[-1]),
        "rsi14": _r(r.iloc[-1], 1),
        "macd": _r(m_line.iloc[-1], 3), "macd_signal": _r(m_sig.iloc[-1], 3), "macd_hist": _r(m_hist.iloc[-1], 3),
        "bollinger_lower": _r(bb_lo.iloc[-1]), "bollinger_mid": _r(bb_mid.iloc[-1]), "bollinger_upper": _r(bb_up.iloc[-1]),
        "volume_vs_20d_avg": _r(df["Volume"].iloc[-1] / vol20.iloc[-1], 2) if vol20.iloc[-1] else None,
        "high_52w": _r(df["High"].tail(252).max()), "low_52w": _r(df["Low"].tail(252).min()),
    }

    score, reasons = 0, []

    def add(pts: int, text: str):
        nonlocal score
        score += pts
        reasons.append(("+" if pts > 0 else "−" if pts < 0 else "•") + " " + text)

    if ind["sma50"] is not None:
        add(1 if price > ind["sma50"] else -1,
            f"Fiyat 50 günlük ortalamanın {'üstünde' if price > ind['sma50'] else 'altında'} (orta vade trend)")
    if ind["sma200"] is not None:
        add(1 if price > ind["sma200"] else -1,
            f"Fiyat 200 günlük ortalamanın {'üstünde' if price > ind['sma200'] else 'altında'} (uzun vade trend)")
        x = _crossed(sma[50], sma[200], 10)
        if x == "yukarı":
            add(1, "Son 10 günde 50 günlük ortalama 200 günlüğü yukarı kesti (golden cross)")
        elif x == "aşağı":
            add(-1, "Son 10 günde 50 günlük ortalama 200 günlüğü aşağı kesti (death cross)")
    else:
        add(0, "200 günlük ortalama için yeterli veri yok (period='1y' veya daha uzun seçin)")
    add(1 if ind["macd_hist"] and ind["macd_hist"] > 0 else -1,
        f"MACD sinyal çizgisinin {'üstünde' if (ind['macd_hist'] or 0) > 0 else 'altında'} (momentum)")
    x = _crossed(m_line, m_sig, 5)
    if x:
        reasons.append(f"• MACD son 5 günde sinyal çizgisini {x} kesti")
    rv = ind["rsi14"]
    if rv is not None:
        if rv >= 70:
            add(-1, f"RSI {rv}: aşırı alım bölgesi, geri çekilme riski")
        elif rv <= 30:
            add(1, f"RSI {rv}: aşırı satım bölgesi, tepki gelebilir")
        else:
            add(0, f"RSI {rv}: nötr bölge")
    if ind["bollinger_upper"] and price > ind["bollinger_upper"]:
        add(0, "Fiyat üst Bollinger bandının dışında: hareket sert, kısa vadede dinlenme olabilir")
    elif ind["bollinger_lower"] and price < ind["bollinger_lower"]:
        add(0, "Fiyat alt Bollinger bandının dışında: satış sert, kısa vadede tepki olabilir")
    if ind["volume_vs_20d_avg"] and ind["volume_vs_20d_avg"] >= 1.5:
        add(0, f"Hacim 20 günlük ortalamanın {ind['volume_vs_20d_avg']} katı: hareket güçlü")

    if score >= 2:
        label = "olumlu"
    elif score <= -2:
        label = "olumsuz"
    else:
        label = "nötr / kararsız"
    return {
        "signal": label,
        "score": score,
        "reasons": reasons,
        "indicators": ind,
        "levels": support_resistance(df, price),
        "bars_used": n,
        "last_date": str(df.index[-1])[:10],
        "disclaimer": "Bu, fiyat verisinden mekanik olarak hesaplanmış teknik görünümdür; yatırım tavsiyesi değildir.",
    }
