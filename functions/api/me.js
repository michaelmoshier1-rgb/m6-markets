import {RATE} from "../_people.js";
// Who is signed in. The app uses this to build the personal view.
export async function onRequestGet({data, env, request}) {
  const p = data.person, origin = new URL(request.url).origin;
  return Response.json({
    key: p.key, name: p.name, full: p.full, email: p.email, admin: p.admin, master: !!p.master, rate: RATE,
    ics: env.ICS_TOKEN ? `${origin}/cal/${env.ICS_TOKEN}.ics` : null,
    logout: "/cdn-cgi/access/logout",
  }, {headers: {"Cache-Control": "no-store"}});
}
