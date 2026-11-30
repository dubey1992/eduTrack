import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/network/dio_client.dart';
import '../../../core/network/paginated_response.dart';
import 'agent.dart';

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
