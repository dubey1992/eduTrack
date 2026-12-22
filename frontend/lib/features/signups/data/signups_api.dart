import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/network/dio_client.dart';
import '../../../core/network/paginated_response.dart';
import 'models/school_signup.dart';

final signupsApiProvider = Provider<SignupsApi>((ref) => SignupsApi(ref.watch(dioClientProvider)));

/// The website sign-up (docs/multi-tenant.md): the public form and link, and
/// the Super Admin's review.
class SignupsApi {
  SignupsApi(this._dio);

  final Dio _dio;

  Future<String> submit(Map<String, dynamic> payload) async {
    final response = await _dio.post('/signup', data: payload);
    return response.data['message'] as String;
  }

  Future<SignupLink> link(String token) async {
    final response = await _dio.get('/signup/verify', queryParameters: {'token': token});
    return SignupLink.fromJson(response.data as Map<String, dynamic>);
  }

  Future<String> confirm({required String token, required String password}) async {
    final response = await _dio.post('/signup/verify', data: {'token': token, 'password': password});
    return response.data['message'] as String;
  }

  Future<PaginatedResponse<SchoolSignup>> list({String? status, String? search, int page = 1, int perPage = 20}) async {
    final response = await _dio.get(
      '/signups',
      queryParameters: {
        'status': ?status,
        if (search != null && search.isNotEmpty) 'search': search,
        'page': page,
        'per_page': perPage,
      },
    );
    return PaginatedResponse.fromJson(response.data as Map<String, dynamic>, SchoolSignup.fromJson);
  }

  Future<SchoolSignup> approve(int id) async {
    final response = await _dio.post('/signups/$id/approve');
    return SchoolSignup.fromJson(response.data as Map<String, dynamic>);
  }

  Future<SchoolSignup> reject(int id, {String? reason}) async {
    final response = await _dio.post('/signups/$id/reject', data: {'reason': ?reason});
    return SchoolSignup.fromJson(response.data as Map<String, dynamic>);
  }
}
