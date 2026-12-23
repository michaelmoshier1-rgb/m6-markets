// M6 Outlook: business-wide projection (Finances > Outlook), Dec 23, 2026.
// Monthly simulation of M6's plan as the family runs it:
//   - start with Dad's $1M; pay about $60K of salaries in year 1 (rising 3%/yr)
//   - buy distressed 2-4 unit properties (3 units on average) with cash at about 60-67% of their renovated value
//   - do a real renovation right away (3-5 months, property empty), then lease at market rent
//   - refinance at 75% of the renovated value (capped at what rent supports at a 1.20 DSCR) after 6-9 months,
//     which returns most of the cash, and use it for the next purchase or for salaries
//   - rent covers each mortgage with a little left over; values and rents keep growing
//   - cash-out refinance again every 5 years as values rise
// A purchase only happens if the down payment, closing and renovation can be paid while keeping reserves.
(function (root) {
  const BASE = {
    start: 2027,
    seed: 1000000,          // Dad's loan to M6
    units: 3,               // 2-4 unit properties, 3 on average
    closingPct: 0.03, dealCosts: 3000,
    refiLtv: 0.75, minDscr: 1.20, amortYears: 30, refiCostPct: 0.02, rerefiEvery: 60,
    taxPct: 0.012, insuranceUnit: 800, pmPct: 0.10, leasePct: 0.5, tenantYears: 2.5, rmPct: 0.066, capexPct: 0.05,
    utilities: 30, other: 600, costGrowth: 0.03,
    salary: 30000,          // year-1 salaries, rising with costGrowth
    overhead: 15000,        // accounting, state fees, registered agent, software, insurance, travel
    overheadPerDoor: 250,
    reserveMonths: 6, reserveMin: 50000,
  };
  // The four growth levers M6 plans to use:
  //   distressed:  buy at a discount to renovated value (buyPct = price / value after renovation)
  //   emerging:    markets growing faster than the US average (premium added to home price and rent growth)
  //   renovation:  budget sized so all-in cost is ~75% of renovated value, so the refinance returns the cash
  //   rent:        renovated units leased at the top of the market (rent premium) while staying full year-round
  const MARKET = {arv: 300000, rent: 1250, appreciation: 0.03, rentGrowth: 0.03};
  const SCEN = {
    Downside:  {deals: y => Math.min(2 + Math.floor(y / 2), 10), buyPct: 0.67, emerging: 0.005, rentPremium: 0.04, vacancy: 0.09,
                rate: 0.075, renoMonths: 5, refiMonth: 9, insMult: 1.15, renoOver: 0.15},
    Projected: {deals: y => Math.min(3 + y, 20), buyPct: 0.62, emerging: 0.015, rentPremium: 0.08, vacancy: 0.06,
                rate: 0.07, renoMonths: 4, refiMonth: 6, insMult: 1, renoOver: 0},
    Upside:    {deals: y => Math.min(4 + 2 * y, 30), buyPct: 0.58, emerging: 0.025, rentPremium: 0.12, vacancy: 0.05,
                rate: 0.065, renoMonths: 3, refiMonth: 6, insMult: 1, renoOver: 0},
  };
  for (const k in SCEN) {   // derive each case's deal from the levers
    const c = SCEN[k];
    c.arv = MARKET.arv; c.price = Math.round(MARKET.arv * c.buyPct);
    c.appreciation = MARKET.appreciation + c.emerging; c.rentGrowth = MARKET.rentGrowth + c.emerging;
    c.rent = Math.round(MARKET.rent * (1 + c.rentPremium));
    const budget = (0.75 * c.arv - c.price * (1 + BASE.closingPct) - BASE.dealCosts) / BASE.units;   // all-in = 75% of value
    c.rehabUnit = Math.round(Math.min(25000, Math.max(12000, budget)) * (1 + c.renoOver));       // Downside runs 15% over budget
  }
  const pmt = (r, n, pv) => r === 0 ? pv / n : pv * r / (1 - Math.pow(1 + r, -n));

  function project(name, years) {
    const b = BASE, s = SCEN[name], M = years * 12, props = [], out = [];
    let cash = b.seed, skipped = 0;
    const g = (rate, m) => Math.pow(1 + rate, m / 12), r = s.rate / 12, n = b.amortYears * 12;
    const fixedMonthly = (p, m) => p.value * b.taxPct / 12 + b.insuranceUnit * p.units * s.insMult * g(b.costGrowth, m) / 12
      + b.utilities * p.units * g(b.costGrowth, m) + b.other * g(b.costGrowth, m) / 12;
    const noiMonthly = (p, m) => {   // leased property's monthly NOI
      const gpr = p.units * p.rent, egi = gpr * (1 - s.vacancy);
      return egi - fixedMonthly(p, m) - egi * b.pmPct - gpr * b.leasePct / (b.tenantYears * 12) - gpr * (b.rmPct + b.capexPct);
    };
    const loanCap = (p, m) => Math.max(0, Math.min(b.refiLtv * p.value, noiMonthly(p, m) / b.minDscr * (1 - Math.pow(1 + r, -n)) / r));
    const refi = (p, m) => {   // cash-out refinance if the new loan is bigger than the old one
      const cap = loanCap(p, m);
      if (cap > p.loan * 1.03 + 1000) { const cost = cap * b.refiCostPct; cash += cap - p.loan - cost; p.loan = cap; p.pay = pmt(r, n, cap); return -cost; }
      return 0;
    };
    let prevWorth = cash;
    for (let m = 0; m < M; m++) {
      const y = Math.floor(m / 12), mo = m % 12, target = s.deals(y), cf = g(b.costGrowth, m);
      let earn = 0, noi = 0, debt = 0, deals = 0;
      for (let k = 0; k < target; k++) if (Math.floor((k + 0.5) * 12 / target) === mo) {
        const price = s.price * g(s.appreciation, m), rehab = s.rehabUnit * b.units * cf;
        const need = price * (1 + b.closingPct) + b.dealCosts * cf + rehab;   // bought with cash
        const monthly = props.reduce((t, p) => t + p.pay + fixedMonthly(p, m), 0);
        if (cash - need < Math.max(b.reserveMin, b.reserveMonths * monthly)) { skipped++; continue; }
        const loan = 0, rentNow = s.rent * g(s.rentGrowth, m);
        cash -= need; earn -= price * b.closingPct + b.dealCosts * cf; deals++;
        props.push({buy: m, units: b.units, value: price + rehab, after: s.arv * g(s.appreciation, m), rent: rentNow, loan, pay: 0, leased: false, refied: false, lastRefi: m});
      }
      for (const p of props) {
        const age = m - p.buy;
        p.after *= g(s.appreciation, 1);
        if (!p.leased && age >= s.renoMonths) { p.leased = true; p.value = Math.max(p.value, p.after); }
        if (p.leased) { p.value = p.after; p.rent *= g(s.rentGrowth, 1); }
        if (p.leased && !p.refied && age >= s.refiMonth) { earn += refi(p, m); p.refied = true; p.lastRefi = m; }
        else if (p.refied && m - p.lastRefi >= b.rerefiEvery) { earn += refi(p, m); p.lastRefi = m; }
        const op = p.leased ? noiMonthly(p, m) : -fixedMonthly(p, m);   // empty during renovation
        noi += op; debt += p.pay;
        p.loan = p.loan * (1 + r) - p.pay;   // amortize
      }
      const doors = props.reduce((t, p) => t + p.units, 0);
      // salaries are paid from rent and refinance cash when there's enough above the reserve floor; otherwise that month is skipped
      const fixedOh = (b.overhead + b.overheadPerDoor * doors) * cf / 12, wantPay = b.salary * cf / 12;
      const pay = Math.max(0, Math.min(wantPay, cash + noi - debt - fixedOh - b.reserveMin));
      const overhead = fixedOh + pay;
      earn += noi - debt - overhead; cash += noi - debt - overhead;
      const value = props.reduce((t, p) => t + p.value, 0), loans = props.reduce((t, p) => t + Math.max(0, p.loan), 0);
      const w = cash + value - loans, ret = w - prevWorth; prevWorth = w;
      out.push({m, ret, earn, noi, debt, overhead, pay, wantPay, doors, deals, props: props.length, cash, value, loans, equity: value - loans});
    }
    return {name, months: out, skipped};
  }
  root.M6Outlook = {project, BASE, SCEN, MARKET};
})(typeof window !== 'undefined' ? window : globalThis);
