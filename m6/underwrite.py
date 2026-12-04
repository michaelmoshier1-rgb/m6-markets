"""The M6 underwriting model (M6 Deal Pipeline workbook) in Python.

Same math as the workbook, line for line: Inputs quick read, Operations (5-year), Refinance, Returns and the
buy-box checks, plus the deal-master extras (max offer, rent needed for the DSCR hurdle). Tested against every
deal tab in the workbook (see scripts note in scan.py). Keep this file and the workbook in step.
"""
from math import isfinite

# Rehab tab line items: (name, cost, per)   per = "unit" or "building"
REHAB_ITEMS = {
    "Roof replacement": (9000, "building"),
    "HVAC (furnace + AC)": (5500, "unit"),
    "Kitchen": (6000, "unit"),
    "Bathroom": (4000, "unit"),
    "Flooring (LVP)": (3500, "unit"),
    "Interior paint": (2500, "unit"),
    "Electrical updates": (1500, "unit"),
    "Plumbing updates": (1500, "unit"),
    "Windows": (450, "window"),          # per window; 10 windows per unit
    "Lead-safe work (pre-1978)": (1500, "unit"),
    "Permits": (1500, "building"),
    "Exterior / landscaping / cleanout": (2500, "building"),
}
WINDOWS_PER_UNIT = 10
CONTINGENCY = 0.125
SCOPES = {
    "light": ["Flooring (LVP)", "Interior paint", "Lead-safe work (pre-1978)"],
    "medium": ["Kitchen", "Bathroom", "Flooring (LVP)", "Interior paint", "Electrical updates", "Plumbing updates",
               "Lead-safe work (pre-1978)", "Permits"],
}
SCOPES["heavy"] = SCOPES["medium"] + ["HVAC (furnace + AC)", "Windows", "Exterior / landscaping / cleanout"]

# City Defaults (Indianapolis column) + Inputs constants: the defaults every deal starts from
DEFAULTS = dict(
    closing=0.03, hold_months=6, other_income=0, g12=0.015, g3=0.03, vacancy=0.07, tax_rate=0.02, insurance=1670,
    pm=0.09, leasing=0.5, stay=2.5, rm=0.06, capex=0.05, utilities=60, other=600,
    ltv=0.75, rate=0.07, amort=30, refi_cost=0.025, min_dscr=1.2, max_allin=0.75, min_coc=0.10,
    tax_g=0.02, ins_g=0.05, other_g=0.03, appreciation=0.03, selling=0.07,
    financing="Cash", hm_rate=0.11, hm_points=0.02, hm_ltc=0.85,
)


def rehab_budget(items, units, year_built=1920):
    total = 0.0
    for name in items:
        if name == "Lead-safe work (pre-1978)" and year_built and year_built >= 1978:
            continue
        cost, per = REHAB_ITEMS[name]
        if per == "unit":
            total += cost * units
        elif per == "window":
            total += cost * WINDOWS_PER_UNIT * units
        else:
            total += cost
    return total * (1 + CONTINGENCY)


def pmt(rate, n, pv):
    """Excel -PMT(rate, n, pv): positive payment."""
    return pv * rate / (1 - (1 + rate) ** -n) if rate else pv / n


def pv_of(rate, n, payment):
    """Excel PV(rate, n, -payment): loan a payment supports."""
    return payment * (1 - (1 + rate) ** -n) / rate if rate else payment * n


def balance(rate, n_paid, payment, principal):
    """Loan balance after n_paid payments (Excel -FV(rate, n, -payment, principal))."""
    g = (1 + rate) ** n_paid
    return principal * g - payment * (g - 1) / rate


def irr(flows, lo=-0.99, hi=10.0):
    def npv(r):
        return sum(f / (1 + r) ** i for i, f in enumerate(flows))
    if npv(lo) * npv(hi) > 0:
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        if npv(lo) * npv(mid) <= 0:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2


def underwrite(units, price, arv, rent, rehab, hold_cost, **over):
    """All the deal-master results for one property. `over` overrides any DEFAULTS key."""
    a = dict(DEFAULTS, **over)
    u = units
    # ---- purchase, rehab, refinance (Refinance tab)
    closing = price * a["closing"]
    holding = a["hold_months"] * hold_cost
    hm_cost = (price + rehab) * a["hm_ltc"] * (a["hm_rate"] * a["hold_months"] / 12 + a["hm_points"]) if a["financing"] == "Hard money" else 0
    allin = price + closing + rehab + holding + hm_cost
    cash_in = allin - (price + rehab) * a["hm_ltc"] if a["financing"] == "Hard money" else allin
    # ---- operations, years 1-5 (Operations tab)
    rents, noi, cf = [], [], []
    r = rent
    mrate, n = a["rate"] / 12, a["amort"] * 12
    for y in range(5):
        if y:
            r *= 1 + (a["g12"] if y + 1 <= 2 else a["g3"])
        gpr = r * u * 12
        other = a["other_income"] * u * 12 * (r / rent if rent else 1)
        egi = (gpr + other) * (1 - a["vacancy"])
        opex = (arv * a["tax_rate"] * (1 + a["tax_g"]) ** y + a["insurance"] * (1 + a["ins_g"]) ** y + egi * a["pm"]
                + r * a["leasing"] * u / a["stay"] + gpr * a["rm"] + gpr * a["capex"]
                + a["utilities"] * 12 * u * (1 + a["other_g"]) ** y + a["other"] * (1 + a["other_g"]) ** y)
        rents.append(r)
        noi.append(egi - opex)
        if y == 0:
            egi1, opex1 = egi, opex
    loan_ltv = arv * a["ltv"]
    loan_dscr = pv_of(mrate, n, noi[0] / a["min_dscr"] / 12)
    loan = min(loan_ltv, loan_dscr)
    binding = "Rent (DSCR)" if loan_dscr < loan_ltv else "Value (LTV)"
    refi_cost = loan * a["refi_cost"]
    hm_payoff = (price + rehab) * a["hm_ltc"] if a["financing"] == "Hard money" else 0
    cash_back = loan - refi_cost - hm_payoff
    cash_left = cash_in - cash_back
    pay = pmt(mrate, n, loan)
    ds = pay * 12
    cf = [x - ds for x in noi]
    # ---- returns (Returns tab)
    sale = arv * (1 + a["appreciation"]) ** 5
    flows = [-cash_in + cash_back] + cf[:4] + [cf[4] + sale - sale * a["selling"] - balance(mrate, 60, pay, loan)]
    coc = "Infinite" if cash_left <= 0 else cf[0] / cash_left
    dscr_full = noi[0] / (pmt(mrate, n, loan_ltv) * 12) if loan_ltv else None
    checks = {
        "allin": allin / arv <= a["max_allin"] if arv else False,
        "dscr": dscr_full is not None and dscr_full >= a["min_dscr"],
        "coc": cash_left <= 0 or cf[0] / cash_left >= a["min_coc"],
        "cashflow": min(cf) > 0,
    }
    # ---- deal-master extras
    max_offer = max(0.0, (arv * a["max_allin"] - rehab - holding) / (1 + a["closing"]))

    def noi_at(rr):
        gpr = rr * u * 12
        egi = (gpr + a["other_income"] * u * 12) * (1 - a["vacancy"])
        return egi - (arv * a["tax_rate"] + a["insurance"] + egi * a["pm"] + rr * a["leasing"] * u / a["stay"]
                      + gpr * (a["rm"] + a["capex"]) + a["utilities"] * 12 * u + a["other"])
    slope = (noi_at(1100) - noi_at(1000)) / 100
    rent_needed = 1000 + (a["min_dscr"] * pmt(mrate, n, loan_ltv) * 12 - noi_at(1000)) / slope if slope else None
    i5 = irr(flows)
    return {
        "units": u, "price": price, "rehab": rehab, "rehab_pu": rehab / u, "allin_cost": allin, "arv": arv,
        "allin": allin / arv if arv else None, "rent": rent, "noi": noi[0], "yield": noi[0] / arv if arv else None,
        "dscr": dscr_full, "loan": loan, "binding": binding, "cash_in": cash_in, "cash_left": cash_left,
        "recovered": cash_back / cash_in if cash_in else None, "cf": cf[0], "coc": coc,
        "irr": i5 if i5 is not None and isfinite(i5) else None, "equity": arv - loan,
        "hurdles": sum(checks.values()), "checks": checks, "max_offer": max_offer,
        "offer_ratio": max_offer / price if price else None, "rent_needed": rent_needed,
        "egi": egi1, "opex": opex1, "cf5": cf,
    }
