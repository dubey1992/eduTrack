# Agents and commission - plan (2026-11-30)

**Status: approved 2026-11-30; AG1 to AG7 built 2026-11-30, not deployed.** Built from the brief "School365AI Agent Commission
Management Module" and the decisions below (2026-11-30). Nothing is built yet.

School365AI signs up schools through agents. The Super Admin creates agents and
assigns each school to one. Commission is worked out by itself from the school's
maintenance payments. Agents sign in to their own portal to follow their schools and
commission and to ask to be paid; the Super Admin approves and pays.

This records commission on money a school has already paid. It never decides whether a
school can use the product (CLAUDE.md rule 4): the billing cycle added here is a
label for how often a school pays maintenance, not a subscription.

## Decisions (2026-11-30)

| # | Decision |
|---|---|
| 1 | Each school gets a **billing cycle** - monthly or annual - and payments get a new **Monthly Maintenance** type beside Annual Maintenance. |
| 2 | Commission is on the **maintenance part of what was actually received, tax excluded**. A part payment earns part commission; the rest earns a top-up line when it arrives. |
| 3 | **Option B:** commission is *pending* for a **holding period** (a platform setting, default 30 days) after the money is received, then becomes *available*. A refund or cancellation inside that time reverses it before it can be asked for. |
| 4 | The **Super Admin** approves, rejects and pays payout requests. No School Admin ever sees agents or commission. |
| 5 | **Per currency.** Commission stays in each school's currency; balances, requests and minimums are per currency, never converted. Minimum request: 100 in that currency (INR 100 for Indian schools). |
| 6 | A **default rate on each agent**, copied to each school assignment and editable there. A change of rate or agent starts a new period; earlier commission keeps its rate. |
| 7 | **Disabled** = temporary: cannot sign in, keeps earning, can be re-enabled. **Deactivated** = permanent: cannot sign in, earns nothing new; their schools must be moved to another agent first; commission already earned can still be paid. |
| 8 | **Email** to agents (through the platform mail settings) plus a notice list in the portal; the Super Admin gets a dashboard badge and an email for each new request. |

Also settled: reuse the existing `audit_logs` table (no separate agent audit table);
PDFs in the existing house style; the portal is web only (no agent phone app).

## How commission is worked out

**Eligible lines.** Only the payment's Monthly Maintenance and Annual Maintenance
items. Setup Fee, Additional Service (SMS and WhatsApp usage included) and Other never
earn.

**Who earns it.** The agent whose assignment covers the moment the payment was
*recorded* (its `created_at`, not its payment date): on or after the start, before the
end if there is one. Payments recorded before an agent's start earn them nothing, and
a later change of agent never moves commission.

**How much.**

```
received share = amount received x (eligible items / payment total)   - tax falls out
commission     = received share x rate%                                 - 2 decimals, half up
```

Example: a school owes INR 59,000 (Annual Maintenance 50,000 + GST 9,000) and pays
INR 29,500. At 10% the agent earns 10% x 29,500 x 50,000/59,000 = **INR 2,500.00**.
When the school pays the other 29,500, a second line of INR 2,500.00 is added.

**Once only.** A commission line belongs to one payment and one received amount; the
database refuses a second line for the same payment and the same running total
received. Recording the same payment twice in the app is already blocked by the
payment screens.

**Changes to the payment.**
- More received: a top-up line.
- Less received, cancelled or refunded: a **reversal** line (a minus amount) against
  the earlier lines. Pending lines are reversed straight away; if commission was
  already requested or paid, the reversal is held against the agent's next available
  balance - nothing is ever deleted.
- Rate or agent changed later: earlier lines are untouched.

**Billing cycle.** Each line records the school's billing cycle at the time, and the
portal and reports group by month (monthly schools) or year (annual schools). A
monthly school's annual-maintenance payment, or the reverse, still earns - it is money
for maintenance - but is shown with a warning on the Super Admin's screen so a wrong
cycle or type gets noticed.

## Statuses

**Commission line:** `pending` -> `available` (holding period over, done by the daily
cron) -> `requested` (reserved by a payout request) -> `paid`; or `reversed`. A
rejected or cancelled request puts its lines back to `available`.

**Payout request:** `requested` -> `approved` -> `paid`; `requested` -> `rejected`
(reason required); `requested` -> `cancelled` (by the agent, before approval).

**Agent:** `active`, `disabled`, `deactivated` (decision 7).

## How a payout request reserves money (no double spend)

In one database transaction, with the agent's row locked:

1. Add up the agent's `available` lines in that currency.
2. Refuse below the minimum (100) or above the balance.
3. Take available lines oldest first until the amount is covered. If the last line is
   bigger than what is left, split it: the requested part goes with the request, the
   rest stays available as a new line linked to the original.
4. Mark the taken lines `requested`, linked to the new request, and record the
   balance at that moment.

Two requests at the same instant queue on the lock, so the second sees the smaller
balance. Approve, reject and mark paid each lock the request row and check its status,
so a double click or two Super Admins never approve or pay twice.

## Database (Laravel migrations; Python models)

- **schools** - `billing_cycle` (`monthly` | `annual`, null until set).
- **payment items** - new service value `monthly_maintenance` (labels on receipts).
- **agents** - `user_id` (the sign-in), `code` (`AG-0001`), name, email (unique), mobile,
  address, joined_on, default_commission_rate DECIMAL(5,2), status, notes,
  created_by, timestamps.
- **agent_school_assignments** - agent_id, school_id, commission_rate DECIMAL(5,2),
  starts_at, ends_at (null = current), created_by, end_reason, timestamps. The service
  keeps one open assignment per school under a lock on the school row (PostgreSQL and
  MySQL both run it; no engine-only partial index).
- **agent_commissions** - agent_id, school_id, payment_id, assignment_id, kind (`earned`
  | `reversal`), billing_cycle, payment_type, received_total (the running total it was
  worked from), base_amount, rate, amount, currency_code, status, available_on,
  payout_request_id, split_from_id, timestamps. Unique (payment_id, kind,
  received_total). Indexes on (agent_id, status, currency_code), school_id, payment_id.
- **agent_payout_requests** - code (`PR-000001`), agent_id, amount, currency_code,
  balance_at_request, remarks, status, decided_by, decided_at, rejection_reason,
  paid_at, payment_mode, payment_reference, paid_by, timestamps.
- **platform setting** - `agent_commission_hold_days` (default 30) and
  `agent_payout_minimum` (default 100), on the Super Admin's settings.
- **users** - new role `AGENT` (no school).

All money DECIMAL(12,2) with a currency code. Every agent, assignment, rate, status,
commission, reversal and payout event is written to `audit_logs`.

## API

Super Admin (`/api/v1/...`):

- `GET/POST /agents`, `GET/PATCH /agents/{id}`, `POST /agents/{id}/status`
- `GET /agents/{id}/schools`, `POST /schools/{id}/agent` (assign or change, with start,
  rate), `POST /schools/{id}/agent/end`, `GET /schools/{id}/agent/history`
- `GET /agent-commissions` (all agents; filters agent, school, status, cycle, dates)
- `GET /agent-payouts`, `POST /agent-payouts/{id}/approve|reject|pay`
- `GET /agents/dashboard` (the Super Admin's cards)
- Reports: `GET /reports/agent-commission?...&format=pdf|csv`
- Settings: hold days and minimum

Agent (identity always from the signed-in user, never from the request):

- `GET /agent/me`, `GET /agent/dashboard`, `GET /agent/schools`,
  `GET /agent/schools/{id}` (404 unless it is, or was, theirs)
- `GET /agent/commissions`, `GET /agent/reports/{kind}?format=pdf|csv`,
  `GET /agent/statement?from=&to=` (PDF)
- `GET/POST /agent/payouts`, `POST /agent/payouts/{id}/cancel`
- `GET /agent/notices`

Lists paginated; filters and sorting on the server.

## Screens

**Super Admin** - a new **Agents** area:
- Agents list (search, status) and agent page: details, schools with their rates,
  commission by status, payout history; create, edit, disable, re-enable, deactivate.
- A school's page gets an **Agent** card (agent, rate, since, history; assign / change /
  end) and a **Billing cycle** field. The Payments screen gets the Monthly Maintenance
  tick.
- **Payout requests**: queue with balance shown, approve / reject (reason) / mark paid
  (mode, reference, date), each with a confirm dialog.
- **Dashboard cards**: agents (active / disabled / deactivated), schools assigned,
  commission generated, available, requests waiting, approved, paid.
- Commission report across agents (PDF / CSV), settings for hold days and minimum.

**Agent portal** - signing in as an agent opens only this:
- Dashboard: assigned schools, earned, available, pending, requested, paid (per
  currency), with date / school / cycle / status filters.
- My schools and a school's commission history.
- Summary by month and by year.
- Reports: school-wise, monthly, annual, date range, pending, available, requested,
  approved, paid, payout history, consolidated statement - PDF and CSV.
- Request payout (shows the available balance and minimum, refuses above or below),
  my requests with status and rejection reasons, cancel before approval.
- Notices and profile.

## Who can do what

| | Super Admin | Agent | Anyone in a school |
|---|---|---|---|
| Create / edit / change status of agents | yes | no | no |
| Assign schools, set rates | yes | no | no |
| See all commission | yes | own only | no |
| Request payout | no | own | no |
| Approve / reject / pay | yes | no (not even own) | no |
| Settings | yes | no | no |

An agent is blocked from every school endpoint (a new role in no school), and every
agent endpoint filters by the signed-in agent - another agent's school, commission or
request answers 404. Disabled and deactivated agents cannot sign in, and their
sessions end when the status changes.

## Notifications (sent once per event)

Agent: school assigned, commission available, request received, approved, rejected
(with reason), paid, account disabled / deactivated. Super Admin: new payout request.
Email through the platform mail settings, queued like the other emails; each send is
keyed by event and record so a retry never sends twice.

## As built - AG1

- Super Admin: **Agents** area (list with search and status filter, add / edit, disable,
  switch back on, deactivate - each with an optional reason), the **commission rules**
  line (hold days, smallest payout) with Edit, a **Billing cycle** field on Add / Edit
  School and the school page, and **Monthly Maintenance** among the payment services.
- Agent: signs in with the normal sign-in and lands on **/agent** (their details for
  now); every other screen sends them back there, and the API refuses an agent's
  session anything outside `/agent/`, their account and the public pages
  (`AGENT_PORTAL_ONLY`).
- Disabling or deactivating ends the agent's sessions at once; sign-in then says
  "This agent account is switched off. Contact School365AI."
- Agents never appear in, and cannot be edited through, Admin Users.

## As built - AG2

- A school's page (Super Admin) has an **Agent** card: who has it now, at what rate and
  since when, who is to come, and the earlier periods. **Assign agent** / **Change agent
  or rate** picks an active agent; the rate starts at the agent's standard rate and can
  be changed; the start is today or a later day, never earlier. **End** leaves the
  school without an agent from a day.
- Commission is worked out whenever a payment is recorded or edited (cancelling is an
  edit), in the same transaction - see "How commission is worked out" above. The
  uniqueness rule in the plan became "work out the difference": the lines already
  written for a payment add up to what it has earned, and only the difference is
  written, so running it twice writes nothing.
- A reversal is taken from the payment's pending commission first (released on the same
  day), then from what is available now.
- `manage.py release_agent_commission` (daily cron) makes pending commission available
  once its holding period is over.
- An agent with schools cannot be deactivated (`AGENT_HAS_SCHOOLS`); only an active
  agent is given a school (`AGENT_NOT_ACTIVE`).
- The agent list shows each agent's number of schools; an agent's page shows their
  figures per currency, their schools and every commission line, with a warning when a
  payment's maintenance does not match the school's billing cycle.

## As built - AG3

- The Agent Portal: **Dashboard** (assigned schools; per currency total earned, available
  to request, pending, requested, paid; the latest commission), **My Schools** (each
  school they have or had, its billing cycle, their rate and what it earned them),
  a school's page (their periods with it and its commission), **Commission** (every
  line), **Summary** (monthly or annual table) and **My Details**.
- Filters on every page: date range (the day the commission was earned), school,
  billing cycle and status (status narrows the lines, not the cards).
- The API answers from the signed-in agent only: `agent/dashboard`, `agent/schools`,
  `agent/schools/{id}` (404 for a school that was never theirs), `agent/commissions`,
  `agent/summary?period=month|year`. An agent sees the maintenance amount each line was
  worked from, never the school's whole payment.

## As built - AG4

- Reports for one agent, each as PDF or CSV from the same rows: statement, school-wise,
  monthly, annual, by date, pending, available, requested, paid. The approved-payouts
  report and the payout history come with payout requests (AG5).
- The commission statement (PDF): School365AI letterhead, the agent, the period, figures
  per currency, a school-wise breakdown, every line with its eligible amount and rate, and
  a payouts table.
- Agents download their own from **Reports** in the portal (with the date, school and
  billing-cycle filters); the Super Admin downloads any agent's from the agent's page
  (**Reports**) and the **Commission report** across every agent from the Agents screen.
- API: `agent/reports/{kind}`, `agents/{id}/reports/{kind}`, `agent-commission-report`,
  each with `format=pdf|csv` and the portal's filters.

## As built - AG5

- Agents ask from **Payouts** in the portal: what is available per currency, a request at
  least the minimum and at most the balance, with remarks; their requests with status,
  rejection reasons and payment references; cancel while undecided.
- Asking reserves exactly the amount, under a lock on the agent: minus lines first, then
  the oldest commission, the last line split when it is bigger than what is left. A test
  with two real concurrent requests shows only one reserved.
- The Super Admin's **Payout requests** (under Agents): waiting first, with the balance
  then and now; **Approve** (confirm), **Reject** (reason, releases the money), **Mark
  paid** (date, mode, reference) once approved. Each locks the request and checks its
  status, so nothing is decided or paid twice (`PAYOUT_NOT_ALLOWED`).
- The Agents screen carries the dashboard cards: agents by status, schools assigned,
  commission generated and available per currency, payout requests waiting, approved,
  paid.
- Reports gain **Approved** and **Payout history**; the statement lists the requests.

## As built - AG6

- `agent_notices`: one row per event (`event_key` unique), shown in the portal and
  emailed through the queue (job `agent_notice_email`, written in the same transaction as
  what it reports; `emailed_at` stops a retried job sending twice).
- The agent is told: a school given to them, commission becoming available (once a day
  per currency, by `release_agent_commission`), a payout request received, approved,
  rejected (with the reason) or paid (with the reference), and their account paused or
  closed (emailed even though they can no longer sign in).
- The Super Admin is emailed (every active Super Admin) about each new payout request,
  and once a day about requests still waiting.
- Portal: **Notices** page (newest first, mark all read) and a "new notices" banner on
  the dashboard. API: `agent/notices`, `agent/notices/read`.

## As built - AG7

- **The sweep** (`test_agent_security_api.py`) walks every agent route in
  `config/urls.py`, so a route added later is covered without anyone remembering to.
  Each route is called with GET, POST and PATCH while signed out (always 401), as a
  School Admin (403), as the Super Admin on the portal's routes (403), and as an agent on
  the Super Admin's routes (403). None of them may get a 2xx.
- **Changing an id**: one agent asking for another agent's payout, school or notices gets
  "not found" (404), which does not say whether the record exists. Adding `agent_id` to
  the portal's query string changes nothing. Marking notices read touches only your own.
- **Rate limits**, per account: reports and statements 60 an hour (PDFs are costly to
  make), and payout requests 20 an hour. Only asking for a payout counts; reading the
  list does not.
- **Checked, already safe**: CSV cells that start with `=`, `+`, `-` or `@` are
  neutralised by the shared exporter. Every value in the PDFs and emails is HTML-escaped.
  A payment's school cannot change after it is recorded, so its commission cannot move
  to another agent. Two payout requests at once cannot reserve the same money
  (`TwoRequestsAtOnce`).

## Deploying AG1 to AG7

1. Back up the database (the deploy script does this).
2. Pull `main`, then run the migrations. There are four:
   `2026_11_30_100000_create_agents_tables`, `..._110000_create_agent_commission_tables`,
   `..._120000_create_agent_payout_requests_table` and `..._130000_create_agent_notices_table`.
   Then run `check_models`.
3. Add one daily cron line, early morning, to make commission available and send the
   reminders:
   `cd /home/uschool365ai/edutrack/backend-python && <venv python> manage.py release_agent_commission >> /home/uschool365ai/var/agent-commission.log 2>&1`
4. The existing queue worker sends the emails. Nothing new is needed for it.
5. Upload the web build (`/app/`), after backing up `public_html/app`.
6. Check: `GET /api/v1/agents` and `GET /api/v1/agent/me` answer 401 (not 404) without
   a sign-in. Then sign in as the Super Admin and open **Agents**.
7. Existing schools start with no billing cycle. Set it per school (monthly or annual)
   when giving the school to an agent.

## Phases

| Phase | What | Size |
|---|---|---|
| **AG1** | Agent role and sign-in, agents screen (create, edit, statuses), billing cycle on schools, Monthly Maintenance payment type, settings, audit | M |
| **AG2** | Assignments with rates and history; commission worked out from payments (record, edit, cancel), top-ups and reversals, daily cron making lines available | L |
| **AG3** | Agent portal: dashboard, schools, commission history, monthly / annual summaries | M |
| **AG4** | Reports and the consolidated statement, PDF and CSV, for agents and the Super Admin | M |
| **AG5** | Payout requests with reservation and splitting; Super Admin approval panel; dashboard cards | M |
| **AG6** | Notifications (email + portal notices) | S |
| **AG7** | Full security pass (ALLOW / DENY on every endpoint, IDOR, concurrency), browser trial, docs, deploy | S |

After each phase: backend and Flutter tests, analyze, a run in the browser, and a
short report. Each deploy waits for your go-ahead.

## Tests (beyond the usual ALLOW / DENY per endpoint)

The brief's 23 scenarios, among them: setup fee, additional service and SMS / WhatsApp
never earn; payments recorded before the assignment earn nothing; a payment earns once;
reassignment moves nothing; part payment and top-up; cancellation and refund reverse
(before and after payout); lines become available only after the holding period;
requests below the minimum or above the balance are refused; two requests at once
cannot reserve the same money (a real concurrency test); a rejected request frees its
money; only approved requests can be paid; a payout cannot be paid twice; an agent
cannot see another agent's data or approve their own request; disabled agents cannot
sign in; PDFs carry the right figures.

## Not in this plan

Paying agents through a bank or UPI gateway (payouts are recorded, not sent), tax
deducted at source on commission, agent sub-agents, and an agent phone app. Any of
these can be planned later.
