"""M6 Markets: settings, sources, pillar weights, screens and signal rules.

Everything that decides a rank lives in this file, so the board stays mechanical: change a number
here and every metro is treated the same way on the next run.
"""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
DOCS = os.path.join(ROOT, "docs")

# ---- which metros get scanned --------------------------------------------------------------
UNIVERSE_MAX_RANK = 300      # Zillow size rank: the 300 largest metros
UNIVERSE_MAX_VALUE = 400000  # typical home value cap (buy box)

# Watchlist: always scanned and shown on its own tab.
WATCHLIST = [
    {"key": "ind", "name": "Indianapolis", "zillow": "Indianapolis, IN"},
    {"key": "cle", "name": "Cleveland", "zillow": "Cleveland, OH"},
    {"key": "kc", "name": "Kansas City", "zillow": "Kansas City, MO"},
    {"key": "cin", "name": "Cincinnati", "zillow": "Cincinnati, OH"},
    {"key": "mem", "name": "Memphis", "zillow": "Memphis, TN"},
]

# ---- sources -------------------------------------------------------------------------------
Z = "https://files.zillowstatic.com/research/public_csvs/"
ZILLOW = {
    "rent":  Z + "zori/Metro_zori_uc_sfrcondomfr_sm_month.csv",
    "value": Z + "zhvi/Metro_zhvi_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv",
    "invt":  Z + "invt_fs/Metro_invt_fs_uc_sfrcondo_sm_month.csv",
    "dtp":   Z + "mean_doz_pending/Metro_mean_doz_pending_uc_sfrcondo_sm_month.csv",
    "cuts":  Z + "perc_listings_price_cut/Metro_perc_listings_price_cut_uc_sfrcondo_sm_month.csv",
    "sales": Z + "sales_count_now/Metro_sales_count_now_uc_sfrcondo_month.csv",
}
ZILLOW_FULL = {"rent", "value"}           # keep full history (back to 2000/2015) for stability measures
BLS_DATA = "https://download.bls.gov/pub/time.series/la/la.data.60.Metro"
BLS_AREA = "https://download.bls.gov/pub/time.series/la/la.area"
BLS_FROM_YEAR = 2000                      # history kept for downturn and volatility measures
ACS_URL = "https://api.census.gov/data/{y}/acs/acs1"
CENSUS_KEY = os.environ.get("CENSUS_KEY", "")   # GitHub secret; Census now requires a key
ACS_PROFILE_URL = "https://api.census.gov/data/{y}/acs/acs1/profile"
FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}"
RATE_SERIES = "MORTGAGE30US"
CONTACT = "michael.moshier@m6group.net"   # BLS asks bulk downloaders for a contact in the User-Agent
UA = f"m6-markets/3.0 ({CONTACT})"

# ---- the four pillars ----------------------------------------------------------------------
# Every metric is turned into a percentile across all scanned metros (100 = best of the group),
# then weighted inside its pillar. Direction: +1 higher is better, -1 lower is better.
PILLARS = {
    "growth": {"label": "Growth", "w": 40, "desc": "5-year track record: is it growing?", "metrics": {
        "jobs_5y":     (25, +1, "Job growth, 5y (per yr)"),
        "pop_5y":      (20, +1, "Population growth, 5y (per yr)"),
        "income_5y":   (15, +1, "Household income growth, 5y (per yr)"),
        "rent_5y":     (15, +1, "Rent growth, 5y (per yr)"),
        "underpriced": (15, +1, "Fundamentals growth minus home price growth"),
        "value_5y":    (10, +1, "Home value growth, 5y (per yr)"),
    }},
    "momentum": {"label": "Momentum", "w": 25, "desc": "Right now: is the growth still going?", "metrics": {
        "spread":      (20, +1, "Rent growth minus value growth (1y)"),
        "rent_accel":  (20, +1, "Rent growth speeding up (3 mo vs 12 mo)"),
        "jobs_yoy":    (20, +1, "Job growth (1y)"),
        "jobs_accel":  (15, +1, "Job growth speeding up (vs 6 mo ago)"),
        "unemp_chg":   (15, -1, "Unemployment change (1y)"),
        "n_signals":   (10, +1, "Signals firing"),
    }},
    "stability": {"label": "Stability", "w": 20, "desc": "Will it hold up in a downturn?", "metrics": {
        "price_dd":    (20, -1, "Home price drop, 2007-12 crash"),
        "jobs_dd":     (15, -1, "Job loss, 2008-10 recession"),
        "covid_dd":    (5,  -1, "Job loss, spring 2020"),
        "jobs_vol":    (15, -1, "Job growth volatility (yr to yr)"),
        "price_vol":   (10, -1, "Home price volatility (yr to yr)"),
        "diversity":   (15, +1, "Industry diversity"),
        "rent_vacancy": (10, -1, "Rental vacancy rate"),
        "poverty":     (10, -1, "Poverty rate"),
    }},
    "fit": {"label": "Deal fit", "w": 15, "desc": "Does it produce BRRRR deals?", "metrics": {
        "yield":       (30, +1, "Gross rent yield (rent x 12 / value)"),
        "small_mf":    (25, +1, "Share of homes in 2-19 unit buildings"),
        "pre1980":     (20, +1, "Share of homes built before 1980"),
        "tax_rate":    (15, -1, "Property tax rate"),
        "liquidity":   (10, +1, "Home sales per 1,000 people (yr)"),
    }},
}
MIN_PILLAR_WEIGHT = 50       # a pillar needs at least this share of its metric weight to score

# ---- screens (must pass all to be ranked) --------------------------------------------------
SCREENS = {
    "stability_pct": 20,     # stability score must beat this percentile of all scanned metros
    "min_yield": 0.050,      # metro gross rent yield (metro-wide, so suburbs pull it down)
    "min_small_mf": 0.10,    # share of homes in 2-19 unit buildings
}

# ---- quadrant labels -----------------------------------------------------------------------
UPSIDE_HIGH = 60             # upside = growth + momentum, weighted
STABILITY_HIGH = 50

# ---- signals -------------------------------------------------------------------------------
SIG = {
    "yields_widening":   {"spread_min": 0.015},
    "rent_turning":      {"accel_min": 0.015},
    "jobs_ahead":        {"jobs_min": 0.015, "value_max": 0.010},
    "sellers_weakening": {"cuts_pp": 0.03, "dtp_pct": 0.20, "invt_pct": 0.10},
    "unemp_falling":     {"drop_pp": 0.005},
}

HISTORY_DAYS = 400
