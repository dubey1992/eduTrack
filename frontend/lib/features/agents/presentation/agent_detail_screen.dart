import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../core/network/paginated_response.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/utils/currency_formatter.dart';
import '../../../core/utils/date_format.dart';
import '../../../core/widgets/async_value_view.dart';
import '../../../core/widgets/pagination_controls.dart';
import '../../../core/widgets/section_header.dart';
import '../../../core/widgets/status_badge.dart';
import '../application/agents_providers.dart';
import '../../agent_portal/presentation/report_list.dart';
import '../data/agent.dart';
import '../data/agents_repository.dart';
import '../data/commission.dart';

/// One agent, for the Super Admin (docs/agents.md, AG2): their schools, what
/// they have earned in each currency, and every commission line.
class AgentDetailScreen extends ConsumerWidget {
  const AgentDetailScreen({super.key, required this.agentId});

  final int agentId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    return AsyncValueView<Agent>(
      value: ref.watch(agentProvider(agentId)),
      onRetry: () => ref.invalidate(agentProvider(agentId)),
      data: (context, agent) => ListView(
        padding: const EdgeInsets.only(bottom: 24),
        children: [
          SectionHeader(
            title: '${agent.name} · ${agent.code}',
            actions: [
              FilledButton.tonalIcon(
                key: const Key('agent-reports'),
                onPressed: () => showDialog<void>(
                  context: context,
                  builder: (dialogContext) => AlertDialog(
                    title: Text('Reports for ${agent.name}'),
                    content: SizedBox(
                      width: 560,
                      child: SingleChildScrollView(
                        child: ReportList(
                          owner: agent.code,
                          fetch: (kind, format) =>
                              ref.read(agentsRepositoryProvider).agentReport(agent.id, kind, format),
                        ),
                      ),
                    ),
                    actions: [
                      TextButton(onPressed: () => Navigator.of(dialogContext).pop(), child: const Text('Close')),
                    ],
                  ),
                ),
                icon: const Icon(Icons.download_outlined),
                label: const Text('Reports'),
              ),
              TextButton.icon(
                onPressed: () => context.go('/agents'),
                icon: const Icon(Icons.arrow_back),
                label: const Text('All agents'),
              ),
            ],
          ),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 20),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Text(
                  '${agent.email} · ${agent.mobile} · standard commission ${agent.rateLabel} · ${agent.status.label}',
                  style: TextStyle(color: context.appColors.muted),
                ),
                const SizedBox(height: 16),
                _Figures(agentId: agentId),
                const SizedBox(height: 16),
                _Schools(agentId: agentId),
                const SizedBox(height: 16),
                _Lines(agentId: agentId),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _Figures extends ConsumerWidget {
  const _Figures({required this.agentId});

  final int agentId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    return AsyncValueView<List<CommissionTotals>>(
      value: ref.watch(agentCommissionSummaryProvider(agentId)),
      onRetry: () => ref.invalidate(agentCommissionSummaryProvider(agentId)),
      isEmpty: (rows) => rows.isEmpty,
      emptyBuilder: (context) => Card(
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Text('No commission yet.', style: TextStyle(color: context.appColors.muted)),
        ),
      ),
      data: (context, rows) => Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          for (final row in rows)
            Card(
              key: Key('agent-figures-${row.currencyCode}'),
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Wrap(
                  spacing: 28,
                  runSpacing: 12,
                  children: [
                    for (final (label, value) in [
                      ('Earned', row.earned),
                      ('Pending', row.pending),
                      ('Available', row.available),
                      ('Requested', row.requested),
                      ('Paid', row.paid),
                    ])
                      Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(label, style: TextStyle(color: context.appColors.muted, fontSize: 12)),
                          Text(formatCurrency(value, row.currencyCode), style: Theme.of(context).textTheme.titleMedium),
                        ],
                      ),
                  ],
                ),
              ),
            ),
        ],
      ),
    );
  }
}

class _Schools extends ConsumerWidget {
  const _Schools({required this.agentId});

  final int agentId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final muted = context.appColors.muted;

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('Schools', style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: 8),
            AsyncValueView<List<AgentAssignment>>(
              value: ref.watch(agentSchoolsProvider(agentId)),
              onRetry: () => ref.invalidate(agentSchoolsProvider(agentId)),
              isEmpty: (rows) => rows.isEmpty,
              emptyBuilder: (context) => Text(
                'No schools yet. Give them one from the school\'s page under Schools.',
                style: TextStyle(color: muted),
              ),
              data: (context, rows) => Column(
                children: [
                  for (final period in rows)
                    ListTile(
                      key: Key('agent-school-${period.id}'),
                      contentPadding: EdgeInsets.zero,
                      title: Text(period.schoolName),
                      subtitle: Text(
                        [
                          period.rateLabel,
                          'from ${formatDate(period.startsAt)}',
                          if (period.endsAt != null) 'to ${formatDate(period.endsAt!)}',
                        ].join(' · '),
                        style: TextStyle(color: muted),
                      ),
                      trailing: period.isCurrent
                          ? const StatusBadge(label: 'Now', tone: BadgeTone.success)
                          : period.isUpcoming
                          ? const StatusBadge(label: 'Starts later', tone: BadgeTone.info)
                          : const StatusBadge(label: 'Ended', tone: BadgeTone.neutral),
                      onTap: () => context.go('/schools/${period.schoolId}'),
                    ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _Lines extends ConsumerStatefulWidget {
  const _Lines({required this.agentId});

  final int agentId;

  @override
  ConsumerState<_Lines> createState() => _LinesState();
}

class _LinesState extends ConsumerState<_Lines> {
  CommissionStatus? _status;
  int _page = 1;
  int _perPage = 20;

  @override
  Widget build(BuildContext context) {
    final query = (agentId: widget.agentId, status: _status, page: _page, perPage: _perPage);
    final muted = context.appColors.muted;

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Wrap(
              spacing: 12,
              runSpacing: 8,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                Text('Commission', style: Theme.of(context).textTheme.titleMedium),
                SegmentedButton<CommissionStatus?>(
                  segments: [
                    const ButtonSegment(value: null, label: Text('All')),
                    for (final status in CommissionStatus.values)
                      ButtonSegment(value: status, label: Text(status.label)),
                  ],
                  selected: {_status},
                  onSelectionChanged: (selected) => setState(() {
                    _status = selected.first;
                    _page = 1;
                  }),
                ),
              ],
            ),
            const SizedBox(height: 8),
            AsyncValueView<PaginatedResponse<CommissionLine>>(
              value: ref.watch(agentCommissionsProvider(query)),
              onRetry: () => ref.invalidate(agentCommissionsProvider(query)),
              isEmpty: (page) => page.items.isEmpty,
              emptyBuilder: (context) => Padding(
                padding: const EdgeInsets.symmetric(vertical: 12),
                child: Text(
                  _status == null
                      ? 'No commission yet. It appears when a school of theirs pays maintenance.'
                      : 'Nothing ${_status!.label.toLowerCase()}.',
                  style: TextStyle(color: muted),
                ),
              ),
              data: (context, page) => Column(
                children: [
                  for (final line in page.items) _LineTile(line: line),
                  PaginationControls(
                    currentPage: page.currentPage,
                    lastPage: page.lastPage,
                    total: page.total,
                    perPage: page.perPage,
                    onPageChanged: (value) => setState(() => _page = value),
                    onPerPageChanged: (value) => setState(() {
                      _perPage = value;
                      _page = 1;
                    }),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _LineTile extends StatelessWidget {
  const _LineTile({required this.line});

  final CommissionLine line;

  BadgeTone get _tone => switch (line.status) {
    CommissionStatus.pending => BadgeTone.warning,
    CommissionStatus.available => BadgeTone.success,
    CommissionStatus.requested => BadgeTone.info,
    CommissionStatus.paid => BadgeTone.neutral,
  };

  @override
  Widget build(BuildContext context) {
    final colors = context.appColors;
    final note = line.cycleNote;

    return ListTile(
      key: Key('commission-line-${line.id}'),
      contentPadding: EdgeInsets.zero,
      title: Text(
        line.isReversal ? '${line.schoolName} - reversed' : line.schoolName,
        style: TextStyle(color: line.isReversal ? colors.danger : null),
      ),
      subtitle: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            [
              '${line.maintenanceLabel} paid ${formatIsoDate(line.paymentDate)}',
              '${formatCurrency(line.baseAmount, line.currencyCode)} at ${percent(line.rate)}',
              if (line.status == CommissionStatus.pending) 'available ${formatIsoDate(line.availableOn)}',
            ].join(' · '),
            style: TextStyle(color: colors.muted, fontSize: 12),
          ),
          if (note != null)
            Row(
              children: [
                Icon(Icons.warning_amber_rounded, size: 14, color: colors.warning),
                const SizedBox(width: 4),
                Expanded(
                  child: Text(note, style: TextStyle(color: colors.warning, fontSize: 12)),
                ),
              ],
            ),
        ],
      ),
      trailing: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          StatusBadge(label: line.status.label, tone: _tone),
          const SizedBox(width: 12),
          Text(
            formatCurrency(line.amount, line.currencyCode),
            style: Theme.of(context).textTheme.titleSmall?.copyWith(color: line.isReversal ? colors.danger : null),
          ),
        ],
      ),
    );
  }
}
