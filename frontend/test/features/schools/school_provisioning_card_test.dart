import 'dart:async';

import 'package:edutrack_app/core/errors/failure.dart';
import 'package:edutrack_app/core/theme/app_theme.dart';
import 'package:edutrack_app/features/schools/data/models/school_provisioning.dart';
import 'package:edutrack_app/features/schools/data/school_repository.dart';
import 'package:edutrack_app/features/schools/presentation/widgets/school_provisioning_card.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/fake_school_repository.dart';

/// A school's set-up on its page (docs/multi-tenant.md, T3).
Widget wrap(FakeSchoolRepository fake) {
  return ProviderScope(
    overrides: [schoolRepositoryProvider.overrideWithValue(fake)],
    child: MaterialApp(
      theme: AppTheme.light(),
      home: const Scaffold(body: SingleChildScrollView(child: SchoolProvisioningCard(schoolId: 7))),
    ),
  );
}

const _failed = SchoolProvisioning(
  status: SchoolProvisioning.failed,
  steps: [
    ProvisioningStep(step: 'address', label: 'School address', status: 'done', detail: 'abbey.school365ai.com'),
    ProvisioningStep(
      step: 'database',
      label: 'Database',
      status: 'skipped',
      detail: 'Uses the shared database until each school has its own.',
    ),
    ProvisioningStep(
      step: 'first_admin',
      label: 'First School Admin',
      status: 'failed',
      detail: 'No active School Admin yet. Add one in Users, then retry.',
      attempts: 2,
    ),
  ],
);

void main() {
  testWidgets('a school that is set up says Ready, with each step and what it did', (tester) async {
    await tester.pumpWidget(wrap(FakeSchoolRepository()));
    await tester.pumpAndSettle();

    expect(find.text('Set-up'), findsOneWidget);
    expect(find.text('Ready'), findsOneWidget);
    expect(find.text('School address - Done'), findsOneWidget);
    expect(find.text('abc.school365ai.com'), findsOneWidget);
    expect(find.text('Database - Not needed'), findsOneWidget);
    expect(find.text('First School Admin - Done'), findsOneWidget);
    expect(find.byKey(const Key('school-provisioning-retry')), findsNothing);
  });

  testWidgets('a failed step says why, and offers a retry', (tester) async {
    final fake = FakeSchoolRepository()..provisioningOf[7] = _failed;
    await tester.pumpWidget(wrap(fake));
    await tester.pumpAndSettle();

    expect(find.text('Needs attention'), findsOneWidget);
    expect(find.text('First School Admin - Failed'), findsOneWidget);
    expect(find.text('No active School Admin yet. Add one in Users, then retry.'), findsOneWidget);
    expect(find.byKey(const Key('school-provisioning-retry')), findsOneWidget);
  });

  testWidgets('a retry runs once however often it is tapped, then says so', (tester) async {
    final gate = Completer<void>();
    final fake = FakeSchoolRepository()
      ..provisioningOf[7] = _failed
      ..retryGate = gate;
    await tester.pumpWidget(wrap(fake));
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const Key('school-provisioning-retry')));
    await tester.pump();
    await tester.tap(find.byKey(const Key('school-provisioning-retry')), warnIfMissed: false);
    await tester.pump();

    expect(fake.retriedSchools, [7]);
    final button = tester.widget<ButtonStyleButton>(find.byKey(const Key('school-provisioning-retry')));
    expect(button.onPressed, isNull);

    gate.complete();
    await tester.pumpAndSettle();

    expect(find.text('Set-up started again. Refresh in a minute to see how it went.'), findsOneWidget);
    expect(find.text('Setting up'), findsOneWidget);
    expect(find.text('First School Admin - Waiting'), findsOneWidget);
  });

  testWidgets('a retry the server refuses shows its message and keeps the button', (tester) async {
    final fake = FakeSchoolRepository()
      ..provisioningOf[7] = _failed
      ..failRetryWith = const Failure(
        code: 'NOTHING_TO_RETRY',
        message: 'Nothing has failed, so there is nothing to retry.',
      );
    await tester.pumpWidget(wrap(fake));
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const Key('school-provisioning-retry')));
    await tester.pumpAndSettle();

    expect(find.text('Nothing has failed, so there is nothing to retry.'), findsOneWidget);
    final button = tester.widget<ButtonStyleButton>(find.byKey(const Key('school-provisioning-retry')));
    expect(button.onPressed, isNotNull);
  });

  testWidgets('a set-up that will not load says so, with a way to try again', (tester) async {
    final fake = FakeSchoolRepository()..failProvisioningWith = Failure.network();
    await tester.pumpWidget(wrap(fake));
    await tester.pumpAndSettle();

    expect(find.byIcon(Icons.error_outline), findsOneWidget);

    fake.failProvisioningWith = null;
    await tester.tap(find.byType(OutlinedButton));
    await tester.pumpAndSettle();

    expect(find.text('Ready'), findsOneWidget);
  });

  testWidgets('a branch shows no card: it is set up with its group', (tester) async {
    final fake = FakeSchoolRepository()
      ..provisioningOf[7] = const SchoolProvisioning(status: SchoolProvisioning.branch, steps: []);
    await tester.pumpWidget(wrap(fake));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('school-provisioning-card')), findsNothing);
  });

  test('reads the server shape', () {
    final setUp = SchoolProvisioning.fromJson({
      'status': 'in_progress',
      'steps': [
        {
          'step': 'address',
          'label': 'School address',
          'status': 'running',
          'detail': null,
          'attempts': 1,
          'started_at': '2026-12-22T10:00:00Z',
          'finished_at': null,
        },
      ],
    });

    expect(setUp.status, SchoolProvisioning.inProgress);
    expect(setUp.isBranch, isFalse);
    expect(setUp.steps.single.status, ProvisioningStep.running);
    expect(setUp.steps.single.attempts, 1);
    expect(setUp.steps.single.finishedAt, isNull);
  });
}
