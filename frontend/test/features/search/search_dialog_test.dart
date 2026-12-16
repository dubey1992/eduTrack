import 'package:edutrack_app/core/errors/failure.dart';
import 'package:edutrack_app/core/models/module_access.dart';
import 'package:edutrack_app/core/models/user_role.dart';
import 'package:edutrack_app/core/network/dio_client.dart';
import 'package:edutrack_app/core/routing/app_nav.dart';
import 'package:edutrack_app/core/storage/key_value_store.dart';
import 'package:edutrack_app/core/theme/app_theme.dart';
import 'package:edutrack_app/core/widgets/app_shell.dart';
import 'package:edutrack_app/features/auth/data/auth_repository.dart';
import 'package:edutrack_app/features/auth/data/models/authenticated_user.dart';
import 'package:edutrack_app/features/search/application/app_search.dart';
import 'package:edutrack_app/features/search/presentation/search_dialog.dart';
import 'package:edutrack_app/features/setup_guide/data/setup_guide_repository.dart';
import 'package:edutrack_app/features/staff/data/models/staff_profile.dart';
import 'package:edutrack_app/features/staff/data/staff_repository.dart';
import 'package:edutrack_app/features/students/data/models/student.dart';
import 'package:edutrack_app/features/students/data/student_repository.dart';
import 'package:edutrack_app/features/users/data/models/app_user.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

import '../../support/fake_auth_repository.dart';
import '../../support/fake_photo_dio.dart';
import '../../support/fake_setup_guide_repository.dart';
import '../../support/fake_staff_repository.dart';
import '../../support/fake_student_repository.dart';
import '../../support/in_memory_key_value_store.dart';
import '../../support/session_users.dart';

const _arjun = Student(
  id: 12,
  schoolId: 1,
  schoolName: 'Sunrise Public School',
  classSectionId: 1,
  classSectionName: 'Grade 8 A',
  admissionNumber: 'STU-0042',
  firstName: 'Arjun',
  lastName: 'Kumar',
  name: 'Arjun Kumar',
  rollNumber: '12',
  guardianName: 'Raj Kumar',
  guardianMobile: '9876543210',
  address: null,
  status: StudentStatus.active,
);

final _priya = StaffProfile(
  id: 4,
  userId: 20,
  employeeId: 'TCH-004',
  firstName: 'Priya',
  lastName: 'Sharma',
  name: 'Priya Sharma',
  email: 'priya@example.com',
  mobile: null,
  role: UserRole.teacher,
  status: UserStatus.active,
  schoolId: 1,
  schoolName: 'Sunrise Public School',
  departmentId: null,
  departmentName: null,
  designation: null,
  joiningDate: DateTime(2024, 6, 1),
  address: null,
  classTeacherOf: const [],
);

/// Search / Ctrl+K (docs/navigation-tabs.md).
void main() {
  group('matching screens', () {
    final admin = sessionUser(UserRole.schoolAdmin);
    final teacher = sessionUser(UserRole.teacher);
    List<String> paths(String query, AuthenticatedUser user) => [
      for (final hit in matchScreens(query, AppNav.groupsFor(user), (item) => item.allows(user))) hit.item.path,
    ];

    test("finds a screen by its name, whichever area it is in", () {
      expect(paths('receipts', admin), contains('/fee-receipts'));
      expect(paths('LEAVE', admin), contains('/leaves'));
    });

    test('every word must match', () {
      expect(paths('staff attendance', admin), contains('/staff-attendance'));
      expect(paths('staff attendance', admin), isNot(contains('/attendance')));
    });

    test('a screen the menu would not offer is never found', () {
      expect(paths('receipts', teacher), isEmpty);
      expect(paths('audit', teacher), isEmpty);
    });

    test('nothing typed finds nothing', () {
      expect(paths('   ', admin), isEmpty);
    });
  });

  group('the search box', () {
    late FakeStudentRepository students;
    late FakeStaffRepository staff;
    late String? landedOn;

    setUp(() {
      students = FakeStudentRepository(students: [_arjun]);
      staff = FakeStaffRepository(staff: [_priya]);
      landedOn = null;
    });

    Future<void> pump(WidgetTester tester, AuthenticatedUser user) async {
      tester.view.physicalSize = const Size(1280, 900);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      Widget landing(GoRouterState state) {
        landedOn = state.uri.toString();
        return const Scaffold(body: Text('landed'));
      }

      final router = GoRouter(
        initialLocation: '/start',
        routes: [
          GoRoute(
            path: '/start',
            builder: (context, state) => Scaffold(
              body: Builder(
                builder: (context) =>
                    TextButton(onPressed: () => showAppSearch(context), child: const Text('open search')),
              ),
            ),
          ),
          GoRoute(path: '/students/:id', builder: (context, state) => landing(state)),
          GoRoute(path: '/staff/:id', builder: (context, state) => landing(state)),
          for (final item in AppNav.allItems) GoRoute(path: item.path, builder: (context, state) => landing(state)),
        ],
      );
      addTearDown(router.dispose);

      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            studentRepositoryProvider.overrideWithValue(students),
            staffRepositoryProvider.overrideWithValue(staff),
            setupGuideRepositoryProvider.overrideWithValue(FakeSetupGuideRepository()),
            dioClientProvider.overrideWithValue(fakePhotoDio()),
            authRepositoryProvider.overrideWithValue(FakeAuthRepository(sessionOnRestore: user)),
          ],
          child: MaterialApp.router(theme: AppTheme.light(), routerConfig: router),
        ),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.text('open search'));
      await tester.pumpAndSettle();
    }

    Future<void> type(WidgetTester tester, String text) async {
      await tester.enterText(find.byKey(const Key('search-field')), text);
      await tester.pump(SearchDialog.debounce);
      await tester.pumpAndSettle();
    }

    testWidgets('finds a student and opens their record', (tester) async {
      await pump(tester, sessionUser(UserRole.schoolAdmin));
      await type(tester, 'arjun');

      expect(find.text('STU-0042 · Grade 8 A'), findsOneWidget);
      await tester.tap(find.byKey(const Key('search-student-12')));
      await tester.pumpAndSettle();

      expect(landedOn, '/students/12');
      expect(find.byKey(const Key('search-dialog')), findsNothing);
    });

    testWidgets('finds a member of staff and opens their record', (tester) async {
      await pump(tester, sessionUser(UserRole.schoolAdmin));
      await type(tester, 'priya');
      await tester.tap(find.byKey(const Key('search-staff-4')));
      await tester.pumpAndSettle();

      expect(landedOn, '/staff/4');
    });

    testWidgets('a screen opens by its address; Enter opens the first result', (tester) async {
      await pump(tester, sessionUser(UserRole.schoolAdmin));
      await type(tester, 'receipts');
      expect(find.byKey(const Key('search-screen-/fee-receipts')), findsOneWidget);

      await tester.testTextInput.receiveAction(TextInputAction.search);
      await tester.pumpAndSettle();

      expect(landedOn, '/fee-receipts');
    });

    testWidgets('with Students switched off, no student is searched or shown', (tester) async {
      await pump(tester, sessionUser(UserRole.schoolAdmin, modules: {AppModules.students: false}));
      await type(tester, 'arjun');

      expect(students.searchCalls, isEmpty);
      expect(find.byKey(const Key('search-student-12')), findsNothing);
    });

    testWidgets('one letter searches screens only, and says so', (tester) async {
      await pump(tester, sessionUser(UserRole.schoolAdmin));
      await type(tester, 'a');

      expect(students.searchCalls, isEmpty);
      expect(find.text('Type one more letter to search people too.'), findsOneWidget);
    });

    testWidgets('typing fast sends one search, not one per letter', (tester) async {
      await pump(tester, sessionUser(UserRole.schoolAdmin));
      for (final text in ['ar', 'arj', 'arju', 'arjun']) {
        await tester.enterText(find.byKey(const Key('search-field')), text);
        await tester.pump(const Duration(milliseconds: 50));
      }
      await tester.pump(SearchDialog.debounce);
      await tester.pumpAndSettle();

      expect(students.searchCalls, ['arjun']);
    });

    testWidgets('students that will not load still leave the staff, with the reason', (tester) async {
      students.failListWith = const Failure(code: 'NETWORK_ERROR', message: 'Could not reach the server.');
      await pump(tester, sessionUser(UserRole.schoolAdmin));
      await type(tester, 'ri');

      expect(find.byKey(const Key('search-staff-4')), findsOneWidget);
      expect(find.text('Some people could not be searched: Could not reach the server.'), findsOneWidget);
    });

    testWidgets('nothing found says so', (tester) async {
      await pump(tester, sessionUser(UserRole.schoolAdmin));
      await type(tester, 'zzqx');

      expect(find.byKey(const Key('search-nothing')), findsOneWidget);
    });
  });

  group('opening it', () {
    Future<void> pumpShell(WidgetTester tester, {Size size = const Size(1400, 1000)}) async {
      tester.view.physicalSize = size;
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            authRepositoryProvider.overrideWithValue(
              FakeAuthRepository(sessionOnRestore: sessionUser(UserRole.teacher, name: 'Asha Rao')),
            ),
            keyValueStoreProvider.overrideWithValue(InMemoryKeyValueStore()),
            dioClientProvider.overrideWithValue(fakePhotoDio()),
          ],
          child: MaterialApp.router(
            theme: AppTheme.light(),
            routerConfig: GoRouter(
              initialLocation: '/dashboard',
              routes: [
                ShellRoute(
                  builder: (context, state, child) => AppShell(child: child),
                  routes: [GoRoute(path: '/dashboard', builder: (context, state) => const Text('The page behind'))],
                ),
              ],
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
    }

    testWidgets('Ctrl + K opens it from any page, wherever the focus is', (tester) async {
      await pumpShell(tester);
      FocusManager.instance.primaryFocus?.unfocus();

      await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
      await tester.sendKeyEvent(LogicalKeyboardKey.keyK);
      await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('search-dialog')), findsOneWidget);
    });

    testWidgets('the search button in the top bar opens it, on a computer and on a phone', (tester) async {
      await pumpShell(tester);
      await tester.tap(find.byKey(const Key('header-search')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('search-dialog')), findsOneWidget);

      await pumpShell(tester, size: const Size(400, 860));
      await tester.tap(find.byKey(const Key('header-search')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('search-dialog')), findsOneWidget);
    });
  });
}
