"""Check the fund-vs-index maths in recompute.py.  Run: python scripts/test_recompute.py"""
import math, random
from recompute import factors_for_window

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
print("recompute checks OK")
