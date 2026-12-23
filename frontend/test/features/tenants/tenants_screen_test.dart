import 'package:edutrack_app/core/errors/failure.dart';
import 'package:edutrack_app/core/theme/app_theme.dart';
import 'package:edutrack_app/features/schools/data/models/school.dart';
import 'package:edutrack_app/features/tenants/data/models/tenant.dart';
import 'package:edutrack_app/features/tenants/data/tenants_repository.dart';
import 'package:edutrack_app/features/tenants/presentation/tenants_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/fake_tenants_repository.dart';

/// The Super Admin's Tenants list (docs/multi-tenant.md, T4).
Widget wrap(FakeTenantsRepository fake) {
  return ProviderScope(
    overrides: [tenantsRepositoryProvider.overrideWithValue(fake)],
    child: MaterialApp(
      theme: AppTheme.light(),
      home: const Scaffold(body: TenantsScreen()),
    ),
  );
}

void useDesktop(WidgetTester tester) {
  tester.view.physicalSize = const Size(1600, 1000);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
}

void usePhone(WidgetTester tester) {
  tester.view.physicalSize = const Size(400, 900);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
}

/// The row's button may sit past the right edge of a wide table.
Future<void> tapSwitch(WidgetTester tester, int id) async {
  await tester.ensureVisible(find.byKey(Key('tenant-switch-$id')));
  await tester.pumpAndSettle();
  await tester.tap(find.byKey(Key('tenant-switch-$id')));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('each address shows its figures, type, set-up and status', (tester) async {
    useDesktop(tester);
    final fake = FakeTenantsRepository(
      tenants: [
        aTenant(branches: 2, lastSignInAt: DateTime(2026, 12, 22, 9, 30)),
        aTenant(
          id: 2,
          name: 'Riverbend',
          subdomain: 'riverbend',
          category: SchoolCategory.trial,
          trialDaysLeft: 29,
          setup: TenantSetup.failed,
        ),
      ],
    );
    await tester.pumpWidget(wrap(fake));
    await tester.pumpAndSettle();

    expect(find.text('Greenfield Academy'), findsOneWidget);
    expect(find.text('greenfield.school365ai.com - Shared database'), findsOneWidget);
    expect(find.text('120'), findsNWidgets(2));
    expect(find.text('Ready'), findsOneWidget);
    expect(find.text('Needs attention'), findsOneWidget);
    expect(find.text('In Trial'), findsOneWidget);
    expect(find.text('Trial ends in 29 days'), findsOneWidget);
    expect(find.text('Never'), findsOneWidget);
    expect(find.textContaining('Shared database'), findsNWidgets(2));
    expect(find.text('Switch off'), findsNWidgets(2));
  });

  testWidgets('nothing matching says so', (tester) async {
    useDesktop(tester);
    await tester.pumpWidget(wrap(FakeTenantsRepository(tenants: [])));
    await tester.pumpAndSettle();

    expect(find.text('No schools match.'), findsOneWidget);
  });

  testWidgets('a list that will not load says so, with a retry', (tester) async {
    useDesktop(tester);
    final fake = FakeTenantsRepository()..failListWith = Failure.network();
    await tester.pumpWidget(wrap(fake));
    await tester.pumpAndSettle();

    expect(find.byIcon(Icons.error_outline), findsOneWidget);

    fake.failListWith = null;
    await tester.tap(find.byType(OutlinedButton));
    await tester.pumpAndSettle();

    expect(find.text('Greenfield Academy'), findsOneWidget);
  });

  testWidgets('the filters and the search ask the server', (tester) async {
    useDesktop(tester);
    final fake = FakeTenantsRepository(
      tenants: [
        aTenant(),
        aTenant(id: 2, name: 'Riverbend', isActive: false, setup: TenantSetup.failed),
      ],
    );
    await tester.pumpWidget(wrap(fake));
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const Key('tenants-status')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Switched off').last);
    await tester.pumpAndSettle();
    expect(fake.listAsked.last.status, 'inactive');
    expect(find.text('Greenfield Academy'), findsNothing);

    await tester.tap(find.byKey(const Key('tenants-setup')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Needs attention').last);
    await tester.pumpAndSettle();
    expect(fake.listAsked.last.setup, 'failed');

    await tester.enterText(find.byKey(const Key('tenants-search')), 'river ');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();
    expect(fake.listAsked.last.search, 'river');
    expect(find.text('Riverbend'), findsOneWidget);
  });

  testWidgets('switching off asks first, says who is signed out, and sends the reason', (tester) async {
    useDesktop(tester);
    final fake = FakeTenantsRepository(tenants: [aTenant(branches: 2)]);
    await tester.pumpWidget(wrap(fake));
    await tester.pumpAndSettle();

    await tapSwitch(tester, 1);
    expect(find.text('Switch Greenfield Academy off?'), findsOneWidget);
    expect(find.textContaining('and its 2 branches can sign in'), findsOneWidget);
    expect(find.textContaining('signed out at once'), findsOneWidget);
    expect(fake.switched, isEmpty);

    await tester.enterText(find.byKey(const Key('tenant-switch-reason')), '  Trial misuse ');
    await tester.tap(find.byKey(const Key('tenant-switch-confirm')));
    await tester.pumpAndSettle();

    expect(fake.switched.single, (id: 1, on: false, reason: 'Trial misuse'));
    expect(find.text('Greenfield Academy is switched off.'), findsOneWidget);
    expect(find.text('Switched off'), findsWidgets);
    expect(find.text('Switch on'), findsOneWidget);
  });

  testWidgets('cancelling changes nothing', (tester) async {
    useDesktop(tester);
    final fake = FakeTenantsRepository();
    await tester.pumpWidget(wrap(fake));
    await tester.pumpAndSettle();

    await tapSwitch(tester, 1);
    await tester.tap(find.text('Cancel'));
    await tester.pumpAndSettle();

    expect(fake.switched, isEmpty);
    expect(find.text('Switch off'), findsOneWidget);
  });

  testWidgets('a switched-off school is switched back on without a reason', (tester) async {
    useDesktop(tester);
    final fake = FakeTenantsRepository(tenants: [aTenant(isActive: false)]);
    await tester.pumpWidget(wrap(fake));
    await tester.pumpAndSettle();

    await tapSwitch(tester, 1);
    expect(find.text('Switch Greenfield Academy back on?'), findsOneWidget);
    await tester.tap(find.byKey(const Key('tenant-switch-confirm')));
    await tester.pumpAndSettle();

    expect(fake.switched.single, (id: 1, on: true, reason: null));
    expect(find.text('Greenfield Academy is switched back on.'), findsOneWidget);
    expect(find.text('Switch off'), findsOneWidget);
  });

  testWidgets('a refusal is shown and the row stays as it was', (tester) async {
    useDesktop(tester);
    final fake = FakeTenantsRepository()
      ..failSwitchWith = const Failure(code: 'TENANT_STATUS_UNCHANGED', message: 'Greenfield is already switched off.');
    await tester.pumpWidget(wrap(fake));
    await tester.pumpAndSettle();

    await tapSwitch(tester, 1);
    await tester.tap(find.byKey(const Key('tenant-switch-confirm')));
    await tester.pumpAndSettle();

    expect(find.text('Greenfield is already switched off.'), findsOneWidget);
    expect(find.byKey(const Key('tenant-switch-confirm')), findsOneWidget);
  });

  testWidgets('on a phone each address is a card', (tester) async {
    usePhone(tester);
    await tester.pumpWidget(wrap(FakeTenantsRepository(tenants: [aTenant(branches: 1)])));
    await tester.pumpAndSettle();

    expect(find.byType(Card), findsOneWidget);
    expect(find.textContaining('120 students - 14 staff - 1 branch'), findsOneWidget);
    expect(find.text('Switch off'), findsOneWidget);
  });
}
