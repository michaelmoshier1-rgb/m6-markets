// Shared helpers for the timesheet API. The table is created automatically on first use.
let READY = false;
export async function ensure(env) {
  if (READY) return;
  await env.DB.prepare("CREATE TABLE IF NOT EXISTS hours (email TEXT NOT NULL, day TEXT NOT NULL, hours REAL NOT NULL, updated TEXT, PRIMARY KEY (email, day))").run();
  // One row per person per week (week = that Monday) once Mom or Dad marks the week paid.
  await env.DB.prepare("CREATE TABLE IF NOT EXISTS payouts (email TEXT NOT NULL, week TEXT NOT NULL, hours REAL NOT NULL, amount REAL NOT NULL, paid_on TEXT NOT NULL, paid_by TEXT NOT NULL, PRIMARY KEY (email, week))").run();
  // Permanent record of every paid / not-paid change (never deleted), for filing.
  await env.DB.prepare("CREATE TABLE IF NOT EXISTS payout_log (ts TEXT NOT NULL, action TEXT NOT NULL, email TEXT NOT NULL, week TEXT NOT NULL, hours REAL, amount REAL, by_name TEXT NOT NULL)").run();
  READY = true;
}
export const ymd = s => (/^\d{4}-\d{2}-\d{2}$/.test(String(s || "")) ? String(s) : null);
export const ok = o => Response.json(o, {headers: {"Cache-Control": "no-store"}});
export const bad = (msg, status = 400) => Response.json({error: msg}, {status, headers: {"Cache-Control": "no-store"}});
