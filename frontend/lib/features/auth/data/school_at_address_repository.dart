import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/network/dio_client.dart';
import '../../../core/network/school_address.dart';

/// The school whose own address the web app was opened at
/// (docs/multi-tenant.md, T2).
class SchoolAtAddress {
  const SchoolAtAddress({required this.name, required this.subdomain, required this.portalUrl});

  factory SchoolAtAddress.fromJson(Map<String, dynamic> json) => SchoolAtAddress(
    name: json['name'] as String,
    subdomain: json['subdomain'] as String,
    portalUrl: json['portal_url'] as String,
  );

  final String name;
  final String subdomain;
  final String portalUrl;
}

/// Asks the API which school this address belongs to: GET /tenant.
class SchoolAtAddressRepository {
  SchoolAtAddressRepository(this._dio);

  final Dio _dio;

  /// The school, or null at the main address. Throws a Failure - with the
  /// code SCHOOL_NOT_FOUND when no school uses the address.
  Future<SchoolAtAddress?> current() async {
    try {
      final response = await _dio.get('/tenant');
      final school = (response.data as Map<String, dynamic>)['school'];
      return school is Map<String, dynamic> ? SchoolAtAddress.fromJson(school) : null;
    } on DioException catch (e) {
      throw failureFromDioException(e);
    }
  }

  /// The school that uses [code], asked before the code is saved on a phone
  /// (T7). Throws a Failure - SCHOOL_NOT_FOUND when no school uses it.
  Future<SchoolAtAddress?> lookUp(String code) async {
    try {
      final response = await _dio.get('/tenant', options: Options(headers: {schoolSubdomainHeader: code}));
      final school = (response.data as Map<String, dynamic>)['school'];
      return school is Map<String, dynamic> ? SchoolAtAddress.fromJson(school) : null;
    } on DioException catch (e) {
      throw failureFromDioException(e);
    }
  }
}

final schoolAtAddressRepositoryProvider = Provider<SchoolAtAddressRepository>(
  (ref) => SchoolAtAddressRepository(ref.watch(dioClientProvider)),
);

/// The school at this address, asked once. Null without a call when the app
/// was not opened at a school's address - the phone apps, the main site.
///
/// Not retried: an address no school uses stays that way, and asking again
/// five times only loads the server.
final schoolAtAddressProvider = FutureProvider<SchoolAtAddress?>((ref) async {
  if (ref.watch(schoolSubdomainProvider) == null) return null;
  return ref.watch(schoolAtAddressRepositoryProvider).current();
}, retry: (retryCount, error) => null);
