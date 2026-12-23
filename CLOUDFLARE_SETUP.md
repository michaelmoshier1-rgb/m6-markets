# M6 Markets — private, signed-in app on Cloudflare

The app moves from GitHub Pages (public) to Cloudflare Pages behind Cloudflare Access (email sign-in).
Each of the six logins gets their own Timesheet tab, and Mom and Dad also get the Everyone view.
The code is already in this repo (`functions/` plus `docs/index.html`). These are the one-time dashboard steps.
Total time: about 20 minutes. Everything here is on Cloudflare's free plan.

## 1. Cloudflare account
1. Sign up at https://dash.cloudflare.com (free).

## 2. Create the Pages project
1. **Workers & Pages → Create → Pages → Connect to Git.** Authorize GitHub and pick `m6-markets`.
2. Build settings: Framework preset **None**, Build command **(leave empty)**, Build output directory **`docs`**.
3. **Save and Deploy.** Note the address, for example `https://m6-markets.pages.dev`.
4. **Settings → Build → Build watch paths:** leave Include paths as `*`, and add these four **Exclude paths**: `docs/*.json`, `docs/*.ics`, `data/*`, `data/raw/*`
   (The data files change about 25 times a day. They are read live from GitHub by the app, so they don't need a rebuild, and this keeps you far under the 500-builds-a-month free limit.)

## 3. Timesheet database
1. **Workers & Pages → D1 SQL Database → Create**, name it `m6-hours`.
2. Pages project → **Settings → Bindings → Add → D1 database**. Variable name **`DB`**, database **`m6-hours`**.
   (The table is created automatically on first use.)

## 4. GitHub read token (lets the app read the data files once the repo is private)
1. GitHub → Settings → Developer settings → **Fine-grained personal access tokens → Generate new token**.
2. Repository access: **Only select repositories → m6-markets**. Permissions: **Contents → Read-only**. Expiration: 1 year (add a reminder to renew it).
3. Copy the token.

## 5. Turn on sign-in (Cloudflare Access)
1. Dashboard → **Zero Trust**. Pick a team name (for example `m6group`) and the **Free** plan. Cloudflare asks for a card even on the free plan.
2. **Settings → Authentication → Login methods:** make sure **One-time PIN** is on.
3. **Access → Applications → Add an application → Self-hosted.**
   - Name: `M6 Markets`
   - Domains: `m6-markets.pages.dev` and `*.m6-markets.pages.dev` (the second covers preview copies)
   - Session duration: **1 month** (each device stays signed in for a month, then one email code)
   - Policy: Action **Allow**, Include → **Emails** → the seven addresses in `functions/_people.js` (the six family logins plus the master login)
4. Add a second application for the calendar feed (phone calendars can't sign in):
   - Self-hosted, name `M6 calendar feed`, domain `m6-markets.pages.dev`, **path `cal`**
   - Policy: Action **Bypass**, Include **Everyone**. The feed address contains a secret token, so only people with the link can open it.
5. Open the `M6 Markets` application → **Overview** → copy the **Application Audience (AUD) Tag**.

## 6. App settings
Pages project → **Settings → Variables and Secrets → Production → Add:**

| Name | Type | Value |
|---|---|---|
| `TEAM_DOMAIN` | Text | `<your-team-name>.cloudflareaccess.com` |
| `POLICY_AUD` | Secret | the AUD tag from step 5.5 |
| `GITHUB_TOKEN` | Secret | the token from step 4 |
| `ICS_TOKEN` | Secret | the random calendar secret (Claude gave you one, or make your own long random string) |

Then **Deployments → latest → Retry deployment** so the settings take effect.

## 7. Test, then make the repo private
1. Open the address in a private window. You should get the email-code screen. Sign in, and the **Timesheet** tab appears.
2. Check that the other tabs load data (Today, Markets, Calendar).
3. When it all works: GitHub → `m6-markets` → **Settings → General → Danger zone → Change visibility → Private.**
   This turns off the old `github.io` address, so the Cloudflare address becomes the only one. Update home-screen shortcuts, and re-subscribe to the calendar from the Calendar tab (it now shows the new secret link).

## Changing who can sign in
- Edit `functions/_people.js` (names, emails, who is admin) and commit.
- Add or remove the same email in the Access policy (step 5.3).
