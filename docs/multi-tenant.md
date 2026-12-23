# Multi-tenant: a subdomain and a database per school

Status: **T1 + T2 + T3 + website sign-up built 2026-12-22, T4 + T7 built 2026-12-23** (not deployed); T5 and T6 not started. Asked for 2026-12-22. D1-D4 decided
2026-12-22 (below). **Target host changed 2026-12-22: production moves from
cPanel to AWS**, which removes the cPanel blockers - see "On AWS".

## Decided 2026-12-22

- **D1 = (a) database per school, now.**
- **D2 = school type + payments.** No subscription system; CLAUDE.md §4 stands.
- **D3 = yes:** website sign-up creates an **In Trial** school, only after the
  email is verified, rate limited, suspendable by Super Admin.
- **D4 = one tenant per group:** a group's branches share one subdomain and
  one database; Group Admin unchanged.

## On AWS (decided 2026-12-22)

The owner is moving production off cPanel to AWS, so the plan is built for
AWS. The cPanel figures are kept because they are why database per school
could not have lived there: 5 PostgreSQL databases (1 used), 5 subdomains,
PostgreSQL 10, CGI, no SSH (read from cPanel `StatsBar/get_stats`).

| Need | On AWS |
|---|---|
| Base + one database per school | **One RDS for PostgreSQL 16 instance** holding the base database and every school database (local dev is 16.16). No database cap worth meeting; size the instance, not the count. |
| The app creating databases | A provisioning role with `CREATEDB` (not a superuser) creates each school's database and a login role that owns only that database. Its password is generated, encrypted with the existing per-school credential encryption, and kept in the base registry - never in a file. |
| Too many connections | Many databases on one instance multiply connections (processes x tenants). `CONN_MAX_AGE` kept short for tenant aliases; RDS Proxy if the count bites. Measured in T0. |
| Subdomains | DNS for `school365ai.com` moves to **Route 53**; one wildcard record `*.school365ai.com`. One **ACM wildcard certificate** covers every school - HTTPS from the first second, nothing per school. |
| Migrations per school | No CGI time limit: provisioning runs in the worker (`manage.py work_queue` as a service), and a deploy runs `migrate_tenants` across every school database. |
| Cron | Scheduled jobs (EventBridge Scheduler or the instance's cron) call the same management commands, which loop over tenants. |
| Backups | RDS automated backups + snapshots cover the whole instance; a nightly per-school `pg_dump` to S3 gives one-school restore. |
| Files | The S3 move CLAUDE.md §6 already allows for (uploads, PDFs, photos), with a per-school prefix. |

Still to choose (see D8): what runs the app (EC2, Elastic Beanstalk or ECS
Fargate), the region (Mumbai `ap-south-1` is closest to the current schools),
and when to cut over from cPanel.

## The request

1. A central (base) database: the registry of every school, its subdomain
   (`abcschool.school365ai.com`), its database reference, its status.
2. A database of its own for every school: students, staff, attendance,
   fees, examinations, everything school-owned, isolated from every other.
3. Provisioning on registration: check the subdomain, create the database,
   migrate it, create the first School Admin, map subdomain to database,
   switch the school on.
4. Super Admin screens to create, suspend and deactivate schools, and to
   see each tenant's subdomain, database and provisioning state, without
   reading the school's own data.
5. Database-per-tenant, secure subdomain identification, automated
   provisioning, backup, monitoring.

## Where the code stands today

- **One database, a `school_id` on every school-owned row.** 110 models; 77
  foreign keys to `schools`. Isolation is enforced server-side by one class,
  `school/scope.py` (`SchoolScope`), used in 249 places, with ALLOW/DENY
  tests in every phase (CLAUDE.md §10).
- **Some records are deliberately shared across schools**, and they are what
  a split has to answer for:
  - platform: `schools`, Super Admin users, `payments` (Super Admin records
    what schools paid), agents and commission (`Agent`,
    `AgentSchoolAssignment`, `AgentCommission`, payouts), platform messaging
    and its monthly statements, site pages / blog / help, demo and
    early-access requests;
  - **branches**: a group is several `schools` rows joined by
    `parent_school_id`, and a Group Admin reads across them
    (`docs/branches.md`);
  - **sign-in**: `users.email` is unique across the platform, and the web
    app, Staff app, Driver app and Family app sign in at one address without
    being told which school;
  - Super Admin figures and Analytics count across schools.
- **Website sign-up does not create a school.** The early-access form makes
  a request; the Super Admin turns it into a school (Add School creates the
  first admin in the same save).
- **The production host** (`docs/deployment.md`, Phase 22 notes): cPanel, no
  SSH, cron as the only way to run a command, long processes killed,
  PostgreSQL **10.23**, the API served as **CGI** (~1.9 s a request), DNS at
  GoDaddy as A records, Let's Encrypt via AutoSSL.

## What database-per-tenant costs here

Written against cPanel; on AWS the database-creation, subdomain and
migration rows are answered by "On AWS" above. The rest stand.
None of these block it; each one has to be designed, not discovered.

| Area | What changes |
|---|---|
| Creating a database | The app cannot run `CREATE DATABASE` as the cPanel database user. On cPanel a database is made through UAPI `Postgresql::create_database` + `create_user` + `grant_all_privileges`, which means the API holds a cPanel token able to create (and drop) databases. Names get the account prefix (`uschool365ai_`). The plan may cap the number of databases - **unknown until checked**. |
| Migrating it | All school migrations against an empty database, longer than a CGI request is allowed to live. Must run as a queued job from cron (`manage.py work_queue`), with the school in a *provisioning* state the UI shows. |
| Every request | Middleware reads the host (`abc.school365ai.com`), looks the school up in the registry, and points the request at that school's database (a Django database router + a per-request connection). A host the registry does not know is a 404, never a fallback to some default school. |
| Every cron job | Today one run covers all schools. Each job (reminders, commission release, statements, nudges ...) loops over tenant databases, and one tenant failing must not stop the rest. |
| Every schema change | `migrate` runs once per tenant database. A deploy is done only when every tenant is migrated; `check_models` per tenant. |
| Subdomains on the web | Each school needs DNS (one wildcard `*` A record at GoDaddy covers all) and HTTPS. AutoSSL **cannot issue a wildcard certificate** while DNS lives at GoDaddy, so each subdomain is added in cPanel and certified on its own, minutes to hours after sign-up. The API's CORS list and the CSP must accept `https://*.school365ai.com`. |
| Phone apps | Staff, Driver and Family apps must learn the school before sign-in: a school code (the subdomain) typed once and remembered. |
| Cross-school features | Payments, agents, messaging statements, Super Admin figures live in the base database and read tenants only through summaries the tenant pushes up. Branches: a whole group shares one tenant database, or Group Admin stops working. |
| Backups | One dump per tenant database, plus the base. Restore of one school no longer touches the others - the real gain. |
| Existing live schools | Copied out of the shared database into their own, one at a time, with the school read-only for the minutes it takes, and checked row-count for row-count before the switch. |

## Decisions

**D1 - Database per school, or one database with subdomains?**
- *(a) Database per school, as asked.* Strongest isolation and per-school
  backup/restore; the costs in the table above; every later feature pays
  the per-tenant migration and cron cost.
- *(b) Subdomains + central registry now, one database kept.* Delivers the
  subdomain, registry, provisioning and Super Admin screens (items 1, 3, 4)
  in weeks, on the isolation that already has 4,954 tests behind it; the
  database split stays possible later because every row already carries
  `school_id`.
- Recommendation: **(b) first, then (a) as a separate, later step** if the
  owner still wants it once the host question (D7) is answered. Either way
  the subdomain and registry work is the same.

**D2 - "Subscription details".** CLAUDE.md §4 says there is no subscription
system; the only exception is messaging usage. Does the registry hold (i) the
existing school type (Demo / In Trial / Live / Testing) and trial end, plus
the payment records that already exist - recommended - or (ii) a real
subscription with plans and renewals, which reverses §4?

**D3 - Self sign-up.** Today the website asks; the Super Admin creates.
Should the website create a school by itself? Recommended: yes, as an
**In Trial** school, only after the email address is verified, rate limited,
and Super Admin can suspend it - otherwise anyone can create databases on the
host.

**D4 - Branches.** One tenant per group (all branches in one database,
Group Admin unchanged) - recommended - or one per branch (Group Admin needs
cross-database reads)?

**D5 - Phone apps.** *Decided 2026-12-23: school code typed once, in all three apps (Family included).* School code typed once at first sign-in (recommended),
or sign-in at a central address that looks the email up in the registry?

**D6 - Existing schools.** Moved to their own databases (needs D1 = a), or
kept on the shared database until a later date?

**D7 - The host.** Settled by the AWS move: RDS PostgreSQL 16 with a
`CREATEDB` provisioning role (see "On AWS").

**D8 - AWS shape.** What runs the API and the worker (EC2 with systemd -
closest to today; Elastic Beanstalk; ECS Fargate, which needs a container
image and so an exception to CLAUDE.md §6's no-Docker rule), the region, and
the cut-over date. T1-T4 do not depend on it.

## Slices (once decided)

| # | Slice | Needs |
|---|---|---|
| T0 | AWS proof: RDS instance, the provisioning role, create + migrate + drop one school database, connection count under load. | D8 |
| T1 | Registry: `subdomain` on `schools` (unique, validated: lowercase, 3-30 chars, letters/digits/hyphen, a reserved list - `www`, `api`, `admin`, `mail`, `app`, ...), provisioning state, database reference. Super Admin edits it. | - |
| T2 | Tenant from the host: middleware resolves `*.school365ai.com` to a school; a signed-in user on the wrong school's subdomain is refused (DENY tests); CORS/CSP for subdomains; the web app reads its subdomain. | T1 |
| T3 | Provisioning job: queued, idempotent steps (subdomain -> DNS/SSL in cPanel -> [database -> migrate] -> first admin -> active), each step's state visible; failure leaves the school *provisioning failed* with a retry. | T1, D3 |
| T4 | Super Admin tenant screen: status, subdomain, provisioning steps, last backup, activate/suspend/deactivate - figures only, no school records. | T3 |
| T5 | Database per tenant: router, base vs tenant models split, cron loop, migrate-all-tenants deploy step, per-tenant backup. | D1 = a, T0 |
| T6 | Move existing schools one at a time. | T5, D6 |
| T7 | Phone apps: school code at first sign-in. | T2, D5 |

T1-T4 and T7 are needed whichever way D1 goes.

## T1 as built (2026-12-22)

- `schools.subdomain` varchar(30), null, unique, lower case - migration
  `0004_school_subdomain`, which also gave every existing standalone school
  and group parent an address made from its name (oldest school keeps the
  plain name; then `-2`, `-3` ...). Branches stay null.
- Rules in `school/subdomains.py`: 3-30 characters, `a-z 0-9 -`, no hyphen at
  either end, no `--`, not reserved (`www`, `api`, `admin`, `mail`, ... -
  `RESERVED`), not taken. The domain is the `TENANT_BASE_DOMAIN` setting
  (default `school365ai.com`; Flutter `--dart-define=TENANT_BASE_DOMAIN`).
- Create/edit (`StoreSchoolRequest` / `UpdateSchoolRequest`, Super Admin
  only): blank on create = made from the name; an existing address cannot be
  emptied; a branch may not have one, and becoming a branch clears it in the
  same save; a branch leaving its group gets one. Changes are audited with the
  rest of the school's fields.
- `GET /api/v1/schools/subdomain-check?subdomain=&school_id=` or `?name=`
  (Super Admin only): `{subdomain, available, message, portal_url}`.
- The school resource carries `subdomain` and `portal_url`.
- Flutter: `SubdomainField` on Add/Edit School (suggests from the name until
  somebody types; checks a typed address a moment after typing; a branch
  shows where its address is instead), and "School address" on the school's
  page.
- Not yet: nothing answers on `abc.school365ai.com` - that is T2.

## T2 as built (2026-12-22)

- `school/tenancy.py` `TenantMiddleware` (after CommonMiddleware) sets
  `request.tenant`. The school comes from the host's one label under
  `TENANT_BASE_DOMAIN` (`abc.school365ai.com`); when the host is the main
  address or a reserved label (`api.`, `www.` ...) the `X-School-Subdomain`
  header, sent by the web app, is used instead. A reserved label in either
  place means "no school". Only standalone schools and group parents have
  addresses, so a tenant is never a branch.
- A label no school uses: every request answers 404 `SCHOOL_NOT_FOUND`
  ("No school uses x.school365ai.com. Check the address.").
- The tenant only narrows, never widens: `SchoolScope` is unchanged. An account
  belongs at an address when its school is the tenant or one of the tenant's
  branches. Super Admin and agents belong only at the main address.
- Refused with 403 `WRONG_SCHOOL_ADDRESS`, `details.portal_url` = the
  account's own address (or none, for the main address):
  - sign-in by email (`AuthService.login`), bus-crew passcode
    (`AttendantService.login`) and Family (`FamilyAuthService.login`); checked
    only after the password is right, so it says nothing about which emails
    exist;
  - every token-authenticated request (`SanctumTokenAuthentication`), so a
    token from one school cannot be used at another school's address.
- `GET /api/v1/tenant` (public): `{"school": null}` at the main address, or
  `{"school": {name, subdomain, portal_url}}`.
- CORS: `https://<label>.<base>` is allowed by `config/cors.py`
  `tenant_origin_patterns` (plus `http://<label>.localhost:<port>` with
  DJANGO_DEBUG), and `x-school-subdomain` is an allowed header.
- Flutter: `subdomainOfHost` / `schoolSubdomainProvider` (web only) and the
  `X-School-Subdomain` header on every call. The login page says "Sign in to
  <school>"; at an unknown address it shows "No school at this address" with a
  link to the main site; a wrong-school refusal shows the server's message.
  The phone apps send no header and are unchanged (their school code is T7).
- Tests: `test_tenancy_api.py` (34: hosts, origins, which school, sign-in for
  staff, crew and Family, every request, CORS); Flutter
  `school_address_test`, `school_at_address_test`, login screen tests.
- Try it locally: build with `--dart-define=TENANT_BASE_DOMAIN=localhost`, run
  the API with `TENANT_BASE_DOMAIN=localhost DJANGO_DEBUG=true`, open
  `http://<subdomain>.localhost:5000`.
- Needed on AWS before it works live: wildcard DNS `*.school365ai.com` and a
  wildcard certificate (D8), and `TENANT_BASE_DOMAIN` set. Until then nothing
  changes for the live site: no school address is ever reached.

## T3 as built (2026-12-22)

- Table `school_provisioning_steps` (migration `0005`): one row per tenant and
  step - `step`, `status` (pending / running / done / skipped / failed),
  `attempts`, `detail` (words for the Super Admin, never a trace),
  `started_at`, `finished_at`; unique on (school, step). Branches have none.
- Steps, in order (`school/provisioning.py` `STEPS`):
  1. **address** - the school has a valid address; one is made from the name
     if it has none.
  2. **database** - *skipped* for now ("Uses the shared database until each
     school has its own"); T5 makes it create and migrate the school's
     database.
  3. **first_admin** - an active School Admin exists; otherwise failed with
     "No active School Admin yet. Add one in Users, then retry."
- Add School (and a branch leaving its group) writes the steps and queues
  `provision_school` in the same save. The worker runs waiting steps in order,
  claims each one by flipping pending -> running so two workers never run the
  same step, never reruns a done step, and stops at the first failure. A
  failure is recorded on the step rather than thrown, so the queue does not
  retry it blindly.
- Not changed: a school is usable from the moment it is saved, as before.
  While all schools share one database the steps only confirm what Add School
  made. In T5 a school waits for its database step.
- The DNS/SSL step in the slice table is not needed on AWS: one wildcard
  record and certificate cover every school (D8).
- `GET /api/v1/schools/{id}/provisioning` -> `{status: ready | in_progress |
  failed | branch, steps: [{step, label, status, detail, attempts,
  started_at, finished_at}]}`; `POST .../provisioning/retry` (202) puts failed
  steps, and steps stuck running over 15 minutes, back to waiting and queues
  the job; audited as `school.provisioning_retried`. 409 `NOTHING_TO_RETRY`,
  409 `NOT_A_TENANT` for a branch. Super Admin only; every other role 403.
- The migration records existing schools: address done, database skipped,
  first School Admin done (or failed where the school has no active one - 2
  schools in dev).
- Flutter: a "Set-up" card on the school's page (Super Admin only): Ready /
  Setting up / Needs attention, each step with what it did, Refresh, and
  "Retry failed steps".
- Tests: `test_school_provisioning_api.py` (25); Flutter
  `school_provisioning_card_test.dart` and the school page's DENY test.
- Website sign-up creating an In Trial school (D3) is the next slice, on top
  of this: it calls the same `SchoolService.create`, so its school is set up
  by the same steps.

## Website sign-up (built 2026-12-22)

Decided by the owner 2026-12-22: a **30-day** trial; the emailed link both
confirms the address and **sets the password**; the early-access request
form **stays** beside it; and **a Super Admin approves** each sign-up before
the school is created (overriding D3's "straight away").

- Table `school_signups` (migration `0006`): the school's details as typed
  (name, contact first/last name, email, phone, address, city, state, postal
  code, country, currency, timezone), `status` (email_unverified ->
  awaiting_approval -> approved | rejected), `token_digest` (SHA-256 of the
  link's token, unique, cleared once used) + `token_expires_at`, `password`
  (hash of the chosen password, dropped on approval or rejection),
  `verified_at`, `school_id`, `reviewed_by`, `reviewed_at`,
  `rejection_reason`, `ip`.
- `POST /api/v1/signup` (public; 5/min and 20/hour per IP): validates the
  form, and answers 202 "We have sent a link..." **whatever happened** - an
  address that already signs in or is a school's own gets the same answer and
  no email, so the form never reveals who has an account. Asking again before
  using the link keeps one row with the latest answers and a new link (the old
  one stops working); a sign-up already awaiting approval is left alone.
- The email (`welcome_emails.signup_link`) is sent from the queue; the token
  is made when the job runs (never in a queue row) and the link is
  `FRONTEND_URL/#/signup/verify?token=...`, valid 24 hours, once.
- `GET /api/v1/signup/verify?token=` -> `{school_name, first_name, email}`;
  `POST` `{token, password}` (the usual password rules) -> awaiting approval.
  A used, expired or made-up link is 410 `SIGNUP_LINK_INVALID`.
- Super Admin only: `GET /api/v1/signups` (paginated; `status`, `search`;
  without a status, every confirmed one), `GET /api/v1/signups/{id}`,
  `POST .../approve`, `POST .../reject` `{reason?}`. Approving calls
  `SchoolService.create`: the school is **In Trial**, `trial_ends_on` = today
  in the school's zone + 30, its address made from the name, and the person is
  its School Admin signing in with **the password they chose**; the usual
  welcome emails go and the T3 set-up steps run. 409 `SIGNUP_NOT_AWAITING`,
  409 `SIGNUP_EMAIL_TAKEN` (the address got an account meanwhile - nothing is
  created). Rejecting creates nothing and **emails nobody**. Every step is
  audited (`signup.email_confirmed`, `signup.approved`, `signup.rejected`).
- `GET /api/v1/timezones` is now public: the form needs it and it is the same
  fixed list for everybody.
- Flutter: `/signup` (the form, then "Check your email") and `/signup/verify`
  (choose a password; the token is taken out of the address), both public;
  "New school? Start a free trial" on the sign-in page; a **Sign-ups** screen
  for the Super Admin (opens on Awaiting approval; Review -> Approve, with a
  confirmation, or Reject with an optional reason).
- Not done: no link from the public website pages yet (the marketing HTML is
  built separately; adding a button there touches SEO, so it waits for the
  owner); no email to the person on rejection; no Super Admin notice when a
  sign-up arrives beyond the list.

## T4 as built (2026-12-23)

Decided by the owner 2026-12-23: **no new "suspended" status - an inactive
school now blocks sign-in** (before, it only dropped out of scheduled jobs
and the figures, and its people kept signing in); and the tenant view is **a
new Tenants screen**, not columns on the Schools list.

- **An inactive school is shut.** Everybody whose account belongs to it -
  staff, bus crew, families - is refused with 403 `SCHOOL_INACTIVE` ("Your
  school's account is switched off. Contact School365AI.") at every sign-in
  (email, crew passcode and phone set-up, Family passcode and set-up), checked
  only after the password or passcode is right. A token held by such an
  account answers 401 on every request (`SanctumTokenAuthentication`).
  Super Admin and agents have no school and are never stopped
  (`tenancy.school_is_off` / `assert_school_on`).
- **Switching off ends sessions at once**: `tokens.revoke_schools` deletes
  every session of the school's accounts. Both paths do it - the existing
  per-school Deactivate (`PATCH /schools/{id}/deactivate`) and the new tenant
  switch.
- `GET /api/v1/tenants` (Super Admin only; paginated; `search` on name,
  address, city; `status`; `category`; `setup` = ready / in_progress /
  failed, the same rule as `provisioning.overall`, in SQL). One row per
  standalone school or group parent; branches are counted into their group
  and never listed: `subdomain`, `portal_url`, `status`, category and trial
  days left, `setup`, `branches`, `students` (on roll), `staff` (active),
  `last_sign_in_at` (from the sign-in audit, branches included),
  `database` ("shared" until T5), `created_at`. Figures only - no school
  record leaves the school. A fixed handful of queries per page.
- `POST /api/v1/tenants/{id}/deactivate` and `/activate` `{reason?}` (500
  characters): the school **and every branch** in one save; audited once as
  `school.deactivated` / `school.activated` with the reason, the branch ids
  and `sessions_ended`. 409 `TENANT_STATUS_UNCHANGED` when it is already so,
  409 `NOT_A_TENANT` for a branch (it goes with its group). Every other role
  403.
- Last backup: not shown per school. Until T5 every school is in the one
  shared database and is backed up with it; the row says "Shared database".
  Per-school backups come with T5.
- Flutter: **Tenants** under Schools (Super Admin): Status (All / On /
  Switched off) and Set-up filters, search, the figures, the school name
  opening its page, and Switch off / Switch on with a confirmation that says
  who is signed out and an optional reason.
- Tests: `test_tenants_api.py` (27: every sign-in path refused, sessions
  ended, other schools untouched, Super Admin unaffected, list rows, figures,
  set-up filter, cascade to branches, audit, 409s, every role 403); Flutter
  `tenants_screen_test.dart` (9).
- Checked live 2026-12-23: Riverbend switched off from the screen, its signed-in
  admin's next request was 401, sign-in showed the message, switched back on,
  sign-in worked.
- Care before deploying: any school that is inactive on the live site today
  loses access when this goes live - check the list first.

## T7 as built (2026-12-23)

Decided by the owner 2026-12-23: **D5 = a school code typed once**, in the
Staff, Driver and **Family** apps (the Family app is still parked; nothing of
it goes live until the owner says so).

- The **school code** is the first part of the school's address
  (`riverbend` for riverbend.school365ai.com). The person may type it any
  way - capitals, the whole address, the whole link - and the app keeps only
  the code (`normaliseSchoolCode`, the server's own 3-30 character rule).
- `SchoolCodeGate` wraps every sign-in route: Staff `/login`, Driver
  `/sign-in`, Family `/login`, and the office app's `/login` and
  `/attendant-login` when it runs on a phone. On the web it does nothing:
  the school comes from the address (T2).
- No code saved: a **Which school?** screen. The code is checked with
  `GET /tenant` and the `X-School-Subdomain` header before it is kept; a code
  no school uses says "No school uses this code. Check it with your school
  office."; no signal says so and can be tried again.
- Code saved (secure storage, `school_code`): the sign-in opens as before,
  under "School: <name>" and **Change school**. Signing out keeps the code.
- Every call from the phone then carries the code in `X-School-Subdomain`
  (`schoolSubdomainProvider`), so T2's checks apply to phones exactly as to a
  school's address on the web.
- On a phone the wrong-school refusal names the right code: "This account
  belongs to another school. Tap "Change school" and enter the code x."
- No server change: T2's header and `/tenant` already did what the phones
  need.
- **People already signed in are not asked** - their app keeps working
  without a code until they next sign in. **For T5:** a request with a token
  but no school code must still reach the right database. The server should
  take the school from the token's account, not only from the header.
- Tests: `school_code_gate_test.dart` (12: typing rules, ask / unknown / no
  signal / kept / saved / change / web untouched, the header, the phone
  wording). The router tests that are not about the code switch it off
  (`asksForSchoolCodeProvider`).
- Checked live 2026-12-23 on the Android emulator (Staff app, debug build):
  asked for the school; an unknown code was refused; `riverbend-demo-school`
  was kept; Meera signed in; after signing out the code was remembered;
  changing to Greenfield and signing in as Meera named her own code.

