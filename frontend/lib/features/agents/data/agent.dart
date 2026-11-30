/// An agent's account (docs/agents.md, decision 7).
enum AgentStatus {
  active('active', 'Active'),

  /// Paused: cannot sign in, keeps earning, can be switched back on.
  disabled('disabled', 'Disabled'),

  /// Ended for good: cannot sign in, earns nothing new, cannot come back.
  deactivated('deactivated', 'Deactivated');

  const AgentStatus(this.apiValue, this.label);

  final String apiValue;
  final String label;

  static AgentStatus fromApiValue(String value) =>
      values.firstWhere((status) => status.apiValue == value, orElse: () => active);
}

/// Somebody who signs schools up for School365AI.
class Agent {
  const Agent({
    required this.id,
    required this.code,
    required this.firstName,
    required this.lastName,
    required this.name,
    required this.email,
    required this.mobile,
    required this.joinedOn,
    required this.defaultCommissionRate,
    required this.status,
    this.address,
    this.notes,
    this.createdBy,
    this.schoolsCount = 0,
  });

  factory Agent.fromJson(Map<String, dynamic> json) => Agent(
    id: json['id'] as int,
    code: json['code'] as String,
    firstName: json['first_name'] as String,
    lastName: json['last_name'] as String,
    name: json['name'] as String,
    email: json['email'] as String,
    mobile: json['mobile'] as String? ?? '',
    address: json['address'] as String?,
    joinedOn: json['joined_on'] as String,
    defaultCommissionRate: json['default_commission_rate'] as String,
    status: AgentStatus.fromApiValue(json['status'] as String),
    notes: json['notes'] as String?,
    createdBy: json['created_by'] as String?,
    schoolsCount: json['schools_count'] as int? ?? 0,
  );

  final int id;

  /// "AG-0007".
  final String code;
  final String firstName;
  final String lastName;
  final String name;
  final String email;
  final String mobile;
  final String? address;

  /// yyyy-MM-dd.
  final String joinedOn;

  /// "10.00" - a percentage, kept as the API sent it.
  final String defaultCommissionRate;
  final AgentStatus status;

  /// The Super Admin's own notes; never sent to the agent.
  final String? notes;
  final String? createdBy;

  /// Schools they have now, or will have from a later day.
  final int schoolsCount;

  /// "10%", "12.5%".
  String get rateLabel {
    final rate = double.tryParse(defaultCommissionRate) ?? 0;
    final text = rate == rate.roundToDouble() ? rate.toStringAsFixed(0) : rate.toString();
    return '$text%';
  }
}

/// The platform's commission rules.
class AgentSettings {
  const AgentSettings({required this.commissionHoldDays, required this.payoutMinimum});

  factory AgentSettings.fromJson(Map<String, dynamic> json) => AgentSettings(
    commissionHoldDays: json['commission_hold_days'] as int,
    payoutMinimum: json['payout_minimum'] as String,
  );

  /// Days commission waits after the school pays before it can be asked for.
  final int commissionHoldDays;

  /// The smallest payout an agent may ask for, in any currency ("100.00").
  final String payoutMinimum;
}
