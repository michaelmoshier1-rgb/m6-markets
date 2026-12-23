// Full history for filing: every day of hours, every payout, and the permanent paid/not-paid log.
// Only Mom and Dad (admin logins) get an answer.
import {ensure, ok, bad} from "./_db.js";
import {PEOPLE, RATE} from "../_people.js";

export async function onRequestGet({env, data}) {
  if (!data.person.admin) return bad("Only Mom and Dad can download the history.", 403);
  await ensure(env);
  const hours = await env.DB.prepare("SELECT email, day, hours, updated FROM hours ORDER BY day, email").all();
  const payouts = await env.DB.prepare("SELECT email, week, hours, amount, paid_on, paid_by FROM payouts ORDER BY week, email").all();
  const log = await env.DB.prepare("SELECT ts, action, email, week, hours, amount, by_name FROM payout_log ORDER BY ts").all();
  return ok({generated: new Date().toISOString(), by: data.person.full, rate: RATE,
    people: PEOPLE.map(p => ({name: p.full, email: p.email})), hours: hours.results, payouts: payouts.results, log: log.results});
}
