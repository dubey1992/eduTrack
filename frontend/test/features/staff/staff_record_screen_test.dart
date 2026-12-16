import 'package:edutrack_app/core/errors/failure.dart';
import 'package:edutrack_app/core/models/user_role.dart';
import 'package:edutrack_app/core/network/dio_client.dart';
import 'package:edutrack_app/core/theme/app_theme.dart';
import 'package:edutrack_app/features/auth/data/auth_repository.dart';
import 'package:edutrack_app/features/auth/data/models/authenticated_user.dart';
import 'package:edutrack_app/features/staff/data/models/staff_profile.dart';
import 'package:edutrack_app/features/staff/data/staff_repository.dart';
import 'package:edutrack_app/features/staff/presentation/staff_record_screen.dart';
import 'package:edutrack_app/features/staff_attendance/data/models/staff_attendance_record.dart';
import 'package:edutrack_app/features/staff_attendance/data/models/staff_attendance_status.dart';
import 'package:edutrack_app/features/staff_attendance/data/staff_attendance_repository.dart';
import 'package:edutrack_app/features/staff_leave/data/models/leave_status.dart';
import 'package:edutrack_app/features/staff_leave/data/models/leave_type.dart';
import 'package:edutrack_app/features/staff_leave/data/models/staff_leave.dart';
import 'package:edutrack_app/features/staff_leave/data/staff_leave_repository.dart';
import 'package:edutrack_app/features/timetable/data/models/day_of_week.dart';
import 'package:edutrack_app/features/timetable/data/models/timetable_entry.dart';
import 'package:edutrack_app/features/timetable/data/timetable_repository.dart';
import 'package:edutrack_app/features/users/data/models/app_user.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

import '../../support/fake_auth_repository.dart';
import '../../support/fake_photo_dio.dart';
import '../../support/fake_staff_attendance_repository.dart';
import '../../support/fake_staff_leave_repository.dart';
import '../../support/fake_staff_repository.dart';
import '../../support/fake_timetable_repository.dart';
import '../../support/session_users.dart';

StaffProfile _member({int id = 4, int userId = 20, UserRole role = UserRole.teacher}) => StaffProfile(
  id: id,
  userId: userId,
  employeeId: 'TCH-004',
  firstName: 'Priya',
  lastName: 'Sharma',
  name: 'Priya Sharma',
  email: 'priya@example.com',
  mobile: '9876500000',
  role: role,
  status: UserStatus.active,
  schoolId: 1,
  schoolName: 'Sunrise Public School',
  departmentId: 2,
  departmentName: 'Mathematics',
  designation: 'Senior Teacher',
  joiningDate: DateTime(2024, 6, 1),
  address: null,
  classTeacherOf: const ['Grade 8 A'],
);

StaffLeave _leave(int id, int staffProfileId, LeaveStatus status) => StaffLeave(
  id: id,
  schoolId: 1,
  staffProfileId: staffProfileId,
  employeeId: 'TCH-004',
  staffName: 'Priya Sharma',
  departmentName: 'Mathematics',
  leaveType: LeaveType.medical,
  startDate: '2026-12-01',
  endDate: '2026-12-02',
  reason: 'Fever',
  status: status,
  appliedByName: 'Priya Sharma',
  reviewedByName: null,
  reviewRemarks: null,
);

/// A staff member's record in tabs (docs/navigation-tabs.md, N3).
void main() {
  late FakeStaffRepository staff;
  late FakeStaffLeaveRepository leave;

  setUp(() {
    staff = FakeStaffRepository(
      staff: [
        _member(),
        _member(id: 5, userId: 21, role: UserRole.staff),
      ],
    );
    leave = FakeStaffLeaveRepository(leaves: [_leave(1, 4, LeaveStatus.approved), _leave(2, 9, LeaveStatus.pending)]);
  });

  Future<void> pump(WidgetTester tester, AuthenticatedUser viewer, {String at = '/staff/4'}) async {
    tester.view.physicalSize = const Size(1280, 900);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    final router = GoRouter(
      initialLocation: at,
      routes: [
        GoRoute(
          path: '/staff',
          builder: (context, state) => const Scaffold(body: Text('the list')),
        ),
        GoRoute(
          path: '/staff/:id',
          builder: (context, state) => Scaffold(
            body: StaffRecordScreen(
              staffProfileId: int.parse(state.pathParameters['id']!),
              initialTab: state.uri.queryParameters['tab'],
            ),
          ),
        ),
      ],
    );
    addTearDown(router.dispose);

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          staffRepositoryProvider.overrideWithValue(staff),
          staffLeaveRepositoryProvider.overrideWithValue(leave),
          staffAttendanceRepositoryProvider.overrideWithValue(
            FakeStaffAttendanceRepository(
              records: const [
                StaffAttendanceRecord(
                  id: 1,
                  staffProfileId: 4,
                  employeeId: 'TCH-004',
                  staffName: 'Priya Sharma',
                  departmentName: 'Mathematics',
                  attendanceDate: '2026-12-15',
                  status: StaffAttendanceStatus.present,
                  checkIn: '08:02',
                  checkOut: '15:40',
                  workingHours: null,
                  remarks: null,
                  markedByName: null,
                ),
              ],
            ),
          ),
          timetableRepositoryProvider.overrideWithValue(
            FakeTimetableRepository(
              entries: const [
                TimetableEntry(
                  id: 1,
                  schoolId: 1,
                  classSectionId: 81,
                  classSectionName: 'Grade 8 A',
                  periodId: 1,
                  periodNumber: 1,
                  dayOfWeek: DayOfWeek.tuesday,
                  subjectId: 3,
                  subjectName: 'Mathematics',
                  teacherId: 20,
                  teacherName: 'Priya Sharma',
                  periodStartTime: '09:00',
                  periodEndTime: '09:45',
                ),
                TimetableEntry(
                  id: 2,
                  schoolId: 1,
                  classSectionId: 91,
                  classSectionName: 'Grade 9 A',
                  periodId: 2,
                  periodNumber: 2,
                  dayOfWeek: DayOfWeek.monday,
                  subjectId: 3,
                  subjectName: 'Mathematics',
                  teacherId: 20,
                  teacherName: 'Priya Sharma',
                  periodStartTime: '09:45',
                  periodEndTime: '10:30',
                ),
                TimetableEntry(
                  id: 3,
                  schoolId: 1,
                  classSectionId: 91,
                  classSectionName: 'Grade 9 A',
                  periodId: 3,
                  periodNumber: 3,
                  dayOfWeek: DayOfWeek.monday,
                  subjectId: 4,
                  subjectName: 'Science',
                  teacherId: 99,
                  teacherName: 'Someone else',
                ),
              ],
            ),
          ),
          dioClientProvider.overrideWithValue(fakePhotoDio()),
          authRepositoryProvider.overrideWithValue(FakeAuthRepository(sessionOnRestore: viewer)),
        ],
        child: MaterialApp.router(theme: AppTheme.light(), routerConfig: router),
      ),
    );
    await tester.pumpAndSettle();
  }

  List<String> tabs(WidgetTester tester) => [
    for (final tab in tester.widgetList<Tab>(find.descendant(of: find.byType(TabBar), matching: find.byType(Tab))))
      tab.text!,
  ];

  Future<void> open(WidgetTester tester, String key) async {
    await tester.tap(find.byKey(Key('staff-tab-$key')));
    await tester.pumpAndSettle();
  }

  group('which tabs', () {
    testWidgets("a School Admin sees a teacher's whole record and may edit it", (tester) async {
      await pump(tester, sessionUser(UserRole.schoolAdmin));

      expect(tabs(tester), ['Profile', 'Attendance', 'Leave', 'Timetable']);
      expect(find.byKey(const Key('staff-record-edit')), findsOneWidget);
    });

    testWidgets('someone who does not teach has no Timetable tab', (tester) async {
      await pump(tester, sessionUser(UserRole.schoolAdmin), at: '/staff/5');

      expect(tabs(tester), isNot(contains('Timetable')));
    });

    testWidgets('a teacher sees only what their own menu offers, and cannot edit', (tester) async {
      await pump(tester, sessionUser(UserRole.teacher));

      expect(tabs(tester), isNot(contains('Attendance')), reason: 'Staff Attendance is not on their menu');
      expect(find.byKey(const Key('staff-record-edit')), findsNothing);
    });

    testWidgets('the address can open a tab directly', (tester) async {
      await pump(tester, sessionUser(UserRole.schoolAdmin), at: '/staff/4?tab=leave');

      expect(find.byKey(const Key('staff-leave')), findsOneWidget);
    });
  });

  testWidgets('Profile shows their details', (tester) async {
    await pump(tester, sessionUser(UserRole.schoolAdmin));

    expect(find.text('TCH-004 · Senior Teacher'), findsOneWidget);
    expect(find.text('Grade 8 A'), findsOneWidget);
    expect(find.text('priya@example.com'), findsOneWidget);
  });

  testWidgets('Attendance totals the days and shows the check-in times', (tester) async {
    await pump(tester, sessionUser(UserRole.schoolAdmin));
    await open(tester, 'attendance');

    expect(find.text('Last 90 days: 1 present, 0 half days, 0 absent, 0 on leave'), findsOneWidget);
    expect(find.text('In 8:02 AM · Out 3:40 PM'), findsOneWidget);
  });

  testWidgets("Leave lists only this person's requests", (tester) async {
    await pump(tester, sessionUser(UserRole.schoolAdmin));
    await open(tester, 'leave');

    expect(leave.lastListStaffProfileId, 4);
    expect(find.text('Medical Leave · 12/01/2026 to 12/02/2026'), findsOneWidget);
    expect(find.text('Approved'), findsOneWidget);
    expect(find.text('Pending'), findsNothing);
  });

  testWidgets('Timetable lists their week in day order, nobody else\'s periods', (tester) async {
    await pump(tester, sessionUser(UserRole.schoolAdmin));
    await open(tester, 'timetable');

    expect(find.text('2 periods a week'), findsOneWidget);
    expect(find.text('Science · Grade 9 A'), findsNothing);
    final monday = tester.getTopLeft(find.text('Monday')).dy;
    final tuesday = tester.getTopLeft(find.text('Tuesday')).dy;
    expect(monday, lessThan(tuesday));
  });

  testWidgets('a record the server will not show is an error with a retry', (tester) async {
    staff.failGetWith = const Failure(code: 'FORBIDDEN', message: 'You may not see this person.');
    await pump(tester, sessionUser(UserRole.teacher));

    expect(find.text('You may not see this person.'), findsOneWidget);
    expect(find.text('Retry'), findsOneWidget);
  });

  testWidgets('back goes to the list', (tester) async {
    await pump(tester, sessionUser(UserRole.schoolAdmin));
    await tester.tap(find.byKey(const Key('staff-record-back')));
    await tester.pumpAndSettle();

    expect(find.text('the list'), findsOneWidget);
  });
}
