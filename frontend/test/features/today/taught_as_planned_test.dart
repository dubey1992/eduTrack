import 'package:edutrack_app/core/errors/failure.dart';
import 'package:edutrack_app/core/models/user_role.dart';
import 'package:edutrack_app/core/storage/key_value_store.dart';
import 'package:edutrack_app/core/theme/app_theme.dart';
import 'package:edutrack_app/features/auth/data/auth_repository.dart';
import 'package:edutrack_app/features/check_in/data/check_in_repository.dart';
import 'package:edutrack_app/features/my_teaching/data/outbox.dart';
import 'package:edutrack_app/features/teaching_reports/data/teaching_report_repository.dart';
import 'package:edutrack_app/features/today/data/models/teacher_day.dart';
import 'package:edutrack_app/features/today/data/today_repository.dart';
import 'package:edutrack_app/features/today/presentation/today_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/fake_auth_repository.dart';
import '../../support/fake_check_in_repository.dart';
import '../../support/fake_teaching_report_repository.dart';
import '../../support/fake_today_repository.dart';
import '../../support/in_memory_key_value_store.dart';
import '../../support/session_users.dart';

/// "Taught as planned" on Today (docs/automation.md, A1): the next topic
/// under an owed period, one tap to file it, and one button for them all.
void main() {
  late InMemoryKeyValueStore store;
  late FakeTeachingReportRepository reports;

  setUp(() {
    store = InMemoryKeyValueStore();
    reports = FakeTeachingReportRepository();
  });

  TodayPeriod period(int id, int number, {PeriodState state = PeriodState.done, SuggestedTopic? topic}) => TodayPeriod(
    timetableEntryId: id,
    periodNumber: number,
    startTime: '09:00',
    endTime: '09:45',
    state: state,
    classSectionId: 81,
    classSection: 'Grade 8 A',
    subject: 'Mathematics',
    subjectId: 31,
    reportFiled: false,
    reportId: null,
    suggestedTopic: topic,
  );

  const fractions = SuggestedTopic(id: 101, title: 'Fractions');
  const decimals = SuggestedTopic(id: 102, title: 'Decimals');

  Future<void> pump(WidgetTester tester, List<TodayPeriod> periods) async {
    tester.view.physicalSize = const Size(480, 1600);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          todayRepositoryProvider.overrideWithValue(FakeTodayRepository(days: [teacherDay(periods: periods)])),
          teachingReportRepositoryProvider.overrideWithValue(reports),
          keyValueStoreProvider.overrideWithValue(store),
          checkInRepositoryProvider.overrideWithValue(FakeCheckInRepository()),
          authRepositoryProvider.overrideWithValue(
            FakeAuthRepository(sessionOnRestore: sessionUser(UserRole.teacher, id: 7, name: 'Asha Rao')),
          ),
        ],
        child: MaterialApp(
          theme: AppTheme.light(),
          home: const Scaffold(body: TodayScreen()),
        ),
      ),
    );
    await tester.pumpAndSettle();
  }

  group('one period', () {
    testWidgets('an owed period with a suggestion shows the next topic and the button', (tester) async {
      await pump(tester, [period(11, 1, topic: fractions)]);

      expect(find.text('Next: Fractions'), findsOneWidget);
      expect(find.byKey(const Key('today-as-planned-11')), findsOneWidget);
      expect(find.byKey(const Key('today-file-all-as-planned')), findsNothing, reason: 'one period needs no "all"');
    });

    testWidgets('no suggestion, a period still to come, or one already filed: nothing new', (tester) async {
      await pump(tester, [
        period(11, 1),
        period(13, 3, state: PeriodState.upcoming, topic: fractions),
        TodayPeriod(
          timetableEntryId: 15,
          periodNumber: 5,
          startTime: '13:30',
          endTime: '14:15',
          state: PeriodState.done,
          classSectionId: 81,
          classSection: 'Grade 8 A',
          subject: 'Mathematics',
          reportFiled: true,
          reportId: 501,
          suggestedTopic: decimals,
        ),
      ]);

      expect(find.textContaining('Next:'), findsNothing);
      expect(find.byKey(const Key('today-as-planned-11')), findsNothing);
      expect(find.byKey(const Key('today-as-planned-13')), findsNothing);
      expect(find.byKey(const Key('today-as-planned-15')), findsNothing);
    });

    testWidgets('one tap files the report with the topic, ticking it off the syllabus', (tester) async {
      await pump(tester, [period(11, 1, topic: fractions)]);

      await tester.tap(find.byKey(const Key('today-as-planned-11')));
      await tester.pumpAndSettle();

      expect(reports.lastStorePayload, {
        'timetable_entry_id': 11,
        'report_date': '2026-10-26',
        'topic_taught': 'Fractions',
        'syllabus_topic_id': 101,
        'homework': null,
        'remarks': null,
      });
      expect(find.text('Filed: Fractions'), findsOneWidget);
    });

    testWidgets("a refusal says why in the server's words and keeps nothing", (tester) async {
      reports.failStoreWith = const Failure(code: 'CHECK_IN_REQUIRED', message: 'Check in first.');
      await pump(tester, [period(11, 1, topic: fractions)]);

      await tester.tap(find.byKey(const Key('today-as-planned-11')));
      await tester.pumpAndSettle();

      expect(find.text('Not filed: Check in first.'), findsOneWidget);
      expect(await OutboxStore(store).read(), isEmpty);
      expect(find.byKey(const Key('today-as-planned-11')), findsOneWidget, reason: 'it can be tried again');
    });

    testWidgets('with no signal it waits in the outbox, and the button goes', (tester) async {
      reports.failStoreWith = Failure.network();
      await pump(tester, [period(11, 1, topic: fractions)]);

      await tester.tap(find.byKey(const Key('today-as-planned-11')));
      await tester.pumpAndSettle();

      expect(find.text('No signal: the report is saved on this phone and sent when there is.'), findsOneWidget);
      final saved = await OutboxStore(store).read();
      expect(saved.single.kind, OutboxKind.report);
      expect(saved.single.key, OutboxItem.reportKey(11, '2026-10-26'));
      expect((saved.single.payload['topic_taught'], saved.single.payload['syllabus_topic_id']), ('Fractions', 101));
      expect(find.byKey(const Key('today-as-planned-11')), findsNothing);

      // Leave nothing retrying behind the test.
      await tester.pumpWidget(const SizedBox());
    });
  });

  group('every owed period at once', () {
    final both = [period(11, 1, topic: fractions), period(12, 2, topic: decimals)];

    testWidgets('the button counts them; confirming files each with its own topic', (tester) async {
      await pump(tester, both);
      expect(find.text('File 2 reports as planned'), findsOneWidget);

      await tester.tap(find.byKey(const Key('today-file-all-as-planned')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('file-all-dialog')), findsOneWidget);
      expect(find.text('Mathematics - Fractions'), findsOneWidget);
      expect(find.text('Mathematics - Decimals'), findsOneWidget);

      await tester.tap(find.byKey(const Key('file-all-confirm')));
      await tester.pumpAndSettle();

      expect(reports.reports.map((r) => (r.timetableEntryId, r.topicTaught)), [(11, 'Fractions'), (12, 'Decimals')]);
      expect(find.text('2 reports filed'), findsOneWidget);
    });

    testWidgets('cancelling files nothing', (tester) async {
      await pump(tester, both);

      await tester.tap(find.byKey(const Key('today-file-all-as-planned')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('file-all-cancel')));
      await tester.pumpAndSettle();

      expect(reports.reports, isEmpty);
      expect(find.byKey(const Key('file-all-dialog')), findsNothing);
    });

    testWidgets('a period already waiting in the outbox is not counted again', (tester) async {
      await OutboxStore(store).save([
        OutboxItem(
          kind: OutboxKind.report,
          key: OutboxItem.reportKey(12, '2026-10-26'),
          userId: 7,
          label: 'Mathematics, Grade 8 A, period 2',
          payload: const {},
          savedAt: DateTime(2026, 10, 26),
          refusal: 'Check in first.',
        ),
      ]);
      await pump(tester, [...both, period(14, 4, topic: decimals)]);

      expect(find.text('File 2 reports as planned'), findsOneWidget);
      expect(find.byKey(const Key('today-as-planned-12')), findsNothing);
    });

    testWidgets('not shown on a day of leave', (tester) async {
      tester.view.physicalSize = const Size(480, 1600);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            todayRepositoryProvider.overrideWithValue(
              FakeTodayRepository(
                days: [
                  teacherDay(
                    periods: both,
                    leaveToday: LeaveSpan(
                      id: 1,
                      leaveType: 'casual',
                      startDate: DateTime(2026, 10, 26),
                      endDate: DateTime(2026, 10, 26),
                    ),
                  ),
                ],
              ),
            ),
            teachingReportRepositoryProvider.overrideWithValue(reports),
            keyValueStoreProvider.overrideWithValue(store),
            checkInRepositoryProvider.overrideWithValue(FakeCheckInRepository()),
            authRepositoryProvider.overrideWithValue(
              FakeAuthRepository(sessionOnRestore: sessionUser(UserRole.teacher, id: 7, name: 'Asha Rao')),
            ),
          ],
          child: MaterialApp(
            theme: AppTheme.light(),
            home: const Scaffold(body: TodayScreen()),
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('today-file-all-as-planned')), findsNothing);
    });
  });
}
