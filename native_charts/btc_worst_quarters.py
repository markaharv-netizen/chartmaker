"""Worst Bitcoin Quarters: calendar-quarter declines and forward returns.

Port of Steve's approved table. Data: Yahoo Finance BTC-USD daily closes,
starting with Q4 2014. The image has no source footer.
"""
import datetime as D
import math
import os

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
from matplotlib.patches import FancyBboxPatch, Rectangle

HORIZONS = [("1-Quarter", 1), ("2-Quarters", 2), ("1-Year", 4), ("2-Year", 8), ("3-Year", 12)]
HZ = [h for h, _ in HORIZONS]

def q_end(year, q):
    month = q * 3
    if month == 12:
        return pd.Timestamp(year, 12, 31)
    return pd.Timestamp(year, month + 1, 1) - pd.Timedelta(days=1)


def close_on_or_before(daily, ts):
    sub = daily[daily.index <= ts]
    if len(sub) == 0:
        return None, None
    return sub.index[-1], float(sub.iloc[-1])


def quarter_ends(daily, last_complete):
    """Q3 2014 (first prior close) through the current quarter, inclusive."""
    first = daily.index[0]
    y, q = first.year, (first.month - 1) // 3 + 1
    # start at the quarter that contains the first daily bar (so its end close exists)
    out = []
    cur_y, cur_q = last_complete.year, (last_complete.month - 1) // 3 + 1
    while (y, q) <= (cur_y, cur_q):
        e = q_end(y, q)
        used, px = close_on_or_before(daily, e if e <= last_complete else last_complete)
        if used is not None and px is not None:
            out.append({
                "year": y, "q": q, "q_end": e, "used_end": used, "close": px,
                "is_qtd": e > last_complete,
            })
        q += 1
        if q == 5:
            q = 1
            y += 1
    return out


def build_rows(qs):
    rows = []
    for i in range(1, len(qs)):
        prev, cur = qs[i - 1], qs[i]
        rec = {
            "label": f"Q{cur['q']} {cur['year']}",
            "year": cur["year"], "q": cur["q"],
            "q_end": cur["q_end"], "used_end": cur["used_end"],
            "start_btc": prev["close"], "start_date": prev["used_end"],
            "end_btc": cur["close"],
            "decline": cur["close"] / prev["close"] - 1,
            "is_qtd": cur["is_qtd"],
        }
        for name, k in HORIZONS:
            j = i + k
            if j >= len(qs) or qs[j]["is_qtd"]:
                rec[name] = None
            else:
                rec[name] = qs[j]["close"] / cur["close"] - 1
        rows.append(rec)
    return rows


def agg(rows, fn):
    out = {}
    for k in ["decline"] + HZ:
        vals = [r[k] for r in rows if r[k] is not None]
        out[k] = (float(fn(vals)) if vals else None, len(vals))
    return out


def iso(x):
    if hasattr(x, "strftime"):
        return x.strftime("%Y-%m-%d")
    return str(x)


def serialize_row(r):
    out = {k: r[k] for k in r}
    for k in ("q_end", "used_end", "start_date"):
        if k in out and out[k] is not None:
            out[k] = iso(out[k])
    return out

def calculate(daily: dict, now=None) -> dict:
    daily = pd.Series(
        [daily[k] for k in sorted(daily)],
        index=pd.to_datetime(sorted(daily)),
        dtype=float,
    ).dropna()
    now = now or D.datetime.now(D.UTC)
    asof = pd.Timestamp(now.date())
    # Exclude the still-open UTC daily bar (Yahoo crypto days close at 00:00 UTC).
    last_complete = asof - pd.Timedelta(days=1) if daily.index[-1] >= asof else daily.index[-1]
    d = daily[daily.index <= last_complete]
    today_partial = float(daily.loc[asof]) if asof in daily.index else None

    if len(d) == 0 or d.index[-1] != last_complete:
        raise RuntimeError(f"Latest complete close for {last_complete.date()} is unavailable; stopping.")

    qs = quarter_ends(d, last_complete)
    # Never substitute an earlier close for the latest quarter's boundary closes.
    for boundary in qs[-2:]:
        if not boundary["is_qtd"] and boundary["used_end"] != boundary["q_end"]:
            raise RuntimeError(f"Final close for {boundary['q_end'].date()} is unavailable; stopping.")
    all_rows = build_rows(qs)
    neg = sorted([r for r in all_rows if r["decline"] < 0], key=lambda r: r["decline"])
    top = neg[:15]
    for rk, r in enumerate(top, 1):
        r["rank"] = rk

    # On the first day of a new quarter there is no completed daily bar yet;
    # the latest quarter is the one that just closed.
    cur = all_rows[-1]
    # Rank among negative quarters; if the current quarter is not negative, rank is None.
    if cur["decline"] < 0:
        cur_rank = next(i for i, r in enumerate(neg, 1) if r["label"] == cur["label"])
    else:
        cur_rank = None
    cur["rank"] = cur_rank
    cur_in_top = any(r["label"] == cur["label"] for r in top)

    avg, med = agg(top, np.mean), agg(top, np.median)

    res = {
        "asof": str(asof.date()),
        "last_complete_day": str(last_complete.date()),
        "today_partial_close": today_partial,
        "first_daily": str(daily.index[0].date()),
        "first_quarter": all_rows[0]["label"],
        "current_quarter": cur["label"],
        "current_used_end": iso(cur["used_end"]),
        "n_quarters": len(all_rows),
        "n_negative": len(neg),
        "rows": [serialize_row(r) for r in top],
        "current": serialize_row(cur),
        "current_in_top15": cur_in_top,
        "avg": avg,
        "median": med,
        "all_quarters": [
            {"label": r["label"], "used_end": iso(r["used_end"]), "decline": r["decline"], "is_qtd": r["is_qtd"]}
            for r in all_rows
        ],
    }
    return res


def mdy(s):
    d = D.date.fromisoformat(s) if isinstance(s, str) else s
    return f"{d.month}/{d.day}/{d.year}"


# --- render -----------------------------------------------------------------
FD = "/usr/share/fonts/truetype/sand-box/google/Poppins/"
def font(weight):
    path = FD + f"Poppins-{weight}.ttf"
    if os.path.exists(path):
        return fm.FontProperties(fname=path)
    weights = {"Regular": "normal", "Medium": "medium", "SemiBold": "semibold",
               "Bold": "bold", "Light": "light", "Italic": "normal"}
    try:
        path = fm.findfont(fm.FontProperties(family="Poppins", weight=weights[weight],
                                            style="italic" if weight == "Italic" else "normal"),
                           fallback_to_default=False)
        return fm.FontProperties(fname=path)
    except ValueError:
        return fm.FontProperties(family="DejaVu Sans", weight=weights[weight],
                                 style="italic" if weight == "Italic" else "normal")

F = {w: font(w) for w in ["Regular", "Medium", "SemiBold", "Bold", "Light", "Italic"]}
BG, ROW_A, ROW_B = "#0b1530", "#101d3d", "#0d1936"
TXT, DIM, ACC = "#e8eefc", "#8da0c8", "#ffc247"
POS, NEG = np.array([0x22, 0xd3, 0xb0]) / 255, np.array([0xff, 0x5c, 0x7a]) / 255
CAP = 5.0  # +/-500% saturates (signed-log scale)


def hexrgb(h):
    return np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)]) / 255


def scale(v):
    if v is None:
        return 0
    return math.copysign(min(1, math.log1p(abs(v)) / math.log1p(CAP)), v)


def cell_color(v, base):
    t = scale(v)
    tgt = POS if t > 0 else NEG
    a = 0.12 + 0.78 * abs(t)
    return tuple(hexrgb(base) * (1 - a) + tgt * a)


def pct(v):
    if v is None:
        return ""
    n = int(round(v * 100))
    if n == 0:
        return "0%"
    return f"{n:+,d}%"


def usd(v):
    # Escape $ so matplotlib does not treat "$12 to $34" as mathtext.
    return f"\\${v:,.0f}"


def render(res, out):
    rows = res["rows"]
    cur = res["current"]
    cur_in = res["current_in_top15"]
    HZL = ["1 QUARTER", "2 QUARTERS", "1 YEAR", "2 YEARS", "3 YEARS"]
    lines = [dict(kind="row", r=r) for r in rows]
    if not cur_in:
        lines.append(dict(kind="gap"))
        lines.append(dict(kind="row", r=cur))
    lines += [dict(kind="stat", label="Average", s=res["avg"]),
              dict(kind="stat", label="Median", s=res["median"])]

    W, RH = 3200, 116
    top, hdr = 360, 100
    H = top + hdr + len(lines) * RH + 70
    fig = plt.figure(figsize=(W / 200, H / 200), dpi=200, facecolor=BG)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, W)
    ax.set_ylim(H, 0)
    ax.axis("off")
    ax.add_patch(Rectangle((0, 0), W, H, color=BG))
    ax.add_patch(Rectangle((0, 0), 14, H, color=ACC))

    ax.text(110, 105, "BITCOIN  ·  CALENDAR QUARTERS", fontproperties=F["SemiBold"], fontsize=15, color=ACC)
    ax.text(110, 215, "Worst Bitcoin Quarters", fontproperties=F["Bold"], fontsize=40, color=TXT)
    ax.text(110, 290, "…and what BTC did next", fontproperties=F["Light"], fontsize=24, color=DIM)

    headline = (f"Through {mdy(res['last_complete_day'])}:" if cur["is_qtd"]
                else f"{cur['label']} final  ·  through {mdy(res['last_complete_day'])}:")
    if False: ax.text(W - 110, 150, headline,
            ha="right", fontproperties=F["Regular"], fontsize=15, color=DIM)
    rank_txt = (f"{usd(cur['start_btc'])} to {usd(cur['end_btc'])}  ·  "
                + (f"rank #{cur['rank']} of {res['n_negative']} negative quarters" if cur["rank"] is not None
                   else "not a negative quarter"))
    if False: ax.text(W - 110, 230, rank_txt, ha="right", fontproperties=F["Medium"], fontsize=16, color=ACC)

    cols = [("RANK", 140, "c"), ("QUARTER", 400, "c"), ("START BTC", 280, "r"),
            ("END BTC", 280, "r"), ("QTR DECLINE", 330, "c")] + [(h, 300, "c") for h in HZL]
    tot = sum(c[1] for c in cols)
    x0 = 110
    scl = (W - 2 * x0) / tot
    xs, x = [], x0
    for c in cols:
        xs.append((x, x + c[1] * scl))
        x += c[1] * scl

    ax.text((xs[5][0] + xs[9][1]) / 2, top - 22,
            "FORWARD BITCOIN RETURNS AFTER THE QUARTER",
            ha="center", fontproperties=F["SemiBold"], fontsize=15, color=DIM)
    ax.plot([xs[5][0] + 20, xs[9][1] - 20], [top - 2, top - 2], color="#2a3d6e", lw=1.5)
    for (n, w_, al), (a, b) in zip(cols, xs):
        px = {"c": (a + b) / 2, "r": b - 40}[al]
        ax.text(px, top + hdr / 2 + 8, n, ha={"c": "center", "r": "right"}[al], va="center",
                fontproperties=F["SemiBold"], fontsize=15, color=TXT)
    ax.plot([x0, W - x0], [top + hdr - 6, top + hdr - 6], color="#2a3d6e", lw=1.5)

    y, i = top + hdr, 0
    for ln in lines:
        if ln["kind"] == "gap":
            ax.text(W / 2, y + RH / 2 - 8, "·  ·  ·", ha="center", va="center",
                    color=DIM, fontproperties=F["Regular"], fontsize=14)
            y += RH * 0.6
            continue
        base = ROW_A if i % 2 == 0 else ROW_B
        if ln["kind"] == "stat":
            base = "#16264d"
            ax.add_patch(Rectangle((x0, y), W - 2 * x0, RH, color=base, lw=0))
            s = ln["s"]
            n_decl = s["decline"][1]
            ax.text((xs[0][0] + xs[1][1]) / 2, y + RH / 2, ln["label"].upper(),
                    ha="center", va="center", fontproperties=F["Bold"], fontsize=15, color=TXT)
            ax.text((xs[2][0] + xs[3][1]) / 2 + 60, y + RH / 2, f"n = {n_decl} quarters",
                    ha="center", va="center", fontproperties=F["Light"], fontsize=15, color=DIM)
            v = s["decline"][0]
            ax.add_patch(Rectangle((xs[4][0] + 6, y + 6), xs[4][1] - xs[4][0] - 12, RH - 12,
                                   color=cell_color(v, base), lw=0))
            ax.text((xs[4][0] + xs[4][1]) / 2, y + RH / 2, pct(v), ha="center", va="center",
                    fontproperties=F["Bold"], fontsize=16, color="white")
            for k, h in enumerate(HZ):
                v, n = s[h]
                a, b = xs[5 + k]
                ax.add_patch(Rectangle((a + 6, y + 6), b - a - 12, RH - 12,
                                       color=cell_color(v, base), lw=0))
                ax.text((a + b) / 2 - 14, y + RH / 2, pct(v), ha="center", va="center",
                        fontproperties=F["Bold"], fontsize=16, color="white")
                if n != n_decl:
                    if False: ax.text(b - 22, y + RH - 17, f"n={n}", ha="right", va="center",
                            fontproperties=F["Light"], fontsize=8.5, color="#dfe8ff")
            y += RH
            i += 1
            continue

        r = ln["r"]
        is_qtd_row = bool(r.get("is_qtd"))
        is_cur = is_qtd_row or r["label"] == cur["label"]
        ax.add_patch(Rectangle((x0, y), W - 2 * x0, RH, color=base, lw=0))
        tc = TXT
        ax.text((xs[0][0] + xs[0][1]) / 2, y + RH / 2, "—" if r['rank'] is None else f"{r['rank']}",
                ha="center", va="center", fontproperties=F["Bold"], fontsize=16,
                color=ACC if is_cur else DIM)
        # two-line quarter label
        q_color = ACC if is_cur else tc
        ax.text((xs[1][0] + xs[1][1]) / 2, y + RH / 2 - 22, r["label"],
                ha="center", va="center",
                fontproperties=F["SemiBold"] if is_cur else F["Medium"],
                fontsize=15, color=q_color)
        date_label = mdy(r["used_end"]) + ("  QTD" if is_qtd_row else "")
        ax.text((xs[1][0] + xs[1][1]) / 2, y + RH / 2 + 26, date_label,
                ha="center", va="center", fontproperties=F["Regular"], fontsize=15,
                color=ACC if is_cur else DIM)
        ax.text(xs[2][1] - 40, y + RH / 2, usd(r["start_btc"]), ha="right", va="center",
                fontproperties=F["Regular"], fontsize=15, color=tc)
        ax.text(xs[3][1] - 40, y + RH / 2, usd(r["end_btc"]), ha="right", va="center",
                fontproperties=F["Regular"], fontsize=15, color=tc)
        a, b = xs[4]
        ax.add_patch(Rectangle((a + 6, y + 6), b - a - 12, RH - 12,
                               color=cell_color(r["decline"] * 5.0, base), lw=0))
        ax.text((a + b) / 2, y + RH / 2, pct(r["decline"]), ha="center", va="center",
                fontproperties=F["Bold"], fontsize=16, color="white")
        for k, h in enumerate(HZ):
            v = r[h]
            a, b = xs[5 + k]
            if v is None:
                continue
            ax.add_patch(Rectangle((a + 6, y + 6), b - a - 12, RH - 12,
                                   color=cell_color(v, base), lw=0))
            ax.text((a + b) / 2, y + RH / 2, pct(v), ha="center", va="center",
                    fontproperties=F["SemiBold"], fontsize=16, color="white")
        if is_cur:
            ax.add_patch(FancyBboxPatch(
                (x0 - 2, y + 2), W - 2 * x0 + 4, RH - 4,
                boxstyle="round,pad=0,rounding_size=14", fill=False, ec=ACC, lw=3.4))
            ax.text((xs[5][0] + xs[9][1]) / 2, y + RH / 2,
                    f"{r['label']}{' QTD' if is_qtd_row else ''}  ·  forward returns not yet known",
                    ha="center", va="center", fontproperties=F["Italic"], fontsize=15, color=ACC)
        y += RH
        i += 1

    try:
        fig.savefig(out, dpi=200, facecolor=BG)
    finally:
        plt.close(fig)



def build(repo: str, btc: dict) -> dict:
    from native_charts.pipeline import build_thumbnail, write_csv

    gid = 1231662205
    res = calculate(btc)
    out_png = os.path.join(repo, "static", "sheets", "full", "bot3", f"{gid}.png")
    out_thumb = os.path.join(repo, "static", "sheets", "thumbs", "bot3", f"{gid}.jpg")
    csv_path = os.path.join(repo, "data", "charts", "bot3", f"{gid}.csv")
    rows = []
    for r in res["rows"]:
        rows.append([
            r["rank"], r["label"], r["start_date"], r["used_end"],
            round(r["start_btc"], 2), round(r["end_btc"], 2), round(r["decline"] * 100, 4),
            *["" if r[h] is None else round(r[h] * 100, 4) for h in HZ],
            "QTD" if r["is_qtd"] else "final",
        ])
    write_csv(csv_path, [
        "rank", "quarter", "start_date", "end_date", "start_btc", "end_btc", "decline_pct",
        "fwd_1q_pct", "fwd_2q_pct", "fwd_1y_pct", "fwd_2y_pct", "fwd_3y_pct", "status",
    ], rows)
    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    render(res, out_png)
    build_thumbnail(out_png, out_thumb)
    return {"key": f"bot3/{gid}", "tab": "Worst Bitcoin Quarters",
            "latest": res["last_complete_day"], "rows": len(rows)}
