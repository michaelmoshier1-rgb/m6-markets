// GET /api/payouts -> the weeks (Mondays) of your own timesheet that Mom or Dad have marked paid.
// Mark a person's week as paid or not paid. Only admin logins (Mom, Dad and the master login) can do this.
//  PUT /api/payouts {email, week: "YYYY-MM-DD" (the Monday), paid: true|false}
// When marked paid, it records that week's hours and the amount at the current rate, the date, and who marked it.
import {ensure, ymd, ok, bad} from "./_db.js";
import {PEOPLE, RATE} from "../_people.js";

export async function onRequestGet({env, data}) {
  await ensure(env);
  const {results} = await env.DB.prepare("SELECT week FROM payouts WHERE email = ?").bind(data.person.email).all();
  return ok({weeks: results.map(r => r.week)});
}

export async function onRequestPut({request, env, data}) {
  if (!data.person.admin) return bad("Only Mom, Dad and the master login can record payouts.", 403);
  await ensure(env);
  let b;
  try { b = await request.json(); } catch (e) { return bad("bad request"); }
  const week = ymd(b.week), who = PEOPLE.find(p => p.email === b.email && !p.master);
  if (!week || !who) return bad("unknown person or week");
  if (new Date(week + "T12:00:00Z").getUTCDay() !== 1) return bad("week must start on a Monday");
  const log = (action, hours, amount) => env.DB.prepare("INSERT INTO payout_log (ts, action, email, week, hours, amount, by_name) VALUES (?, ?, ?, ?, ?, ?, ?)")
    .bind(new Date().toISOString(), action, who.email, week, hours, amount, data.person.name).run();
  if (!b.paid) {
    const prev = await env.DB.prepare("SELECT hours, amount FROM payouts WHERE email = ? AND week = ?").bind(who.email, week).first();
    await env.DB.prepare("DELETE FROM payouts WHERE email = ? AND week = ?").bind(who.email, week).run();
    if (prev) await log("Marked not paid", prev.hours, prev.amount);
    return ok({email: who.email, week, paid: false});
  }
  const fri = new Date(new Date(week + "T12:00:00Z").getTime() + 4 * 864e5).toISOString().slice(0, 10);
  const r = await env.DB.prepare("SELECT COALESCE(SUM(hours), 0) AS h FROM hours WHERE email = ? AND day BETWEEN ? AND ?").bind(who.email, week, fri).first();
  const hours = r.h, amount = hours * RATE, paid_on = new Date().toISOString().slice(0, 10);
  await env.DB.prepare("INSERT INTO payouts (email, week, hours, amount, paid_on, paid_by) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(email, week) DO UPDATE SET hours = excluded.hours, amount = excluded.amount, paid_on = excluded.paid_on, paid_by = excluded.paid_by")
    .bind(who.email, week, hours, amount, paid_on, data.person.name).run();
  await log("Marked paid", hours, amount);
  return ok({email: who.email, week, paid: true, hours, amount, paid_on, paid_by: data.person.name});
}
