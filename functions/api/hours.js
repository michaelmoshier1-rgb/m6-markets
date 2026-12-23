// Timesheet: total hours per person per day, stored in Cloudflare D1 (binding "DB").
//  GET  /api/hours?from=YYYY-MM-DD&to=YYYY-MM-DD   -> your own days
//  PUT  /api/hours  {day, hours}                     -> save your own day in whole hours (0 or blank clears it)
// Each person can only ever read or write their own rows; the email comes from the verified sign-in.
import {ensure, ymd, ok, bad} from "./_db.js";

export async function onRequestGet({request, env, data}) {
  await ensure(env);
  const u = new URL(request.url), from = ymd(u.searchParams.get("from")), to = ymd(u.searchParams.get("to"));
  if (!from || !to) return bad("from and to dates are required");
  const {results} = await env.DB.prepare("SELECT day, hours FROM hours WHERE email = ? AND day BETWEEN ? AND ? ORDER BY day")
    .bind(data.person.email, from, to).all();
  return ok({days: results});
}

export async function onRequestPut({request, env, data}) {
  if (data.person.master) return bad("The master login doesn't have its own timesheet.", 403);
  await ensure(env);
  let b;
  try { b = await request.json(); } catch (e) { return bad("bad request"); }
  const day = ymd(b.day);
  if (!day) return bad("day must be YYYY-MM-DD");
  const ahead = (new Date(day + "T12:00:00Z") - Date.now()) / 864e5;
  if (ahead > 1) return bad("can't log hours for a future day");
  const h = b.hours === "" || b.hours == null ? 0 : Number(b.hours);
  if (!Number.isFinite(h) || h < 0 || h > 24) return bad("hours must be between 0 and 24");
  if (!Number.isInteger(h)) return bad("hours must be a whole number");
  const hours = h;   // whole hours only
  if (hours === 0) {
    await env.DB.prepare("DELETE FROM hours WHERE email = ? AND day = ?").bind(data.person.email, day).run();
  } else {
    await env.DB.prepare("INSERT INTO hours (email, day, hours, updated) VALUES (?, ?, ?, ?) ON CONFLICT(email, day) DO UPDATE SET hours = excluded.hours, updated = excluded.updated")
      .bind(data.person.email, day, hours, new Date().toISOString()).run();
  }
  return ok({day, hours});
}
