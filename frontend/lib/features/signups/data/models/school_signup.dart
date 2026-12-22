import '../../../../core/utils/date_format.dart';

/// Where a website sign-up stands (docs/multi-tenant.md, "Website sign-up").
enum SignupStatus {
  emailUnverified('email_unverified', 'Email not confirmed'),
  awaitingApproval('awaiting_approval', 'Awaiting approval'),
  approved('approved', 'Approved'),
  rejected('rejected', 'Rejected');

  const SignupStatus(this.apiValue, this.label);

  final String apiValue;
  final String label;

  static SignupStatus fromApi(String value) =>
      values.firstWhere((status) => status.apiValue == value, orElse: () => SignupStatus.awaitingApproval);
}

/// A school that signed itself up on the website, as the Super Admin sees it.
class SchoolSignup {
  const SchoolSignup({
    required this.id,
    required this.schoolName,
    required this.firstName,
    required this.lastName,
    required this.email,
    required this.phone,
    required this.address,
    required this.city,
    required this.state,
    required this.postalCode,
    required this.country,
    required this.currencyCode,
    required this.timezone,
    required this.status,
    this.createdAt,
    this.verifiedAt,
    this.reviewedAt,
    this.reviewedBy,
    this.rejectionReason,
    this.schoolId,
    this.schoolSubdomain,
  });

  factory SchoolSignup.fromJson(Map<String, dynamic> json) {
    DateTime? moment(String key) {
      final value = json[key] as String?;
      return value == null ? null : DateTime.tryParse(value)?.toLocal();
    }

    final school = json['school'] as Map<String, dynamic>?;
    final reviewer = json['reviewed_by'] as Map<String, dynamic>?;

    return SchoolSignup(
      id: json['id'] as int,
      schoolName: json['school_name'] as String,
      firstName: json['first_name'] as String,
      lastName: json['last_name'] as String,
      email: json['email'] as String,
      phone: json['phone'] as String,
      address: json['address'] as String,
      city: json['city'] as String,
      state: json['state'] as String,
      postalCode: json['postal_code'] as String,
      country: json['country'] as String,
      currencyCode: json['currency_code'] as String,
      timezone: json['timezone'] as String,
      status: SignupStatus.fromApi(json['status'] as String),
      createdAt: moment('created_at'),
      verifiedAt: moment('verified_at'),
      reviewedAt: moment('reviewed_at'),
      reviewedBy: reviewer?['name'] as String?,
      rejectionReason: json['rejection_reason'] as String?,
      schoolId: school?['id'] as int?,
      schoolSubdomain: school?['subdomain'] as String?,
    );
  }

  final int id;
  final String schoolName;
  final String firstName;
  final String lastName;
  final String email;
  final String phone;
  final String address;
  final String city;
  final String state;
  final String postalCode;
  final String country;
  final String currencyCode;
  final String timezone;
  final SignupStatus status;
  final DateTime? createdAt;
  final DateTime? verifiedAt;
  final DateTime? reviewedAt;
  final String? reviewedBy;
  final String? rejectionReason;

  /// The school approving it created.
  final int? schoolId;
  final String? schoolSubdomain;

  String get contactName => '$firstName $lastName'.trim();
  String get location => [city, state, country].where((part) => part.isNotEmpty).join(', ');
  String get received => createdAt == null ? '-' : formatDateTime(createdAt!);
  bool get isAwaitingApproval => status == SignupStatus.awaitingApproval;
}

/// Whose sign-up an emailed link belongs to.
class SignupLink {
  const SignupLink({required this.schoolName, required this.firstName, required this.email});

  factory SignupLink.fromJson(Map<String, dynamic> json) => SignupLink(
    schoolName: json['school_name'] as String,
    firstName: json['first_name'] as String,
    email: json['email'] as String,
  );

  final String schoolName;
  final String firstName;
  final String email;
}
