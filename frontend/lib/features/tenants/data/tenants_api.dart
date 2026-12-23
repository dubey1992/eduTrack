import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/network/dio_client.dart';
import '../../../core/network/paginated_response.dart';
import 'models/tenant.dart';

final tenantsApiProvider = Provider<TenantsApi>((ref) => TenantsApi(ref.watch(dioClientProvider)));

/// The Super Admin's Tenants list (docs/multi-tenant.md, T4).
class TenantsApi {
  TenantsApi(this._dio);

  final Dio _dio;

  Future<PaginatedResponse<Tenant>> list({
    String? status,
    String? setup,
    String? search,
    int page = 1,
    int perPage = 20,
  }) async {
    final response = await _dio.get(
      '/tenants',
      queryParameters: {
        'status': ?status,
        'setup': ?setup,
        if (search != null && search.isNotEmpty) 'search': search,
        'page': page,
        'per_page': perPage,
      },
    );
    return PaginatedResponse.fromJson(response.data as Map<String, dynamic>, Tenant.fromJson);
  }

  /// Switches the school and its branches off (or back on); the answer is
  /// the message to show.
  Future<String> switchTo(int id, {required bool on, String? reason}) async {
    final response = await _dio.post('/tenants/$id/${on ? 'activate' : 'deactivate'}', data: {'reason': ?reason});
    return response.data['message'] as String;
  }
}
