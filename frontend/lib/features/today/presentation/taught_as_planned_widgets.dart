import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/l10n/l10n.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/utils/date_format.dart';
import '../../my_teaching/application/staff_outbox.dart';
import '../../my_teaching/application/taught_as_planned.dart';
import '../../my_teaching/data/outbox.dart';
import '../data/models/teacher_day.dart';

/// The periods "Taught as planned" can file now: owed, with a suggested
/// topic, and not already waiting in (or turned back from) the outbox.
List<TodayPeriod> plannedPeriods(TeacherDay day, List<OutboxItem> outbox) {
  final inOutbox = {for (final item in outbox) item.key};
  final date = apiDate(day.date);

  return [
    for (final period in day.periods)
      if (period.canFileAsPlanned && !inOutbox.contains(OutboxItem.reportKey(period.timetableEntryId, date))) period,
  ];
}

String _outboxLabel(BuildContext context, TodayPeriod period) =>
    context.l10n.staffOutboxReportLabel(period.subject, period.classSection, period.periodNumber);

/// Under a period on Today (docs/automation.md, A1): the topic the class is
/// on next, and a button that files the report with it. Tapping the period
/// itself still opens the form, already filled with the same topic.
class AsPlannedLine extends ConsumerStatefulWidget {
  const AsPlannedLine({super.key, required this.period, required this.date});

  final TodayPeriod period;
  final DateTime date;

  @override
  ConsumerState<AsPlannedLine> createState() => _AsPlannedLineState();
}

class _AsPlannedLineState extends ConsumerState<AsPlannedLine> {
  bool _sending = false;

  Future<void> _file() async {
    if (_sending) return;
    setState(() => _sending = true);

    final l10n = context.l10n;
    final messenger = ScaffoldMessenger.of(context);
    final period = widget.period;
    final result = await ref
        .read(taughtAsPlannedProvider)
        .file(period, apiDate(widget.date), label: _outboxLabel(context, period));

    if (mounted) setState(() => _sending = false);

    messenger.showSnackBar(
      SnackBar(
        key: const Key('as-planned-result'),
        content: Text(switch (result.outcome) {
          PlannedOutcome.filed => l10n.staffFiledAsPlanned(period.suggestedTopic!.title),
          PlannedOutcome.keptForLater => l10n.staffReportKeptForLater,
          PlannedOutcome.refused => l10n.staffNotFiledBecause(result.failure!.message),
        }),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final period = widget.period;
    final key = OutboxItem.reportKey(period.timetableEntryId, apiDate(widget.date));
    final inOutbox = ref.watch(staffOutboxProvider).any((item) => item.key == key);
    if (!period.canFileAsPlanned || inOutbox) return const SizedBox.shrink();

    final colors = context.appColors;
    final l10n = context.l10n;

    return Padding(
      padding: const EdgeInsets.only(top: 8),
      child: Wrap(
        crossAxisAlignment: WrapCrossAlignment.center,
        spacing: 8,
        runSpacing: 4,
        children: [
          Text(
            l10n.staffNextTopic(period.suggestedTopic!.title),
            key: Key('today-next-topic-${period.timetableEntryId}'),
            style: TextStyle(fontSize: 13, color: colors.muted),
          ),
          OutlinedButton.icon(
            key: Key('today-as-planned-${period.timetableEntryId}'),
            onPressed: _sending ? null : _file,
            icon: _sending
                ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2))
                : const Icon(Icons.done_all, size: 18),
            label: Text(l10n.staffTaughtAsPlanned),
          ),
        ],
      ),
    );
  }
}

/// Above the periods when two or more can be filed as planned: one button
/// for all of them, after a list of what each will say.
class FileAllAsPlannedButton extends ConsumerStatefulWidget {
  const FileAllAsPlannedButton({super.key, required this.day});

  final TeacherDay day;

  @override
  ConsumerState<FileAllAsPlannedButton> createState() => _FileAllAsPlannedButtonState();
}

class _FileAllAsPlannedButtonState extends ConsumerState<FileAllAsPlannedButton> {
  bool _sending = false;

  Future<void> _fileAll(List<TodayPeriod> periods) async {
    if (_sending) return;

    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => _ConfirmDialog(periods: periods),
    );
    if (confirmed != true || !mounted) return;

    setState(() => _sending = true);
    final l10n = context.l10n;
    final messenger = ScaffoldMessenger.of(context);
    final labels = {for (final period in periods) period.timetableEntryId: _outboxLabel(context, period)};

    final results = await ref
        .read(taughtAsPlannedProvider)
        .fileAll(periods, apiDate(widget.day.date), labelFor: (period) => labels[period.timetableEntryId]!);

    if (mounted) setState(() => _sending = false);

    int count(PlannedOutcome outcome) => results.where((r) => r.outcome == outcome).length;
    final filed = count(PlannedOutcome.filed);
    final kept = count(PlannedOutcome.keptForLater);
    final refused = count(PlannedOutcome.refused);

    messenger.showSnackBar(
      SnackBar(
        key: const Key('file-all-result'),
        content: Text(
          [
            if (filed > 0) l10n.staffFiledCount(filed),
            if (kept > 0) l10n.staffKeptCount(kept),
            if (refused > 0) l10n.staffRefusedCount(refused),
          ].join(', '),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final periods = plannedPeriods(widget.day, ref.watch(staffOutboxProvider));
    if (periods.length < 2) return const SizedBox.shrink();

    return Padding(
      padding: const EdgeInsets.only(bottom: 12),
      child: Align(
        alignment: Alignment.centerLeft,
        child: FilledButton.tonalIcon(
          key: const Key('today-file-all-as-planned'),
          onPressed: _sending ? null : () => _fileAll(periods),
          icon: _sending
              ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2))
              : const Icon(Icons.done_all),
          label: Text(context.l10n.staffFileAllAsPlanned(periods.length)),
        ),
      ),
    );
  }
}

class _ConfirmDialog extends StatelessWidget {
  const _ConfirmDialog({required this.periods});

  final List<TodayPeriod> periods;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final colors = context.appColors;

    return AlertDialog(
      key: const Key('file-all-dialog'),
      title: Text(l10n.staffFileAllTitle),
      content: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(l10n.staffFileAllBody, style: TextStyle(color: colors.muted)),
            const SizedBox(height: 12),
            for (final period in periods)
              ListTile(
                contentPadding: EdgeInsets.zero,
                dense: true,
                title: Text(l10n.staffClassAndPeriod(period.classSection, period.periodNumber)),
                subtitle: Text('${period.subject} - ${period.suggestedTopic!.title}'),
              ),
          ],
        ),
      ),
      actions: [
        TextButton(
          key: const Key('file-all-cancel'),
          onPressed: () => Navigator.of(context).pop(false),
          child: Text(l10n.cancel),
        ),
        FilledButton(
          key: const Key('file-all-confirm'),
          onPressed: () => Navigator.of(context).pop(true),
          child: Text(l10n.staffFileAllConfirm),
        ),
      ],
    );
  }
}
