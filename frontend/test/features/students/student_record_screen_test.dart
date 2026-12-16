import 'package:edutrack_app/core/errors/failure.dart';
import 'package:edutrack_app/core/models/module_access.dart';
import 'package:edutrack_app/core/models/user_role.dart';
import 'package:edutrack_app/core/network/dio_client.dart';
import 'package:edutrack_app/core/theme/app_theme.dart';
import 'package:edutrack_app/features/attendance/data/attendance_repository.dart';
import 'package:edutrack_app/features/attendance/data/models/attendance_record.dart';
import 'package:edutrack_app/features/attendance/data/models/attendance_status.dart';
import 'package:edutrack_app/features/auth/data/auth_repository.dart';
import 'package:edutrack_app/features/auth/data/models/authenticated_user.dart';
import 'package:edutrack_app/features/students/data/models/student.dart';
import 'package:edutrack_app/features/students/data/models/student_enrollment.dart';
import 'package:edutrack_app/features/students/data/student_repository.dart';
import 'package:edutrack_app/features/students/presentation/student_record_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

import '../../support/fake_attendance_repository.dart';
import '../../support/fake_auth_repository.dart';
import '../../support/fake_photo_dio.dart';
import '../../support/fake_student_repository.dart';
import '../../support/session_users.dart';

const _student = Student(
  id: 7,
  schoolId: 1,
  schoolName: 'Test School',
  classSectionId: 3,
  classSectionName: 'Grade 7 A',
  admissionNumber: 'ADM-1',
  firstName: 'Aarav',
  lastName: 'Shah',
  name: 'Aarav Shah',
  rollNumber: '4',
  guardianName: 'Neha Shah',
  guardianMobile: '9876543210',
  address: '12 Park Road',
  status: StudentStatus.active,
  transport: StudentTransport(
    routeId: 1,
    routeName: 'Green Park',
    routeLabel: 'Bus 04 - Green Park',
    vehicleName: 'Bus 04',
    stopId: 2,
    stopName: 'Main Gate',
  ),
);

AttendanceRecord _mark(int id, String date, AttendanceStatus status) => AttendanceRecord(
  id: id,
  classSectionId: 3,
  classSectionName: 'Grade 7 A',
  studentId: 7,
  studentName: 'Aarav Shah',
  attendanceDate: date,
  status: status,
  remarks: null,
  markedByName: 'Teacher',
);

/// A student's record in tabs (docs/navigation-tabs.md, N3).
void main() {
  late FakeStudentRepository students;
  late FakeAttendanceRepository attendance;

  setUp(() {
    students = FakeStudentRepository(
      students: [_student],
      enrollments: const [
        StudentEnrollment(
          id: 1,
          academicYearId: 1,
          academicYearName: '2026-27',
          className: 'Grade 7',
          sectionName: 'A',
          rollNumber: '4',
          status: EnrollmentStatus.studying,
        ),
      ],
    );
    attendance = FakeAttendanceRepository(
      records: [
        _mark(1, '2026-12-15', AttendanceStatus.present),
        _mark(2, '2026-12-14', AttendanceStatus.absent),
        _mark(3, '2026-12-11', AttendanceStatus.present),
      ],
    );
  });

  Future<void> pump(WidgetTester tester, AuthenticatedUser user, {String at = '/students/7'}) async {
    tester.view.physicalSize = const Size(1280, 900);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    final router = GoRouter(
      initialLocation: at,
      routes: [
        GoRoute(
          path: '/students',
          builder: (context, state) => const Scaffold(body: Text('the list')),
        ),
        GoRoute(
          path: '/students/:id',
          builder: (context, state) => Scaffold(
            body: StudentRecordScreen(
              studentId: int.parse(state.pathParameters['id']!),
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
          studentRepositoryProvider.overrideWithValue(students),
          attendanceRepositoryProvider.overrideWithValue(attendance),
          dioClientProvider.overrideWithValue(fakePhotoDio()),
          authRepositoryProvider.overrideWithValue(FakeAuthRepository(sessionOnRestore: user)),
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

  group('which tabs', () {
    testWidgets('a School Admin sees every part of the record, and may edit it', (tester) async {
      await pump(tester, sessionUser(UserRole.schoolAdmin));

      expect(tabs(tester), ['Profile', 'Attendance', 'Results', 'Fees', 'Class History']);
      expect(find.byKey(const Key('student-record-edit')), findsOneWidget);
      expect(find.byKey(const Key('student-record-guardians')), findsOneWidget);
    });

    testWidgets('a teacher sees no Fees tab and cannot edit, as on the list', (tester) async {
      await pump(tester, sessionUser(UserRole.teacher));

      expect(tabs(tester), isNot(contains('Fees')));
      expect(tabs(tester), containsAll(['Profile', 'Attendance', 'Class History']));
      expect(find.byKey(const Key('student-record-edit')), findsNothing);
      expect(find.byKey(const Key('student-record-guardians')), findsNothing);
    });

    testWidgets('class tests switched off: no Results tab', (tester) async {
      await pump(tester, sessionUser(UserRole.schoolAdmin, modules: {AppModules.assessments: false}));

      expect(tabs(tester), isNot(contains('Results')));
    });

    testWidgets('the address can open a tab directly; an unknown one opens Profile', (tester) async {
      await pump(tester, sessionUser(UserRole.schoolAdmin), at: '/students/7?tab=history');
      expect(find.text('Grade 7 A'), findsWidgets);
      expect(find.text('2026-27 · Roll 4'), findsOneWidget);

      await pump(tester, sessionUser(UserRole.schoolAdmin), at: '/students/7?tab=nonsense');
      expect(find.byKey(const Key('student-profile')), findsOneWidget);
    });
  });

  testWidgets('Profile shows what the school recorded, the bus included', (tester) async {
    await pump(tester, sessionUser(UserRole.schoolAdmin));

    expect(find.byKey(const Key('student-record-name')), findsOneWidget);
    expect(find.text('ADM-1 · Grade 7 A'), findsOneWidget);
    expect(find.text('Neha Shah'), findsOneWidget);
    expect(find.text('Bus 04 - Green Park · Main Gate'), findsOneWidget);
    expect(find.text('12 Park Road'), findsOneWidget);
  });

  testWidgets('Attendance totals the marks and lists them day by day', (tester) async {
    await pump(tester, sessionUser(UserRole.schoolAdmin));
    await tester.tap(find.byKey(const Key('student-tab-attendance')));
    await tester.pumpAndSettle();

    expect(find.text('Last 90 days: 2 present, 1 absent, 0 on leave'), findsOneWidget);
    expect(find.text('12/14/2026'), findsOneWidget);
  });

  testWidgets('a student the server will not show is an error with a retry, not a blank page', (tester) async {
    students = FakeStudentRepository(
      students: [_student],
      failWith: {'get': const Failure(code: 'FORBIDDEN', message: 'You may not see this student.')},
    );
    await pump(tester, sessionUser(UserRole.teacher));

    expect(find.text('You may not see this student.'), findsOneWidget);
    expect(find.text('Retry'), findsOneWidget);
  });

  testWidgets('back goes to the list', (tester) async {
    await pump(tester, sessionUser(UserRole.schoolAdmin));
    await tester.tap(find.byKey(const Key('student-record-back')));
    await tester.pumpAndSettle();

    expect(find.text('the list'), findsOneWidget);
  });
}
