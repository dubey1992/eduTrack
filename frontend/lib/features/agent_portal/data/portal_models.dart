import '../../../core/network/paginated_response.dart';
import '../../agents/data/commission.dart';

/// What an agent narrows their portal by (docs/agents.md, AG3).
class PortalFilters {
  const PortalFilters({this.from, this.to, this.schoolId, this.billingCycle, this.status});

  final DateTime? from;
  final DateTime? to;
  final int? schoolId;

  /// 'monthly' | 'annual'.
  final String? billingCycle;
  final CommissionStatus? status;

  bool get isEmpty => from == null && to == null && schoolId == null && billingCycle == null && status == null;

  PortalFilters copyWith({
    DateTime? Function()? from,
    DateTime? Function()? to,
    int? Function()? schoolId,
    String? Function()? billingCycle,
    CommissionStatus? Function()? status,
  }) => PortalFilters(
    from: from != null ? from() : this.from,
    to: to != null ? to() : this.to,
    schoolId: schoolId != null ? schoolId() : this.schoolId,
    billingCycle: billingCycle != null ? billingCycle() : this.billingCycle,
    status: status != null ? status() : this.status,
  );

  static String _day(DateTime day) =>
      '${day.year}-${day.month.toString().padLeft(2, '0')}-${day.day.toString().padLeft(2, '0')}';

  Map<String, dynamic> toQuery({bool withStatus = true}) => {
    if (from != null) 'from': _day(from!),
    if (to != null) 'to': _day(to!),
    'school_id': ?schoolId,
    'billing_cycle': ?billingCycle,
    if (withStatus) 'status': ?status?.apiValue,
  };

  @override
  bool operator ==(Object other) =>
      other is PortalFilters &&
      other.from == from &&
      other.to == to &&
      other.schoolId == schoolId &&
      other.billingCycle == billingCycle &&
      other.status == status;

  @override
  int get hashCode => Object.hash(from, to, schoolId, billingCycle, status);
}

/// The dashboard: schools now, and the money per currency.
class PortalDashboard {
  const PortalDashboard({required this.schoolsCount, required this.totals});

  factory PortalDashboard.fromJson(Map<String, dynamic> json) =>
      PortalDashboard(schoolsCount: json['schools_count'] as int, totals: CommissionTotals.listFromJson(json));

  final int schoolsCount;
  final List<CommissionTotals> totals;
}

/// One period of the agent with a school.
class OwnPeriod {
  const OwnPeriod({
    required this.rate,
    required this.startsAt,
    required this.isCurrent,
    required this.isUpcoming,
    this.endsAt,
  });

  factory OwnPeriod.fromJson(Map<String, dynamic> json) => OwnPeriod(
    rate: json['commission_rate'] as String,
    startsAt: DateTime.parse(json['starts_at'] as String).toLocal(),
    endsAt: json['ends_at'] == null ? null : DateTime.parse(json['ends_at'] as String).toLocal(),
    isCurrent: json['is_current'] as bool,
    isUpcoming: json['is_upcoming'] as bool,
  );

  final String rate;
  final DateTime startsAt;
  final DateTime? endsAt;
  final bool isCurrent;
  final bool isUpcoming;
}

/// A school the agent has, or had.
class OwnSchool {
  const OwnSchool({
    required this.id,
    required this.name,
    required this.city,
    required this.periods,
    required this.isCurrent,
    required this.earned,
    this.billingCycle,
  });

  factory OwnSchool.fromJson(Map<String, dynamic> json) => OwnSchool(
    id: json['id'] as int,
    name: json['name'] as String,
    city: json['city'] as String? ?? '',
    billingCycle: json['billing_cycle'] as String?,
    periods: [for (final p in (json['periods'] as List).cast<Map<String, dynamic>>()) OwnPeriod.fromJson(p)],
    isCurrent: json['is_current'] as bool,
    earned: {
      for (final entry in (json['earned'] as Map<String, dynamic>).entries)
        entry.key: double.parse(entry.value as String),
    },
  );

  final int id;
  final String name;
  final String city;
  final String? billingCycle;
  final List<OwnPeriod> periods;
  final bool isCurrent;

  /// Net earned, per currency.
  final Map<String, double> earned;

  String get cycleLabel => switch (billingCycle) {
    'monthly' => 'Billed monthly',
    'annual' => 'Billed annually',
    _ => 'Billing cycle not set',
  };

  /// The rate now, or the last one they had.
  String get rate => periods.isEmpty ? '0' : periods.first.rate;
}

/// A commission line as its agent sees it.
class OwnLine {
  const OwnLine({
    required this.id,
    required this.isReversal,
    required this.status,
    required this.schoolId,
    required this.schoolName,
    required this.paymentDate,
    required this.paymentType,
    required this.eligibleAmount,
    required this.rate,
    required this.amount,
    required this.currencyCode,
    required this.availableOn,
    required this.createdAt,
    this.billingCycle,
  });

  factory OwnLine.fromJson(Map<String, dynamic> json) {
    final school = json['school'] as Map<String, dynamic>;
    return OwnLine(
      id: json['id'] as int,
      isReversal: json['kind'] == 'reversal',
      status: CommissionStatus.fromApiValue(json['status'] as String),
      schoolId: school['id'] as int,
      schoolName: school['name'] as String,
      paymentDate: json['payment_date'] as String,
      billingCycle: json['billing_cycle'] as String?,
      paymentType: json['payment_type'] as String,
      eligibleAmount: double.parse(json['eligible_amount'] as String),
      rate: json['rate'] as String,
      amount: double.parse(json['amount'] as String),
      currencyCode: json['currency_code'] as String,
      availableOn: json['available_on'] as String,
      createdAt: DateTime.parse(json['created_at'] as String).toLocal(),
    );
  }

  final int id;
  final bool isReversal;
  final CommissionStatus status;
  final int schoolId;
  final String schoolName;

  /// yyyy-MM-dd.
  final String paymentDate;
  final String? billingCycle;
  final String paymentType;

  /// The maintenance received that the commission was worked from.
  final double eligibleAmount;
  final String rate;

  /// Signed: a reversal is negative.
  final double amount;
  final String currencyCode;

  /// yyyy-MM-dd.
  final String availableOn;

  /// When the commission was worked out.
  final DateTime createdAt;

  String get maintenanceLabel => [
    for (final kind in paymentType.split(','))
      if (kind == 'monthly_maintenance')
        'Monthly maintenance'
      else if (kind == 'annual_maintenance')
        'Annual maintenance',
  ].join(' + ');
}

/// One month or year of commission, in one currency.
class SummaryRow {
  const SummaryRow({
    required this.period,
    required this.currencyCode,
    required this.earned,
    required this.pending,
    required this.available,
    required this.requested,
    required this.paid,
  });

  factory SummaryRow.fromJson(Map<String, dynamic> json) => SummaryRow(
    period: json['period'] as String,
    currencyCode: json['currency_code'] as String,
    earned: double.parse(json['earned'] as String),
    pending: double.parse(json['pending'] as String),
    available: double.parse(json['available'] as String),
    requested: double.parse(json['requested'] as String),
    paid: double.parse(json['paid'] as String),
  );

  /// "2026-11" for a month, "2026" for a year.
  final String period;
  final String currencyCode;
  final double earned;
  final double pending;
  final double available;
  final double requested;
  final double paid;

  /// "November 2026" or "2026".
  String get label {
    final parts = period.split('-');
    if (parts.length == 1) return period;
    const months = [
      'January',
      'February',
      'March',
      'April',
      'May',
      'June',
      'July',
      'August',
      'September',
      'October',
      'November',
      'December',
    ];
    return '${months[int.parse(parts[1]) - 1]} ${parts[0]}';
  }
}

/// Something the agent was told (docs/agents.md, AG6).
class AgentNotice {
  const AgentNotice({
    required this.id,
    required this.title,
    required this.body,
    required this.read,
    required this.createdAt,
    this.link,
  });

  factory AgentNotice.fromJson(Map<String, dynamic> json) => AgentNotice(
    id: json['id'] as int,
    title: json['title'] as String,
    body: json['body'] as String,
    link: json['link'] as String?,
    read: json['read'] as bool,
    createdAt: DateTime.parse(json['created_at'] as String).toLocal(),
  );

  final int id;
  final String title;
  final String body;

  /// The portal page it is about, e.g. "/agent/payouts".
  final String? link;
  final bool read;
  final DateTime createdAt;
}

class NoticesPage {
  const NoticesPage({required this.page, required this.unread});

  factory NoticesPage.fromJson(Map<String, dynamic> json) =>
      NoticesPage(page: PaginatedResponse.fromJson(json, AgentNotice.fromJson), unread: json['unread'] as int? ?? 0);

  final PaginatedResponse<AgentNotice> page;
  final int unread;
}
