import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/failure.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/utils/date_format.dart';
import '../../../core/widgets/async_value_view.dart';
import '../../../core/widgets/dialog_message.dart';
import '../application/agents_providers.dart';
import '../data/agent.dart';
import '../data/agents_repository.dart';
import '../data/commission.dart';

/// The school's agent on its page (docs/agents.md, AG2): who has it, at what
/// rate and since when, who is to come, and every period before. The Super
/// Admin's only - the page shows it to nobody else.
class SchoolAgentCard extends ConsumerWidget {
  const SchoolAgentCard({super.key, required this.schoolId, required this.schoolName});

  final int schoolId;
  final String schoolName;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final theme = Theme.of(context);
    final muted = context.appColors.muted;

    return Card(
      key: const Key('school-agent-card'),
      child: Padding(
        padding: const EdgeInsets.all(18),
        child: AsyncValueView<List<AgentAssignment>>(
          value: ref.watch(schoolAgentProvider(schoolId)),
          onRetry: () => ref.invalidate(schoolAgentProvider(schoolId)),
          data: (context, periods) {
            final current = periods.where((p) => p.isCurrent).firstOrNull;
            final upcoming = periods.where((p) => p.isUpcoming).firstOrNull;
            final past = [
              for (final p in periods)
                if (!p.isCurrent && !p.isUpcoming) p,
            ];

            Future<void> open(Widget dialog, String done) async {
              final saved = await showDialog<bool>(context: context, builder: (_) => dialog);
              if (saved == true) {
                ref.invalidate(schoolAgentProvider(schoolId));
                if (context.mounted) {
                  ScaffoldMessenger.maybeOf(context)?.showSnackBar(SnackBar(content: Text(done)));
                }
              }
            }

            return Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisSize: MainAxisSize.min,
              children: [
                Row(
                  children: [
                    Expanded(child: Text('Agent', style: theme.textTheme.titleMedium)),
                    if (current != null || upcoming != null)
                      TextButton(
                        key: const Key('school-agent-end'),
                        onPressed: () => open(
                          EndSchoolAgentDialog(schoolId: schoolId, period: (current ?? upcoming)!),
                          '$schoolName has no agent from the day you chose.',
                        ),
                        child: const Text('End'),
                      ),
                    const SizedBox(width: 8),
                    FilledButton.tonal(
                      key: const Key('school-agent-assign'),
                      onPressed: () => open(
                        AssignAgentDialog(schoolId: schoolId, schoolName: schoolName, current: current),
                        'Agent saved for $schoolName.',
                      ),
                      child: Text(current == null && upcoming == null ? 'Assign agent' : 'Change agent or rate'),
                    ),
                  ],
                ),
                const SizedBox(height: 8),
                if (current == null && upcoming == null)
                  Text(
                    'No agent. Payments recorded while the school has none earn no commission.',
                    style: TextStyle(color: muted),
                  ),
                if (current != null) _Period(period: current, heading: 'Now'),
                if (upcoming != null) _Period(period: upcoming, heading: 'From ${formatDate(upcoming.startsAt)}'),
                if (past.isNotEmpty) ...[
                  const SizedBox(height: 8),
                  ExpansionTile(
                    key: const Key('school-agent-history'),
                    tilePadding: EdgeInsets.zero,
                    title: Text('Earlier (${past.length})', style: TextStyle(color: muted)),
                    children: [for (final period in past) _Period(period: period)],
                  ),
                ],
              ],
            );
          },
        ),
      ),
    );
  }
}

class _Period extends StatelessWidget {
  const _Period({required this.period, this.heading});

  final AgentAssignment period;
  final String? heading;

  @override
  Widget build(BuildContext context) {
    final muted = context.appColors.muted;
    final ends = period.endsAt;

    return ListTile(
      key: Key('school-agent-period-${period.id}'),
      contentPadding: EdgeInsets.zero,
      leading: const Icon(Icons.handshake_outlined),
      title: Text('${period.agentName} · ${period.agentCode} · ${period.rateLabel}'),
      subtitle: Text(
        [
          ?heading,
          'from ${formatDate(period.startsAt)}',
          if (ends != null) 'to ${formatDate(ends)}',
          if ((period.endReason ?? '').isNotEmpty) period.endReason!,
        ].join(' · '),
        style: TextStyle(color: muted),
      ),
    );
  }
}

String _iso(DateTime day) =>
    '${day.year}-${day.month.toString().padLeft(2, '0')}-${day.day.toString().padLeft(2, '0')}';

/// Gives the school to an agent, or changes the agent or the rate, from
/// today or a later day. Returns true once saved.
class AssignAgentDialog extends ConsumerStatefulWidget {
  const AssignAgentDialog({super.key, required this.schoolId, required this.schoolName, this.current});

  final int schoolId;
  final String schoolName;
  final AgentAssignment? current;

  @override
  ConsumerState<AssignAgentDialog> createState() => _AssignAgentDialogState();
}

class _AssignAgentDialogState extends ConsumerState<AssignAgentDialog> {
  final _formKey = GlobalKey<FormState>();
  final _rate = TextEditingController();
  final _reason = TextEditingController();
  int? _agentId;
  DateTime _startsOn = DateUtils.dateOnly(DateTime.now());
  bool _saving = false;
  String? _error;
  Map<String, List<String>> _fieldErrors = const {};

  @override
  void initState() {
    super.initState();
    final current = widget.current;
    if (current != null) {
      _agentId = current.agentId;
      _rate.text = current.commissionRate;
    }
  }

  @override
  void dispose() {
    _rate.dispose();
    _reason.dispose();
    super.dispose();
  }

  void _choose(int? agentId, List<Agent> agents) {
    setState(() {
      _agentId = agentId;
      final agent = agents.where((a) => a.id == agentId).firstOrNull;
      if (agent != null) _rate.text = agent.defaultCommissionRate;
    });
  }

  Future<void> _pick() async {
    final today = DateUtils.dateOnly(DateTime.now());
    final picked = await showDatePicker(
      context: context,
      initialDate: _startsOn,
      firstDate: today,
      lastDate: DateTime(2100),
    );
    if (picked != null) setState(() => _startsOn = picked);
  }

  Future<void> _save() async {
    if (_saving || !_formKey.currentState!.validate()) return;
    setState(() {
      _saving = true;
      _error = null;
      _fieldErrors = const {};
    });
    try {
      final reason = _reason.text.trim();
      await ref
          .read(agentsRepositoryProvider)
          .assignSchool(
            widget.schoolId,
            agentId: _agentId!,
            rate: _rate.text.trim(),
            startsOn: _iso(_startsOn),
            reason: reason.isEmpty ? null : reason,
          );
      if (mounted) Navigator.of(context).pop(true);
    } on Failure catch (failure) {
      if (mounted) {
        setState(() {
          _error = failure.message;
          _fieldErrors = failure.validationErrors;
        });
      }
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final agents = ref.watch(activeAgentsProvider);
    final muted = context.appColors.muted;

    return AlertDialog(
      title: Text(widget.current == null ? 'Assign an agent' : 'Change agent or rate'),
      content: SizedBox(
        width: 480,
        child: agents.when(
          loading: () => const SizedBox(height: 80, child: Center(child: CircularProgressIndicator())),
          error: (error, _) => Text(
            'The agents could not be loaded. Close this and try again.',
            style: TextStyle(color: context.appColors.danger),
          ),
          data: (list) => Form(
            key: _formKey,
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                if (list.isEmpty)
                  const DialogMessage('There is no active agent yet. Add one under Agents first.')
                else ...[
                  DropdownButtonFormField<int>(
                    key: const Key('assign-agent'),
                    initialValue: list.any((a) => a.id == _agentId) ? _agentId : null,
                    isExpanded: true,
                    decoration: InputDecoration(labelText: 'Agent', errorText: _fieldErrors['agent_id']?.first),
                    items: [
                      for (final agent in list)
                        DropdownMenuItem(value: agent.id, child: Text('${agent.name} · ${agent.code}')),
                    ],
                    validator: (value) => value == null ? 'Choose an agent' : null,
                    onChanged: _saving ? null : (value) => _choose(value, list),
                  ),
                  const SizedBox(height: 12),
                  Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Expanded(
                        child: TextFormField(
                          key: const Key('assign-rate'),
                          controller: _rate,
                          enabled: !_saving,
                          keyboardType: const TextInputType.numberWithOptions(decimal: true),
                          decoration: InputDecoration(
                            labelText: 'Commission (%)',
                            helperText: "The agent's standard rate unless you change it.",
                            helperMaxLines: 2,
                            errorText: _fieldErrors['commission_rate']?.first,
                          ),
                          validator: (value) {
                            final rate = double.tryParse((value ?? '').trim());
                            if (rate == null) return 'Enter a rate, like 10';
                            if (rate <= 0 || rate > 100) return 'Between 0.01 and 100';
                            return null;
                          },
                        ),
                      ),
                      const SizedBox(width: 12),
                      Expanded(
                        child: InkWell(
                          key: const Key('assign-starts-on'),
                          onTap: _saving ? null : _pick,
                          child: InputDecorator(
                            decoration: InputDecoration(
                              labelText: 'From',
                              suffixIcon: const Icon(Icons.calendar_today_outlined),
                              errorText: _fieldErrors['starts_on']?.first,
                            ),
                            child: Text(formatDate(_startsOn)),
                          ),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 8),
                  TextField(
                    key: const Key('assign-reason'),
                    controller: _reason,
                    enabled: !_saving,
                    maxLength: 500,
                    decoration: const InputDecoration(labelText: 'Reason (optional)'),
                  ),
                  Text(
                    'Commission is earned only on payments recorded from this day. Earlier payments, and '
                    'what they earned, stay with whoever had the school then.',
                    style: TextStyle(color: muted, fontSize: 12),
                  ),
                ],
                if (_error != null) ...[
                  const SizedBox(height: 8),
                  Text(
                    _error!,
                    key: const Key('assign-error'),
                    style: TextStyle(color: context.appColors.danger),
                  ),
                ],
              ],
            ),
          ),
        ),
      ),
      actions: [
        TextButton(onPressed: _saving ? null : () => Navigator.of(context).pop(), child: const Text('Cancel')),
        FilledButton(
          key: const Key('assign-save'),
          onPressed: _saving || (agents.value?.isEmpty ?? true) ? null : _save,
          child: const Text('Save'),
        ),
      ],
    );
  }
}

/// The school has no agent from today or a later day.
class EndSchoolAgentDialog extends ConsumerStatefulWidget {
  const EndSchoolAgentDialog({super.key, required this.schoolId, required this.period});

  final int schoolId;
  final AgentAssignment period;

  @override
  ConsumerState<EndSchoolAgentDialog> createState() => _EndSchoolAgentDialogState();
}

class _EndSchoolAgentDialogState extends ConsumerState<EndSchoolAgentDialog> {
  final _reason = TextEditingController();
  DateTime _endsOn = DateUtils.dateOnly(DateTime.now());
  bool _saving = false;
  String? _error;

  @override
  void dispose() {
    _reason.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    if (_saving) return;
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      final reason = _reason.text.trim();
      await ref
          .read(agentsRepositoryProvider)
          .endSchoolAgent(widget.schoolId, endsOn: _iso(_endsOn), reason: reason.isEmpty ? null : reason);
      if (mounted) Navigator.of(context).pop(true);
    } on Failure catch (failure) {
      if (mounted) setState(() => _error = failure.message);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: Text('End ${widget.period.agentName}\'s time with this school?'),
      content: SizedBox(
        width: 440,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const DialogMessage(
              'Payments recorded from this day earn no commission until the school is given to an agent '
              'again. What the agent already earned stays theirs.',
            ),
            const SizedBox(height: 12),
            InkWell(
              key: const Key('end-agent-ends-on'),
              onTap: _saving
                  ? null
                  : () async {
                      final today = DateUtils.dateOnly(DateTime.now());
                      final picked = await showDatePicker(
                        context: context,
                        initialDate: _endsOn,
                        firstDate: today,
                        lastDate: DateTime(2100),
                      );
                      if (picked != null) setState(() => _endsOn = picked);
                    },
              child: InputDecorator(
                decoration: const InputDecoration(labelText: 'From', suffixIcon: Icon(Icons.calendar_today_outlined)),
                child: Text(formatDate(_endsOn)),
              ),
            ),
            const SizedBox(height: 8),
            TextField(
              key: const Key('end-agent-reason'),
              controller: _reason,
              enabled: !_saving,
              maxLength: 500,
              decoration: const InputDecoration(labelText: 'Reason (optional)'),
            ),
            if (_error != null) Text(_error!, style: TextStyle(color: context.appColors.danger)),
          ],
        ),
      ),
      actions: [
        TextButton(onPressed: _saving ? null : () => Navigator.of(context).pop(), child: const Text('Cancel')),
        FilledButton(
          key: const Key('end-agent-save'),
          style: FilledButton.styleFrom(backgroundColor: Theme.of(context).colorScheme.error),
          onPressed: _saving ? null : _save,
          child: const Text('End'),
        ),
      ],
    );
  }
}
