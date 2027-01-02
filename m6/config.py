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
    {"key": "jax", "name": "Jacksonville", "zillow": "Jacksonville, FL"},
    {"key": "ral", "name": "Raleigh", "zillow": "Raleigh, NC"},
    {"key": "nap", "name": "Naples", "zillow": "Naples, FL"},
    {"key": "col", "name": "Columbus", "zillow": "Columbus, OH"},
    {"key": "bhm", "name": "Birmingham", "zillow": "Birmingham, AL"},
    {"key": "slc", "name": "Salt Lake City", "zillow": "Salt Lake City, UT"},
    {"key": "rno", "name": "Reno", "zillow": "Reno, NV"},
    {"key": "sav", "name": "Savannah", "zillow": "Savannah, GA"},
    {"key": "ilm", "name": "Wilmington", "zillow": "Wilmington, NC"},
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
CENSUS_KEY = os.environ.get("CENSUS_KEY", "").strip().strip('"').strip("'")   # GitHub secret; Census now requires a key
ACS_PROFILE_URL = "https://api.census.gov/data/{y}/acs/acs1/profile"
FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}"
RATE_SERIES = "MORTGAGE30US"
# Buying-conditions gauge (top of the Rates tab). Each series is scored 0-100 by where today's value sits
# in its own last 10 years (100 = most favorable for buying), then weighted. Weights add to 100.
BUY_WEIGHTS = {"MORTGAGE30US": 20, "SOFR": 15, "CUSR0000SEHA": 15, "DGS10": 10, "T10Y2Y": 10, "WPUSI012011": 10,
               "RRVRUSQ156N": 10, "DPRIME": 5, "DFF": 5}
# Default view ("Mixed"): each series judged against the window that fits how fast it moves.
# Borrowing costs vs the current cycle (5 yrs); recession signal, rents, vacancy and build costs vs a full cycle (10 yrs).
BUY_LOOKBACK = {"MORTGAGE30US": 5, "DGS10": 5, "SOFR": 5, "DPRIME": 5, "DFF": 5,
                "T10Y2Y": 10, "CUSR0000SEHA": 10, "RRVRUSQ156N": 10, "WPUSI012011": 10}
BUY_VIEWS = ["mix", 5, 10, 20]   # toggle on the chart: Mixed (default), then everything vs 5 / 10 / 20 years
# Rates tab. kind: "level" = the rate itself, "yoy" = 1-year % change of an index.
# good: which direction helps M6 ("down", "up" or None).
RATES = [
    {"id": "MORTGAGE30US", "group": "Borrowing costs", "label": "30-year fixed mortgage", "kind": "level", "good": "down", "src": "Freddie Mac, weekly",
     "why": "The baseline long-term borrowing rate. Our refinance at the end of each BRRRR is priced off this market, and investor/DSCR loans usually run about 0.5-1.5 pts above it.",
     "tells": "Lower = bigger cash-out refinances and better cash flow, and more buyers supporting the after-repair value (ARV). Higher = smaller refis and thinner cash flow."},
    {"id": "DGS10", "group": "Borrowing costs", "label": "10-year Treasury yield", "kind": "level", "good": "down", "src": "U.S. Treasury, daily",
     "why": "Long-term loans, including DSCR and small-multifamily loans, are priced as a spread over this yield, and it moves daily.",
     "tells": "An early read on where mortgage and DSCR rates are heading over the next few weeks, before lenders reprice."},
    {"id": "SOFR", "group": "Borrowing costs", "label": "SOFR (overnight benchmark)", "kind": "level", "good": "down", "src": "NY Fed, daily",
     "why": "The floating benchmark behind bridge, rehab and many commercial adjustable loans: the money we'd borrow for the Buy and Rehab phases.",
     "tells": "Our carrying cost while a property is being renovated and isn't rented yet. Rising SOFR = every month of rehab costs more."},
    {"id": "DPRIME", "group": "Borrowing costs", "label": "Prime rate", "kind": "level", "good": "down", "src": "Federal Reserve, daily",
     "why": "HELOCs, business lines of credit and many private and hard-money lenders quote rates as 'prime plus'.",
     "tells": "What short-term and credit-line money costs us. It moves in step with the Fed's decisions."},
    {"id": "DFF", "group": "Economy", "label": "Fed funds rate", "kind": "level", "good": "down", "src": "Federal Reserve, daily",
     "why": "The Fed's policy rate. It sets the floor for SOFR, prime and every short-term loan.",
     "tells": "The direction of monetary policy. Cuts usually lead to cheaper borrowing within months; hikes the opposite."},
    {"id": "T10Y2Y", "group": "Economy", "label": "Yield curve (10-yr minus 2-yr)", "kind": "level", "good": None, "src": "Federal Reserve, daily",
     "why": "The gap between long and short Treasury yields. A negative gap (inverted curve) has come before most U.S. recessions.",
     "tells": "Recession risk, meaning job losses that hit tenants. Watch for the curve turning positive again after a long inversion: that has often happened close to a downturn."},
    {"id": "CUSR0000SEHA", "group": "Rents & costs", "label": "U.S. rent inflation", "kind": "yoy", "good": "up", "src": "BLS CPI, rent of primary residence, monthly",
     "why": "How fast rents are rising nationally, across all leases (not just new listings).",
     "tells": "A benchmark for our markets: rent growth above this is beating the country. Slower rent growth squeezes BRRRR cash flow."},
    {"id": "WPUSI012011", "group": "Rents & costs", "label": "Construction materials prices", "kind": "yoy", "good": "down", "src": "BLS producer prices, monthly",
     "why": "Lumber, drywall, roofing, concrete and other materials that drive our rehab budgets ($20K-35K per unit).",
     "tells": "Whether rehab budgets need padding. Rising 5%+ a year means older underwriting is too low."},
    {"id": "RRVRUSQ156N", "group": "Rents & costs", "label": "U.S. rental vacancy rate", "kind": "level", "good": "down", "src": "Census, quarterly",
     "why": "The share of rental homes sitting empty nationally.",
     "tells": "Demand for rentals. Rising vacancy = longer lease-ups and pressure on rents; falling = landlords have the upper hand."},
]
GAZETTEER = "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2024_Gazetteer/2024_Gaz_cbsa_national.zip"   # metro map coordinates
CONTACT = "michael.moshier@m6group.net"   # BLS asks bulk downloaders for a contact in the User-Agent
UA = f"m6-group/3.0 ({CONTACT})"

# ---- the four pillars ----------------------------------------------------------------------
# Every metric is turned into a percentile across all scanned metros (100 = best of the group),
# then weighted inside its pillar. Direction: +1 higher is better, -1 lower is better.
PILLARS = {
    "growth": {"label": "Growth", "w": 35, "desc": "5-year track record: is it growing?", "metrics": {
        "jobs_5y":     (25, +1, "Job growth, 5y (per yr)"),
        "pop_5y":      (20, +1, "Population growth, 5y (per yr)"),
        "income_5y":   (15, +1, "Household income growth, 5y (per yr)"),
        "rent_5y":     (15, +1, "Rent growth, 5y (per yr)"),
        "underpriced": (15, +1, "Fundamentals growth minus home price growth"),
        "value_5y":    (10, +1, "Home value growth, 5y (per yr)"),
    }},
    "momentum": {"label": "Momentum", "w": 20, "desc": "Right now: is the growth still going?", "metrics": {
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
    "fit": {"label": "Deal fit", "w": 25, "desc": "Does it produce $400K-$600K fourplex BRRRR deals?", "metrics": {
        "yield":       (35, +1, "Gross rent yield (rent x 12 / value)"),
        "rent":        (20, +1, "Typical rent (fourplex units need about $1,900+)"),
        "small_mf":    (20, +1, "Share of homes in 2-19 unit buildings"),
        "tax_rate":    (15, -1, "Property tax rate"),
        "pre1980":     (5,  +1, "Share of homes built before 1980"),
        "liquidity":   (5,  +1, "Home sales per 1,000 people (yr)"),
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

# ---- weekly tasks (Week tab) ---------------------------------------------------------------
# Published Zoho sheets (File > Publish > To External World, download as CSV). If a sheet has a
# "Category" column it's used; otherwise every task in that sheet gets the sheet's default category.
TASK_CATEGORIES = ["Acquisitions/Research", "Finance/Admin", "Marketing"]
# This Week milestones box: its own published sheet (Date, Time, Task = Meeting/Decision, Title,
# Description, Completed = "yes"). Leave the URL empty to fall back to picking milestones from the task sheets.
MILESTONE_SHEET = "https://sheet.zohopublic.com/sheet/publishedsheet/e5c2ac51ce9817c84f46d11b99b236bbdeb1836ddf94eb02714d28762414cb73?type=grid&download=csv"
# People filter on the Week tab. A task belongs to someone when its Owner names them (e.g. "Brian/Michael");
# "All" / "Everyone" / "Family" counts for everyone. A sheet's "owner" setting fills in blank owners.
PEOPLE = ["Dad", "Mom", "Michael", "Maggie", "Sarah", "Brian"]
PEOPLE_ALIASES = {"Michael": ["mike"], "Maggie": ["margaret"], "Dad": ["michael sr", "sr"], "Mom": ["elizabeth"]}
TASK_SOURCES = [
    {"name": "Daily Acquisition Checklist", "category": "Acquisitions/Research", "owner": "Michael",
     "url": "https://sheet.zohopublic.com/sheet/publishedsheet/cbfaaebd30f081a8aa078a7e663733fe6279e77085b00f2e328a93e17e2847b9?type=grid&download=csv"},
    {"name": "Weekly Finance & Administration Checklist", "category": "Finance/Admin",
     "url": "https://sheet.zohopublic.com/sheet/publishedsheet/d04c5e9d2c3d90c4f9bd92be18697172b5e6c8e9525ef766798c87a32231a346?type=grid&download=csv"},
    {"name": "Weekly Marketing Checklist", "category": "Marketing",
     "url": "https://sheet.zohopublic.com/sheet/publishedsheet/83ee88e85d55f13b2d220864eca71c18c7239a1ac2a1dec08662871fb2c90911?type=grid&download=csv"},
]

# ---- compliance calendar (Business Plan > Calendar) ---------------------------------------
# The "Calendar" sheet of M6_Compliance_Calendar (Zoho), published as CSV (File > Publish > To External
# World > that sheet only > CSV). Columns are read by header name: Date, Label, Event, Category, Jurisdiction,
# Fee, Owner, Applies, Status, Notes, Link. Rows with Status "Not applicable" are skipped.
# Leave empty to keep the last calendar.json as is.
CALENDAR_SHEET = "https://sheet.zohopublic.com/sheet/publishedsheet/71f339c72817faeea58058d8f7c6f58b417aefe2f59243fe626f533ce1b5a21b?type=grid&download=csv"

# ---- deal pipeline (Deal Pipeline tab) -----------------------------------------------------
# The Pipeline sheet of "M6 Deal Pipeline" (Zoho), published as CSV. One row per deal; columns are
# read by their header names (row 5), so keep those names. The hub rates each deal mechanically below.
PIPELINE_SHEET = "https://sheet.zohopublic.com/sheet/publishedsheet/d79df1409730b578436df3517c143cb95144f35cac4dc9c365d4c25093c249ab?type=grid&download=csv"
# Rating: 100 points, each part scored linearly between "zero" (0 pts) and "full" (all pts).
DEAL_RATING = [
    # (key, label, points, zero, full)   -- M6 buyer rating (Dec 31): the M6 BRRRR formula, check for check.
    # 1 buy at a discount, 2 rent that carries the loan, 3 a rehab that adds value, 4 a refinance that hands our cash back.
    ("buy_pct",   "1. Price + rehab ÷ value after rehab (target ≤ 70%)",      25, 0.90, 0.70),
    ("rent_pct",  "2. Monthly rent ÷ value per unit (target ≥ 1.3%)",          25, 0.008, 0.013),
    ("value_add", "3. Value added per $1 of rehab (target ≥ $1.50, ≤ $35K/unit)", 10, 1.0, 1.5),
    ("refi_net",  "4. Refinance: cash profit, or cash left stuck (target: all back)", 40, -60000, 20000),
]
# The formula's pass lines (the four checks shown first on every property)
FORMULA = dict(buy_pct=0.70, rent_pct=0.013, value_add=1.5, rehab_pu=35000, refi_left=5000)
DEAL_GRADES = [(80, "A"), (65, "B"), (50, "C"), (35, "D"), (0, "F")]
DEAL_GREEN_SCORE = 65           # buyer rating shows green at or above this, red below
DEAL_ALLIN_CAP = 1.00           # all-in above this share of ARV (paying more than renovated value)...
DEAL_CAPPED_SCORE = 40          # ...caps the buyer rating here
DEAL_MAX_CASH_IN = None         # capital ceiling for one deal ($). Set after Gate 1 (e.g. 250000); deals needing more cash are capped too
DEAL_HURDLES = 4                 # buy-box checks on each deal tab
DEAL_WATCH_SCORE = 50            # Watch if the score reaches this...
DEAL_WATCH_OFFER = 0.90          # ...or the max offer that meets the all-in hurdle is within 10% of the ask
DEAL_MAX_REHAB_PU = 35000        # buy box: max rehab per unit

# ---- daily deal scan (Underwriting tab, m6/scan.py) -----------------------------------------
# Free plan: RentCast gives 50 API calls/month. One call = one market's listings. The scan refreshes the
# stalest markets first, at most SCAN_DAILY_CALLS a day and SCAN_MONTHLY_CAP a month, so it can't exceed the free plan.
SCAN_ALWAYS = ["Indianapolis, IN", "Kansas City, MO", "Raleigh, NC"]   # our focus markets: scanned even when they're not in the Buy zone
SCAN_TOP_BUYZONE = 6             # plus this many fourplex-fit markets (9 markets x ~4.3 weekly searches stay under the 45/month cap)
# Dec 31: the extra markets are picked for fourplex fit, not Buy zone rank: growing (5-yr population >= 0, not Lagging),
# typical rent high enough to support $1,900+ renovated fourplex units, ranked by rent / value.
SCAN_FIT_MIN_RENT = 1450
SCAN_FIT_MIN_POP5 = 0.0
SCAN_PER_MARKET = 25             # best-rated listings kept per market
SCAN_MIN_PRICE, SCAN_MAX_PRICE = 400000, 600000   # Dec 31: M6 targets $400K-$600K fourplexes
SCAN_MIN_UNITS = 4               # keep fourplexes only (unit count estimated from sq ft, baths, beds unless confirmed)
SCAN_DAILY_CALLS = 2
SCAN_MONTHLY_CAP = 40            # hard stop well under the 50 free calls (RentCast also counts calls we don't see)
SCAN_PERIOD_START_DAY = 5        # RentCast bills the 4th to the 4th; our count resets on the 5th to stay inside it
SCAN_ENABLED = True              # master switch: False = never call RentCast
SCAN_REFRESH_DAYS = 7            # a market is re-searched when its listings are this old
SAFMR_YEAR = 2026
SAFMR_URLS = [                   # tried in order until one returns the real .xlsx
    "https://www.huduser.gov/portal/datasets/fmr/fmr2026/fy2026_safmrs_revised.xlsx",
    "https://www.huduser.gov/portal/datasets/fmr/fmr2026/fy2026_safmrs.xlsx",
    "https://www.huduser.gov/portal/datasets/fmr/fmr2025/fy2025_safmrs.xlsx",
]
ZORI_TO_2BR = 0.79               # backup when HUD is unavailable: metro Zillow rent index x 0.79 = 2BR (Indy: $1,510 -> $1,193 vs comps $1,188)
BED_FACTOR = {1: 0.82, 2: 1.00, 3: 1.17, 4: 1.35}   # bedroom ratios (Zumper KC citywide averages)
SAFMR_TO_RENT = 0.90             # HUD SAFMR is gross rent incl. utilities; 0.90 matches Indy rent comps (2BR $1,188 vs SAFMR $1,320)
ARV_LIST_TO_SALE = 0.95          # median asking $/unit x 0.95 (matched Indy sold comps and KC renovated asks within ~1%)
ARV_MIN_ZIP_LISTINGS = 5         # use the ZIP median when the ZIP has this many listings, else the market median
# Unit count: RentCast sale listings carry no unit count or Duplex/Fourplex subtype ("Multi-Family" = 2-4 units),
# so the scan assumes a duplex unless the building is big enough to hold more units.
SCAN_SQFT_PER_UNIT = 900         # 3 units need >= 2,700 sq ft, 4 units >= 3,600 sq ft, plus enough baths and beds
SCAN_UNITS_OVERRIDE = {          # unit counts confirmed from the listing or a walkthrough (address as in the feed)
    "3026 N Capitol Ave, Indianapolis, IN 46208": 2,
    "2413 Guilford Ave, Indianapolis, IN 46205": 2,
    "945 W 28th St, Indianapolis, IN 46208": 2,
    "301 E Southern Ave, Indianapolis, IN 46225": 2,
    "2207 Admiral Dr, Indianapolis, IN 46219": 2,
}
SCAN_HOLD_PER_UNIT = 325         # $/month per unit while vacant before the refinance
SCAN_TAX_OVERRIDE = {"Indianapolis, IN": 0.02, "Kansas City, MO": 0.0159, "Raleigh, NC": 0.009091}   # from the workbook's City Defaults
SCAN_TAX_RENTAL_MULT = 2.0       # other markets: metro effective (owner-heavy) tax rate x this for rentals
SCAN_TAX_MIN, SCAN_TAX_MAX = 0.008, 0.03
SCAN_INSURANCE_PER_UNIT = {"IN": 835, "MO": 1383, "TX": 1400, "OK": 1400, "LA": 1600, "FL": 2000, "AL": 1200, "NC": 1621, "default": 1000}   # NC: Steadily quote Dec 16 2026, 2812 Ferret Ct Raleigh duplex $3,241/yr incl. taxes & fees (paid in full)

# ---- business plan (Business Plan tab) -----------------------------------------------------
# Milestones split the three checklists by due date. Every task falls in the milestone whose
# window holds its date, so the plan updates itself as the sheets change.
PLAN = {
    "goal": "Buy, renovate and refinance our first distressed small multifamily property, then repeat.",
    "facts": [
        ["Strategy", "BRRRR, long-term hold"], ["Seed capital", "$1M + debt"], ["Buy box", "$100K–$500K multifamily"],
        ["Rehab budget", "$20K–$35K / unit"], ["Offer discipline", "65–70% of ARV"], ["Refi test", "DSCR ≥ 1.25x"],
        ["First close", "Feb 15 – Mar 31, 2027"],
    ],
}
# Business formation: done before the checklists started (from the Family Business Packet, Nov 9).
FORMATION_DONE = [
    ("Name finalized: M6 Group, LLC", "Marketing"),
    ("Delaware registered agent", "Finance/Admin"),
    ("Delaware LLC formed (Sept 2026)", "Finance/Admin"),
    ("EIN issued", "Finance/Admin"),
    ("Delaware Certificate of Good Standing", "Finance/Admin"),
    ("NJ registered agent named", "Finance/Admin"),
    ("NJ foreign qualification approved", "Finance/Admin"),
    ("NJ-REG tax registration (BRC)", "Finance/Admin"),
    ("Business checking account", "Finance/Admin"),
    ("Business savings account", "Finance/Admin"),
    ("Business credit card", "Finance/Admin"),
    ("Zoho email live on m6group.net", "Finance/Admin"),
]
FORMATION_DATE = "2026-11-08"
MILESTONES = [
    {"name": "Business formation", "start": "2026-09-01", "end": "2026-11-08",
     "goal": "Form the LLC in Delaware, qualify in New Jersey, get the EIN and tax registration, open the bank accounts and card, and set up the company email. Complete."},
    {"name": "Gate 1 · Choose the market", "start": "2026-11-09", "end": "2026-12-13",
     "goal": "Research the candidate markets (now 14), cut to finalists, build the predictive scorecard and cross-check it against the historical one, start the models, get the operating agreement and accountant moving, set the brand basics, and hold the family vote on the final market(s) on Dec 13."},
    {"name": "Deal-ready · Team, models, outreach", "start": "2026-12-14", "end": "2026-12-21",
     "goal": "Talk to agents, lenders, property managers and contractors; neighborhood research if the final market is new; finish the underwriting model; sign the operating agreement; register the LLC in the chosen state; set up the funding transfer."},
    {"name": "Gate 2 · Site visit & first offer", "start": "2026-12-22", "end": "2027-01-11",
     "goal": "Visit the market (Jan 5–7), tour 6–10 properties, meet the PM and contractors, have the family approve offer terms, and submit the first offer (Jan 11)."},
    {"name": "Under contract · Due diligence", "start": "2027-01-12", "end": "2027-01-24",
     "goal": "Negotiate, inspect, get contractor bids and insurance, review the PM agreement, and set wire and expense controls."},
    {"name": "Closing prep · Books & systems", "start": "2027-01-25", "end": "2027-02-14",
     "goal": "Lock the refinance plan, set up deal bookkeeping and the cash-flow forecast, leases and compliance, the closing checklist, and the Q1 roadmap."},
    {"name": "First close", "start": "2027-02-15", "end": "2027-03-31",
     "goal": "Contract signed by Feb 13, close between Feb 15 and Mar 31, then start the rehab."},
]

# ---- contacts (Contacts tab, from a Notion database) ---------------------------------------
# GitHub secrets: NOTION_TOKEN (internal integration secret) and NOTION_CONTACTS_DB (database id).
NOTION_TOKEN = os.environ.get("NOTION_TOKEN", "")
NOTION_CONTACTS_DB = os.environ.get("NOTION_CONTACTS_DB", "")
# Phone numbers and emails ARE published (the site is public). Properties whose name contains one of
# the words below stay in Notion only. Add "phone" / "email" back here to hide them again.
CONTACT_HIDE_TYPES = set()
CONTACT_HIDE_WORDS = ["address", "note", "ssn", "dob", "birthday"]

# ---- neighborhoods (Markets > Neighborhoods tab, m6/hoods.py) --------------------------------
# Source of truth: the Notion "Neighborhoods" database (grades, Target/Watch/Cut, stats, notes, census tracts).
# The NOTION_TOKEN integration must be connected to that database (in Notion: ••• > Connections).
NOTION_HOODS_DB = os.environ.get("NOTION_HOODS_DB", "") or "41b66966b353801180b7f8a099257298"
HOOD_MARKETS = [   # notion = the database's Market tag; scan = the market name used by the deal scan; state = FIPS code
    {"key": "Indianapolis", "notion": "Indianapolis", "scan": "Indianapolis, IN", "state": "18", "role": "Focus #1"},
    {"key": "Kansas City", "notion": "Kansas City", "scan": "Kansas City, MO", "state": "29", "role": "Focus #2"},
    {"key": "Raleigh", "notion": "Raleigh", "scan": "Raleigh, NC", "state": "37", "role": "Focus #3"},
]
GRADE_ORDER = ["A+", "A", "A−", "B+", "B", "B−", "C+", "C", "C−", "D+", "D", "D−", "F"]
HOOD_GEOCODE_PER_RUN = 400       # Census geocoder lookups per run (free; results cached in data/tracts.json)


# ---- M6 target-neighborhood score (Dec 31) -------------------------------------------------------
# Mechanical score (0-100) from the M6 target-neighborhood checklist: working-class streets with stable
# renters, where rent is high relative to value. (key, label, points, zero, full)
HOOD_RATING = [
    ("ratio",   "Rent ÷ home value (target ≥ 1.2–1.3%)",    35, 0.006, 0.013),
    ("crime",   "Violent crime vs city (target ≤ 1.2×)",   25, 1.4, 0.8),
    ("rentlvl", "Typical rent (fourplex units need ~$1,900; target ≥ $1,500)", 15, 900, 1500),
    ("vacancy", "Rental vacancy (target < 8%)",            10, 12, 5),
    ("renters", "Renter share (target ≥ 40%)",             10, 20, 50),
    ("mf",      "2–4 unit buildings (share of homes)",       5, 0, 10),
]
HOOD_RISING_CRIME = 20       # crime up more than this % in the trend note costs 5 points
HOOD_TARGET = 65             # Target at or above this score (and passing the screens below)
HOOD_WATCH = 50              # Watch at or above this; Cut below
HOOD_MAX_CRIME_TARGET = 1.2  # above this × city violent crime: never Target
HOOD_MAX_CRIME = 1.4         # above this: Cut
