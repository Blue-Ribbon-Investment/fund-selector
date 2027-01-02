"""Compute per-fund factor values and write data/agg.json.

The site does the ranking itself (so each visitor's weights apply live), but
this script precomputes the raw factor numbers it needs:

  per fund, per window (5y/3y/1y):
    sharpe   reward per unit of total risk
    vol      annualised volatility
    info     information ratio = alpha / tracking error
    cagr     annualised return for the window
    er       expense ratio, if data/expense.json has it (else null)

Data: data/nav/<code>.json price histories + data/nifty.json benchmark.
The expense-ratio file is optional (produced by fetch_expense.py; may fail).
"""
import json, os, sys, math, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
NAV_DIR = os.path.join(ROOT, "data", "nav")

def mean(a):
    return sum(a) / len(a)

def stdev(a):
    m = mean(a)
    return math.sqrt(sum((x - m) ** 2 for x in a) / (len(a) - 1))

def slope(y, x):
    my, mx = mean(y), mean(x)
    num = sum((y[i] - my) * (x[i] - mx) for i in range(len(y)))
    den = sum((x[i] - mx) ** 2 for i in range(len(x)))
    return num / den if den else 0.0

def log_returns(series):
    out = []
    for i in range(1, len(series)):
        if series[i][1] > 0 and series[i - 1][1] > 0:
            out.append([series[i][0], math.log(series[i][1] / series[i - 1][1])])
    return out

def factors_for_window(seg, index_level, rf):
    """Factor numbers for one window. Returns None if too little data.

    seg: [[date, nav], ...] oldest first. index_level: {date: index close}.
    Only days that BOTH the fund and the index have are used, so every fund
    return is compared with the index return over exactly the same days. (One
    missing index day must never shift the two lists against each other: that
    pushes beta to ~0 and makes alpha and the information ratio meaningless.)
    """
    both = [p for p in seg if p[1] > 0 and index_level.get(p[0], 0) > 0]
    if len(both) < max(61, int(0.6 * len(seg))):
        return None
    fr = [v for _, v in log_returns(both)]
    mr = [v for _, v in log_returns([[d, index_level[d]] for d, _ in both])]
    ret = mean(fr) * 250
    vol = stdev(fr) * math.sqrt(250)
    beta = slope(fr, mr)
    mavg = mean(mr) * 250
    sharpe = (ret - rf) / vol if vol else None
    treynor = (ret - rf) / beta if beta else None
    alpha = ret - (rf + beta * (mavg - rf))
    mv = stdev(mr) * math.sqrt(250)
    # properly-diversified return -> net selectivity (the team's "Returns If
    # Properly Diversified" decomposition)
    div = rf + (mavg - rf) * (vol / mv) if mv else rf
    selnet = ret - div
    tracking = stdev([fr[i] - mr[i] for i in range(len(fr))]) * math.sqrt(250)
    info = alpha / tracking if tracking > 0 else None
    def r4(x):
        return None if x is None else round(x, 6)
    return {"cagr": r4(ret), "vol": r4(vol), "beta": r4(beta), "sharpe": r4(sharpe),
            "treynor": r4(treynor), "alpha": r4(alpha), "selnet": r4(selnet),
            "tracking": r4(tracking), "info": r4(info), "n": len(fr)}

def same_days(group, index_level, start):
    """Cut every fund in an index group to exactly the same days. Returns {code: seg}.

    Funds copying one index end up within a few tenths of a percent of each other,
    so starting a month later, or missing one day, would decide the ranking. Funds
    that do not cover the whole window (from `start`), have large gaps, or stopped
    being priced are left out.
    """
    market = sorted(d for d in index_level if d >= start)
    have = {c: {d for d, v in seg if v > 0 and index_level.get(d, 0) > 0} for c, seg in group.items()}
    have = {c: days for c, days in have.items() if days}
    if not have or len(market) < 61:
        return {}
    newest = datetime.date.fromisoformat(max(max(days) for days in have.values()))
    fresh = (newest - datetime.timedelta(days=7)).isoformat()
    full = {c: days for c, days in have.items()
            if min(days) <= market[3] and max(days) >= fresh
            and len(days) >= 0.97 * sum(1 for d in market if d <= max(days))}
    if not full:
        return {}
    common = set.intersection(*full.values())
    return {c: [p for p in group[c] if p[0] in common] for c in full}

def main():
    cfg = json.load(open(os.path.join(HERE, "config.json")))
    funds = json.load(open(os.path.join(ROOT, "data", "funds.json")))
    nifty = json.load(open(os.path.join(ROOT, "data", "nifty.json")))["index"]
    rf = cfg["risk_free_rate"]
    windows = cfg["windows_years"]
    index_level = dict(nifty)

    # optional expense-ratio source
    er_path = os.path.join(ROOT, "data", "expense.json")
    expense = json.load(open(er_path)) if os.path.exists(er_path) else {}

    # Index funds: work out each group's shared days first.
    index_tabs, groups = set(cfg.get("include_indexes", {})), {}
    for f in funds["funds"]:
        p = os.path.join(NAV_DIR, f["code"] + ".json")
        if f["category"] in index_tabs and os.path.exists(p):
            groups.setdefault(f["category"], {})[f["code"]] = json.load(open(p))["nav"]
    shared = {}  # (window, code) -> price history on the group's shared days
    for w in windows:
        start = f"{int(nifty[-1][0][:4]) - w}-01-01"
        for group in groups.values():
            cut = {c: [pt for pt in h if pt[0] >= start] for c, h in group.items()}
            for c, seg in same_days(cut, index_level, start).items():
                shared[w, c] = seg

    last_dates = []  # latest day each fund shares with the index
    out = {"asOf": None, "rf": rf, "windows": windows, "funds": {}, "missing": []}
    for f in funds["funds"]:
        p = os.path.join(NAV_DIR, f["code"] + ".json")
        if not os.path.exists(p):
            out["missing"].append(f["code"])
            continue
        hist = json.load(open(p))["nav"]
        recent = [pt[0] for pt in hist[-10:] if pt[0] in index_level]
        if recent:
            last_dates.append(recent[-1])
        per = {}
        for w in windows:
            y0 = str(int(nifty[-1][0][:4]) - w)
            seg = [pt for pt in hist if pt[0] >= f"{y0}-01-01"]
            if f["category"] in index_tabs:
                seg = shared.get((w, f["code"]), [])
            s = factors_for_window(seg, index_level, rf) if seg else None
            if s:
                per[str(w) + "y"] = s
        per["ageYrs"] = round(len(hist) / 250.0, 2) if hist else 0
        per["er"] = expense.get(f["code"])
        per["name"] = f["name"]
        per["amc"] = f.get("amc") or ""
        per["category"] = f["category"]
        out["funds"][f["code"]] = per

    # "As of" is the day most funds are priced to. The index alone can be a day
    # ahead: the job runs while the market is open, before that day's NAVs exist.
    out["asOf"] = max(set(last_dates), key=lambda d: (last_dates.count(d), d))
    json.dump(out, open(os.path.join(ROOT, "data", "agg.json"), "w"), indent=1)
    json.dump({"ok": True, "lastFetch": out["asOf"], "funds": len(out["funds"]),
               "note": "recomputed " + datetime.datetime.now(datetime.timezone.utc).isoformat()},
              open(os.path.join(ROOT, "data", "status.json"), "w"), indent=1)
    print(f"agg: {len(out['funds'])} funds; missing history: {len(out['missing'])}; "
          f"expense ratios loaded: {len(expense)}; asOf={out['asOf']}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
