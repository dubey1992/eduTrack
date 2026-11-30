import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../core/network/paginated_response.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/utils/currency_formatter.dart';
import '../../../core/utils/date_format.dart';
import '../../../core/widgets/async_value_view.dart';
import '../../../core/widgets/debounced_search_field.dart';
import '../../../core/widgets/pagination_controls.dart';
import '../../../core/widgets/section_header.dart';
import '../../../core/widgets/status_badge.dart';
import '../../../core/errors/failure.dart';
import '../../agent_portal/presentation/report_list.dart';
import '../application/agents_providers.dart';
import '../data/agents_repository.dart';
import '../data/agent.dart';
import 'agent_dialogs.dart';
import 'agent_form_dialog.dart';

/// The Super Admin's agents (docs/agents.md, AG1): add, edit, pause or end
/// an agent's account, and the commission rules every agent works under.
class AgentsScreen extends ConsumerStatefulWidget {
  const AgentsScreen({super.key});

  @override
  ConsumerState<AgentsScreen> createState() => _AgentsScreenState();
}

class _AgentsScreenState extends ConsumerState<AgentsScreen> {
  final _search = TextEditingController();
  String _searchText = '';
  AgentStatus? _status;
  int _page = 1;
  int _perPage = 20;

  AgentsQuery get _query => (search: _searchText, status: _status, page: _page, perPage: _perPage);

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  void _filter(VoidCallback change) => setState(() {
    change();
    _page = 1;
  });

  void _saved(String message) {
    ref.invalidate(agentsProvider);
    ScaffoldMessenger.maybeOf(context)?.showSnackBar(SnackBar(content: Text(message)));
  }

  Future<void> _downloadAll(String format) async {
    try {
      final bytes = await ref.read(agentsRepositoryProvider).allAgentsReport(format);
      ref.read(reportSaverProvider)(
        'commission-all-agents.$format',
        bytes,
        format == 'pdf' ? 'application/pdf' : 'text/csv',
      );
      if (mounted) {
        ScaffoldMessenger.maybeOf(context)
            ?.showSnackBar(const SnackBar(content: Text('Commission report downloaded.')));
      }
    } on Failure catch (failure) {
      debugPrint('The commission report could not be downloaded: ${failure.code}');
      if (mounted) ScaffoldMessenger.maybeOf(context)?.showSnackBar(SnackBar(content: Text(failure.message)));
    }
  }

  Future<void> _add() async {
    final saved = await showDialog<Agent>(context: context, builder: (_) => const AgentFormDialog());
    if (saved != null && mounted) _saved('${saved.name} added as ${saved.code}.');
  }

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        SectionHeader(
          title: 'Agents',
          actions: [
            PopupMenuButton<String>(
              key: const Key('agents-commission-report'),
              tooltip: 'Commission across every agent',
              onSelected: (format) => _downloadAll(format),
              itemBuilder: (_) => const [
                PopupMenuItem(value: 'pdf', child: Text('Commission report (PDF)')),
                PopupMenuItem(value: 'csv', child: Text('Commission report (CSV)')),
              ],
              child: const Padding(
                padding: EdgeInsets.symmetric(horizontal: 12, vertical: 8),
                child: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [Icon(Icons.download_outlined, size: 18), SizedBox(width: 6), Text('Commission report')],
                ),
              ),
            ),
            FilledButton.icon(
              key: const Key('agents-add'),
              onPressed: _add,
              icon: const Icon(Icons.person_add_alt_1_outlined),
              label: const Text('Add agent'),
            ),
          ],
        ),
        const _DashboardCards(),
        const _RulesLine(),
        Padding(
          padding: const EdgeInsets.fromLTRB(20, 0, 20, 12),
          child: Wrap(
            spacing: 12,
            runSpacing: 12,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              SizedBox(
                width: 320,
                child: DebouncedSearchField(
                  controller: _search,
                  label: 'Name, number, email or mobile',
                  onSearch: (text) => _filter(() => _searchText = text),
                ),
              ),
              SegmentedButton<AgentStatus?>(
                segments: [
                  const ButtonSegment(value: null, label: Text('All')),
                  for (final status in AgentStatus.values) ButtonSegment(value: status, label: Text(status.label)),
                ],
                selected: {_status},
                onSelectionChanged: (selected) => _filter(() => _status = selected.first),
              ),
            ],
          ),
        ),
        Expanded(
          child: AsyncValueView<PaginatedResponse<Agent>>(
            value: ref.watch(agentsProvider(_query)),
            onRetry: () => ref.invalidate(agentsProvider(_query)),
            isEmpty: (page) => page.items.isEmpty,
            emptyBuilder: (context) => Center(
              child: Padding(
                padding: const EdgeInsets.all(24),
                child: Text(
                  _searchText.isNotEmpty || _status != null
                      ? 'No agent matches these filters.'
                      : 'No agents yet. Add the people who sign schools up for School365AI.',
                  textAlign: TextAlign.center,
                  style: TextStyle(color: context.appColors.muted),
                ),
              ),
            ),
            data: (context, page) => Column(
              children: [
                Expanded(
                  child: ListView.separated(
                    padding: const EdgeInsets.fromLTRB(20, 0, 20, 12),
                    itemCount: page.items.length,
                    separatorBuilder: (_, _) => const SizedBox(height: 8),
                    itemBuilder: (context, index) => _AgentCard(agent: page.items[index], onSaved: _saved),
                  ),
                ),
                PaginationControls(
                  currentPage: page.currentPage,
                  lastPage: page.lastPage,
                  total: page.total,
                  perPage: page.perPage,
                  onPageChanged: (value) => setState(() => _page = value),
                  onPerPageChanged: (value) => _filter(() => _perPage = value),
                ),
              ],
            ),
          ),
        ),
      ],
    );
  }
}

/// The brief's Super Admin dashboard (section 9): agents, schools,
/// commission and payout requests.
class _DashboardCards extends ConsumerWidget {
  const _DashboardCards();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final data = ref.watch(agentsDashboardProvider).value;
    if (data == null) return const SizedBox.shrink();
    final muted = context.appColors.muted;

    Widget card(String label, String value, {String? note, Key? key}) => SizedBox(
      width: 200,
      child: Card(
        key: key,
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(label, style: TextStyle(color: muted, fontSize: 12)),
              const SizedBox(height: 4),
              Text(value, style: Theme.of(context).textTheme.titleMedium),
              if (note != null) Text(note, style: TextStyle(color: muted, fontSize: 11)),
            ],
          ),
        ),
      ),
    );

    return Padding(
      padding: const EdgeInsets.fromLTRB(20, 0, 20, 12),
      child: Wrap(
        spacing: 10,
        runSpacing: 10,
        children: [
          card(
            'Agents',
            '${data.agents}',
            note: '${data.active} active · ${data.disabled} disabled · ${data.deactivated} deactivated',
            key: const Key('agents-card-agents'),
          ),
          card('Schools assigned', '${data.schoolsAssigned}'),
          for (final totals in data.commission) ...[
            card('Commission generated', formatCurrency(totals.earned, totals.currencyCode)),
            card('Available to agents', formatCurrency(totals.available, totals.currencyCode)),
          ],
          card(
            'Payout requests',
            '${data.waiting} waiting',
            note: '${data.approved} approved · ${data.paid} paid · ${data.requests} in all',
            key: const Key('agents-card-requests'),
          ),
        ],
      ),
    );
  }
}

/// "Commission is held 30 days. Smallest payout 100." - with Edit.
class _RulesLine extends ConsumerWidget {
  const _RulesLine();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final settings = ref.watch(agentSettingsProvider).value;
    if (settings == null) return const SizedBox.shrink();
    final minimum = double.tryParse(settings.payoutMinimum) ?? 0;
    final minimumText = minimum == minimum.roundToDouble() ? minimum.toStringAsFixed(0) : settings.payoutMinimum;

    return Padding(
      padding: const EdgeInsets.fromLTRB(20, 0, 20, 12),
      child: Row(
        children: [
          Icon(Icons.rule_outlined, size: 18, color: context.appColors.muted),
          const SizedBox(width: 8),
          Expanded(
            child: Text(
              'Commission is held ${settings.commissionHoldDays} '
              'day${settings.commissionHoldDays == 1 ? '' : 's'} after a school pays. '
              'Smallest payout request: $minimumText in the school\'s currency.',
              key: const Key('agents-rules'),
              style: TextStyle(color: context.appColors.muted),
            ),
          ),
          TextButton(
            key: const Key('agents-rules-edit'),
            onPressed: () async {
              final saved = await showDialog<AgentSettings>(
                context: context,
                builder: (_) => AgentSettingsDialog(settings: settings),
              );
              if (saved != null) {
                ref.invalidate(agentSettingsProvider);
                if (context.mounted) {
                  ScaffoldMessenger.maybeOf(context)
                      ?.showSnackBar(const SnackBar(content: Text('Commission rules saved.')));
                }
              }
            },
            child: const Text('Edit'),
          ),
        ],
      ),
    );
  }
}

class _AgentCard extends StatelessWidget {
  const _AgentCard({required this.agent, required this.onSaved});

  final Agent agent;
  final void Function(String message) onSaved;

  BadgeTone get _tone => switch (agent.status) {
    AgentStatus.active => BadgeTone.success,
    AgentStatus.disabled => BadgeTone.warning,
    AgentStatus.deactivated => BadgeTone.neutral,
  };

  Future<void> _status(BuildContext context, AgentStatus status) async {
    final saved = await showDialog<Agent>(
      context: context,
      builder: (_) => AgentStatusDialog(agent: agent, status: status),
    );
    if (saved != null) onSaved('${saved.name} is now ${saved.status.label.toLowerCase()}.');
  }

  @override
  Widget build(BuildContext context) {
    final muted = context.appColors.muted;
    final ended = agent.status == AgentStatus.deactivated;

    return Card(
      key: Key('agent-${agent.id}'),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: () => context.go('/agents/${agent.id}'),
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Row(
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Wrap(
                      spacing: 8,
                      crossAxisAlignment: WrapCrossAlignment.center,
                      children: [
                        Text(agent.name, style: Theme.of(context).textTheme.titleSmall),
                        Text(agent.code, style: TextStyle(color: muted)),
                        StatusBadge(label: agent.status.label, tone: _tone),
                      ],
                    ),
                    const SizedBox(height: 4),
                    Text('${agent.email} · ${agent.mobile}', style: TextStyle(color: muted, fontSize: 13)),
                    Text(
                      'Default commission ${agent.rateLabel} · '
                      '${agent.schoolsCount} school${agent.schoolsCount == 1 ? '' : 's'} · '
                      'joined ${formatIsoDate(agent.joinedOn)}',
                      style: TextStyle(color: muted, fontSize: 13),
                    ),
                    if ((agent.notes ?? '').isNotEmpty)
                      Text(
                        agent.notes!,
                        style: TextStyle(color: muted, fontSize: 12, fontStyle: FontStyle.italic),
                      ),
                  ],
                ),
              ),
              if (!ended)
                PopupMenuButton<String>(
                  key: Key('agent-actions-${agent.id}'),
                  tooltip: 'Actions',
                  onSelected: (action) async {
                    switch (action) {
                      case 'edit':
                        final saved = await showDialog<Agent>(
                          context: context,
                          builder: (_) => AgentFormDialog(agent: agent),
                        );
                        if (saved != null) onSaved('${saved.name} saved.');
                      case 'enable':
                        if (context.mounted) await _status(context, AgentStatus.active);
                      case 'disable':
                        if (context.mounted) await _status(context, AgentStatus.disabled);
                      case 'deactivate':
                        if (context.mounted) await _status(context, AgentStatus.deactivated);
                    }
                  },
                  itemBuilder: (_) => [
                    const PopupMenuItem(value: 'edit', child: Text('Edit')),
                    if (agent.status == AgentStatus.disabled)
                      const PopupMenuItem(value: 'enable', child: Text('Switch back on'))
                    else
                      const PopupMenuItem(value: 'disable', child: Text('Disable')),
                    const PopupMenuItem(value: 'deactivate', child: Text('Deactivate')),
                  ],
                ),
            ],
          ),
        ),
      ),
    );
  }
}
