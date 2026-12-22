import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/network/dio_client.dart';
import '../../../core/network/paginated_response.dart';
import 'models/school.dart';
import 'models/school_provisioning.dart';
import 'models/subdomain_check.dart';
import 'models/timezone_option.dart';

final schoolApiProvider = Provider<SchoolApi>((ref) => SchoolApi(ref.watch(dioClientProvider)));

class SchoolApi {
  SchoolApi(this._dio);

  final Dio _dio;

  Future<PaginatedResponse<School>> list({int? page, int? perPage, String? q, String? status, String? category}) async {
    final response = await _dio.get(
      '/schools',
      queryParameters: {'page': ?page, 'per_page': ?perPage, 'q': ?q, 'status': ?status, 'category': ?category},
    );
    return PaginatedResponse.fromJson(response.data as Map<String, dynamic>, School.fromJson);
  }

  Future<List<TimezoneOption>> listTimezones() async {
    final response = await _dio.get('/timezones');
    final data = (response.data as Map<String, dynamic>)['data'] as List<dynamic>;

    return data.map((item) => TimezoneOption.fromJson(item as Map<String, dynamic>)).toList();
  }

  /// One school, by id. The map holds every school the actor may see;
  /// the list holds a page of twenty, so opening a pin from page four has
  /// nothing in hand to open.
  Future<School> find(int schoolId) async {
    final response = await _dio.get('/schools/$schoolId');
    return School.fromJson(response.data as Map<String, dynamic>);
  }

  /// Whether [subdomain] is free - or, given only a [name], a free one made
  /// from it. [schoolId] is the school being edited, which may keep its own.
  Future<SubdomainCheck> checkSubdomain({String? subdomain, String? name, int? schoolId}) async {
    final response = await _dio.get(
      '/schools/subdomain-check',
      queryParameters: {'subdomain': ?subdomain, 'name': ?name, 'school_id': ?schoolId},
    );
    return SubdomainCheck.fromJson(response.data as Map<String, dynamic>);
  }

  Future<SchoolProvisioning> provisioning(int schoolId) async {
    final response = await _dio.get('/schools/$schoolId/provisioning');
    return SchoolProvisioning.fromJson(response.data as Map<String, dynamic>);
  }

  Future<SchoolProvisioning> retryProvisioning(int schoolId) async {
    final response = await _dio.post('/schools/$schoolId/provisioning/retry');
    return SchoolProvisioning.fromJson(response.data as Map<String, dynamic>);
  }

  Future<School> create(Map<String, dynamic> payload) async {
    final response = await _dio.post('/schools', data: payload);
    return School.fromJson(response.data as Map<String, dynamic>);
  }

  Future<School> update(int schoolId, Map<String, dynamic> payload) async {
    final response = await _dio.patch('/schools/$schoolId', data: payload);
    return School.fromJson(response.data as Map<String, dynamic>);
  }

  Future<School> activate(int schoolId) async {
    final response = await _dio.patch('/schools/$schoolId/activate');
    return School.fromJson(response.data as Map<String, dynamic>);
  }

  Future<School> deactivate(int schoolId) async {
    final response = await _dio.patch('/schools/$schoolId/deactivate');
    return School.fromJson(response.data as Map<String, dynamic>);
  }
}
