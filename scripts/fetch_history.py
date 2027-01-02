"""Fetch per-fund NAV history from api.mfapi.in into data/nav/<code>.json.

Resumable: skips funds that already have a file, so a slow first run can be
resumed safely. Also backfills each fund's amc (fund house) into funds.json.
"""
import json, os, sys, time, urllib.request, datetime
from concurrent.futures import ThreadPoolExecutor

def ddmmyyyy_to_iso(d):
    """'30-10-2026' -> '2026-10-30'"""
    p = d.split("-")
    return f"{p[2]}-{p[1]}-{p[0]}"

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
NAV_DIR = os.path.join(ROOT, "data", "nav")

REFRESH = "--refresh" in sys.argv
WORKERS = 4          # gentle on a free API, and still minutes rather than an hour
TIMEOUT = 15         # seconds; a healthy reply takes about one
ROUNDS = 4
MAX_FAILED = 0.05    # above this share, stop: old prices must not be ranked against new ones

def adjust_splits(pts):
    """Undo unit splits, e.g. an ETF going from 2,784 to 280 overnight (10 new units for 1 old).

    Older prices are divided by the split, so the series is what one unit really earned.
    No fund here can lose 40% in a day, so a jump that large next to a whole number is a split.
    """
    out, factor = [pts[-1]], 1.0
    for i in range(len(pts) - 2, -1, -1):
        step = pts[i][1] / pts[i + 1][1] if pts[i][1] > 0 and pts[i + 1][1] > 0 else 1.0
        size = step if step >= 1 else 1 / step
        whole = round(size)
        if size > 1.7 and abs(size / whole - 1) < 0.15:
            factor *= whole if step >= 1 else 1 / whole
        out.append([pts[i][0], round(pts[i][1] / factor, 4)])
    return out[::-1]

def fetch_one(code):
    """Save one fund's history. Returns None, or the error text."""
    try:
        req = urllib.request.Request("https://api.mfapi.in/mf/" + code, headers={"User-Agent": "Mozilla/5.0"})
        d = json.load(urllib.request.urlopen(req, timeout=TIMEOUT))
        if d.get("status") != "SUCCESS" or not d.get("data"):
            raise ValueError("no history")
        meta, hist = d["meta"], d["data"]
        # history is newest-first; keep last 5 years + buffer, store ISO dates oldest-first
        cutoff = (datetime.date.today() - datetime.timedelta(days=365 * 5 + 45)).isoformat()
        pts = []
        for h in reversed(hist):  # oldest -> newest
            iso = ddmmyyyy_to_iso(h["date"])
            if iso >= cutoff:
                pts.append([iso, round(float(h["nav"]), 4)])
        if not pts:
            raise ValueError("no recent history (fund too new?)")
        pts = adjust_splits(pts)
        rec = {"code": code, "name": meta.get("scheme_name"),
               "amc": meta.get("fund_house"), "category": meta.get("scheme_category"),
               "nav": pts, "source": "mfapi.in"}
        target = os.path.join(NAV_DIR, code + ".json")
        blob = json.dumps(rec, separators=(",", ":"))
        existing = open(target).read() if os.path.exists(target) else None
        if existing != blob:
            with open(target, "w") as fh:
                fh.write(blob)
        time.sleep(0.15)
        return None
    except Exception as e:
        return str(e)[:120]

def main():
    funds = json.load(open(os.path.join(ROOT, "data", "funds.json")))
    os.makedirs(NAV_DIR, exist_ok=True)
    todo = []
    for f in funds["funds"]:
        p = os.path.join(NAV_DIR, f["code"] + ".json")
        if not os.path.exists(p) or REFRESH:
            todo.append(f["code"])
    print(f"to fetch: {len(todo)} of {len(funds['funds'])}" + (" (refresh)" if REFRESH else ""))

    # mfapi.in leaves a few requests hanging every night, and the same fund
    # loads in about a second when asked again. So: give up quickly, carry on,
    # and come back to the ones that failed.
    failed = {}
    for attempt in range(1, ROUNDS + 1):
        if attempt > 1:
            time.sleep(10)
        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            results = list(pool.map(fetch_one, todo))
        failed = {code: err for code, err in zip(todo, results) if err}
        print(f"  round {attempt}: {len(todo) - len(failed)}/{len(todo)} ok", flush=True)
        todo = list(failed)
        if not todo:
            break
    errors = [{"code": c, "err": e} for c, e in failed.items()]

    # backfill amc into funds.json from what we fetched
    funds_path = os.path.join(ROOT, "data", "funds.json")
    fdata = json.load(open(funds_path))
    filled = 0
    for f in fdata["funds"]:
        p = os.path.join(NAV_DIR, f["code"] + ".json")
        if f.get("amc") in ("", None) and os.path.exists(p):
            f["amc"] = json.load(open(p)).get("amc") or ""
            filled += 1
    json.dump(fdata, open(funds_path, "w"), indent=1)
    print(f"done; errors={len(errors)}; amc backfilled={filled}")
    json.dump(errors, open(os.path.join(ROOT, "data", "fetch_errors.json"), "w"), indent=1)
    if errors:
        print("first errors:", errors[:5])
    if len(errors) > MAX_FAILED * len(funds["funds"]):
        print("too many funds failed - stopping so the site keeps its previous, consistent numbers")
        return 1
    return 0

if __name__ == "__main__":
    sys.exit(main())
