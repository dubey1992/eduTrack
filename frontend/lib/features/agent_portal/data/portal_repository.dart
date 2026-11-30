import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/network/dio_client.dart';
import '../../../core/network/paginated_response.dart';
import '../../agents/data/payout.dart';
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

  /// The agent's own report [kind] as [format] ('pdf' or 'csv').
  Future<List<int>> report(String kind, String format, PortalFilters filters) =>
      _bytes('/agent/reports/$kind', {'format': format, ...filters.toQuery(withStatus: false)});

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

  /// The agent's own requests, and what they may ask for now.
  Future<PayoutsPage> payouts({int page = 1, int perPage = 20}) {
    return _call(() async {
      final response = await _dio.get('/agent/payouts', queryParameters: {'page': page, 'per_page': perPage});
      return PayoutsPage.fromJson(response.data as Map<String, dynamic>);
    });
  }

  Future<PayoutRequest> requestPayout({required String currencyCode, required String amount, String? remarks}) {
    return _call(() async {
      final response = await _dio.post(
        '/agent/payouts',
        data: {'currency_code': currencyCode, 'amount': amount, 'remarks': ?remarks},
      );
      return PayoutRequest.fromJson(response.data as Map<String, dynamic>);
    });
  }

  Future<PayoutRequest> cancelPayout(int id) {
    return _call(() async {
      final response = await _dio.post('/agent/payouts/$id/cancel');
      return PayoutRequest.fromJson(response.data as Map<String, dynamic>);
    });
  }

  /// The agent's notices, newest first, with how many are unread.
  Future<NoticesPage> notices({int page = 1, int perPage = 20}) {
    return _call(() async {
      final response = await _dio.get('/agent/notices', queryParameters: {'page': page, 'per_page': perPage});
      return NoticesPage.fromJson(response.data as Map<String, dynamic>);
    });
  }

  Future<void> markNoticesRead() => _call(() => _dio.post('/agent/notices/read'));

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
