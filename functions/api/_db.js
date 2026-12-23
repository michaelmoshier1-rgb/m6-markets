// Shared helpers for the timesheet API. The table is created automatically on first use.
let READY = false;
export async function ensure(env) {
  if (READY) return;
  await env.DB.prepare("CREATE TABLE IF NOT EXISTS hours (email TEXT NOT NULL, day TEXT NOT NULL, hours REAL NOT NULL, updated TEXT, PRIMARY KEY (email, day))").run();
  READY = true;
}
export const ymd = s => (/^\d{4}-\d{2}-\d{2}$/.test(String(s || "")) ? String(s) : null);
export const ok = o => Response.json(o, {headers: {"Cache-Control": "no-store"}});
export const bad = (msg, status = 400) => Response.json({error: msg}, {status, headers: {"Cache-Control": "no-store"}});
