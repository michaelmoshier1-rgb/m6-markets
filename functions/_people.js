// The six M6 logins. The email must match the address each person signs in with (Cloudflare Access one-time code).
// admin: true = can see everyone's hours (Master timesheet). Edit this list, commit, and the app redeploys.
export const PEOPLE = [
  {key: "dad", name: "Mike Sr.", full: "Mike Moshier, Sr.", email: "mike.moshier@m6group.net", admin: true},
  {key: "mom", name: "Elizabeth", full: "Elizabeth Moshier", email: "elizabeth.moshier@m6group.net", admin: true},
  {key: "michael", name: "Michael", full: "Michael Moshier", email: "michael.moshier@m6group.net", admin: false},
  {key: "brian", name: "Brian", full: "Brian Moshier", email: "brian.moshier@m6group.net", admin: false},
  {key: "sarah", name: "Sarah", full: "Sarah Moshier", email: "sarah.moshier@m6group.net", admin: false},
  {key: "maggie", name: "Maggie", full: "Maggie Johnson", email: "maggie.moshier@m6group.net", admin: false},
  // Master login (Michael's personal email): sees everything Mom and Dad see. It has no timesheet of its own
  // and is left out of the hours tables and payroll.
  {key: "master", name: "Michael (master)", full: "Michael Moshier (master login)", email: "michael.moshier1@gmail.com", admin: true, master: true},
];

// Hourly pay rate for logged hours (whole dollars). Change here and commit.
export const RATE = 40;

export const byEmail = email => PEOPLE.find(p => p.email.toLowerCase() === String(email || "").toLowerCase()) || null;
