/// A period of a school with an agent (docs/agents.md, AG2).
class AgentAssignment {
  const AgentAssignment({
    required this.id,
    required this.agentId,
    required this.agentCode,
    required this.agentName,
    required this.schoolId,
    required this.schoolName,
    required this.commissionRate,
    required this.startsAt,
    required this.isCurrent,
    required this.isUpcoming,
    this.endsAt,
    this.endReason,
  });

  factory AgentAssignment.fromJson(Map<String, dynamic> json) {
    final agent = json['agent'] as Map<String, dynamic>;
    final school = json['school'] as Map<String, dynamic>;
    return AgentAssignment(
      id: json['id'] as int,
      agentId: agent['id'] as int,
      agentCode: agent['code'] as String,
      agentName: agent['name'] as String,
      schoolId: school['id'] as int,
      schoolName: school['name'] as String,
      commissionRate: json['commission_rate'] as String,
      startsAt: DateTime.parse(json['starts_at'] as String).toLocal(),
      endsAt: json['ends_at'] == null ? null : DateTime.parse(json['ends_at'] as String).toLocal(),
      endReason: json['end_reason'] as String?,
      isCurrent: json['is_current'] as bool,
      isUpcoming: json['is_upcoming'] as bool,
    );
  }

  final int id;
  final int agentId;
  final String agentCode;
  final String agentName;
  final int schoolId;
  final String schoolName;

  /// "10.00".
  final String commissionRate;
  final DateTime startsAt;
  final DateTime? endsAt;
  final String? endReason;
  final bool isCurrent;
  final bool isUpcoming;

  /// "10%", "12.5%".
  String get rateLabel => percent(commissionRate);
}

/// "10%" from "10.00", "12.5%" from "12.50".
String percent(String rate) {
  final value = double.tryParse(rate) ?? 0;
  final text = value == value.roundToDouble() ? value.toStringAsFixed(0) : value.toString();
  return '$text%';
}

enum CommissionStatus {
  pending('pending', 'Pending'),
  available('available', 'Available'),
  requested('requested', 'Requested'),
  paid('paid', 'Paid');

  const CommissionStatus(this.apiValue, this.label);

  final String apiValue;
  final String label;

  static CommissionStatus fromApiValue(String value) =>
      values.firstWhere((status) => status.apiValue == value, orElse: () => pending);
}

/// One change in what a payment earns its agent.
class CommissionLine {
  const CommissionLine({
    required this.id,
    required this.isReversal,
    required this.status,
    required this.schoolName,
    required this.paymentId,
    required this.paymentDate,
    required this.paymentType,
    required this.receivedTotal,
    required this.baseAmount,
    required this.rate,
    required this.amount,
    required this.currencyCode,
    required this.availableOn,
    this.cycleNote,
  });

  factory CommissionLine.fromJson(Map<String, dynamic> json) {
    final payment = json['payment'] as Map<String, dynamic>;
    return CommissionLine(
      id: json['id'] as int,
      isReversal: json['kind'] == 'reversal',
      status: CommissionStatus.fromApiValue(json['status'] as String),
      schoolName: (json['school'] as Map<String, dynamic>)['name'] as String,
      paymentId: payment['id'] as int,
      paymentDate: payment['payment_date'] as String,
      paymentType: json['payment_type'] as String,
      receivedTotal: double.parse(json['received_total'] as String),
      baseAmount: double.parse(json['base_amount'] as String),
      rate: json['rate'] as String,
      amount: double.parse(json['amount'] as String),
      currencyCode: json['currency_code'] as String,
      availableOn: json['available_on'] as String,
      cycleNote: json['cycle_note'] as String?,
    );
  }

  final int id;
  final bool isReversal;
  final CommissionStatus status;
  final String schoolName;
  final int paymentId;

  /// yyyy-MM-dd.
  final String paymentDate;

  /// "annual_maintenance", "monthly_maintenance", or both, comma-separated.
  final String paymentType;
  final double receivedTotal;
  final double baseAmount;
  final String rate;

  /// Signed: a reversal is negative.
  final double amount;
  final String currencyCode;

  /// yyyy-MM-dd: when pending commission can be asked for.
  final String availableOn;

  /// Said when the maintenance does not match the school's billing cycle.
  final String? cycleNote;

  String get maintenanceLabel => [
    for (final kind in paymentType.split(','))
      if (kind == 'monthly_maintenance')
        'Monthly maintenance'
      else if (kind == 'annual_maintenance')
        'Annual maintenance',
  ].join(' + ');
}

/// An agent's figures in one currency - never added across currencies.
class CommissionTotals {
  const CommissionTotals({
    required this.currencyCode,
    required this.pending,
    required this.available,
    required this.requested,
    required this.paid,
    required this.earned,
  });

  static List<CommissionTotals> listFromJson(Map<String, dynamic> json) => [
    for (final entry in (json['by_currency'] as Map<String, dynamic>).entries)
      CommissionTotals(
        currencyCode: entry.key,
        pending: double.parse((entry.value as Map<String, dynamic>)['pending'] as String),
        available: double.parse(entry.value['available'] as String),
        requested: double.parse(entry.value['requested'] as String),
        paid: double.parse(entry.value['paid'] as String),
        earned: double.parse(entry.value['earned'] as String),
      ),
  ];

  final String currencyCode;
  final double pending;
  final double available;
  final double requested;
  final double paid;
  final double earned;
}
