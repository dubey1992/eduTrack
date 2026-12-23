import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/network/dio_client.dart';
import '../../../core/network/paginated_response.dart';
import 'models/tenant.dart';
import 'tenants_api.dart';

final tenantsRepositoryProvider = Provider<TenantsRepository>(
  (ref) => TenantsRepository(ref.watch(tenantsApiProvider)),
);

class TenantsRepository {
  TenantsRepository(this._api);

  final TenantsApi _api;

  Future<T> _call<T>(Future<T> Function() request) async {
    try {
      return await request();
    } on DioException catch (e) {
      throw failureFromDioException(e);
    }
  }

  Future<PaginatedResponse<Tenant>> list({
    String? status,
    String? setup,
    String? search,
    int page = 1,
    int perPage = 20,
  }) => _call(() => _api.list(status: status, setup: setup, search: search, page: page, perPage: perPage));

  Future<String> switchTo(int id, {required bool on, String? reason}) =>
      _call(() => _api.switchTo(id, on: on, reason: reason));
}
