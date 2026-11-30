import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/failure.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/widgets/dialog_message.dart';
import '../data/agent.dart';
import '../data/agents_repository.dart';

/// Switches an agent on, pauses them, or ends their account - with a reason
/// for the record (docs/agents.md, decision 7). Returns the updated agent.
class AgentStatusDialog extends ConsumerStatefulWidget {
  const AgentStatusDialog({super.key, required this.agent, required this.status});

  final Agent agent;
  final AgentStatus status;

  @override
  ConsumerState<AgentStatusDialog> createState() => _AgentStatusDialogState();
}

class _AgentStatusDialogState extends ConsumerState<AgentStatusDialog> {
  final _reason = TextEditingController();
  bool _saving = false;
  String? _error;

  @override
  void dispose() {
    _reason.dispose();
    super.dispose();
  }

  ({String title, String message, String button}) get _words => switch (widget.status) {
    AgentStatus.active => (
      title: 'Switch ${widget.agent.name} back on?',
      message: 'They can sign in to the Agent Portal again.',
      button: 'Switch on',
    ),
    AgentStatus.disabled => (
      title: 'Disable ${widget.agent.name}?',
      message:
          'They are signed out now and cannot sign in until you switch them back on. '
          'Their schools stay with them and they keep earning commission.',
      button: 'Disable',
    ),
    AgentStatus.deactivated => (
      title: 'Deactivate ${widget.agent.name}?',
      message:
          'This is permanent. They are signed out now, cannot sign in again and earn no new '
          'commission. Their history and anything already earned are kept.',
      button: 'Deactivate',
    ),
  };

  Future<void> _save() async {
    if (_saving) return;
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      final reason = _reason.text.trim();
      final saved = await ref
          .read(agentsRepositoryProvider)
          .setStatus(widget.agent.id, widget.status, reason: reason.isEmpty ? null : reason);
      if (mounted) Navigator.of(context).pop(saved);
    } on Failure catch (failure) {
      if (mounted) setState(() => _error = failure.message);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final words = _words;
    final destructive = widget.status == AgentStatus.deactivated;

    return AlertDialog(
      title: Text(words.title),
      content: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          DialogMessage(words.message),
          const SizedBox(height: 12),
          SizedBox(
            width: 420,
            child: TextField(
              key: const Key('agent-status-reason'),
              controller: _reason,
              enabled: !_saving,
              maxLength: 500,
              decoration: const InputDecoration(labelText: 'Reason (optional)'),
            ),
          ),
          if (_error != null) Text(_error!, style: TextStyle(color: context.appColors.danger)),
        ],
      ),
      actions: [
        TextButton(onPressed: _saving ? null : () => Navigator.of(context).pop(), child: const Text('Cancel')),
        FilledButton(
          key: const Key('agent-status-save'),
          style: destructive ? FilledButton.styleFrom(backgroundColor: Theme.of(context).colorScheme.error) : null,
          onPressed: _saving ? null : _save,
          child: Text(words.button),
        ),
      ],
    );
  }
}

/// The platform's commission rules: how long commission is held after a
/// school pays, and the smallest payout an agent may ask for.
class AgentSettingsDialog extends ConsumerStatefulWidget {
  const AgentSettingsDialog({super.key, required this.settings});

  final AgentSettings settings;

  @override
  ConsumerState<AgentSettingsDialog> createState() => _AgentSettingsDialogState();
}

class _AgentSettingsDialogState extends ConsumerState<AgentSettingsDialog> {
  final _formKey = GlobalKey<FormState>();
  late final _days = TextEditingController(text: '${widget.settings.commissionHoldDays}');
  late final _minimum = TextEditingController(text: widget.settings.payoutMinimum);
  bool _saving = false;
  String? _error;

  @override
  void dispose() {
    _days.dispose();
    _minimum.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    if (_saving || !_formKey.currentState!.validate()) return;
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      final saved = await ref
          .read(agentsRepositoryProvider)
          .updateSettings(commissionHoldDays: int.parse(_days.text.trim()), payoutMinimum: _minimum.text.trim());
      if (mounted) Navigator.of(context).pop(saved);
    } on Failure catch (failure) {
      if (mounted) setState(() => _error = failure.message);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Commission rules'),
      content: SizedBox(
        width: 420,
        child: Form(
          key: _formKey,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              TextFormField(
                key: const Key('agent-settings-days'),
                controller: _days,
                enabled: !_saving,
                keyboardType: TextInputType.number,
                decoration: const InputDecoration(
                  labelText: 'Days commission is held',
                  helperText: 'After a school pays, before the agent can ask for it. 0 to 365.',
                ),
                validator: (v) {
                  final days = int.tryParse((v ?? '').trim());
                  if (days == null) return 'Enter a whole number of days';
                  if (days < 0 || days > 365) return 'Between 0 and 365';
                  return null;
                },
              ),
              const SizedBox(height: 12),
              TextFormField(
                key: const Key('agent-settings-minimum'),
                controller: _minimum,
                enabled: !_saving,
                keyboardType: const TextInputType.numberWithOptions(decimal: true),
                decoration: const InputDecoration(
                  labelText: 'Smallest payout request',
                  helperText: 'The same figure in each currency - 100 means INR 100 for an Indian school.',
                ),
                validator: (v) {
                  final value = double.tryParse((v ?? '').trim());
                  if (value == null) return 'Enter an amount';
                  if (value < 1) return 'At least 1';
                  return null;
                },
              ),
              if (_error != null) ...[
                const SizedBox(height: 8),
                Text(_error!, style: TextStyle(color: context.appColors.danger)),
              ],
            ],
          ),
        ),
      ),
      actions: [
        TextButton(onPressed: _saving ? null : () => Navigator.of(context).pop(), child: const Text('Cancel')),
        FilledButton(
          key: const Key('agent-settings-save'),
          onPressed: _saving ? null : _save,
          child: const Text('Save'),
        ),
      ],
    );
  }
}
