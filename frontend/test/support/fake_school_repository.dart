import 'dart:async';

import 'package:edutrack_app/core/errors/failure.dart';
import 'package:edutrack_app/core/network/paginated_response.dart';
import 'package:edutrack_app/features/schools/data/models/school.dart';
import 'package:edutrack_app/features/schools/data/models/school_provisioning.dart';
import 'package:edutrack_app/features/schools/data/models/subdomain_check.dart';
import 'package:edutrack_app/features/schools/data/models/working_week.dart';
import 'package:edutrack_app/features/schools/data/models/timezone_option.dart';
import 'package:edutrack_app/features/schools/data/school_repository.dart';

import 'fake_pagination.dart';

class FakeSchoolRepository implements SchoolRepository {
  /// The School Admin the last create() was asked for - null when none.
  Map<String, String?>? lastCreateAdmin;

  FakeSchoolRepository({
    List<School>? schools,
    this.failCreateWith,
    this.failUpdateWith,
    this.failListPageWith,
    this.failListTimezonesWith,
  }) : _schools = schools ?? [];

  final List<School> _schools;
  Failure? failCreateWith;
  Failure? failUpdateWith;
  Failure? failListPageWith;
  Failure? failListTimezonesWith;
  int listCallCount = 0;

  /// A couple of real zones is enough for the picker; the full list comes
  /// from PHP's database and is not worth restating here.
  List<TimezoneOption> timezones = const [
    TimezoneOption(name: 'UTC', region: 'Other', label: 'UTC (GMT+00:00)', offsetMinutes: 0),
    TimezoneOption(name: 'Asia/Kolkata', region: 'Asia', label: 'Asia/Kolkata (GMT+05:30)', offsetMinutes: 330),
  ];

  @override
  Future<List<TimezoneOption>> listTimezones() async {
    if (failListTimezonesWith != null) throw failListTimezonesWith!;

    return timezones;
  }

  @override
  Future<List<School>> list() async {
    listCallCount++;
    return List.unmodifiable(_schools);
  }

  /// What the list was last narrowed by, so a test can check the screen
  /// asked the server rather than filtering rows it already had.
  String? lastQuery;
  String? lastStatus;
  String? lastCategory;

  /// What the last create and update sent as the school's category.
  SchoolCategory? lastCreateCategory;
  DateTime? lastCreateTrialEndsOn;
  SchoolCategory? lastUpdateCategory;

  @override
  Future<PaginatedResponse<School>> listPage({
    required int page,
    required int perPage,
    String? q,
    String? status,
    String? category,
  }) async {
    if (failListPageWith != null) throw failListPageWith!;

    lastQuery = q;
    lastStatus = status;
    lastCategory = category;

    // Narrowed here only so a screen test can see fewer rows come back.
    // The real one is a query; see SchoolService.scoped.
    var rows = _schools;

    if (q != null && q.isNotEmpty) {
      rows = rows.where((school) => school.name.toLowerCase().contains(q.toLowerCase())).toList();
    }

    if (status != null) {
      rows = rows.where((school) => school.status.apiValue == status).toList();
    }

    if (category != null) {
      rows = rows.where((school) => school.category.apiValue == category).toList();
    }

    return paginateFake(rows, page: page, perPage: perPage);
  }

  /// What the map calls to open a pin that is not on the list's page.
  int finds = 0;
  int? lastFound;
  Failure? failFindWith;

  @override
  Future<School> find(int schoolId) async {
    finds++;
    lastFound = schoolId;

    if (failFindWith != null) throw failFindWith!;

    return _schools.firstWhere((school) => school.id == schoolId);
  }

  @override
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
    lastCreateCategory = category;
    lastCreateTrialEndsOn = trialEndsOn;
    lastCreateSubdomain = subdomain;
    lastCreateAdmin = adminFirstName == null
        ? null
        : {'first_name': adminFirstName, 'last_name': adminLastName, 'email': adminEmail, 'password': adminPassword};
    if (failCreateWith != null) throw failCreateWith!;

    final school = School(
      id: _schools.length + 1,
      name: name,
      registrationNumber: registrationNumber,
      email: email,
      phone: phone,
      address: address,
      city: city,
      state: state,
      country: country,
      postalCode: postalCode,
      currencyCode: currencyCode,
      timezone: timezone,
      latitude: latitude,
      longitude: longitude,
      logoUrl: null,
      status: SchoolStatus.active,
      category: category,
      subdomain: parentSchoolId == null ? subdomain ?? _stem(name) : null,
    );
    _schools.add(school);
    return school;
  }

  BillingCycle? lastUpdateBillingCycle;

  @override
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
    bool changeParent = false,
    int? parentSchoolId,
    SchoolCategory? category,
    DateTime? trialEndsOn,
    bool setBillingCycle = false,
    BillingCycle? billingCycle,
    String? subdomain,
  }) async {
    lastUpdateCategory = category;
    lastUpdateSubdomain = subdomain;
    lastUpdateBillingCycle = setBillingCycle ? billingCycle : lastUpdateBillingCycle;
    if (failUpdateWith != null) throw failUpdateWith!;

    final index = _schools.indexWhere((s) => s.id == schoolId);
    final existing = _schools[index];
    final updated = School(
      id: existing.id,
      name: name ?? existing.name,
      registrationNumber: registrationNumber,
      email: email ?? existing.email,
      phone: phone ?? existing.phone,
      address: address ?? existing.address,
      city: city ?? existing.city,
      state: state ?? existing.state,
      country: country ?? existing.country,
      postalCode: postalCode ?? existing.postalCode,
      currencyCode: currencyCode ?? existing.currencyCode,
      timezone: timezone ?? existing.timezone,
      latitude: latitude ?? existing.latitude,
      longitude: longitude ?? existing.longitude,
      logoUrl: existing.logoUrl,
      status: existing.status,
      category: category ?? existing.category,
      subdomain: subdomain == null
          ? existing.subdomain
          : (subdomain.isEmpty ? _stem(name ?? existing.name) : subdomain),
    );
    _schools[index] = updated;
    return updated;
  }

  /// What the last create and update sent as the address; null when left out.
  String? lastCreateSubdomain;
  String? lastUpdateSubdomain;

  /// Addresses the fake server says another school has.
  Set<String> takenSubdomains = {};
  Failure? failCheckWith;

  /// Each school's set-up as the server would answer it; a school not here is
  /// ready with every step done.
  final Map<int, SchoolProvisioning> provisioningOf = {};
  Failure? failProvisioningWith;
  Failure? failRetryWith;

  /// Gates a retry so a test can see the button while it is busy.
  Completer<void>? retryGate;
  final List<int> retriedSchools = [];

  static const readySetUp = SchoolProvisioning(
    status: SchoolProvisioning.ready,
    steps: [
      ProvisioningStep(step: 'address', label: 'School address', status: 'done', detail: 'abc.school365ai.com'),
      ProvisioningStep(step: 'database', label: 'Database', status: 'skipped'),
      ProvisioningStep(step: 'first_admin', label: 'First School Admin', status: 'done', detail: 'ada@abc.test'),
    ],
  );

  @override
  Future<SchoolProvisioning> provisioning(int schoolId) async {
    if (failProvisioningWith != null) throw failProvisioningWith!;
    return provisioningOf[schoolId] ?? readySetUp;
  }

  @override
  Future<SchoolProvisioning> retryProvisioning(int schoolId) async {
    retriedSchools.add(schoolId);
    await retryGate?.future;
    if (failRetryWith != null) throw failRetryWith!;
    final setUp = provisioningOf[schoolId] = const SchoolProvisioning(
      status: SchoolProvisioning.inProgress,
      steps: [
        ProvisioningStep(step: 'address', label: 'School address', status: 'done'),
        ProvisioningStep(step: 'database', label: 'Database', status: 'skipped'),
        ProvisioningStep(step: 'first_admin', label: 'First School Admin', status: 'pending'),
      ],
    );
    return setUp;
  }

  /// Every address check asked, as (subdomain, name, schoolId).
  final List<(String?, String?, int?)> subdomainChecks = [];

  @override
  Future<SubdomainCheck> checkSubdomain({String? subdomain, String? name, int? schoolId}) async {
    subdomainChecks.add((subdomain, name, schoolId));
    if (failCheckWith != null) throw failCheckWith!;

    var address = subdomain ?? _stem(name ?? '');
    if (subdomain == null) {
      var number = 1;
      final stem = address;
      while (takenSubdomains.contains(address)) {
        address = '$stem-${++number}';
      }
    }

    final taken = takenSubdomains.contains(address);

    return SubdomainCheck(
      subdomain: address,
      available: !taken,
      message: taken ? '"$address.school365ai.com" is already used by another school.' : null,
      portalUrl: taken ? null : 'https://$address.school365ai.com',
    );
  }

  /// The server's rule, near enough for a fake: words joined by hyphens.
  static String _stem(String name) =>
      name.toLowerCase().replaceAll("'", '').replaceAll(RegExp(r'[^a-z0-9]+'), '-').replaceAll(RegExp(r'^-|-$'), '');

  @override
  Future<School> setActive(int schoolId, bool active) async {
    final index = _schools.indexWhere((s) => s.id == schoolId);
    final updated = _schools[index].copyWith(status: active ? SchoolStatus.active : SchoolStatus.inactive);
    _schools[index] = updated;
    return updated;
  }
}
