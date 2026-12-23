// Master timesheet: everyone's hours. Only logins marked admin (Mom, Dad and the master login) get an answer;
// everyone else gets 403, so the data never reaches their device.
import {ensure, ymd, ok, bad} from "../_db.js";
import {PEOPLE, RATE} from "../../_people.js";

export async function onRequestGet({request, env, data}) {
  if (!data.person.admin) return bad("Only Mom, Dad and the master login can see everyone's hours.", 403);
  await ensure(env);
  const u = new URL(request.url), from = ymd(u.searchParams.get("from")), to = ymd(u.searchParams.get("to"));
  if (!from || !to) return bad("from and to dates are required");
  const {results} = await env.DB.prepare("SELECT email, day, hours FROM hours WHERE day BETWEEN ? AND ? ORDER BY day").bind(from, to).all();
  const pay = await env.DB.prepare("SELECT email, week, hours, amount, paid_on, paid_by FROM payouts WHERE week BETWEEN ? AND ?").bind(from, to).all();
  const people = PEOPLE.filter(p => !p.master).map(p => ({key: p.key, name: p.name, full: p.full, email: p.email}));
  return ok({people, rows: results, payouts: pay.results, rate: RATE});
}
