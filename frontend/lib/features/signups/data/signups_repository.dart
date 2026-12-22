import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/network/dio_client.dart';
import '../../../core/network/paginated_response.dart';
import 'models/school_signup.dart';
import 'signups_api.dart';

final signupsRepositoryProvider = Provider<SignupsRepository>(
  (ref) => SignupsRepository(ref.watch(signupsApiProvider)),
);

class SignupsRepository {
  SignupsRepository(this._api);

  final SignupsApi _api;

  Future<T> _call<T>(Future<T> Function() request) async {
    try {
      return await request();
    } on DioException catch (e) {
      throw failureFromDioException(e);
    }
  }

  /// The public form; the answer is the same whatever happened.
  Future<String> submit(Map<String, dynamic> payload) => _call(() => _api.submit(payload));

  /// Whose sign-up the emailed link belongs to - a SIGNUP_LINK_INVALID
  /// failure once it has expired or been used.
  Future<SignupLink> link(String token) => _call(() => _api.link(token));

  Future<String> confirm({required String token, required String password}) =>
      _call(() => _api.confirm(token: token, password: password));

  Future<PaginatedResponse<SchoolSignup>> list({String? status, String? search, int page = 1, int perPage = 20}) =>
      _call(() => _api.list(status: status, search: search, page: page, perPage: perPage));

  Future<SchoolSignup> approve(int id) => _call(() => _api.approve(id));

  Future<SchoolSignup> reject(int id, {String? reason}) => _call(() => _api.reject(id, reason: reason));
}
