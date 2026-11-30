import '../../../core/network/paginated_response.dart';
import 'commission.dart';

/// An agent's payout request (docs/agents.md, AG5).
enum PayoutStatus {
  requested('requested', 'Waiting'),
  approved('approved', 'Approved'),
  rejected('rejected', 'Rejected'),
  paid('paid', 'Paid'),
  cancelled('cancelled', 'Cancelled');

  const PayoutStatus(this.apiValue, this.label);

  final String apiValue;
  final String label;

  static PayoutStatus fromApiValue(String value) =>
      values.firstWhere((status) => status.apiValue == value, orElse: () => requested);
}

/// How a payout was sent.
const payoutModes = {
  'bank_transfer': 'Bank Transfer',
  'upi': 'UPI',
  'cash': 'Cash',
  'cheque': 'Cheque',
  'online': 'Online Transfer',
};

class PayoutRequest {
  const PayoutRequest({
    required this.id,
    required this.code,
    required this.agentId,
    required this.agentCode,
    required this.agentName,
    required this.amount,
    required this.currencyCode,
    required this.balanceAtRequest,
    required this.status,
    required this.requestedAt,
    this.remarks,
    this.decidedAt,
    this.decidedBy,
    this.rejectionReason,
    this.paidOn,
    this.paymentMode,
    this.paymentReference,
    this.availableNow,
    this.lines = const [],
  });

  factory PayoutRequest.fromJson(Map<String, dynamic> json) {
    final agent = json['agent'] as Map<String, dynamic>;
    return PayoutRequest(
      id: json['id'] as int,
      code: json['code'] as String,
      agentId: agent['id'] as int,
      agentCode: agent['code'] as String,
      agentName: agent['name'] as String,
      amount: double.parse(json['amount'] as String),
      currencyCode: json['currency_code'] as String,
      balanceAtRequest: double.parse(json['balance_at_request'] as String),
      remarks: json['remarks'] as String?,
      status: PayoutStatus.fromApiValue(json['status'] as String),
      requestedAt: DateTime.parse(json['requested_at'] as String).toLocal(),
      decidedAt: json['decided_at'] == null ? null : DateTime.parse(json['decided_at'] as String).toLocal(),
      decidedBy: json['decided_by'] as String?,
      rejectionReason: json['rejection_reason'] as String?,
      paidOn: json['paid_on'] as String?,
      paymentMode: json['payment_mode'] as String?,
      paymentReference: json['payment_reference'] as String?,
      availableNow: json['available_now'] == null ? null : double.parse(json['available_now'] as String),
      lines: [
        for (final line in (json['lines'] as List? ?? const []).cast<Map<String, dynamic>>()) PayoutLine.fromJson(line),
      ],
    );
  }

  final int id;

  /// "PR-000012".
  final String code;
  final int agentId;
  final String agentCode;
  final String agentName;
  final double amount;
  final String currencyCode;

  /// What the agent had available when they asked.
  final double balanceAtRequest;
  final String? remarks;
  final PayoutStatus status;
  final DateTime requestedAt;
  final DateTime? decidedAt;
  final String? decidedBy;
  final String? rejectionReason;

  /// yyyy-MM-dd.
  final String? paidOn;
  final String? paymentMode;
  final String? paymentReference;

  /// The agent's available balance in this currency now (the Super Admin's queue).
  final double? availableNow;

  /// The commission the request holds (its detail only).
  final List<PayoutLine> lines;
}

/// One commission line a payout request holds.
class PayoutLine {
  const PayoutLine({
    required this.id,
    required this.schoolName,
    required this.amount,
    required this.currencyCode,
    required this.isReversal,
    required this.rate,
  });

  factory PayoutLine.fromJson(Map<String, dynamic> json) => PayoutLine(
    id: json['id'] as int,
    schoolName: (json['school'] as Map<String, dynamic>)['name'] as String,
    amount: double.parse(json['amount'] as String),
    currencyCode: json['currency_code'] as String,
    isReversal: json['kind'] == 'reversal',
    rate: json['rate'] as String,
  );

  final int id;
  final String schoolName;
  final double amount;
  final String currencyCode;
  final bool isReversal;
  final String rate;
}

/// The agent's requests, with what they may ask for now.
class PayoutsPage {
  const PayoutsPage({required this.page, required this.available, required this.minimum});

  factory PayoutsPage.fromJson(Map<String, dynamic> json) => PayoutsPage(
    page: PaginatedResponse.fromJson(json, PayoutRequest.fromJson),
    available: {
      for (final entry in (json['available'] as Map<String, dynamic>? ?? const {}).entries)
        entry.key: double.parse(entry.value as String),
    },
    minimum: double.parse(json['minimum'] as String),
  );

  final PaginatedResponse<PayoutRequest> page;

  /// Available to ask for, per currency.
  final Map<String, double> available;

  /// The smallest request, in any currency.
  final double minimum;
}

/// The Super Admin's cards.
class AgentsDashboard {
  const AgentsDashboard({
    required this.agents,
    required this.active,
    required this.disabled,
    required this.deactivated,
    required this.schoolsAssigned,
    required this.commission,
    required this.requests,
    required this.waiting,
    required this.approved,
    required this.paid,
  });

  factory AgentsDashboard.fromJson(Map<String, dynamic> json) {
    final agents = json['agents'] as Map<String, dynamic>;
    final requests = json['payout_requests'] as Map<String, dynamic>;
    return AgentsDashboard(
      agents: agents['total'] as int,
      active: agents['active'] as int,
      disabled: agents['disabled'] as int,
      deactivated: agents['deactivated'] as int,
      schoolsAssigned: json['schools_assigned'] as int,
      commission: CommissionTotals.listFromJson({'by_currency': json['commission']}),
      requests: requests['total'] as int,
      waiting: requests['waiting'] as int,
      approved: requests['approved'] as int,
      paid: requests['paid'] as int,
    );
  }

  final int agents;
  final int active;
  final int disabled;
  final int deactivated;
  final int schoolsAssigned;
  final List<CommissionTotals> commission;
  final int requests;
  final int waiting;
  final int approved;
  final int paid;
}
