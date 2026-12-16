import 'package:edutrack_app/core/errors/failure.dart';
import 'package:edutrack_app/core/models/user_role.dart';
import 'package:edutrack_app/core/network/paginated_response.dart';
import 'package:edutrack_app/features/staff/data/models/staff_profile.dart';
import 'package:edutrack_app/features/staff/data/staff_repository.dart';
import 'package:edutrack_app/features/users/data/models/app_user.dart';

import 'fake_pagination.dart';

class FakeStaffRepository implements StaffRepository {
  FakeStaffRepository({List<StaffProfile>? staff, this.failCreateWith, this.failUpdateWith, this.failListPageWith})
    : _staff = staff ?? [];

  final List<StaffProfile> _staff;
  Failure? failCreateWith;
  Failure? failUpdateWith;
  Failure? failListPageWith;

  /// What the last create sent, so a test can check an attendant went
  /// without an email or password.
  Map<String, Object?>? lastCreate;

  List<StaffProfile> _filtered({
    int? schoolId,
    int? departmentId,
    UserRole? role,
    List<UserRole>? roles,
    String? search,
  }) {
    final query = search?.trim().toLowerCase();
    return _staff
        .where((s) => schoolId == null || s.schoolId == schoolId)
        .where((s) => departmentId == null || s.departmentId == departmentId)
        .where((s) => role == null || s.role == role)
        .where((s) => roles == null || roles.contains(s.role))
        .where((s) => query == null || query.isEmpty || s.name.toLowerCase().contains(query))
        .toList();
  }

  @override
  Future<List<StaffProfile>> list({int? schoolId, int? departmentId, UserRole? role, String? search}) async {
    return List.unmodifiable(_filtered(schoolId: schoolId, departmentId: departmentId, role: role, search: search));
  }

  @override
  Future<PaginatedResponse<StaffProfile>> listPage({
    int? schoolId,
    int? departmentId,
    UserRole? role,
    List<UserRole>? roles,
    String? search,
    required int page,
    required int perPage,
  }) async {
    if (failListPageWith != null) throw failListPageWith!;
    return paginateFake(
      _filtered(schoolId: schoolId, departmentId: departmentId, role: role, roles: roles, search: search),
      page: page,
      perPage: perPage,
    );
  }

  @override
  Future<List<StaffProfile>> activeAttendants({int? schoolId}) async {
    if (failListPageWith != null) throw failListPageWith!;
    return _filtered(
      schoolId: schoolId,
      role: UserRole.busAttendant,
    ).where((s) => s.status == UserStatus.active).toList();
  }

  @override
  Future<StaffProfile> create({
    required String firstName,
    required String lastName,
    String? email,
    String? mobile,
    String? password,
    required UserRole role,
    int? schoolId,
    required String employeeId,
    String? biometricUserId,
    int? departmentId,
    String? designation,
    required DateTime joiningDate,
    String? address,
    String? licenceNumber,
    DateTime? licenceExpiry,
  }) async {
    lastCreate = {
      'email': email,
      'mobile': mobile,
      'password': password,
      'role': role,
      'licence_number': licenceNumber,
      'licence_expiry': licenceExpiry,
    };
    if (failCreateWith != null) throw failCreateWith!;

    final profile = StaffProfile(
      id: _staff.length + 1,
      userId: _staff.length + 1,
      employeeId: employeeId,
      // Blank is nobody, the way the server normalises it.
      biometricUserId: (biometricUserId ?? '').isEmpty ? null : biometricUserId,
      firstName: firstName,
      lastName: lastName,
      name: '$firstName $lastName',
      // As the server does: an attendant without an address gets a
      // placeholder that nobody may be shown.
      email: email ?? 'attendant-${_staff.length + 1}@no-email.invalid',
      hasEmail: email != null,
      mobile: mobile,
      role: role,
      status: UserStatus.active,
      schoolId: schoolId ?? 1,
      schoolName: 'Test School',
      departmentId: departmentId,
      departmentName: departmentId != null ? 'Test Department' : null,
      designation: designation,
      joiningDate: joiningDate,
      address: address,
      classTeacherOf: const [],
      driverId: role == UserRole.driver ? _staff.length + 1 : null,
      licenceNumber: role == UserRole.driver ? licenceNumber : null,
    );
    _staff.add(profile);
    return profile;
  }

  /// What the last update sent, so a test can check a licence went along.
  Map<String, Object?>? lastUpdate;

  /// Set to make [get] fail.
  Failure? failGetWith;

  @override
  Future<StaffProfile> get(int staffProfileId) async {
    if (failGetWith != null) throw failGetWith!;
    return _staff.firstWhere(
      (profile) => profile.id == staffProfileId,
      orElse: () => throw const Failure(code: 'NOT_FOUND', message: 'Staff member not found.'),
    );
  }

  @override
  Future<StaffProfile> update(
    int staffProfileId, {
    String? employeeId,
    int? departmentId,
    String? designation,
    DateTime? joiningDate,
    String? address,
    bool licenceGiven = false,
    String? licenceNumber,
    DateTime? licenceExpiry,
  }) async {
    lastUpdate = {'licence_given': licenceGiven, 'licence_number': licenceNumber, 'licence_expiry': licenceExpiry};
    if (failUpdateWith != null) throw failUpdateWith!;
    final index = _staff.indexWhere((s) => s.id == staffProfileId);
    final updated = _staff[index].copyWith(
      designation: designation,
      departmentId: departmentId,
      licenceNumber: licenceGiven ? licenceNumber : null,
    );
    _staff[index] = updated;
    return updated;
  }
}
