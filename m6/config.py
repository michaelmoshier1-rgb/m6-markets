"""M6 Markets: settings, sources, the watchlist rubric and the signal rules.

Everything that decides a score or a signal lives in this file, so the board stays mechanical:
change a number here and every market is treated the same way on the next run.
"""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
DOCS = os.path.join(ROOT, "docs")

# ---- which markets get scanned -------------------------------------------------------------
UNIVERSE_MAX_RANK = 300      # Zillow size rank: the 300 largest metros (enough liquidity, lenders, PMs)
UNIVERSE_MAX_VALUE = 400000  # skip metros whose typical home value is above this (outside the buy box)

# Watchlist: always shown with the full scorecard. landlord = fixed 0-100 input from your own research.
WATCHLIST = [
    {"key": "ind", "name": "Indianapolis", "zillow": "Indianapolis, IN", "landlord": 85},
    {"key": "cle", "name": "Cleveland", "zillow": "Cleveland, OH", "landlord": 80},
    {"key": "kc", "name": "Kansas City", "zillow": "Kansas City, MO", "landlord": 80},
    {"key": "cin", "name": "Cincinnati", "zillow": "Cincinnati, OH", "landlord": 80},
    {"key": "mem", "name": "Memphis", "zillow": "Memphis, TN", "landlord": 85},
]

# ---- sources -------------------------------------------------------------------------------
Z = "https://files.zillowstatic.com/research/public_csvs/"
ZILLOW = {   # name -> URL (all metro-level, monthly)
    "rent":     Z + "zori/Metro_zori_uc_sfrcondomfr_sm_month.csv",
    "value":    Z + "zhvi/Metro_zhvi_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv",
    "invt":     Z + "invt_fs/Metro_invt_fs_uc_sfrcondo_sm_month.csv",
    "dtp":      Z + "mean_doz_pending/Metro_mean_doz_pending_uc_sfrcondo_sm_month.csv",
    "cuts":     Z + "perc_listings_price_cut/Metro_perc_listings_price_cut_uc_sfrcondo_sm_month.csv",
}
BLS_DATA = "https://download.bls.gov/pub/time.series/la/la.data.60.Metro"   # every metro, unemployment + employment
BLS_AREA = "https://download.bls.gov/pub/time.series/la/la.area"
ACS_URL = "https://api.census.gov/data/{y}/acs/acs1"
FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}"
RATE_SERIES = "MORTGAGE30US"
# BLS asks bulk downloaders to identify themselves with a contact in the User-Agent.
CONTACT = "michael.moshier@m6group.net"
UA = f"m6-markets/2.0 ({CONTACT})"

# ---- opportunity rank (whole universe) -----------------------------------------------------
# Each input is turned into a percentile across all scanned metros (0 = worst, 100 = best), then
# weighted. Levels say where a market is; the changes say where it's heading before it's obvious.
OPP_WEIGHTS = {
    "yield":       20,   # rent x 12 / home value
    "spread":      20,   # rent growth minus home value growth (yields widening)
    "rent_accel":  15,   # last 3 months annualized minus last 12 months (rent momentum turning)
    "jobs_yoy":    15,
    "jobs_accel":  10,   # job growth now vs 6 months ago
    "unemp_chg":   10,   # unemployment change over a year (falling is good)
    "cuts_chg":     5,   # share of listings with a price cut, change over a year (rising = buyer leverage)
    "pop_yoy":      5,
}
LOWER_IS_BETTER = {"unemp_chg"}

# ---- signals -------------------------------------------------------------------------------
# A signal fires when its rule is true for the latest month. "Streak" = how many months in a row.
SIG = {
    "yields_widening":  {"spread_min": 0.015},                     # rents beating values by 1.5+ pts and the gap growing
    "rent_turning":     {"accel_min": 0.015},                      # 3-mo annualized rent growth 1.5+ pts above the 12-mo pace
    "jobs_ahead":       {"jobs_min": 0.015, "value_max": 0.010},   # jobs +1.5%/yr while values are up < 1%/yr
    "sellers_weakening": {"cuts_pp": 0.03, "dtp_pct": 0.20, "invt_pct": 0.10},  # more cuts or slower sales, with more inventory
    "unemp_falling":    {"drop_pp": 0.005},                        # unemployment down 0.5+ pts over a year
}

# ---- watchlist scorecard rubric ------------------------------------------------------------
RUBRIC = [
    # key            label                         weight  bad     good    fmt
    ("rent_yield",   "Gross rent yield",           25,     0.050,  0.100,  "pct"),
    ("rent_yoy",     "Rent growth (1y)",           15,     0.000,  0.050,  "pct"),
    ("jobs_yoy",     "Job growth (1y)",            15,    -0.010,  0.030,  "pct"),
    ("unemp",        "Unemployment rate",          10,     0.060,  0.030,  "pct"),
    ("pop_yoy",      "Population growth (1y)",     10,    -0.005,  0.015,  "pct"),
    ("renter_share", "Renter share",               10,     0.30,   0.45,   "pct"),
    ("income",       "Median household income",     5,     50000,  80000,  "usd"),
    ("value_yoy",    "Home value growth (1y)",      5,     0.000,  0.060,  "pct"),
    ("landlord",     "Landlord-friendly (fixed)",   5,     0,      100,    "num"),
]
GOLD_SCORE = 70
HISTORY_DAYS = 400
