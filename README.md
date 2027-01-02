# Fund Selector

Team ranking tool for Indian equity mutual funds: about 400 active growth funds, plus
about 150 plain index funds and ETFs in five tabs (Nifty 50, Nifty Next 50, Sensex,
Nifty Midcap 150, Nifty Smallcap 250). Each is scored on 10 parameters: expense ratio, Sharpe, information ratio, volatility,
CAGR, beta, Treynor, Jensen's alpha, selectivity, tracking error.

## How the ranking works
Every parameter is ranked within the pool (category, or all funds), best = 100
points. The team-default weights (Sharpe 20, info ratio 20, volatility 20, 5-year
CAGR 20, net selectivity 20; everything else off) turn those into a composite
score. Highest score = rank #1.
Each visitor can move the weight sliders for their own view (saved in their browser,
shareable via link). Funds under 1 year old are shown but not ranked.

## Index funds and ETFs
- Only funds that copy a plain Nifty or Sensex index. Equal weight, momentum, quality,
  bank, IT and every other themed index stays out.
- Funds copying one index differ by a few tenths of a percent a year, so each index tab is
  measured over exactly the same days, and only funds covering the whole period are ranked.
- ETF unit splits (10 new units for 1 old) are undone when the history is saved.
- `scripts/etf_tickers.json` holds the stock exchange codes (NIFTYBEES and so on), because
  that is how ETFs appear in broker apps. Add a line there when a new ETF is listed.
- Nifty 100, 500, LargeMidcap 250, Total Market and the smaller midcap and smallcap indexes
  are left out for now: too few of their funds are five years old to rank. To add one, put
  it in `include_indexes`.
- The client assessment (`assessment/`) does not use them, so its picks are unaffected.

## Data (all free, no API keys)
- Universe + latest NAV: AMFI's daily NAVAll feed (by category)
- 5-year history: api.mfapi.in per scheme
- Nifty 50 benchmark: Yahoo Finance
- Expense ratio: best-effort (shows n/a until a source lands)

## Editing the fund list (one-line changes)
`scripts/config.json` is the single settings file:
- add/remove a whole category -> edit `include_categories`
- add/remove an index tab -> edit `include_indexes`
- force one fund in -> add its AMFI scheme code to `include_codes`
- change the team-default weights -> edit `default_weights`

After any edit: `python scripts/build_universe.py && python scripts/fetch_history.py && python scripts/recompute.py`,
then commit `data/`. The nightly GitHub Actions job (`daily.yml`) does the refresh
automatically and republishes the site.

## Local run
`python -m http.server 8000` in this folder, open http://localhost:8000
