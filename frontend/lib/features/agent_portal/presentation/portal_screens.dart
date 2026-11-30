import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../core/theme/app_colors.dart';
import '../../../core/utils/currency_formatter.dart';
import '../../../core/utils/date_format.dart';
import '../../../core/widgets/async_value_view.dart';
import '../../../core/widgets/horizontal_scroll_table.dart';
import '../../../core/widgets/status_badge.dart';
import '../../agents/data/commission.dart';
import '../application/portal_providers.dart';
import '../data/portal_models.dart';
import '../data/portal_repository.dart';
import 'portal_notices_screen.dart';
import 'portal_widgets.dart';
import 'report_list.dart';

/// The Agent Portal's front page (docs/agents.md, AG3): their schools and
/// their money, narrowed by date, school and billing cycle, and the latest
/// commission below.
class PortalDashboardScreen extends ConsumerStatefulWidget {
  const PortalDashboardScreen({super.key});

  @override
  ConsumerState<PortalDashboardScreen> createState() => _PortalDashboardScreenState();
}

class _PortalDashboardScreenState extends ConsumerState<PortalDashboardScreen> {
  PortalFilters _filters = const PortalFilters();

  @override
  Widget build(BuildContext context) {
    final colors = context.appColors;

    return ListView(
      padding: const EdgeInsets.all(20),
      children: [
        const UnreadNoticesBanner(),
        PortalFilterBar(filters: _filters, onChanged: (filters) => setState(() => _filters = filters)),
        const SizedBox(height: 16),
        AsyncValueView<PortalDashboard>(
          value: ref.watch(portalDashboardProvider(_filters)),
          onRetry: () => ref.invalidate(portalDashboardProvider(_filters)),
          data: (context, dashboard) => Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Wrap(
                spacing: 12,
                runSpacing: 12,
                children: [
                  PortalFigure(
                    key: const Key('portal-figure-schools'),
                    label: 'Assigned schools',
                    value: '${dashboard.schoolsCount}',
                  ),
                  if (dashboard.totals.isEmpty)
                    const PortalFigure(label: 'Total commission earned', value: '-', note: 'Nothing yet'),
                ],
              ),
              for (final totals in dashboard.totals) ...[
                const SizedBox(height: 12),
                Wrap(
                  key: Key('portal-figures-${totals.currencyCode}'),
                  spacing: 12,
                  runSpacing: 12,
                  children: [
                    PortalFigure(
                      label: 'Total commission earned',
                      value: formatCurrency(totals.earned, totals.currencyCode),
                    ),
                    PortalFigure(
                      label: 'Available to request',
                      value: formatCurrency(totals.available, totals.currencyCode),
                      accent: colors.success,
                      note: 'Past the holding period',
                    ),
                    PortalFigure(
                      label: 'Pending',
                      value: formatCurrency(totals.pending, totals.currencyCode),
                      note: 'Still in the holding period',
                    ),
                    PortalFigure(
                      label: 'Requested',
                      value: formatCurrency(totals.requested, totals.currencyCode),
                      note: 'In a payout request',
                    ),
                    PortalFigure(label: 'Paid', value: formatCurrency(totals.paid, totals.currencyCode)),
                  ],
                ),
              ],
            ],
          ),
        ),
        const SizedBox(height: 20),
        Text('Commission', style: Theme.of(context).textTheme.titleMedium),
        const SizedBox(height: 4),
        Card(
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
            child: PortalLines(filters: _filters),
          ),
        ),
      ],
    );
  }
}

/// Every school the agent has, or had.
class PortalSchoolsScreen extends ConsumerWidget {
  const PortalSchoolsScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final muted = context.appColors.muted;

    return AsyncValueView<List<OwnSchool>>(
      value: ref.watch(portalSchoolsProvider),
      onRetry: () => ref.invalidate(portalSchoolsProvider),
      isEmpty: (schools) => schools.isEmpty,
      emptyBuilder: (context) => Center(
        child: Padding(
          padding: const EdgeInsets.all(24),
          child: Text(
            'No schools yet. School365AI adds a school here once it is assigned to you.',
            textAlign: TextAlign.center,
            style: TextStyle(color: muted),
          ),
        ),
      ),
      data: (context, schools) => ListView.separated(
        padding: const EdgeInsets.all(20),
        itemCount: schools.length,
        separatorBuilder: (_, _) => const SizedBox(height: 8),
        itemBuilder: (context, index) {
          final school = schools[index];
          return Card(
            key: Key('portal-school-${school.id}'),
            clipBehavior: Clip.antiAlias,
            child: ListTile(
              contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
              title: Text(school.name),
              subtitle: Text(
                [
                  if (school.city.isNotEmpty) school.city,
                  school.cycleLabel,
                  'commission ${percent(school.rate)}',
                ].join(' · '),
                style: TextStyle(color: muted),
              ),
              trailing: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Column(
                    mainAxisAlignment: MainAxisAlignment.center,
                    crossAxisAlignment: CrossAxisAlignment.end,
                    children: [
                      for (final entry in school.earned.entries)
                        Text(formatCurrency(entry.value, entry.key), style: Theme.of(context).textTheme.titleSmall),
                      if (school.earned.isEmpty) Text('Nothing earned yet', style: TextStyle(color: muted)),
                    ],
                  ),
                  const SizedBox(width: 12),
                  StatusBadge(
                    label: school.isCurrent ? 'Yours now' : 'Earlier',
                    tone: school.isCurrent ? BadgeTone.success : BadgeTone.neutral,
                  ),
                ],
              ),
              onTap: () => context.go('/agent/schools/${school.id}'),
            ),
          );
        },
      ),
    );
  }
}

/// One of the agent's schools: their time with it, and its commission.
class PortalSchoolScreen extends ConsumerStatefulWidget {
  const PortalSchoolScreen({super.key, required this.schoolId});

  final int schoolId;

  @override
  ConsumerState<PortalSchoolScreen> createState() => _PortalSchoolScreenState();
}

class _PortalSchoolScreenState extends ConsumerState<PortalSchoolScreen> {
  late PortalFilters _filters = PortalFilters(schoolId: widget.schoolId);

  @override
  Widget build(BuildContext context) {
    final muted = context.appColors.muted;

    return AsyncValueView<OwnSchool>(
      value: ref.watch(portalSchoolProvider(widget.schoolId)),
      onRetry: () => ref.invalidate(portalSchoolProvider(widget.schoolId)),
      data: (context, school) => ListView(
        padding: const EdgeInsets.all(20),
        children: [
          Row(
            children: [
              Expanded(child: Text(school.name, style: Theme.of(context).textTheme.headlineSmall)),
              TextButton.icon(
                onPressed: () => context.go('/agent/schools'),
                icon: const Icon(Icons.arrow_back),
                label: const Text('My schools'),
              ),
            ],
          ),
          Text(
            ['School no. ${school.id}', if (school.city.isNotEmpty) school.city, school.cycleLabel].join(' · '),
            style: TextStyle(color: muted),
          ),
          const SizedBox(height: 12),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text('Your time with this school', style: Theme.of(context).textTheme.titleMedium),
                  for (final period in school.periods)
                    Padding(
                      padding: const EdgeInsets.only(top: 8),
                      child: Text(
                        [
                          percent(period.rate),
                          'from ${formatDate(period.startsAt)}',
                          if (period.endsAt != null) 'to ${formatDate(period.endsAt!)}',
                          if (period.isCurrent) 'now',
                          if (period.isUpcoming) 'starts later',
                        ].join(' · '),
                      ),
                    ),
                  const SizedBox(height: 8),
                  Text(
                    school.earned.isEmpty
                        ? 'Nothing earned from this school yet.'
                        : 'Earned: ${[for (final e in school.earned.entries) formatCurrency(e.value, e.key)].join(' + ')}',
                    style: Theme.of(context).textTheme.titleSmall,
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 16),
          PortalFilterBar(
            filters: _filters,
            showSchool: false,
            onChanged: (filters) => setState(() => _filters = filters.copyWith(schoolId: () => widget.schoolId)),
          ),
          const SizedBox(height: 8),
          Card(
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
              child: PortalLines(filters: _filters, showSchool: false),
            ),
          ),
        ],
      ),
    );
  }
}

/// Every commission line, with every filter.
class PortalCommissionScreen extends StatefulWidget {
  const PortalCommissionScreen({super.key});

  @override
  State<PortalCommissionScreen> createState() => _PortalCommissionScreenState();
}

class _PortalCommissionScreenState extends State<PortalCommissionScreen> {
  PortalFilters _filters = const PortalFilters();

  @override
  Widget build(BuildContext context) {
    return ListView(
      padding: const EdgeInsets.all(20),
      children: [
        PortalFilterBar(filters: _filters, onChanged: (filters) => setState(() => _filters = filters)),
        const SizedBox(height: 12),
        Card(
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
            child: PortalLines(filters: _filters),
          ),
        ),
      ],
    );
  }
}

/// Commission by month or by year: earned, and where it stands.
class PortalSummaryScreen extends ConsumerStatefulWidget {
  const PortalSummaryScreen({super.key});

  @override
  ConsumerState<PortalSummaryScreen> createState() => _PortalSummaryScreenState();
}

class _PortalSummaryScreenState extends ConsumerState<PortalSummaryScreen> {
  String _period = 'month';
  PortalFilters _filters = const PortalFilters();

  @override
  Widget build(BuildContext context) {
    final query = (period: _period, filters: _filters);
    final muted = context.appColors.muted;

    return ListView(
      padding: const EdgeInsets.all(20),
      children: [
        Wrap(
          spacing: 12,
          runSpacing: 12,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: [
            SegmentedButton<String>(
              key: const Key('portal-summary-period'),
              segments: const [
                ButtonSegment(value: 'month', label: Text('Monthly')),
                ButtonSegment(value: 'year', label: Text('Annual')),
              ],
              selected: {_period},
              onSelectionChanged: (selected) => setState(() => _period = selected.first),
            ),
            PortalFilterBar(
              filters: _filters,
              showStatus: false,
              onChanged: (filters) => setState(() => _filters = filters),
            ),
          ],
        ),
        const SizedBox(height: 12),
        AsyncValueView<List<SummaryRow>>(
          value: ref.watch(portalSummaryProvider(query)),
          onRetry: () => ref.invalidate(portalSummaryProvider(query)),
          isEmpty: (rows) => rows.isEmpty,
          emptyBuilder: (context) => Padding(
            padding: const EdgeInsets.all(24),
            child: Text('No commission in this view yet.', style: TextStyle(color: muted)),
          ),
          data: (context, rows) => Card(
            child: HorizontalScrollTable(
              child: DataTable(
                key: const Key('portal-summary-table'),
                columns: const [
                  DataColumn(label: Text('Period')),
                  DataColumn(label: Text('Earned'), numeric: true),
                  DataColumn(label: Text('Pending'), numeric: true),
                  DataColumn(label: Text('Available'), numeric: true),
                  DataColumn(label: Text('Requested'), numeric: true),
                  DataColumn(label: Text('Paid'), numeric: true),
                ],
                rows: [
                  for (final row in rows)
                    DataRow(
                      cells: [
                        DataCell(Text(row.label)),
                        for (final value in [row.earned, row.pending, row.available, row.requested, row.paid])
                          DataCell(Text(formatCurrency(value, row.currencyCode))),
                      ],
                    ),
                ],
              ),
            ),
          ),
        ),
        const SizedBox(height: 8),
        Text(
          'By the day each commission was earned. Amounts in different currencies are never added together.',
          style: TextStyle(color: muted, fontSize: 12),
        ),
      ],
    );
  }
}

/// The agent's reports and statement, as PDF or CSV, for the dates, school
/// and billing cycle chosen.
class PortalReportsScreen extends ConsumerStatefulWidget {
  const PortalReportsScreen({super.key, required this.owner});

  /// The agent's number, for the files' names.
  final String owner;

  @override
  ConsumerState<PortalReportsScreen> createState() => _PortalReportsScreenState();
}

class _PortalReportsScreenState extends ConsumerState<PortalReportsScreen> {
  PortalFilters _filters = const PortalFilters();

  @override
  Widget build(BuildContext context) {
    return ListView(
      padding: const EdgeInsets.all(20),
      children: [
        PortalFilterBar(
          filters: _filters,
          showStatus: false,
          onChanged: (filters) => setState(() => _filters = filters),
        ),
        const SizedBox(height: 12),
        Card(
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
            child: ReportList(
              owner: widget.owner,
              fetch: (kind, format) => ref.read(portalRepositoryProvider).report(kind, format, _filters),
            ),
          ),
        ),
      ],
    );
  }
}
