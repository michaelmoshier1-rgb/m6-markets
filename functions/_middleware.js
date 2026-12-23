// Runs on every request to the Cloudflare Pages app.
//  1. Confirms who is signed in: verifies the Cloudflare Access token (signature, audience, expiry) and
//     matches the email to one of the six M6 logins. Everyone else is refused.
//  2. Serves the data files (data.json, tasks.json, ...) from the PRIVATE GitHub repo, so the hourly
//     updates show up without redeploying the app.
//  3. Serves the compliance calendar at /cal/<secret>.ics with no sign-in, so phone calendar apps can subscribe.
import {byEmail} from "./_people.js";

const REPO = "michaelmoshier1-rgb/m6-markets";
const DATA_RX = /^\/[A-Za-z0-9_\-]+\.(json|ics)$/;      // top-level data files written by the GitHub jobs
let CERTS = null, CERTS_AT = 0;

const b64url = s => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/") + "===".slice((s.length + 3) % 4)), c => c.charCodeAt(0));

async function verifyAccess(request, env) {
  const tok = request.headers.get("Cf-Access-Jwt-Assertion");
  if (!tok || !env.TEAM_DOMAIN || !env.POLICY_AUD) return null;
  const [h, p, sig] = tok.split(".");
  if (!sig) return null;
  const head = JSON.parse(new TextDecoder().decode(b64url(h))), body = JSON.parse(new TextDecoder().decode(b64url(p)));
  const auds = Array.isArray(body.aud) ? body.aud : [body.aud];
  if (!auds.includes(env.POLICY_AUD) || body.exp * 1000 < Date.now()) return null;
  if (!CERTS || Date.now() - CERTS_AT > 3600e3) {
    const r = await fetch(`https://${env.TEAM_DOMAIN}/cdn-cgi/access/certs`);
    CERTS = (await r.json()).keys; CERTS_AT = Date.now();
  }
  const jwk = CERTS.find(k => k.kid === head.kid);
  if (!jwk) return null;
  const key = await crypto.subtle.importKey("jwk", jwk, {name: "RSASSA-PKCS1-v1_5", hash: "SHA-256"}, false, ["verify"]);
  const ok = await crypto.subtle.verify("RSASSA-PKCS1-v1_5", key, b64url(sig), new TextEncoder().encode(h + "." + p));
  return ok ? body.email : null;
}

async function fromGitHub(path, env, type) {
  const r = await fetch(`https://api.github.com/repos/${REPO}/contents/docs${path}`, {
    headers: {Authorization: `Bearer ${env.GITHUB_TOKEN}`, Accept: "application/vnd.github.raw", "User-Agent": "m6-markets-app"},
    cf: {cacheTtl: 120, cacheEverything: true},
  });
  if (!r.ok) return new Response("Not found", {status: r.status === 404 ? 404 : 502});
  return new Response(r.body, {headers: {"Content-Type": type, "Cache-Control": "private, max-age=60"}});
}

export async function onRequest(ctx) {
  const {request, env, next, data} = ctx;
  const url = new URL(request.url);

  // Compliance calendar subscription: secret link, no sign-in (calendar apps can't sign in).
  if (url.pathname.startsWith("/cal/")) {
    if (env.ICS_TOKEN && url.pathname === `/cal/${env.ICS_TOKEN}.ics`) return fromGitHub("/M6_Compliance_Calendar.ics", env, "text/calendar; charset=utf-8");
    return new Response("Not found", {status: 404});
  }

  // Local testing only (wrangler pages dev on localhost with DEV_EMAIL set). Never active on the live site.
  const local = env.DEV_EMAIL && (url.hostname === 'localhost' || url.hostname === '127.0.0.1');
  const email = local ? env.DEV_EMAIL : await verifyAccess(request, env);
  const person = byEmail(email);
  if (!person) return new Response("This M6 login isn't set up. Ask Michael to add your email.", {status: 403});
  data.person = person;

  if (DATA_RX.test(url.pathname) && env.GITHUB_TOKEN) {
    const type = url.pathname.endsWith(".ics") ? "text/calendar; charset=utf-8" : "application/json; charset=utf-8";
    return fromGitHub(url.pathname, env, type);
  }
  return next();
}
