import 'package:edutrack_app/core/errors/failure.dart';
import 'package:edutrack_app/core/theme/app_theme.dart';
import 'package:edutrack_app/features/signups/data/models/school_signup.dart';
import 'package:edutrack_app/features/signups/data/signups_repository.dart';
import 'package:edutrack_app/features/signups/presentation/signups_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/fake_signups_repository.dart';

/// The Super Admin's review of website sign-ups (docs/multi-tenant.md).
Widget wrap(FakeSignupsRepository fake) {
  return ProviderScope(
    overrides: [signupsRepositoryProvider.overrideWithValue(fake)],
    child: MaterialApp(
      theme: AppTheme.light(),
      home: const Scaffold(body: SignupsScreen()),
    ),
  );
}

void useDesktop(WidgetTester tester) {
  tester.view.physicalSize = const Size(1400, 1000);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
}

/// The row's button may sit past the right edge of a wide table.
Future<void> openReview(WidgetTester tester) async {
  await tester.ensureVisible(find.byKey(const Key('signup-view-1')));
  await tester.pumpAndSettle();
  await tester.tap(find.byKey(const Key('signup-view-1')));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('it opens on the sign-ups awaiting approval', (tester) async {
    useDesktop(tester);
    final fake = FakeSignupsRepository(
      signups: [
        aSignup(),
        aSignup(id: 2, schoolName: 'Done School', status: SignupStatus.approved),
      ],
    );
    await tester.pumpWidget(wrap(fake));
    await tester.pumpAndSettle();

    expect(fake.listAsked.first.status, 'awaiting_approval');
    expect(find.text('Greenfield Academy'), findsOneWidget);
    expect(find.text('Done School'), findsNothing);
    expect(find.text('Awaiting approval'), findsWidgets);
  });

  testWidgets('nothing waiting says so', (tester) async {
    useDesktop(tester);
    await tester.pumpWidget(wrap(FakeSignupsRepository(signups: [])));
    await tester.pumpAndSettle();

    expect(find.text('No sign-ups here.'), findsOneWidget);
  });

  testWidgets('a list that will not load says so, with a retry', (tester) async {
    useDesktop(tester);
    final fake = FakeSignupsRepository()..failListWith = Failure.network();
    await tester.pumpWidget(wrap(fake));
    await tester.pumpAndSettle();

    expect(find.byIcon(Icons.error_outline), findsOneWidget);

    fake.failListWith = null;
    await tester.tap(find.byType(OutlinedButton));
    await tester.pumpAndSettle();

    expect(find.text('Greenfield Academy'), findsOneWidget);
  });

  testWidgets('approving asks first, then creates the school and says so', (tester) async {
    useDesktop(tester);
    final fake = FakeSignupsRepository();
    await tester.pumpWidget(wrap(fake));
    await tester.pumpAndSettle();

    await openReview(tester);
    expect(find.text('ada@greenfield.test'), findsOneWidget);

    await tester.tap(find.byKey(const Key('signup-approve')));
    await tester.pumpAndSettle();
    expect(find.text('Approve Greenfield Academy?'), findsOneWidget);
    expect(fake.approved, isEmpty);

    await tester.tap(find.text('Approve and create'));
    await tester.pumpAndSettle();

    expect(fake.approved, [1]);
    expect(find.text('Greenfield Academy is created and its School Admin has been emailed.'), findsOneWidget);
    expect(find.text('Approved'), findsOneWidget);
  });

  testWidgets('cancelling the approval creates nothing', (tester) async {
    useDesktop(tester);
    final fake = FakeSignupsRepository();
    await tester.pumpWidget(wrap(fake));
    await tester.pumpAndSettle();

    await openReview(tester);
    await tester.tap(find.byKey(const Key('signup-approve')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Cancel'));
    await tester.pumpAndSettle();

    expect(fake.approved, isEmpty);
    expect(find.byKey(const Key('signup-approve')), findsOneWidget);
  });

  testWidgets("an approval the server refuses shows its reason and keeps the dialog", (tester) async {
    useDesktop(tester);
    final fake = FakeSignupsRepository()
      ..failApproveWith = const Failure(
        code: 'SIGNUP_EMAIL_TAKEN',
        message: 'This email now belongs to another account or school.',
      );
    await tester.pumpWidget(wrap(fake));
    await tester.pumpAndSettle();

    await openReview(tester);
    await tester.tap(find.byKey(const Key('signup-approve')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Approve and create'));
    await tester.pumpAndSettle();

    expect(find.text('This email now belongs to another account or school.'), findsOneWidget);
    expect(find.byKey(const Key('signup-approve')), findsOneWidget);
  });

  testWidgets('rejecting takes an optional reason and creates nothing', (tester) async {
    useDesktop(tester);
    final fake = FakeSignupsRepository();
    await tester.pumpWidget(wrap(fake));
    await tester.pumpAndSettle();

    await openReview(tester);
    await tester.tap(find.byKey(const Key('signup-reject')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('signup-reject-reason')), 'Not a school.');
    await tester.tap(find.byKey(const Key('signup-reject-confirm')));
    await tester.pumpAndSettle();

    expect(fake.rejected.single, (id: 1, reason: 'Not a school.'));
    expect(fake.approved, isEmpty);
    expect(find.text('Sign-up rejected. Nothing was created.'), findsOneWidget);
  });

  testWidgets('a decided sign-up can only be looked at', (tester) async {
    useDesktop(tester);
    final fake = FakeSignupsRepository(
      signups: [aSignup(status: SignupStatus.rejected, rejectionReason: 'Spam')],
    );
    await tester.pumpWidget(wrap(fake));
    await tester.pumpAndSettle();

    await tester.tap(find.byType(DropdownButtonFormField<SignupStatus?>));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Rejected').last);
    await tester.pumpAndSettle();

    await openReview(tester);

    expect(find.text('Spam'), findsOneWidget);
    expect(find.byKey(const Key('signup-approve')), findsNothing);
    expect(find.byKey(const Key('signup-reject')), findsNothing);
  });

  testWidgets('searching asks the server', (tester) async {
    useDesktop(tester);
    final fake = FakeSignupsRepository();
    await tester.pumpWidget(wrap(fake));
    await tester.pumpAndSettle();

    await tester.enterText(find.byKey(const Key('signups-search')), 'green');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();

    expect(fake.listAsked.last.search, 'green');
  });
}
