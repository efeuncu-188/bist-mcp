"""Temel analiz verisi (Yahoo Finance üzerinden): çarpanlar, kârlılık, borçluluk, büyüme
ve son çeyrek/yıl finansal tablo özetleri. Yahoo'nun hazır çarpanları boş gelirse
finansal tablolardan kendimiz hesaplarız (son 4 çeyrek toplamı = yıllıklandırılmış).

Tutarlar TL, oranlar yüzde (%) cinsindendir. Bilgi amaçlıdır, yatırım tavsiyesi değildir.
"""
from __future__ import annotations

import math
from typing import Any


def _n(x: Any, nd: int = 2) -> float | None:
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else round(f, nd)


def _pct(x: Any) -> float | None:
    v = _n(x, 6)
    return None if v is None else round(v * 100, 2)


def _div(a: Any, b: Any) -> float | None:
    a, b = _n(a, 6), _n(b, 6)
    if a is None or not b:
        return None
    return round(a / b, 2)


def _row(df, *names) -> list[tuple[str, float | None]]:
    """Finansal tablodan bir satırı (en yeni dönem ilk) [(dönem, değer), ...] olarak döndür."""
    if df is None or getattr(df, "empty", True):
        return []
    for name in names:
        if name in df.index:
            s = df.loc[name]
            return [(str(c)[:10], _n(v, 0)) for c, v in s.items()]
    return []


def _ttm(rows: list[tuple[str, float | None]]) -> float | None:
    vals = [v for _, v in rows[:4]]
    if len(vals) < 4 or any(v is None for v in vals):
        return None
    return sum(vals)


def _latest(rows: list[tuple[str, float | None]]) -> float | None:
    for _, v in rows:
        if v is not None:
            return v
    return None


def fundamentals(tk) -> dict:
    """tk: yfinance.Ticker. Ağ hatalarında ilgili bölüme '..._error' yazar, diğerleri devam eder."""
    out: dict = {}
    info: dict = {}
    try:
        info = tk.info or {}
    except Exception as e:  # noqa: BLE001
        out["info_error"] = str(e)[:200]

    out["profile"] = {"name": info.get("longName") or info.get("shortName"),
                      "sector": info.get("sector"), "industry": info.get("industry"),
                      "employees": info.get("fullTimeEmployees")}

    # ---- finansal tablolar
    qi = qb = ai = None
    try:
        qi = tk.quarterly_income_stmt
    except Exception as e:  # noqa: BLE001
        out["quarterly_income_error"] = str(e)[:200]
    try:
        qb = tk.quarterly_balance_sheet
    except Exception as e:  # noqa: BLE001
        out["balance_sheet_error"] = str(e)[:200]
    try:
        ai = tk.income_stmt
    except Exception as e:  # noqa: BLE001
        out["annual_income_error"] = str(e)[:200]

    q_rev = _row(qi, "Total Revenue", "Operating Revenue")
    q_ni = _row(qi, "Net Income Common Stockholders", "Net Income")
    q_ebitda = _row(qi, "EBITDA", "Normalized EBITDA")
    q_op = _row(qi, "Operating Income")
    a_rev = _row(ai, "Total Revenue", "Operating Revenue")
    a_ni = _row(ai, "Net Income Common Stockholders", "Net Income")

    equity = _latest(_row(qb, "Stockholders Equity", "Common Stock Equity"))
    total_debt = _latest(_row(qb, "Total Debt"))
    cash = _latest(_row(qb, "Cash Cash Equivalents And Short Term Investments",
                        "Cash And Cash Equivalents"))
    assets = _latest(_row(qb, "Total Assets"))
    cur_assets = _latest(_row(qb, "Current Assets"))
    cur_liab = _latest(_row(qb, "Current Liabilities"))

    rev_ttm, ni_ttm, ebitda_ttm = _ttm(q_rev), _ttm(q_ni), _ttm(q_ebitda)
    mcap = _n(info.get("marketCap"), 0)
    if mcap is None:
        try:
            mcap = _n(tk.fast_info["marketCap"], 0)
        except Exception:  # noqa: BLE001
            pass
    net_debt = (total_debt - cash) if total_debt is not None and cash is not None else None
    ev = (mcap + net_debt) if mcap is not None and net_debt is not None else _n(info.get("enterpriseValue"), 0)

    def pick(yahoo_val, own_val):
        v = _n(yahoo_val)
        return (v, "Yahoo") if v is not None else (own_val, "tablolardan hesaplandı" if own_val is not None else None)

    pe, pe_src = pick(info.get("trailingPE"), _div(mcap, ni_ttm) if ni_ttm and ni_ttm > 0 else None)
    pb, pb_src = pick(info.get("priceToBook"), _div(mcap, equity))
    ev_ebitda, ev_src = pick(info.get("enterpriseToEbitda"),
                             _div(ev, ebitda_ttm) if ebitda_ttm and ebitda_ttm > 0 else None)
    ev_sales, evs_src = pick(info.get("enterpriseToRevenue"), _div(ev, rev_ttm))

    out["valuation"] = {
        "market_cap_tl": mcap, "enterprise_value_tl": ev,
        "fk_pe": pe, "pd_dd_pb": pb, "fd_favok_ev_ebitda": ev_ebitda, "fd_satis_ev_sales": ev_sales,
        "forward_pe": _n(info.get("forwardPE")),
        "dividend_yield_pct": _n(info.get("dividendYield")),  # Yahoo zaten yüzde olarak verir
        "sources": {"fk": pe_src, "pd_dd": pb_src, "fd_favok": ev_src, "fd_satis": evs_src},
    }

    own_margin = _div(ni_ttm, rev_ttm)
    own_roe = _div(ni_ttm, equity)
    out["profitability_pct"] = {
        "net_margin": _pct(info.get("profitMargins")) if info.get("profitMargins") is not None
        else (round(own_margin * 100, 2) if own_margin is not None else None),
        "operating_margin": _pct(info.get("operatingMargins")),
        "ebitda_margin": _pct(info.get("ebitdaMargins")) if info.get("ebitdaMargins") is not None
        else (round(_div(ebitda_ttm, rev_ttm) * 100, 2) if _div(ebitda_ttm, rev_ttm) is not None else None),
        "gross_margin": _pct(info.get("grossMargins")),
        "roe": _pct(info.get("returnOnEquity")) if info.get("returnOnEquity") is not None
        else (round(own_roe * 100, 2) if own_roe is not None else None),
        "roa": _pct(info.get("returnOnAssets")),
    }

    out["leverage"] = {
        "total_debt_tl": total_debt, "cash_tl": cash, "net_debt_tl": net_debt,
        "equity_tl": equity, "total_assets_tl": assets,
        "net_debt_to_ebitda": _div(net_debt, ebitda_ttm) if ebitda_ttm and ebitda_ttm > 0 else None,
        "debt_to_equity_pct": _n(info.get("debtToEquity")) if info.get("debtToEquity") is not None
        else (round(_div(total_debt, equity) * 100, 2) if _div(total_debt, equity) is not None else None),
        "current_ratio": _n(info.get("currentRatio")) or _div(cur_assets, cur_liab),
        "quick_ratio": _n(info.get("quickRatio")),
    }

    yoy_ni = None
    if len(q_ni) >= 5 and q_ni[0][1] is not None and q_ni[4][1]:
        yoy_ni = round((q_ni[0][1] - q_ni[4][1]) / abs(q_ni[4][1]) * 100, 2)
    yoy_rev = None
    if len(q_rev) >= 5 and q_rev[0][1] is not None and q_rev[4][1]:
        yoy_rev = round((q_rev[0][1] - q_rev[4][1]) / abs(q_rev[4][1]) * 100, 2)
    out["growth_pct"] = {
        "revenue_yoy_last_quarter": _pct(info.get("revenueGrowth")) if info.get("revenueGrowth") is not None else yoy_rev,
        "net_income_yoy_last_quarter": _pct(info.get("earningsGrowth")) if info.get("earningsGrowth") is not None else yoy_ni,
    }

    out["ttm_tl"] = {"revenue": rev_ttm, "net_income": ni_ttm, "ebitda": ebitda_ttm}
    out["quarterly_tl"] = [
        {"period": p, "revenue": dict(q_rev).get(p), "operating_income": dict(q_op).get(p),
         "ebitda": dict(q_ebitda).get(p), "net_income": dict(q_ni).get(p)}
        for p, _ in (q_rev or q_ni)[:5]
    ]
    out["annual_tl"] = [{"year": p[:4], "revenue": dict(a_rev).get(p), "net_income": dict(a_ni).get(p)}
                        for p, _ in (a_rev or a_ni)[:4]]
    out["beta"] = _n(info.get("beta"))
    return out


def peer_multiples(f: dict) -> dict:
    v, p = f.get("valuation", {}), f.get("profitability_pct", {})
    return {"name": f.get("profile", {}).get("name"), "fk": v.get("fk_pe"), "pd_dd": v.get("pd_dd_pb"),
            "fd_favok": v.get("fd_favok_ev_ebitda"), "net_margin_pct": p.get("net_margin"),
            "roe_pct": p.get("roe")}


def fake_fundamentals(code: str) -> dict:
    return {
        "profile": {"name": f"{code} A.Ş. (test)", "sector": "Energy", "industry": "Oil & Gas Refining"},
        "valuation": {"market_cap_tl": 600e9, "enterprise_value_tl": 650e9, "fk_pe": 9.5, "pd_dd_pb": 1.8,
                      "fd_favok_ev_ebitda": 6.2, "fd_satis_ev_sales": 0.7, "forward_pe": None,
                      "dividend_yield_pct": 4.1, "sources": {"fk": "Yahoo"}},
        "profitability_pct": {"net_margin": 6.3, "operating_margin": 8.0, "ebitda_margin": 11.0,
                              "gross_margin": 12.5, "roe": 19.0, "roa": 9.0},
        "leverage": {"net_debt_tl": 50e9, "net_debt_to_ebitda": 0.5, "debt_to_equity_pct": 45.0,
                     "current_ratio": 1.4},
        "growth_pct": {"revenue_yoy_last_quarter": -8.0, "net_income_yoy_last_quarter": 12.0},
        "ttm_tl": {"revenue": 900e9, "net_income": 57e9, "ebitda": 100e9},
        "quarterly_tl": [], "annual_tl": [], "beta": 0.9,
    }
