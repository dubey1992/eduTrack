import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/network/dio_client.dart';
import '../../../core/network/paginated_response.dart';
import 'agent.dart';
import 'commission.dart';
import 'payout.dart';

final agentsRepositoryProvider = Provider<AgentsRepository>((ref) => AgentsRepository(ref.watch(dioClientProvider)));

/// Agents (docs/agents.md, AG1): the Super Admin's list and forms, the
/// commission rules, and the agent's own record.
class AgentsRepository {
  AgentsRepository(this._dio);

  final Dio _dio;

  Future<T> _call<T>(Future<T> Function() request) async {
    try {
      return await request();
    } on DioException catch (e) {
      throw failureFromDioException(e);
    }
  }

  Future<PaginatedResponse<Agent>> list({String? search, AgentStatus? status, int page = 1, int perPage = 20}) {
    return _call(() async {
      final response = await _dio.get(
        '/agents',
        queryParameters: {
          if (search != null && search.isNotEmpty) 'search': search,
          'status': ?status?.apiValue,
          'page': page,
          'per_page': perPage,
        },
      );
      return PaginatedResponse.fromJson(response.data as Map<String, dynamic>, Agent.fromJson);
    });
  }

  Future<Agent> get(int id) {
    return _call(() async {
      final response = await _dio.get('/agents/$id');
      return Agent.fromJson(response.data as Map<String, dynamic>);
    });
  }

  /// Adds an agent. Without [AgentInput.password] they are emailed a link to
  /// set their own.
  Future<Agent> create(AgentInput input) {
    return _call(() async {
      final response = await _dio.post('/agents', data: input.toJson());
      return Agent.fromJson(response.data as Map<String, dynamic>);
    });
  }

  Future<Agent> update(int id, AgentInput input) {
    return _call(() async {
      final response = await _dio.patch('/agents/$id', data: input.toJson());
      return Agent.fromJson(response.data as Map<String, dynamic>);
    });
  }

  Future<Agent> setStatus(int id, AgentStatus status, {String? reason}) {
    return _call(() async {
      final response = await _dio.post('/agents/$id/status', data: {'status': status.apiValue, 'reason': ?reason});
      return Agent.fromJson(response.data as Map<String, dynamic>);
    });
  }

  Future<AgentSettings> settings() {
    return _call(() async {
      final response = await _dio.get('/agent-settings');
      return AgentSettings.fromJson(response.data as Map<String, dynamic>);
    });
  }

  Future<AgentSettings> updateSettings({required int commissionHoldDays, required String payoutMinimum}) {
    return _call(() async {
      final response = await _dio.patch(
        '/agent-settings',
        data: {'commission_hold_days': commissionHoldDays, 'payout_minimum': payoutMinimum},
      );
      return AgentSettings.fromJson(response.data as Map<String, dynamic>);
    });
  }

  /// The school's agent now, any to come, and every period before - newest first.
  Future<List<AgentAssignment>> schoolAgent(int schoolId) {
    return _call(() async {
      final response = await _dio.get('/schools/$schoolId/agent');
      return _assignments(response.data);
    });
  }

  /// Gives the school to [agentId] - or changes the agent or the rate - from
  /// [startsOn] (today when null). [rate] null means the agent's default.
  Future<List<AgentAssignment>> assignSchool(
    int schoolId, {
    required int agentId,
    String? rate,
    String? startsOn,
    String? reason,
  }) {
    return _call(() async {
      final response = await _dio.post(
        '/schools/$schoolId/agent',
        data: {'agent_id': agentId, 'commission_rate': ?rate, 'starts_on': ?startsOn, 'reason': ?reason},
      );
      return _assignments(response.data);
    });
  }

  Future<List<AgentAssignment>> endSchoolAgent(int schoolId, {String? endsOn, String? reason}) {
    return _call(() async {
      final response = await _dio.post('/schools/$schoolId/agent/end', data: {'ends_on': ?endsOn, 'reason': ?reason});
      return _assignments(response.data);
    });
  }

  /// Every school the agent has had, the open ones first.
  Future<List<AgentAssignment>> agentSchools(int agentId) {
    return _call(() async {
      final response = await _dio.get('/agents/$agentId/schools');
      return _assignments(response.data);
    });
  }

  Future<PaginatedResponse<CommissionLine>> commissions(
    int agentId, {
    CommissionStatus? status,
    int page = 1,
    int perPage = 20,
  }) {
    return _call(() async {
      final response = await _dio.get(
        '/agents/$agentId/commissions',
        queryParameters: {'status': ?status?.apiValue, 'page': page, 'per_page': perPage},
      );
      return PaginatedResponse.fromJson(response.data as Map<String, dynamic>, CommissionLine.fromJson);
    });
  }

  Future<List<CommissionTotals>> commissionSummary(int agentId) {
    return _call(() async {
      final response = await _dio.get('/agents/$agentId/commission-summary');
      return CommissionTotals.listFromJson(response.data as Map<String, dynamic>);
    });
  }

  static List<AgentAssignment> _assignments(Object? data) => [
    for (final row in ((data as Map<String, dynamic>)['data'] as List).cast<Map<String, dynamic>>())
      AgentAssignment.fromJson(row),
  ];

  /// Any agent's report [kind] as [format] ('pdf' or 'csv').
  Future<List<int>> agentReport(int agentId, String kind, String format) =>
      _bytes('/agents/$agentId/reports/$kind', {'format': format});

  /// Commission across every agent.
  Future<List<int>> allAgentsReport(String format) => _bytes('/agent-commission-report', {'format': format});

  Future<List<int>> _bytes(String path, Map<String, dynamic> query) {
    return _call(() async {
      final response = await _dio.get<List<int>>(
        path,
        queryParameters: query,
        options: Options(responseType: ResponseType.bytes),
      );
      return response.data ?? const [];
    });
  }

  /// Every payout request, the waiting ones first.
  Future<PaginatedResponse<PayoutRequest>> payouts({PayoutStatus? status, int page = 1, int perPage = 20}) {
    return _call(() async {
      final response = await _dio.get(
        '/agent-payouts',
        queryParameters: {'status': ?status?.apiValue, 'page': page, 'per_page': perPage},
      );
      return PaginatedResponse.fromJson(response.data as Map<String, dynamic>, PayoutRequest.fromJson);
    });
  }

  Future<PayoutRequest> payout(int id) => _payout(() => _dio.get('/agent-payouts/$id'));

  Future<PayoutRequest> approvePayout(int id) => _payout(() => _dio.post('/agent-payouts/$id/approve'));

  Future<PayoutRequest> rejectPayout(int id, {required String reason}) =>
      _payout(() => _dio.post('/agent-payouts/$id/reject', data: {'reason': reason}));

  Future<PayoutRequest> payPayout(int id, {required String paidOn, required String mode, required String reference}) =>
      _payout(
        () => _dio.post(
          '/agent-payouts/$id/pay',
          data: {'paid_on': paidOn, 'payment_mode': mode, 'payment_reference': reference},
        ),
      );

  Future<PayoutRequest> _payout(Future<Response<dynamic>> Function() send) {
    return _call(() async {
      final response = await send();
      return PayoutRequest.fromJson(response.data as Map<String, dynamic>);
    });
  }

  Future<AgentsDashboard> dashboard() {
    return _call(() async {
      final response = await _dio.get('/agents/dashboard');
      return AgentsDashboard.fromJson(response.data as Map<String, dynamic>);
    });
  }

  /// The signed-in agent's own record.
  Future<Agent> me() {
    return _call(() async {
      final response = await _dio.get('/agent/me');
      return Agent.fromJson(response.data as Map<String, dynamic>);
    });
  }
}

/// What the add and edit forms send.
class AgentInput {
  const AgentInput({
    required this.firstName,
    required this.lastName,
    required this.email,
    required this.mobile,
    required this.joinedOn,
    required this.defaultCommissionRate,
    this.address,
    this.notes,
    this.password,
  });

  final String firstName;
  final String lastName;
  final String email;
  final String mobile;

  /// yyyy-MM-dd.
  final String joinedOn;
  final String defaultCommissionRate;
  final String? address;
  final String? notes;

  /// Only when adding; left out, the agent sets their own from an email.
  final String? password;

  Map<String, dynamic> toJson() => {
    'first_name': firstName,
    'last_name': lastName,
    'email': email,
    'mobile': mobile,
    'joined_on': joinedOn,
    'default_commission_rate': defaultCommissionRate,
    'address': address,
    'notes': notes,
    'password': ?password,
  };
}
