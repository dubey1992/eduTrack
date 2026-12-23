import 'dart:async';

import 'package:edutrack_app/core/network/school_address.dart';
import 'package:edutrack_app/features/site_pages/data/site_page_repository.dart';
import 'package:edutrack_app/features/site_pages/presentation/site_page_screen.dart';
import 'package:edutrack_app/core/errors/failure.dart';
import 'package:edutrack_app/core/models/user_role.dart';
import 'package:edutrack_app/core/network/dio_client.dart';
import 'package:edutrack_app/core/network/maintenance_notifier.dart';
import 'package:edutrack_app/core/routing/app_router.dart';
import 'package:edutrack_app/features/auth/data/auth_repository.dart';
import 'package:edutrack_app/features/dashboard/data/dashboard_repository.dart';
import 'package:edutrack_app/features/auth/data/models/authenticated_user.dart';
import 'package:edutrack_app/features/auth/presentation/attendant_login_screen.dart';
import 'package:edutrack_app/features/auth/presentation/login_screen.dart';
import 'package:edutrack_app/features/auth/presentation/reset_password_screen.dart';
import 'package:edutrack_app/features/classes/data/school_class_repository.dart';
import 'package:edutrack_app/features/students/data/student_repository.dart';
import 'package:edutrack_app/features/users/data/user_repository.dart';
import 'package:edutrack_app/main.dart';
import 'package:edutrack_app/core/widgets/splash_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

import '../../support/fake_auth_repository.dart';
import '../../support/fake_auth_token_storage.dart';
import '../../support/fake_site_page_repository.dart';
import '../../support/fake_school_class_repository.dart';
import '../../support/fake_student_repository.dart';
import '../../support/fake_dashboard_repository.dart';
import '../../support/fake_user_repository.dart';

const _superAdmin = AuthenticatedUser(
  id: 1,
  name: 'Super Admin',
  email: 'admin@example.com',
  role: UserRole.superAdmin,
);

const _teacher = AuthenticatedUser(id: 2, name: 'A Teacher', email: 'teacher@example.com', role: UserRole.teacher);

/// A maintenance notifier that is simply stuck down, with no Dio behind it.
class _DownForMaintenance extends MaintenanceNotifier {
  @override
  bool build() => true;

  @override
  Future<bool> recheck() async => false;
}

void main() {
  group('the route path set', () {
    /// appRoutePaths is what tells "sign in first" apart from "no such page",
    /// so a route added to the router and forgotten there would quietly 404.
    /// This walks the router's own configuration rather than trusting a list.
    test('names every route the router actually serves', () {
      final container = ProviderContainer(
        overrides: [
          // The school code is asked on phones (T7); its own tests are school_code_gate_test.
          asksForSchoolCodeProvider.overrideWithValue(false),
          authRepositoryProvider.overrideWithValue(FakeAuthRepository()),
        ],
      );
      addTearDown(container.dispose);

      Iterable<String> pathsOf(List<RouteBase> routes) sync* {
        for (final route in routes) {
          if (route is GoRoute) yield route.path;
          yield* pathsOf(route.routes);
        }
      }

      final configured = pathsOf(container.read(routerProvider).configuration.routes).toSet();

      // A route with an id in it cannot be in an exact-match set, so it is
      // checked by asking isAppRoute about a real address of that shape -
      // which is the question the redirect actually asks.
      final withAnId = configured.where((path) => path.contains(':')).toSet();
      final exact = configured.difference(withAnId);

      expect(exact.difference(appRoutePaths), isEmpty, reason: 'route(s) missing from appRoutePaths');
      expect(appRoutePaths.difference(exact), isEmpty, reason: 'appRoutePaths names route(s) that do not exist');

      for (final path in withAnId) {
        expect(isAppRoute(path.replaceAll(RegExp(r':\w+'), '42')), isTrue, reason: '$path is not matched');
      }
    });

    test('an id that is not a number is not a route', () {
      // It falls through to the same not-found page a mistyped address
      // gets, rather than reaching the server.
      expect(isAppRoute('/schools/42'), isTrue);
      expect(isAppRoute('/schools/abc'), isFalse);
      expect(isAppRoute('/schools/42/extra'), isFalse);
    });
  });

  group('a path that is not a route', () {
    testWidgets('shows the 404 page rather than bouncing a visitor to login', (tester) async {
      tester.view.physicalSize = const Size(1400, 1000);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            // The school code is asked on phones (T7); its own tests are school_code_gate_test.
            asksForSchoolCodeProvider.overrideWithValue(false),
            authRepositoryProvider.overrideWithValue(FakeAuthRepository()),
            dashboardRepositoryProvider.overrideWithValue(FakeDashboardRepository()),
          ],
          child: const EduTrackApp(),
        ),
      );
      await tester.pumpAndSettle();

      // Reached the way a stale bookmark would.
      tester.state<NavigatorState>(find.byType(Navigator).first);
      final router = ProviderScope.containerOf(tester.element(find.byType(MaterialApp))).read(routerProvider);
      router.go('/no-such-page');
      await tester.pumpAndSettle();

      expect(find.text("We couldn't find that page."), findsOneWidget);
      expect(find.text('/no-such-page'), findsOneWidget);
    });
  });

  group('a maintenance window', () {
    testWidgets('holds the app on the maintenance page', (tester) async {
      tester.view.physicalSize = const Size(1400, 1000);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            // The school code is asked on phones (T7); its own tests are school_code_gate_test.
            asksForSchoolCodeProvider.overrideWithValue(false),
            authRepositoryProvider.overrideWithValue(FakeAuthRepository(sessionOnRestore: _superAdmin)),
            dashboardRepositoryProvider.overrideWithValue(FakeDashboardRepository()),
            maintenanceProvider.overrideWith(_DownForMaintenance.new),
          ],
          child: const EduTrackApp(),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text("We're making School365ai better."), findsOneWidget);
      // Not one screen behind a spinner - the whole app, sidebar included.
      expect(find.text('Reports'), findsNothing);
    });

    testWidgets('will not let anybody walk past it', (tester) async {
      tester.view.physicalSize = const Size(1400, 1000);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            // The school code is asked on phones (T7); its own tests are school_code_gate_test.
            asksForSchoolCodeProvider.overrideWithValue(false),
            authRepositoryProvider.overrideWithValue(FakeAuthRepository(sessionOnRestore: _superAdmin)),
            dashboardRepositoryProvider.overrideWithValue(FakeDashboardRepository()),
            maintenanceProvider.overrideWith(_DownForMaintenance.new),
          ],
          child: const EduTrackApp(),
        ),
      );
      await tester.pumpAndSettle();

      ProviderScope.containerOf(tester.element(find.byType(MaterialApp))).read(routerProvider).go('/students');
      await tester.pumpAndSettle();

      expect(find.text("We're making School365ai better."), findsOneWidget);
    });

    testWidgets('lets go once the API answers again', (tester) async {
      tester.view.physicalSize = const Size(1400, 1000);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            // The school code is asked on phones (T7); its own tests are school_code_gate_test.
            asksForSchoolCodeProvider.overrideWithValue(false),
            authRepositoryProvider.overrideWithValue(FakeAuthRepository(sessionOnRestore: _superAdmin)),
            dashboardRepositoryProvider.overrideWithValue(FakeDashboardRepository()),
          ],
          child: const EduTrackApp(),
        ),
      );
      await tester.pumpAndSettle();

      final container = ProviderScope.containerOf(tester.element(find.byType(MaterialApp)));

      container.read(maintenanceProvider.notifier).reportUnavailable();
      await tester.pumpAndSettle();
      expect(find.text("We're making School365ai better."), findsOneWidget);

      container.read(maintenanceProvider.notifier).state = false;
      await tester.pumpAndSettle();

      // Back where they belong, not left sitting on the maintenance page.
      expect(find.text("We're making School365ai better."), findsNothing);
      expect(find.byKey(const Key('nav-area-Schools')), findsOneWidget);
    });
  });

  testWidgets('an account holding a temporary password gets no further', (tester) async {
    tester.view.physicalSize = const Size(1400, 1000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          // The school code is asked on phones (T7); its own tests are school_code_gate_test.
          asksForSchoolCodeProvider.overrideWithValue(false),
          authRepositoryProvider.overrideWithValue(
            FakeAuthRepository(
              sessionOnRestore: const AuthenticatedUser(
                id: 3,
                name: 'Priya Nair',
                email: 'priya@example.com',
                role: UserRole.teacher,
                mustChangePassword: true,
              ),
            ),
          ),
          dashboardRepositoryProvider.overrideWithValue(FakeDashboardRepository()),
        ],
        child: const EduTrackApp(),
      ),
    );
    await tester.pumpAndSettle();

    expect(
      find.text('Your account was set up with a temporary password. Choose your own to continue.'),
      findsOneWidget,
    );
    // Outside the shell: no sidebar to reach past the screen.
    expect(find.text('Reports'), findsNothing);
  });

  testWidgets('a set-password link loses its code from the address, and the page still has it', (tester) async {
    // A one-time code has no business staying in a shared computer's history.
    tester.view.physicalSize = const Size(1400, 1000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          // The school code is asked on phones (T7); its own tests are school_code_gate_test.
          asksForSchoolCodeProvider.overrideWithValue(false),
          authRepositoryProvider.overrideWithValue(FakeAuthRepository()),
        ],
        child: const EduTrackApp(),
      ),
    );
    await tester.pumpAndSettle();
    final container = ProviderScope.containerOf(tester.element(find.byType(EduTrackApp)));

    container.read(routerProvider).go('/reset-password?email=asha%40school.test&token=a-one-time-code');
    await tester.pumpAndSettle();

    final location = container.read(routerProvider).routerDelegate.currentConfiguration.uri.toString();
    expect(location, isNot(contains('a-one-time-code')));
    expect(location, contains('email=asha'));
    expect(tester.widget<ResetPasswordScreen>(find.byType(ResetPasswordScreen)).token, 'a-one-time-code');
  });

  testWidgets('an ordinary session is not sent to change its password', (tester) async {
    tester.view.physicalSize = const Size(1400, 1000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          // The school code is asked on phones (T7); its own tests are school_code_gate_test.
          asksForSchoolCodeProvider.overrideWithValue(false),
          authRepositoryProvider.overrideWithValue(FakeAuthRepository(sessionOnRestore: _teacher)),
          dashboardRepositoryProvider.overrideWithValue(FakeDashboardRepository()),
        ],
        child: const EduTrackApp(),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Change Password'), findsNothing);
  });

  testWidgets('a super admin sees the admin-only navigation', (tester) async {
    // Desktop width: below the breakpoint the shell puts the sidebar behind a
    // drawer, where none of its entries are on screen to find.
    tester.view.physicalSize = const Size(1400, 1000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          // The school code is asked on phones (T7); its own tests are school_code_gate_test.
          asksForSchoolCodeProvider.overrideWithValue(false),
          authRepositoryProvider.overrideWithValue(FakeAuthRepository(sessionOnRestore: _superAdmin)),
          // The dashboard fetches its figures on mount; without this the
          // screen sits on a spinner and pumpAndSettle never returns.
          dashboardRepositoryProvider.overrideWithValue(FakeDashboardRepository()),
        ],
        child: const EduTrackApp(),
      ),
    );
    await tester.pumpAndSettle();

    // The platform's own areas are a Super Admin's alone.
    expect(find.byKey(const Key('nav-area-Schools')), findsOneWidget);
    expect(find.byKey(const Key('nav-area-Platform')), findsOneWidget);
    expect(find.byKey(const Key('nav-area-Settings')), findsOneWidget);
  });

  testWidgets('a teacher does not see the admin-only navigation', (tester) async {
    tester.view.physicalSize = const Size(1400, 1000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          // The school code is asked on phones (T7); its own tests are school_code_gate_test.
          asksForSchoolCodeProvider.overrideWithValue(false),
          authRepositoryProvider.overrideWithValue(FakeAuthRepository(sessionOnRestore: _teacher)),
          dashboardRepositoryProvider.overrideWithValue(FakeDashboardRepository()),
        ],
        child: const EduTrackApp(),
      ),
    );
    await tester.pumpAndSettle();

    // A teacher marks their own register rather than pulling a school-wide
    // report, so the entry is not offered at all.
    expect(find.text('Reports'), findsNothing);
    expect(find.byKey(const Key('nav-area-Schools')), findsNothing);
    expect(find.byKey(const Key('nav-area-Settings')), findsNothing);
  });

  testWidgets('a non-super-admin is redirected away from /users back to the dashboard', (tester) async {
    final container = ProviderContainer(
      overrides: [
        // The school code is asked on phones (T7); its own tests are school_code_gate_test.
        asksForSchoolCodeProvider.overrideWithValue(false),
        authRepositoryProvider.overrideWithValue(FakeAuthRepository(sessionOnRestore: _teacher)),
        userRepositoryProvider.overrideWithValue(FakeUserRepository()),
        dashboardRepositoryProvider.overrideWithValue(FakeDashboardRepository()),
      ],
    );
    addTearDown(container.dispose);

    await tester.pumpWidget(UncontrolledProviderScope(container: container, child: const EduTrackApp()));
    await tester.pumpAndSettle();

    // Navigate the router directly to /users; the redirect should bounce it
    // straight back to the dashboard for a non-SUPER_ADMIN user.
    container.read(routerProvider).go('/users');
    await tester.pumpAndSettle();

    expect(find.text('Admin Users'), findsNothing);
    expect(find.text('Dashboard'), findsWidgets);
  });

  testWidgets('a failed login shows its error message without losing the login screen', (tester) async {
    // Regression test: AuthNotifier.login() used to set state to
    // AsyncLoading() before the real result, which made the router's
    // redirect (isLoading -> /splash) bounce LoginScreen out and back in on
    // every login attempt. That tore down the widget listening for the
    // error before the failure ever arrived, so the message was silently
    // lost. See CLAUDE.md rule 7 - never a blank/silent failure state.
    //
    // A `loginGate` forces a real frame boundary between the loading and
    // error states (matching real network latency) - without it, a fake
    // repository resolves too fast for the router to ever act on the
    // transient loading state, and the bug wouldn't reproduce here.
    final gate = Completer<void>();
    final fake = FakeAuthRepository(
      loginGate: gate,
      failLoginWith: const Failure(code: 'UNAUTHENTICATED', message: 'These credentials do not match our records.'),
    );
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          // The school code is asked on phones (T7); its own tests are school_code_gate_test.
          asksForSchoolCodeProvider.overrideWithValue(false),
          authRepositoryProvider.overrideWithValue(fake),
          authTokenStorageProvider.overrideWithValue(FakeAuthTokenStorage()),
        ],
        child: const EduTrackApp(),
      ),
    );
    await tester.pumpAndSettle();

    // The app now lands unauthenticated visitors on the public marketing
    // homepage, not directly on the login screen - go there via its Login
    // button first.
    await tester.tap(find.widgetWithText(OutlinedButton, 'Login'));
    await tester.pumpAndSettle();

    await tester.enterText(find.widgetWithText(TextFormField, 'Email'), 'admin@example.com');
    await tester.enterText(find.widgetWithText(TextFormField, 'Password'), 'wrong-password');
    await tester.tap(find.widgetWithText(ElevatedButton, 'Sign In'));
    await tester.pump();

    // While the login request is in flight, the login screen must not be
    // swapped out for the splash screen.
    expect(find.byType(LoginScreen), findsOneWidget);

    gate.complete();
    await tester.pumpAndSettle();

    expect(find.byType(LoginScreen), findsOneWidget);
    expect(find.text('These credentials do not match our records.'), findsOneWidget);
  });

  testWidgets('a fresh logged-out visit to / shows the marketing homepage, not a login bounce', (tester) async {
    // Regression test: the redirect used to send every non-'/splash'
    // location to '/splash' while the session was still restoring, then
    // (since '/splash' itself isn't a public path) fall through to
    // '/login' once loading finished - meaning a first-time, logged-out
    // visitor to '/' would never actually see the marketing homepage, only
    // ever the login screen. Public destinations must render immediately
    // regardless of the still-resolving session.
    final gate = Completer<void>();
    final fake = FakeAuthRepository(restoreGate: gate);
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          // The school code is asked on phones (T7); its own tests are school_code_gate_test.
          asksForSchoolCodeProvider.overrideWithValue(false),
          authRepositoryProvider.overrideWithValue(fake),
          authTokenStorageProvider.overrideWithValue(FakeAuthTokenStorage()),
        ],
        child: const EduTrackApp(),
      ),
    );
    await tester.pump();

    // While the session is still resolving, the marketing homepage must
    // already be showing - not a splash screen bouncing toward /login.
    expect(find.text('A brighter way\nto run your school.'), findsOneWidget);

    gate.complete();
    await tester.pumpAndSettle();

    expect(find.text('A brighter way\nto run your school.'), findsOneWidget);
  });

  group('website pages open with no account, which is the whole point of them', () {
    // Play's reviewer, a parent and a school's lawyer all open these without
    // signing in. Routing them is not enough - a route the redirect does not
    // know is public falls through to /login (docs/driver-app.md, D6.1;
    // docs/site-pages.md).
    Future<void> open(WidgetTester tester, String path) async {
      final container = ProviderContainer(
        overrides: [
          // The school code is asked on phones (T7); its own tests are school_code_gate_test.
          asksForSchoolCodeProvider.overrideWithValue(false),
          authRepositoryProvider.overrideWithValue(FakeAuthRepository()),
          authTokenStorageProvider.overrideWithValue(FakeAuthTokenStorage()),
          sitePageRepositoryProvider.overrideWithValue(FakeSitePageRepository()),
        ],
      );
      addTearDown(container.dispose);

      container.read(routerProvider).go(path);
      await tester.pumpWidget(UncontrolledProviderScope(container: container, child: const EduTrackApp()));
      await tester.pumpAndSettle();
    }

    for (final (path, title) in [
      ('/privacy', 'Privacy Policy'),
      ('/about', 'About Us'),
      ('/pages/privacy', 'Privacy Policy'),
    ]) {
      testWidgets('$path shows its page', (tester) async {
        await open(tester, path);

        expect(find.byType(SitePageScreen), findsOneWidget);
        expect(find.text(title), findsOneWidget);
        expect(find.byType(LoginScreen), findsNothing);
      });
    }

    testWidgets('a page that is not published says so, rather than asking for a sign-in', (tester) async {
      await open(tester, '/terms');

      expect(find.text('This page is not available'), findsOneWidget);
      expect(find.byType(LoginScreen), findsNothing);
    });

    testWidgets('an address that cannot be a page is still not a sign-in', (tester) async {
      await open(tester, '/pages/Not_A_Page');

      expect(find.text('This page is not available'), findsOneWidget);
      expect(find.byType(LoginScreen), findsNothing);
    });
  });

  testWidgets('a deep-linked route survives session restore instead of bouncing to the dashboard', (tester) async {
    // Regression test: a hard reload on e.g. /students used to always land
    // on /dashboard. The redirect gated every non-public destination behind
    // '/splash' while the session was still restoring, and once it
    // resolved, "location == '/splash' -> go to /dashboard" fired
    // unconditionally - the original /students target was never carried
    // through the gate, so a real user reloading mid-session always lost
    // their place. See AppRouter's redirect - the splash detour now carries
    // the original destination as a `from` query param and returns to it
    // once the session resolves.
    final gate = Completer<void>();
    const teacher = AuthenticatedUser(id: 3, name: 'A Teacher', email: 'teacher@example.com', role: UserRole.teacher);
    final fake = FakeAuthRepository(sessionOnRestore: teacher, restoreGate: gate);
    final container = ProviderContainer(
      overrides: [
        // The school code is asked on phones (T7); its own tests are school_code_gate_test.
        asksForSchoolCodeProvider.overrideWithValue(false),
        authRepositoryProvider.overrideWithValue(fake),
        authTokenStorageProvider.overrideWithValue(FakeAuthTokenStorage()),
        studentRepositoryProvider.overrideWithValue(FakeStudentRepository()),
        schoolClassRepositoryProvider.overrideWithValue(FakeSchoolClassRepository()),
      ],
    );
    addTearDown(container.dispose);

    await tester.pumpWidget(UncontrolledProviderScope(container: container, child: const EduTrackApp()));
    await tester.pump();

    // Simulate the browser already being at /students when the session
    // (still restoring) starts resolving - exactly what a hard reload on
    // that route looks like.
    container.read(routerProvider).go('/students');
    await tester.pump();

    gate.complete();
    await tester.pumpAndSettle();

    expect(find.text('Student Management'), findsWidgets);
    expect(find.text('Dashboard'), findsNothing);
  });
  group('the sign-in screens while the saved session is still being checked', () {
    /// Opens the app, then follows the homepage's "Login" button (or any
    /// link) to [path] before the session check has answered.
    Future<ProviderContainer> openBeforeTheSessionAnswers(
      WidgetTester tester, {
      required String path,
      required Completer<void> gate,
      AuthenticatedUser? signedIn,
    }) async {
      final container = ProviderContainer(
        overrides: [
          // The school code is asked on phones (T7); its own tests are school_code_gate_test.
          asksForSchoolCodeProvider.overrideWithValue(false),
          authRepositoryProvider.overrideWithValue(FakeAuthRepository(sessionOnRestore: signedIn, restoreGate: gate)),
          authTokenStorageProvider.overrideWithValue(FakeAuthTokenStorage()),
          dashboardRepositoryProvider.overrideWithValue(FakeDashboardRepository()),
        ],
      );
      addTearDown(container.dispose);

      await tester.pumpWidget(UncontrolledProviderScope(container: container, child: const EduTrackApp()));
      await tester.pump();
      container.read(routerProvider).go(path);
      await tester.pump();

      return container;
    }

    String currentPath(ProviderContainer container) =>
        container.read(routerProvider).routerDelegate.currentConfiguration.uri.path;

    testWidgets('a signed-in user who presses Login waits, then lands on the dashboard', (tester) async {
      final gate = Completer<void>();
      final container = await openBeforeTheSessionAnswers(tester, path: '/login', gate: gate, signedIn: _teacher);

      // No password form for somebody who is already signed in.
      expect(find.byType(SplashScreen), findsOneWidget);
      expect(find.byType(LoginScreen), findsNothing);

      gate.complete();
      await tester.pumpAndSettle();

      expect(currentPath(container), '/dashboard');
      expect(find.byType(LoginScreen), findsNothing);
    });

    testWidgets('a signed-out visitor who presses Login gets the login screen', (tester) async {
      final gate = Completer<void>();
      final container = await openBeforeTheSessionAnswers(tester, path: '/login', gate: gate);

      gate.complete();
      await tester.pumpAndSettle();

      expect(currentPath(container), '/login');
      expect(find.byType(LoginScreen), findsOneWidget);
    });

    testWidgets('a signed-out attendant is returned to the attendant sign-in, not the staff one', (tester) async {
      final gate = Completer<void>();
      final container = await openBeforeTheSessionAnswers(tester, path: '/attendant-login', gate: gate);

      expect(find.byType(AttendantLoginScreen), findsNothing);

      gate.complete();
      // Not pumpAndSettle: the attendant sign-in never settles without its
      // phone storage, and only where it lands is under test here.
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 100));

      expect(currentPath(container), '/attendant-login');
      expect(find.byType(AttendantLoginScreen), findsOneWidget);
    });

    testWidgets('a signed-out visitor with a hand-made splash address goes to login, wherever it claims', (
      tester,
    ) async {
      final gate = Completer<void>();
      final container = await openBeforeTheSessionAnswers(tester, path: '/splash?from=/payroll', gate: gate);

      gate.complete();
      await tester.pumpAndSettle();

      expect(currentPath(container), '/login');
    });
  });
}
