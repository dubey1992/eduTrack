import '../../../../core/config/env.dart';
import '../../../../core/utils/date_format.dart';
import '../../../schools/data/models/school.dart';

/// How far a school's set-up got (docs/multi-tenant.md, T3).
enum TenantSetup {
  ready('ready', 'Ready'),
  inProgress('in_progress', 'Setting up'),
  failed('failed', 'Needs attention');

  const TenantSetup(this.apiValue, this.label);

  final String apiValue;
  final String label;

  static TenantSetup fromApi(String? value) =>
      values.firstWhere((setup) => setup.apiValue == value, orElse: () => TenantSetup.inProgress);
}

/// One school address on the Super Admin's Tenants list (docs/multi-tenant.md,
/// T4): a standalone school or a group with its branches counted in. Figures
/// only - never the school's own records.
class Tenant {
  const Tenant({
    required this.id,
    required this.name,
    required this.subdomain,
    required this.city,
    required this.country,
    required this.isActive,
    required this.category,
    required this.setup,
    required this.branches,
    required this.students,
    required this.staff,
    required this.database,
    this.trialDaysLeft,
    this.trialEndsLabel,
    this.lastSignInAt,
    this.createdAt,
  });

  factory Tenant.fromJson(Map<String, dynamic> json) {
    DateTime? moment(String key) {
      final value = json[key] as String?;
      return value == null ? null : DateTime.tryParse(value)?.toLocal();
    }

    return Tenant(
      id: json['id'] as int,
      name: json['name'] as String,
      subdomain: json['subdomain'] as String?,
      city: json['city'] as String? ?? '',
      country: json['country'] as String? ?? '',
      isActive: json['status'] == 'active',
      category: SchoolCategory.fromApiValue(json['category'] as String?),
      setup: TenantSetup.fromApi(json['setup'] as String?),
      branches: json['branches'] as int? ?? 0,
      students: json['students'] as int? ?? 0,
      staff: json['staff'] as int? ?? 0,
      database: json['database'] as String? ?? 'shared',
      trialDaysLeft: json['trial_days_left'] as int?,
      trialEndsLabel: json['trial_ends_label'] as String?,
      lastSignInAt: moment('last_sign_in_at'),
      createdAt: moment('created_at'),
    );
  }

  final int id;
  final String name;
  final String? subdomain;
  final String city;
  final String country;
  final bool isActive;
  final SchoolCategory category;
  final TenantSetup setup;
  final int branches;
  final int students;
  final int staff;
  final String database;
  final int? trialDaysLeft;
  final String? trialEndsLabel;
  final DateTime? lastSignInAt;
  final DateTime? createdAt;

  String get address => subdomain == null ? '-' : '$subdomain.${Env.tenantBaseDomain}';

  String get location => [city, country].where((part) => part.isNotEmpty).join(', ');

  String get lastSignIn => lastSignInAt == null ? 'Never' : formatDateTime(lastSignInAt!);

  /// Until each school has its own database (T5), every school is in the
  /// shared one and is backed up with it.
  String get databaseLabel => database == 'shared' ? 'Shared database' : database;

  /// "Trial ends in 5 days", "Trial ends today", "Trial ended 09/01/2026".
  String? get trialNote {
    final days = trialDaysLeft;
    if (category != SchoolCategory.trial || days == null) return null;
    if (days < 0) return 'Trial ended $trialEndsLabel';
    if (days == 0) return 'Trial ends today';
    return 'Trial ends in $days day${days == 1 ? '' : 's'}';
  }

  Tenant withActive(bool active) => Tenant(
    id: id,
    name: name,
    subdomain: subdomain,
    city: city,
    country: country,
    isActive: active,
    category: category,
    setup: setup,
    branches: branches,
    students: students,
    staff: staff,
    database: database,
    trialDaysLeft: trialDaysLeft,
    trialEndsLabel: trialEndsLabel,
    lastSignInAt: lastSignInAt,
    createdAt: createdAt,
  );
}
