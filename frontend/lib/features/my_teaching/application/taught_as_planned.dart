import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/failure.dart';
import '../../auth/application/auth_notifier.dart';
import '../../today/data/models/teacher_day.dart';
import '../data/outbox.dart';
import 'my_teaching_providers.dart';
import 'staff_outbox.dart';

/// How filing one period "as planned" ended.
enum PlannedOutcome {
  /// The server has the report.
  filed,

  /// No signal: saved in the outbox, sent when there is some.
  keptForLater,

  /// The server said no (not checked in, outside the filing window, ...).
  refused,
}

class PlannedResult {
  const PlannedResult(this.period, this.outcome, {this.failure});

  final TodayPeriod period;
  final PlannedOutcome outcome;

  /// Why it was refused, in the server's words.
  final Failure? failure;
}

final taughtAsPlannedProvider = Provider<TaughtAsPlanned>(TaughtAsPlanned.new);

/// "Taught as planned" (docs/automation.md, A1): files a period's report
/// with its suggested topic, without opening the form.
///
/// Nothing new is decided here. The report goes through the same call as
/// the form ([FileReport]), so the server's rules - the check-in, the filing
/// window, one report per period - apply unchanged, and the topic is ticked
/// off the syllabus exactly as the form's would be. With no signal it is
/// kept in the same outbox the form uses.
class TaughtAsPlanned {
  TaughtAsPlanned(this._ref);

  final Ref _ref;

  /// Files [period]'s report for [date] (`yyyy-MM-dd`). [label] names it in
  /// the outbox, should it have to wait there.
  Future<PlannedResult> file(TodayPeriod period, String date, {required String label}) async {
    final topic = period.suggestedTopic;
    if (topic == null) throw StateError('Period ${period.timetableEntryId} has no suggested topic.');

    try {
      await _ref
          .read(fileReportProvider)
          .call(
            timetableEntryId: period.timetableEntryId,
            reportDate: date,
            topicTaught: topic.title,
            syllabusTopicId: topic.id,
          );
      return PlannedResult(period, PlannedOutcome.filed);
    } catch (error) {
      final failure = error is Failure ? error : Failure.unknown(error.toString());
      if (failure.code == 'NETWORK_ERROR' && await _keep(period, date, label)) {
        return PlannedResult(period, PlannedOutcome.keptForLater);
      }
      return PlannedResult(period, PlannedOutcome.refused, failure: failure);
    }
  }

  /// Files each period in turn. One refusal does not stop the rest: each
  /// period is its own report, as it would be filed one by one.
  Future<List<PlannedResult>> fileAll(
    List<TodayPeriod> periods,
    String date, {
    required String Function(TodayPeriod period) labelFor,
  }) async {
    final results = <PlannedResult>[];
    for (final period in periods) {
      results.add(await file(period, date, label: labelFor(period)));
    }
    return results;
  }

  Future<bool> _keep(TodayPeriod period, String date, String label) async {
    final me = (await _ref.read(authNotifierProvider.future))?.id;
    if (me == null) return false;

    final topic = period.suggestedTopic!;
    await _ref
        .read(staffOutboxProvider.notifier)
        .add(
          OutboxItem(
            kind: OutboxKind.report,
            key: OutboxItem.reportKey(period.timetableEntryId, date),
            userId: me,
            label: label,
            payload: {
              'timetable_entry_id': period.timetableEntryId,
              'report_date': date,
              'topic_taught': topic.title,
              'syllabus_topic_id': topic.id,
              'homework': null,
              'remarks': null,
            },
            savedAt: DateTime.now(),
          ),
        );
    return true;
  }
}
