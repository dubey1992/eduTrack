/// Mirrors the backend's App\Enums\UserRole (backend CLAUDE.md rule 11).
enum UserRole {
  superAdmin('SUPER_ADMIN', 'Super Admin'),

  /// Reads every branch in a school group and writes into whichever it
  /// names. Not a platform role - see docs/branches.md.
  groupAdmin('GROUP_ADMIN', 'Group Admin'),
  schoolAdmin('SCHOOL_ADMIN', 'School Admin'),
  hod('HOD', 'HOD'),
  teacher('TEACHER', 'Teacher'),
  staff('STAFF', 'Staff'),
  transportManager('TRANSPORT_MANAGER', 'Transport Manager'),

  /// Runs payroll for their own school; otherwise an ordinary employee.
  /// See docs/payroll.md.
  accountant('ACCOUNTANT', 'Accountant'),

  /// The person on the bus: runs the trips of the routes they are assigned
  /// to, from a phone, signing in with a mobile number and passcode on a
  /// registered device. See docs/maps.md.
  busAttendant('BUS_ATTENDANT', 'Bus Attendant'),

  /// Drives the bus. Bus crew like the attendant - same sign-in, same app -
  /// with a licence record kept beside the employment one
  /// (docs/driver-app.md, D10).
  driver('DRIVER', 'Driver'),

  /// Signs schools up for School365AI and earns commission on their
  /// maintenance payments. Belongs to no school; sees only the Agent Portal
  /// (docs/agents.md).
  agent('AGENT', 'Agent');

  const UserRole(this.apiValue, this.label);

  /// Works on the bus - driver or attendant - and signs in with a mobile
  /// number and a passcode on a registered phone, never a password. Every
  /// rule that used to ask "is a Bus Attendant" asks this instead.
  bool get isCrew => this == UserRole.busAttendant || this == UserRole.driver;

  final String apiValue;
  final String label;

  /// Whether a form has to ask which school is deliberately *not* here: a
  /// School Admin spans a group or a single school depending on the school
  /// they are in, which a role cannot know. See
  /// AuthenticatedUser.picksSchool.

  /// Administers schools' own affairs - their own school, and every branch in
  /// its group where there is one. Mirrors the backend's
  /// UserRole::administersSchool().
  bool get administersSchool => this == UserRole.schoolAdmin || this == UserRole.groupAdmin;

  static UserRole fromApiValue(String value) {
    return UserRole.values.firstWhere(
      (role) => role.apiValue == value,
      orElse: () => throw ArgumentError('Unknown role: $value'),
    );
  }
}
