import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/network/dio_client.dart';
import '../../../core/network/paginated_response.dart';
import 'portal_models.dart';

final portalRepositoryProvider = Provider<PortalRepository>((ref) => PortalRepository(ref.watch(dioClientProvider)));

/// The Agent Portal (docs/agents.md, AG3). The server answers from the
/// signed-in agent alone; nothing here names an agent.
class PortalRepository {
  PortalRepository(this._dio);

  final Dio _dio;

  Future<T> _call<T>(Future<T> Function() request) async {
    try {
      return await request();
    } on DioException catch (e) {
      throw failureFromDioException(e);
    }
  }

  Future<PortalDashboard> dashboard(PortalFilters filters) {
    return _call(() async {
      final response = await _dio.get('/agent/dashboard', queryParameters: filters.toQuery(withStatus: false));
      return PortalDashboard.fromJson(response.data as Map<String, dynamic>);
    });
  }

  Future<List<OwnSchool>> schools() {
    return _call(() async {
      final response = await _dio.get('/agent/schools');
      return [
        for (final row in ((response.data as Map<String, dynamic>)['data'] as List).cast<Map<String, dynamic>>())
          OwnSchool.fromJson(row),
      ];
    });
  }

  Future<OwnSchool> school(int id) {
    return _call(() async {
      final response = await _dio.get('/agent/schools/$id');
      return OwnSchool.fromJson(response.data as Map<String, dynamic>);
    });
  }

  Future<PaginatedResponse<OwnLine>> commissions(PortalFilters filters, {int page = 1, int perPage = 20}) {
    return _call(() async {
      final response = await _dio.get(
        '/agent/commissions',
        queryParameters: {...filters.toQuery(), 'page': page, 'per_page': perPage},
      );
      return PaginatedResponse.fromJson(response.data as Map<String, dynamic>, OwnLine.fromJson);
    });
  }

  /// [period] is 'month' or 'year'.
  Future<List<SummaryRow>> summary(String period, PortalFilters filters) {
    return _call(() async {
      final response = await _dio.get(
        '/agent/summary',
        queryParameters: {'period': period, ...filters.toQuery(withStatus: false)},
      );
      return [
        for (final row in ((response.data as Map<String, dynamic>)['data'] as List).cast<Map<String, dynamic>>())
          SummaryRow.fromJson(row),
      ];
    });
  }
}
