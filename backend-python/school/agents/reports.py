"""Commission reports and the agent's statement, as PDF and CSV
(docs/agents.md, AG4).

Every report is a title, its columns and its rows. The CSV writes the rows
as they are and the PDF lays the same rows out in the platform's look, so
the two can never disagree. The statement is the one built differently: the
agent, the period, the figures per currency, a school-wise breakdown and
every line in it, on School365AI's letterhead.

Kinds for one agent (the agent's own, or any agent's for the Super Admin):
- school-wise   one row per school and currency
- monthly       one row per month and currency
- annual        one row per year and currency
- date-range    every line earned between from and to
- pending / available / requested / paid   the lines in that status
- statement     the consolidated statement (PDF), or its lines (CSV)

- approved      the lines in payout requests approved and not yet paid (AG5)
- payouts       the payout history: every request and what became of it (AG5)

Across agents, the Super Admin's commission report has one
row per agent and currency.

Amounts are never added across currencies (CLAUDE.md rule 5).
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from decimal import Decimal

from django.db.models import Count, Q, Sum
from django.utils import timezone

from .. import csv_export, dates, money, pdf_design
from ..clock import SchoolClock
from ..enums import AgentCommissionStatus
from ..models import Agent, AgentCommission
from . import portal
from .commission import ZERO, cents

KINDS = (
    "school-wise", "monthly", "annual", "date-range", "pending", "available", "requested", "approved", "paid",
    "payouts", "statement",
)
STATUS_KINDS = ("pending", "available", "requested", "paid")
FORMATS = ("pdf", "csv")

TITLES = {
    "school-wise": "School-wise commission",
    "monthly": "Monthly commission",
    "annual": "Annual commission",
    "date-range": "Commission by date",
    "pending": "Pending commission",
    "available": "Available commission",
    "requested": "Requested commission",
    "approved": "Approved commission",
    "paid": "Paid commission",
    "payouts": "Payout history",
    "statement": "Commission statement",
    "all-agents": "Commission by agent",
}

STATUS_COLUMNS = ("Earned", "Pending", "Available", "Requested", "Paid")

# Widths in the PDF (landscape A4, about 1,000 px across): names get room so
# a school's name does not wrap over five lines; the rest share what is left.
WIDTHS = {
    "School": "200", "Name": "170", "For": "120", "Earned on": "70", "Paid on": "70", "Rate": "55",
    "Eligible amount": "105", "Commission": "100", "Status": "65", "Available from": "80", "Agent": "70",
    "Lines": "45", "Schools": "55", "Month": "120", "Year": "80", "Request": "80", "Asked on": "70",
    "Decided on": "70", "Paid by": "90", "Reference": "110",
}

CLOSING = ["Amounts in different currencies are never added together. Issued electronically by School365AI and "
           "valid without a signature."]


def pdf_columns(columns: list[tuple[str, bool]]) -> list[tuple[str, str | None, bool]]:
    return [(heading, WIDTHS.get(heading), numeric) for heading, numeric in columns]


@dataclass
class Report:
    kind: str
    title: str
    period: str
    columns: list[tuple[str, bool]]
    rows: list[list[str]]
    tiles: list[dict] = field(default_factory=list)
    note: str = ""


def cash(value, code: str) -> str:
    return money.formatted(cents(Decimal(value or ZERO)), code)


def period_label(filters: dict) -> str:
    start, end = filters.get("from"), filters.get("to")

    if start and end:
        return f"{dates.us(start)} to {dates.us(end)}"
    if start:
        return f"From {dates.us(start)}"
    if end:
        return f"Up to {dates.us(end)}"

    return "All dates"


def filter_notes(filters: dict) -> list[str]:
    notes = []
    if filters.get("billing_cycle"):
        notes.append(f"{filters['billing_cycle'].title()} billing only")
    if filters.get("status"):
        notes.append(f"{filters['status'].title()} only")
    return notes


def maintenance(kinds: str) -> str:
    names = {"monthly_maintenance": "Monthly maintenance", "annual_maintenance": "Annual maintenance"}
    return " + ".join(names.get(kind, kind) for kind in (kinds or "").split(",") if kind)


def by_currency_tiles(lines) -> list[dict]:
    tiles = []

    for code, figures in portal.totals(lines).items():
        tiles += [
            {"label": f"Earned ({code})", "value": cash(figures["earned"], code), "tone": "info"},
            {"label": f"Available ({code})", "value": cash(figures["available"], code), "tone": "success"},
            {"label": f"Pending ({code})", "value": cash(figures["pending"], code)},
            {"label": f"Paid ({code})", "value": cash(figures["paid"], code)},
        ]

    return tiles


def line_rows(lines) -> list[list[str]]:
    rows = []

    for line in lines.select_related("school", "payment").order_by("created_at", "id"):
        rows.append([
            dates.us(line.created_at.astimezone(portal.platform_zone()).date()),
            line.school.name,
            maintenance(line.payment_type) + (" (taken back)" if line.kind == "reversal" else ""),
            dates.us(line.payment.payment_date),
            cash(line.base_amount, line.currency_code),
            f"{line.rate}%",
            cash(line.amount, line.currency_code),
            AgentCommissionStatus(line.status).label,
            dates.us(line.available_on),
        ])

    return rows


LINE_COLUMNS = [
    ("Earned on", False),
    ("School", False),
    ("For", False),
    ("Paid on", False),
    ("Eligible amount", True),
    ("Rate", True),
    ("Commission", True),
    ("Status", False),
    ("Available from", False),
]


def build(kind: str, agent: Agent, filters: dict) -> Report:
    """One agent's report of `kind`, narrowed by `filters`."""
    period = period_label(filters)

    if kind in STATUS_KINDS:
        filters = {**filters, "status": kind}

    lines = portal.lines_of(agent, filters, with_status=kind in STATUS_KINDS or kind == "date-range")

    if kind == "school-wise":
        names = {}
        rows = []
        grouped = (
            lines.values("school_id", "school__name", "currency_code")
            .annotate(
                earned=Sum("amount"),
                pending=Sum("amount", filter=Q(status=AgentCommissionStatus.PENDING)),
                available=Sum("amount", filter=Q(status=AgentCommissionStatus.AVAILABLE)),
                requested=Sum("amount", filter=Q(status=AgentCommissionStatus.REQUESTED)),
                paid=Sum("amount", filter=Q(status=AgentCommissionStatus.PAID)),
                lines=Count("id"),
            )
            .order_by("school__name", "currency_code")
        )
        rates = {period.school_id: period.commission_rate for period in reversed(list(portal.schools_of(agent)))}

        for row in grouped:
            code = row["currency_code"]
            names[row["school_id"]] = row["school__name"]
            rows.append([
                row["school__name"],
                f"{rates.get(row['school_id'], '-')}%",
                str(row["lines"]),
                *[cash(row[key], code) for key in ("earned", "pending", "available", "requested", "paid")],
            ])

        return Report(kind, TITLES[kind], period,
                      [("School", False), ("Rate", True), ("Lines", True), *[(c, True) for c in STATUS_COLUMNS]],
                      rows, by_currency_tiles(lines))

    if kind in ("monthly", "annual"):
        rows = [
            [
                summary_label(row["period"]),
                *[cash(row[key], row["currency_code"]) for key in ("earned", "pending", "available", "requested",
                                                                  "paid")],
            ]
            for row in portal.summary(agent, filters, "month" if kind == "monthly" else "year")
        ]

        return Report(kind, TITLES[kind], period,
                      [("Month" if kind == "monthly" else "Year", False), *[(c, True) for c in STATUS_COLUMNS]],
                      rows, by_currency_tiles(lines))

    if kind == "approved":
        from ..enums import PayoutStatus

        approved = portal.lines_of(agent, {k: v for k, v in filters.items() if k != "status"}, with_status=False)             .filter(payout_request__status=PayoutStatus.APPROVED)
        return Report(kind, TITLES[kind], period, LINE_COLUMNS, line_rows(approved), by_currency_tiles(approved),
                      note="Commission in payout requests School365AI has approved and is about to pay.")

    if kind == "payouts":
        rows = payout_rows(agent, filters)
        return Report(kind, TITLES[kind], period, PAYOUT_COLUMNS, rows)

    # date-range, the four statuses, and the statement's lines.
    return Report(kind, TITLES[kind], period, LINE_COLUMNS, line_rows(lines), by_currency_tiles(lines),
                  note="Eligible amount: the maintenance received that the commission was worked from - setup "
                       "fees, tax and other services never earn commission.")


PAYOUT_COLUMNS = [
    ("Request", False), ("Asked on", False), ("Amount", True), ("Status", False), ("Decided on", False),
    ("Paid on", False), ("Paid by", False), ("Reference", False), ("Reason", False),
]


def payout_rows(agent: Agent, filters: dict) -> list[list[str]]:
    from ..enums import PayoutStatus
    from ..models import AgentPayoutRequest

    rows = AgentPayoutRequest.objects.filter(agent_id=agent.id)
    if "from" in filters:
        rows = rows.filter(created_at__gte=portal.start_of(filters["from"]))
    if "to" in filters:
        rows = rows.filter(created_at__lt=portal.start_of(filters["to"] + dt.timedelta(days=1)))

    modes = {"cash": "Cash", "bank_transfer": "Bank Transfer", "upi": "UPI", "cheque": "Cheque",
             "online": "Online Transfer"}
    zone = portal.platform_zone()

    return [
        [
            payout.code,
            dates.us(payout.created_at.astimezone(zone).date()),
            cash(payout.amount, payout.currency_code),
            PayoutStatus(payout.status).label,
            dates.us(payout.decided_at.astimezone(zone).date()) if payout.decided_at else "-",
            dates.us(payout.paid_on) if payout.paid_on else "-",
            modes.get(payout.payment_mode or "", "-"),
            payout.payment_reference or "-",
            payout.rejection_reason or "-",
        ]
        for payout in rows.order_by("created_at", "id")
    ]


def summary_label(period: str) -> str:
    if len(period) == 4:
        return period

    return dates.month_year(dt.date(int(period[:4]), int(period[5:7]), 1))


def all_agents(filters: dict) -> Report:
    """The Super Admin's view across agents: one row per agent and currency."""
    rows_query = AgentCommission.objects.all()

    if "from" in filters:
        rows_query = rows_query.filter(created_at__gte=portal.start_of(filters["from"]))
    if "to" in filters:
        rows_query = rows_query.filter(created_at__lt=portal.start_of(filters["to"] + dt.timedelta(days=1)))
    if "billing_cycle" in filters:
        rows_query = rows_query.filter(billing_cycle=filters["billing_cycle"])

    grouped = (
        rows_query.values("agent__code", "agent__user__first_name", "agent__user__last_name", "currency_code")
        .annotate(
            schools=Count("school_id", distinct=True),
            earned=Sum("amount"),
            pending=Sum("amount", filter=Q(status=AgentCommissionStatus.PENDING)),
            available=Sum("amount", filter=Q(status=AgentCommissionStatus.AVAILABLE)),
            requested=Sum("amount", filter=Q(status=AgentCommissionStatus.REQUESTED)),
            paid=Sum("amount", filter=Q(status=AgentCommissionStatus.PAID)),
        )
        .order_by("agent__code", "currency_code")
    )
    rows = [
        [
            row["agent__code"],
            f"{row['agent__user__first_name']} {row['agent__user__last_name']}",
            str(row["schools"]),
            *[cash(row[key], row["currency_code"]) for key in ("earned", "pending", "available", "requested", "paid")],
        ]
        for row in grouped
    ]

    return Report("all-agents", TITLES["all-agents"], period_label(filters),
                  [("Agent", False), ("Name", False), ("Schools", True), *[(c, True) for c in STATUS_COLUMNS]],
                  rows, by_currency_tiles(rows_query))


# -- files ------------------------------------------------------------------------


def file_name(report: Report, owner: str, extension: str) -> str:
    stamp = timezone.now().astimezone(portal.platform_zone()).strftime("%Y-%m-%d")
    return f"{report.kind}-{owner}-{stamp}.{extension}".lower()


def as_csv(report: Report, owner: str):
    return csv_export.response(file_name(report, owner, "csv"), [heading for heading, _ in report.columns],
                               report.rows)


def generated_label() -> str:
    clock = SchoolClock.platform()
    now = clock.now()
    return f"{dates.us(now.date())} {dates.us_time(now)} ({clock.timezone()})"


def agent_facts(agent: Agent) -> str:
    user = agent.user
    return pdf_design.facts([
        ("Agent", f"{user.name} ({agent.code})"),
        ("Email", user.email),
        ("Mobile", user.mobile or "-"),
        ("Standard rate", f"{agent.default_commission_rate}%"),
    ])


def as_pdf(report: Report, agent: Agent | None, owner: str) -> bytes:
    return pdf_design.render(report_html(report, agent, owner), f"the {report.title} report")


def report_html(report: Report, agent: Agent | None, owner: str) -> str:
    """A report's PDF as HTML - kept apart so a test can read it."""
    from ..receipts import issuer_band

    e = pdf_design.e
    table = pdf_design.table(
        pdf_columns(report.columns),
        [[e(cell) for cell in row] for row in report.rows],
        empty="Nothing in this report for the dates and filters chosen.",
    )
    sheet = pdf_design.facts([("Period", report.period), ("Generated", generated_label()),
                              ("Rows", str(len(report.rows)))])
    body = f"""
    {issuer_band(owner.upper(), dates.us(timezone.now().date()), title=report.title.upper())}
    {pdf_design.spacer(10)}
    {pdf_design.side_by_side(agent_facts(agent) if agent else sheet, sheet if agent else "", "Agent" if agent else "This report", "This report" if agent else None)}
    {pdf_design.spacer(8)}
    {pdf_design.tiles(report.tiles, per_row=4)}
    {pdf_design.section(report.title)}
    {table}
    {f'<div class="note">{e(report.note)}</div>' if report.note else ""}
    {pdf_design.closing(CLOSING)}
"""
    return pdf_design.page(report.title, body, footer=f"School365AI - {report.title} - {owner}", landscape=True)


def statement_pdf(agent: Agent, filters: dict) -> bytes:
    return pdf_design.render(statement_html(agent, filters), "the commission statement")


def statement_html(agent: Agent, filters: dict) -> str:
    """The consolidated statement: who, when, the figures per currency, a
    school-wise breakdown, every line, and what has been paid out."""
    from ..receipts import issuer_band

    e = pdf_design.e
    schools = build("school-wise", agent, filters)
    lines = build("statement", agent, filters)
    figures = portal.totals(portal.lines_of(agent, filters, with_status=False))
    payout_totals = [
        [e(code), e(cash(values["requested"], code)), e(cash(values["paid"], code)),
         e(cash(values["available"], code))]
        for code, values in figures.items()
    ]

    body = f"""
    {issuer_band(agent.code, dates.us(timezone.now().date()), title="COMMISSION STATEMENT")}
    {pdf_design.spacer(10)}
    {pdf_design.side_by_side(agent_facts(agent), pdf_design.facts([("Statement period", lines.period),
                                                                    ("Generated", generated_label())]),
                             "Agent", "Statement")}
    {pdf_design.spacer(8)}
    {pdf_design.tiles(lines.tiles, per_row=4)}
    {pdf_design.section("By school")}
    {pdf_design.table(pdf_columns(schools.columns), [[e(c) for c in row] for row in schools.rows],
                      empty="No commission in this period.")}
    {pdf_design.section("Every line")}
    {pdf_design.table(pdf_columns(lines.columns), [[e(c) for c in row] for row in lines.rows],
                      empty="No commission in this period.")}
    <div class="note">{e(lines.note)}</div>
    {pdf_design.section("Payouts")}
    {pdf_design.table([("Currency", None, False), ("Requested", None, True), ("Paid", None, True),
                       ("Still available to request", None, True)], payout_totals,
                      empty="Nothing earned in this period yet.")}
    {pdf_design.spacer(8)}
    {pdf_design.table(pdf_columns(PAYOUT_COLUMNS), [[e(c) for c in row] for row in payout_rows(agent, filters)],
                      empty="No payout requests in this period.")}
    {pdf_design.closing(CLOSING)}
"""
    return pdf_design.page(f"Commission statement {agent.code}", body,
                           footer=f"School365AI - Commission statement - {agent.code}", landscape=True)
