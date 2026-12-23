// M6 Outlook: business-wide projection (Finances > Outlook), Dec 23, 2026.
// Monthly simulation of the BRRRR plan: buy distressed duplexes that pass M6's buy box, renovate, rent,
// refinance (lower of 75% of value and what rent supports at a 1.20 DSCR), recycle the cash into the next deal.
//
// The lines show TOTAL RETURN per period = cash earnings + growth in property equity, i.e. the change in
// M6's net worth (cash + property value - mortgages):
//   cash earnings  = rent - vacancy - operating costs - mortgage payments - company overhead (incl. salaries) - deal and refinance costs
//   equity growth  = value created by renovation (after-repair value - cost) + appreciation + mortgage paydown
// Member pay (timesheets) is NOT subtracted: this is what the business produces before paying family hours.
// Purchase price and renovation are investment, not expenses. Dad's loan is the starting cash; repaying it
// is financing and does not change the lines.
(function (root) {
  const BASE = {
    start: 2027,            // first purchases planned for Feb-Mar 2027
    seed: 1000000,          // Dad's loan to M6
    units: 2,               // duplexes
    closingPct: 0.03, dealCosts: 3000, holdPerMonth: 650,
    ltv: 0.75, minDscr: 1.20, amortYears: 30, refiCostPct: 0.02, rerefiEvery: 60,
    taxPct: 0.02, insurance: 1670, pmPct: 0.10, leasePct: 0.5, tenantYears: 2.5, rmPct: 0.066, capexPct: 0.05,
    utilities: 30, other: 600, costGrowth: 0.03,
    overhead: 15000,        // accounting, state fees, registered agent, software, insurance, travel
    overheadPerDoor: 250,
    salaryRate: 40,         // $/hr, same as timesheets
    salaryHours: 2080,      // one full-time member
    salaryFTE: [1, 1.5],    // 1 member in year 1, 1.5 from year 2 on
    reserveMonths: 6, reserveMin: 50000,
  };
  // Buy-box deals: all-in (price + renovation + fees + holding) at or under ~75% of after-repair value, and rent
  // high enough that the refinance returns most of the cash. Downside = same purchases that underperform.
  const SCEN = {
    Downside:  {price: 95000, rehabUnit: 25300, arv: 190000, rent: 1235, vacancy: 0.10, rentGrowth: 0.02, appreciation: 0.015, rate: 0.0775, holdMonths: 8, insMult: 1.15,
                deals: y => Math.min(2 + Math.floor(y / 2), 10)},
    Projected: {price: 95000, rehabUnit: 22000, arv: 200000, rent: 1300, vacancy: 0.07, rentGrowth: 0.03, appreciation: 0.03, rate: 0.07, holdMonths: 6, insMult: 1,
                deals: y => Math.min(3 + y, 20)},
    Upside:    {price: 95000, rehabUnit: 20000, arv: 210000, rent: 1400, vacancy: 0.05, rentGrowth: 0.04, appreciation: 0.045, rate: 0.0625, holdMonths: 5, insMult: 1,
                deals: y => Math.min(3 + 2 * y, 30)},
  };
  const pmt = (r, n, pv) => r === 0 ? pv / n : pv * r / (1 - Math.pow(1 + r, -n));

  function project(name, years) {
    const b = BASE, s = SCEN[name], M = years * 12, props = [], out = [];
    let cash = b.seed, skipped = 0;
    const g = (rate, m) => Math.pow(1 + rate, m / 12);
    const noiMonthly = (p, m) => {   // one property's monthly NOI at month m
      const gpr = p.units * p.rent, egi = gpr * (1 - s.vacancy), cf = g(b.costGrowth, m);
      const opex = p.value * b.taxPct / 12 + b.insurance * s.insMult * cf / 12 + egi * b.pmPct + p.units * p.rent * b.leasePct / (b.tenantYears * 12)
        + gpr * (b.rmPct + b.capexPct) + b.utilities * p.units * cf + b.other * cf / 12;
      return egi - opex;
    };
    const loanCap = (p, m) => {   // refinance amount: lower of 75% of value and what rent supports at a 1.20 DSCR
      const maxPay = noiMonthly(p, m) / b.minDscr, r = s.rate / 12, n = b.amortYears * 12;
      return Math.max(0, Math.min(b.ltv * p.value, maxPay * (1 - Math.pow(1 + r, -n)) / r));
    };
    const worth = () => cash + props.reduce((t, p) => t + p.value - Math.max(0, p.loan), 0);
    let prevWorth = worth();
    for (let m = 0; m < M; m++) {
      const y = Math.floor(m / 12), mo = m % 12, target = s.deals(y);
      let earn = 0, noi = 0, debt = 0, deals = 0;
      // buy: this year's target deals spread evenly through the year, only if the cash is there
      for (let k = 0; k < target; k++) if (Math.floor((k + 0.5) * 12 / target) === mo) {
        const pf = g(s.appreciation, m), cf = g(b.costGrowth, m);
        const price = s.price * pf, rehab = s.rehabUnit * b.units * cf, fees = price * b.closingPct + b.dealCosts * cf;
        const monthly = props.reduce((t, p) => t + p.pay, 0) + props.length * 900;
        const reserve = Math.max(b.reserveMin, b.reserveMonths * monthly);
        if (cash - (price + rehab + fees) < reserve) { skipped++; continue; }
        cash -= price + rehab + fees; earn -= fees; deals++;
        props.push({buy: m, units: b.units, value: price + rehab, arv: s.arv * pf, rent: 0, loan: 0, pay: 0, stab: false, lastRefi: null});
      }
      for (const p of props) {
        if (!p.stab) {
          p.arv *= g(s.appreciation, 1);
          if (m - p.buy < s.holdMonths) { const h = b.holdPerMonth * g(b.costGrowth, m); earn -= h; cash -= h; continue; }
          p.stab = true; p.value = p.arv; p.rent = s.rent * g(s.rentGrowth, m);   // renovated and leased at today's market rent
          p.loan = loanCap(p, m); p.pay = pmt(s.rate / 12, b.amortYears * 12, p.loan); p.lastRefi = m;
          cash += p.loan * (1 - b.refiCostPct); earn -= p.loan * b.refiCostPct;
        } else {
          p.value *= g(s.appreciation, 1); p.rent *= g(s.rentGrowth, 1);
          if (m - p.lastRefi >= b.rerefiEvery) {   // cash-out refinance on built-up equity every 5 years
            const cap = loanCap(p, m);
            if (cap > p.loan * 1.05) { cash += (cap - p.loan) - cap * b.refiCostPct; earn -= cap * b.refiCostPct; p.loan = cap; p.pay = pmt(s.rate / 12, b.amortYears * 12, cap); }
            p.lastRefi = m;
          }
        }
        noi += noiMonthly(p, m); debt += p.pay;
        p.loan = p.loan * (1 + s.rate / 12) - p.pay;   // amortize
      }
      const doors = props.reduce((t, p) => t + p.units, 0);
      const fte = m < 12 ? b.salaryFTE[0] : b.salaryFTE[1];
      const salary = b.salaryRate * b.salaryHours * fte * g(b.costGrowth, m) / 12;
      const overhead = (b.overhead + b.overheadPerDoor * doors) * g(b.costGrowth, m) / 12 + salary;
      earn += noi - debt - overhead;
      cash += noi - debt - overhead;
      const w = worth(), ret = w - prevWorth; prevWorth = w;
      const value = props.reduce((t, p) => t + p.value, 0), loans = props.reduce((t, p) => t + Math.max(0, p.loan), 0);
      out.push({m, ret, earn, noi, debt, overhead, doors, deals, cash, value, loans, equity: value - loans});
    }
    return {name, months: out, skipped};
  }
  root.M6Outlook = {project, BASE, SCEN};
})(typeof window !== 'undefined' ? window : globalThis);
