"""Check the fund-vs-index maths in recompute.py.  Run: python scripts/test_recompute.py"""
import math, random
from recompute import factors_for_window, same_days
from fetch_history import adjust_splits
from build_universe import index_match, CFG

RF = 0.058416

def series(beta, extra_per_day, n=1200, seed=7):
    """An index, and a fund that moves beta x the index plus a fixed daily extra."""
    rnd = random.Random(seed)
    idx, nav, index_level, seg = 20000.0, 100.0, {}, []
    for i in range(n):
        day = f"{2022 + i // 250}-{i % 250 // 21 + 1:02d}-{i % 250 % 21 + 1:02d}"
        move = rnd.gauss(0.0004, 0.01)
        idx *= math.exp(move)
        nav *= math.exp(beta * move + extra_per_day)
        index_level[day] = idx
        seg.append([day, nav])
    return seg, index_level

def close(a, b, tol=1e-4):
    assert abs(a - b) < tol, (a, b)

# complete data: we get back exactly the beta we put in
seg, index_level = series(0.9, 0.0)
close(factors_for_window(seg, index_level, RF)["beta"], 0.9)

# index days missing (the bug): beta must not move
for gap in ([3], [3, 400, 401, 900], list(range(50, 1200, 60))):
    holed = dict(index_level)
    for i in gap:
        holed.pop(seg[i][0])
    close(factors_for_window(seg, holed, RF)["beta"], 0.9)

# fund days missing: same
close(factors_for_window([p for i, p in enumerate(seg) if i % 37], index_level, RF)["beta"], 0.9)

# index one day ahead of the fund (job runs before today's NAVs): no effect
ahead = dict(index_level); ahead["2099-01-01"] = 1.0
assert factors_for_window(seg, ahead, RF) == factors_for_window(seg, index_level, RF)

# a fund that simply tracks the index has zero alpha; a steady daily extra shows up as alpha
seg1, idx1 = series(1.0, 0.0);      close(factors_for_window(seg1, idx1, RF)["alpha"], 0.0)
seg2, idx2 = series(1.0, 0.0001);   close(factors_for_window(seg2, idx2, RF)["alpha"], 0.025)

# too little overlap is refused rather than guessed
assert factors_for_window(seg, dict(list(index_level.items())[:300]), RF) is None
assert factors_for_window(seg[:50], index_level, RF) is None
# index funds: everyone is measured over the same days
def track(cost, seed=7):
    return series(1.0, -cost / 250, seed=seed)[0]
base, level = series(1.0, 0.0)
group = {"cheap": track(0.001), "dear": track(0.005), "late": track(0.0)[40:], "stopped": track(0.0)[:-30],
         "gappy": [p for i, p in enumerate(track(0.0)) if i % 10], "holiday": [p for i, p in enumerate(track(0.002)) if i != 700]}
cut = same_days(group, level, base[0][0])
assert set(cut) == {"cheap", "dear", "holiday"}, set(cut)
assert len({tuple(d for d, _ in seg) for seg in cut.values()}) == 1 and len(cut["cheap"]) == 1199
got = {c: factors_for_window(seg, level, RF)["cagr"] for c, seg in cut.items()}
close(got["cheap"] - got["dear"], 0.004); close(got["cheap"] - got["holiday"], 0.001)
assert same_days({}, level, base[0][0]) == {} and same_days({"late": group["late"]}, level, base[0][0]) == {}

# unit splits are undone, ordinary days (even a crash) are not
split = adjust_splits([["a", 2780.0], ["b", 2784.6], ["c", 280.8], ["d", 281.0], ["e", 56.1]])
assert [round(v, 2) for _, v in split] == [55.6, 55.69, 56.16, 56.2, 56.1], split
assert [round(v) for _, v in adjust_splits([["a", 10.0], ["b", 101.0]])] == [100, 101]
calm = [["a", 100.0], ["b", 65.0], ["c", 90.0]]
assert adjust_splits(calm) == calm

# only plain indexes get in, by exact name
for name, tab in {"UTI Nifty 50 Index Fund": "Nifty 50", "SBI NIFTY INDEX FUND": "Nifty 50", "Nippon India Index Fund - Nifty 50 Plan": "Nifty 50",
                  "Franklin India NSE Nifty 50 Index Fund": "Nifty 50", "Tata Nifty 50 Exchange Traded Fund": "Nifty 50", "Nippon India ETF Nifty 50 BeES": "Nifty 50",
                  "Nippon India ETF Nifty Next 50 Junior BeES": "Nifty Next 50", "UTI - Nifty Next 50 Exchange Traded Fund": "Nifty Next 50",
                  "ICICI Prudential BSE Sensex ETF": "Sensex", "HDFC NIFTY Midcap 150 ETF": "Nifty Midcap 150", "Kotak Nifty SmallCap 250 Index Fund": "Nifty Smallcap 250",
                  "Navi NiftyIT Index Fund": None, "DSP Nifty 50 Equal Weight ETF": None, "Kotak Nifty 50 Value 20 ETF": None, "Nippon India ETF Nifty 50 Shariah BeES": None,
                  "Edelweiss Nifty Midcap150 Momentum 50 Index Fund": None, "DSP Nifty Smallcap250 Quality 50 Index Fund": None, "Motilal Oswal Nifty 500 Index Fund": None,
                  "HDFC Nifty Bank ETF": None, "UTI - BSE Sensex Next 50 Exchange Traded Fund": None, "SBI BSE 100 ETF": None, "Zerodha CASE Nifty Next 100 ETF": None,
                  "360 ONE ELSS Tax Saver Nifty 50 Index Fund": None, "HDFC Mid Cap Fund": None}.items():
    want = tab and "Index: " + tab
    assert index_match(name, CFG["include_indexes"]) == want, (name, index_match(name, CFG["include_indexes"]))
print("recompute checks OK")
