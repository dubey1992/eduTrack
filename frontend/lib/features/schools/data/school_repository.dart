import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/network/dio_client.dart';
import '../../../core/network/paginated_response.dart';
import 'models/school.dart';
import 'models/school_provisioning.dart';
import 'models/subdomain_check.dart';
import 'models/working_week.dart';
import 'models/timezone_option.dart';
import 'school_api.dart';

final schoolRepositoryProvider = Provider<SchoolRepository>((ref) => SchoolRepository(ref.watch(schoolApiProvider)));

class SchoolRepository {
  SchoolRepository(this._api);

  final SchoolApi _api;

  Future<List<School>> list() async {
    try {
      final page = await _api.list();
      return page.items;
    } on DioException catch (e) {
      throw failureFromDioException(e);
    }
  }

  Future<PaginatedResponse<School>> listPage({
    required int page,
    required int perPage,
    String? q,
    String? status,
    String? category,
  }) async {
    try {
      return await _api.list(page: page, perPage: perPage, q: q, status: status, category: category);
    } on DioException catch (e) {
      throw failureFromDioException(e);
    }
  }

  /// The zones a school can be set to. Comes from the server so the picker
  /// can never offer one the backend would reject.
  Future<List<TimezoneOption>> listTimezones() async {
    try {
      return await _api.listTimezones();
    } on DioException catch (e) {
      throw failureFromDioException(e);
    }
  }

  /// One school, by id - what the map needs to open a pin that is not on
  /// the page the list happens to be showing.
  Future<School> find(int schoolId) async {
    try {
      return await _api.find(schoolId);
    } on DioException catch (e) {
      throw failureFromDioException(e);
    }
  }

  Future<School> create({
    required String name,
    int? parentSchoolId,
    int? earlyAccessRequestId,
    String? registrationNumber,
    required String email,
    required String phone,
    required String address,
    required String city,
    required String state,
    required String country,
    required String postalCode,
    required String currencyCode,
    required String timezone,
    required WorkingWeek workingDays,
    String? latitude,
    String? longitude,
    required SchoolCategory category,
    DateTime? trialEndsOn,
    BillingCycle? billingCycle,
    String? subdomain,
    String? adminFirstName,
    String? adminLastName,
    String? adminEmail,
    String? adminPassword,
  }) async {
    try {
      return await _api.create({
        'name': name,
        'parent_school_id': parentSchoolId,
        'early_access_request_id': earlyAccessRequestId,
        'registration_number': registrationNumber,
        'email': email,
        'phone': phone,
        'address': address,
        'city': city,
        'state': state,
        'country': country,
        'postal_code': postalCode,
        'currency_code': currencyCode,
        'timezone': timezone,
        'working_days': workingDays.apiValue,
        'latitude': latitude,
        'longitude': longitude,
        'category': category.apiValue,
        'trial_ends_on': _isoDate(trialEndsOn),
        'billing_cycle': billingCycle?.apiValue,
        // Left out, the server makes one from the name.
        'subdomain': ?subdomain,
        // The first School Admin, created in the same save. Left out, only
        // the school is created; no password means a set-password email.
        'admin_first_name': ?adminFirstName,
        'admin_last_name': ?adminLastName,
        'admin_email': ?adminEmail,
        'admin_password': ?adminPassword,
      });
    } on DioException catch (e) {
      throw failureFromDioException(e);
    }
  }

  Future<School> update(
    int schoolId, {
    String? name,
    String? registrationNumber,
    String? email,
    String? phone,
    String? address,
    String? city,
    String? state,
    String? country,
    String? postalCode,
    String? currencyCode,
    String? timezone,
    WorkingWeek? workingDays,
    String? latitude,
    String? longitude,
    // Sent only when the caller means to change it: a plain edit must not
    // silently pull a branch out of its group.
    bool changeParent = false,
    int? parentSchoolId,
    SchoolCategory? category,
    DateTime? trialEndsOn,
    // Sent only from the edit form, where "Not set" is a real choice.
    bool setBillingCycle = false,
    BillingCycle? billingCycle,
    // Left out for a branch, which has no address of its own. An empty one
    // asks the server to make one (a branch leaving its group).
    String? subdomain,
  }) async {
    try {
      return await _api.update(schoolId, {
        'subdomain': ?subdomain,
        if (setBillingCycle) 'billing_cycle': billingCycle?.apiValue,
        'category': ?category?.apiValue,
        // Only a trial has an end date; the server clears it for the rest.
        if (category == SchoolCategory.trial) 'trial_ends_on': _isoDate(trialEndsOn),
        if (changeParent) 'parent_school_id': parentSchoolId,
        'name': ?name,
        'registration_number': registrationNumber,
        'email': ?email,
        'phone': ?phone,
        'address': ?address,
        'city': ?city,
        'state': ?state,
        'country': ?country,
        'postal_code': ?postalCode,
        'currency_code': ?currencyCode,
        'timezone': ?timezone,
        'working_days': ?workingDays?.apiValue,
        // Sent even when empty, so clearing a coordinate actually clears it.
        'latitude': latitude,
        'longitude': longitude,
      });
    } on DioException catch (e) {
      throw failureFromDioException(e);
    }
  }

  Future<SubdomainCheck> checkSubdomain({String? subdomain, String? name, int? schoolId}) async {
    try {
      return await _api.checkSubdomain(subdomain: subdomain, name: name, schoolId: schoolId);
    } on DioException catch (e) {
      throw failureFromDioException(e);
    }
  }

  /// Where the school's set-up stands (docs/multi-tenant.md, T3).
  Future<SchoolProvisioning> provisioning(int schoolId) async {
    try {
      return await _api.provisioning(schoolId);
    } on DioException catch (e) {
      throw failureFromDioException(e);
    }
  }

  /// Runs the failed or stuck steps again.
  Future<SchoolProvisioning> retryProvisioning(int schoolId) async {
    try {
      return await _api.retryProvisioning(schoolId);
    } on DioException catch (e) {
      throw failureFromDioException(e);
    }
  }

  Future<School> setActive(int schoolId, bool active) async {
    try {
      return active ? await _api.activate(schoolId) : await _api.deactivate(schoolId);
    } on DioException catch (e) {
      throw failureFromDioException(e);
    }
  }

  static String? _isoDate(DateTime? date) => date == null
      ? null
      : '${date.year.toString().padLeft(4, '0')}-${date.month.toString().padLeft(2, '0')}-${date.day.toString().padLeft(2, '0')}';
}
