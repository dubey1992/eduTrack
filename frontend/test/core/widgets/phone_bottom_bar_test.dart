import 'package:edutrack_app/core/models/module_access.dart';
import 'package:edutrack_app/core/models/user_role.dart';
import 'package:edutrack_app/core/network/dio_client.dart';
import 'package:edutrack_app/core/routing/app_nav.dart';
import 'package:edutrack_app/core/storage/key_value_store.dart';
import 'package:edutrack_app/core/theme/app_theme.dart';
import 'package:edutrack_app/core/widgets/app_shell.dart';
import 'package:edutrack_app/features/auth/data/auth_repository.dart';
import 'package:edutrack_app/features/auth/data/models/authenticated_user.dart';
import 'package:edutrack_app/features/setup_guide/data/setup_guide_repository.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

import '../../support/fake_auth_repository.dart';
import '../../support/fake_photo_dio.dart';
import '../../support/fake_setup_guide_repository.dart';
import '../../support/in_memory_key_value_store.dart';
import '../../support/session_users.dart';

/// The phone's bottom bar (docs/navigation-tabs.md).
void main() {
  late GoRouter router;

  Future<void> pump(
    WidgetTester tester,
    AuthenticatedUser user, {
    String at = '/dashboard',
    Size size = const Size(400, 860),
  }) async {
    tester.view.physicalSize = size;
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    router = GoRouter(
      initialLocation: at,
      routes: [
        ShellRoute(
          builder: (context, state, child) => AppShell(child: child),
          routes: [
            for (final item in AppNav.allItems)
              GoRoute(path: item.path, builder: (context, state) => Text('Page ${item.path}')),
          ],
        ),
      ],
    );
    addTearDown(router.dispose);

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          authRepositoryProvider.overrideWithValue(FakeAuthRepository(sessionOnRestore: user)),
          keyValueStoreProvider.overrideWithValue(InMemoryKeyValueStore()),
          setupGuideRepositoryProvider.overrideWithValue(FakeSetupGuideRepository(doneSteps: 6)),
          dioClientProvider.overrideWithValue(fakePhotoDio()),
        ],
        child: MaterialApp.router(theme: AppTheme.light(), routerConfig: router),
      ),
    );
    await tester.pumpAndSettle();
  }

  List<String> places(WidgetTester tester) => [
    for (final destination in tester.widgetList<NavigationDestination>(find.byType(NavigationDestination)))
      destination.label,
  ];

  int selected(WidgetTester tester) =>
      tester.widget<NavigationBar>(find.byKey(const Key('phone-bottom-bar'))).selectedIndex;

  testWidgets('a School Admin has Home, Attendance, Messages, Search and More', (tester) async {
    await pump(tester, sessionUser(UserRole.schoolAdmin));

    expect(places(tester), ['Home', 'Attendance', 'Messages', 'Search', 'More']);
    expect(selected(tester), 0);
  });

  testWidgets('a bus attendant\'s Attendance opens their own leave, the one attendance screen they have', (
    tester,
  ) async {
    await pump(tester, sessionUser(UserRole.busAttendant));

    await tester.tap(find.byKey(const Key('bottom-attendance')));
    await tester.pumpAndSettle();

    expect(router.state.matchedLocation, '/leaves');
  });

  testWidgets('with every attendance module switched off there is no Attendance place', (tester) async {
    await pump(
      tester,
      sessionUser(
        UserRole.schoolAdmin,
        modules: {
          AppModules.attendance: false,
          AppModules.staffAttendance: false,
          AppModules.leave: false,
          AppModules.biometric: false,
        },
      ),
    );

    expect(places(tester), ['Home', 'Messages', 'Search', 'More']);
  });

  testWidgets('Attendance opens the first attendance screen the person may open', (tester) async {
    final admin = sessionUser(UserRole.schoolAdmin);
    await pump(tester, admin);

    await tester.tap(find.byKey(const Key('bottom-attendance')));
    await tester.pumpAndSettle();

    expect(router.state.matchedLocation, AppNav.attendance.itemsFor(admin).first.path);
    expect(selected(tester), 1);
  });

  testWidgets('a page in another area shows as under More', (tester) async {
    await pump(tester, sessionUser(UserRole.schoolAdmin), at: '/fee-receipts');

    expect(selected(tester), places(tester).indexOf('More'));
  });

  testWidgets('More opens the full menu, and Search the search box', (tester) async {
    await pump(tester, sessionUser(UserRole.schoolAdmin));

    await tester.tap(find.byKey(const Key('bottom-more')));
    await tester.pumpAndSettle();
    expect(find.byType(Drawer), findsOneWidget);

    Navigator.of(tester.element(find.byType(Drawer))).pop();
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('bottom-search')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('search-dialog')), findsOneWidget);
  });

  testWidgets('a computer has no bottom bar', (tester) async {
    await pump(tester, sessionUser(UserRole.schoolAdmin), size: const Size(1400, 1000));

    expect(find.byKey(const Key('phone-bottom-bar')), findsNothing);
  });
}
