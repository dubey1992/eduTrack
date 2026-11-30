import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/failure.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/utils/date_format.dart';
import '../../../core/widgets/password_field.dart';
import '../data/agent.dart';
import '../data/agents_repository.dart';

/// Adds an agent, or edits one ([agent] given) - docs/agents.md, AG1.
/// Returns the saved agent.
class AgentFormDialog extends ConsumerStatefulWidget {
  const AgentFormDialog({super.key, this.agent});

  final Agent? agent;

  @override
  ConsumerState<AgentFormDialog> createState() => _AgentFormDialogState();
}

class _AgentFormDialogState extends ConsumerState<AgentFormDialog> {
  final _formKey = GlobalKey<FormState>();
  late final _firstName = TextEditingController(text: widget.agent?.firstName);
  late final _lastName = TextEditingController(text: widget.agent?.lastName);
  late final _email = TextEditingController(text: widget.agent?.email);
  late final _mobile = TextEditingController(text: widget.agent?.mobile);
  late final _address = TextEditingController(text: widget.agent?.address);
  late final _rate = TextEditingController(text: widget.agent?.defaultCommissionRate);
  late final _notes = TextEditingController(text: widget.agent?.notes);
  final _password = TextEditingController();
  late DateTime? _joinedOn = widget.agent == null
      ? DateUtils.dateOnly(DateTime.now())
      : DateTime.parse(widget.agent!.joinedOn);

  bool _saving = false;
  String? _error;

  /// After a refused save, each field checks itself again as it is typed in,
  /// so a message goes the moment the field is put right.
  AutovalidateMode _autovalidate = AutovalidateMode.disabled;
  Map<String, List<String>> _fieldErrors = const {};

  bool get _editing => widget.agent != null;

  @override
  void dispose() {
    for (final controller in [_firstName, _lastName, _email, _mobile, _address, _rate, _notes, _password]) {
      controller.dispose();
    }
    super.dispose();
  }

  String? _serverError(String field) => _fieldErrors[field]?.first;

  String? _required(String? value, String label) => (value ?? '').trim().isEmpty ? '$label is required' : null;

  String? _rateError(String? value) {
    final text = (value ?? '').trim();
    if (text.isEmpty) return 'Commission rate is required';
    final rate = double.tryParse(text);
    if (rate == null) return 'Enter a number, like 10 or 12.5';
    if (rate <= 0 || rate > 100) return 'Between 0.01 and 100';
    if (text.contains('.') && text.split('.').last.length > 2) return 'At most two decimal places';
    return null;
  }

  static String _iso(DateTime day) =>
      '${day.year}-${day.month.toString().padLeft(2, '0')}-${day.day.toString().padLeft(2, '0')}';

  Future<void> _pickJoinedOn() async {
    final picked = await showDatePicker(
      context: context,
      initialDate: _joinedOn ?? DateTime.now(),
      firstDate: DateTime(2015),
      lastDate: DateTime(2100),
    );
    if (picked != null) setState(() => _joinedOn = picked);
  }

  Future<void> _save() async {
    if (_saving) return;
    if (!_formKey.currentState!.validate()) {
      setState(() => _autovalidate = AutovalidateMode.onUserInteraction);
      return;
    }
    if (_joinedOn == null) {
      setState(() => _error = 'Choose the date the agent joined.');
      return;
    }

    setState(() {
      _saving = true;
      _error = null;
      _fieldErrors = const {};
    });
    final input = AgentInput(
      firstName: _firstName.text.trim(),
      lastName: _lastName.text.trim(),
      email: _email.text.trim(),
      mobile: _mobile.text.trim(),
      address: _address.text.trim().isEmpty ? null : _address.text.trim(),
      joinedOn: _iso(_joinedOn!),
      defaultCommissionRate: _rate.text.trim(),
      notes: _notes.text.trim().isEmpty ? null : _notes.text.trim(),
      password: _editing || _password.text.isEmpty ? null : _password.text,
    );
    final repository = ref.read(agentsRepositoryProvider);

    try {
      final saved = _editing ? await repository.update(widget.agent!.id, input) : await repository.create(input);
      if (mounted) Navigator.of(context).pop(saved);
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
    final colors = context.appColors;

    return AlertDialog(
      title: Text(_editing ? 'Edit ${widget.agent!.name}' : 'Add agent'),
      content: SizedBox(
        width: 560,
        child: Form(
          key: _formKey,
          autovalidateMode: _autovalidate,
          child: ListView(
            shrinkWrap: true,
            children: [
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Expanded(
                    child: TextFormField(
                      key: const Key('agent-first-name'),
                      controller: _firstName,
                      enabled: !_saving,
                      maxLength: 100,
                      decoration: InputDecoration(
                        labelText: 'First name',
                        counterText: '',
                        errorText: _serverError('first_name'),
                      ),
                      validator: (v) => _required(v, 'First name'),
                    ),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: TextFormField(
                      key: const Key('agent-last-name'),
                      controller: _lastName,
                      enabled: !_saving,
                      maxLength: 100,
                      decoration: InputDecoration(
                        labelText: 'Last name',
                        counterText: '',
                        errorText: _serverError('last_name'),
                      ),
                      validator: (v) => _required(v, 'Last name'),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 10),
              TextFormField(
                key: const Key('agent-email'),
                controller: _email,
                enabled: !_saving,
                keyboardType: TextInputType.emailAddress,
                decoration: InputDecoration(
                  labelText: 'Email',
                  helperText: 'They sign in with this address.',
                  errorText: _serverError('email'),
                ),
                validator: (v) {
                  final text = (v ?? '').trim();
                  if (text.isEmpty) return 'Email is required';
                  if (!RegExp(r'^[^@\s]+@[^@\s]+\.[^@\s]+$').hasMatch(text)) return 'Enter a valid email address';
                  return null;
                },
              ),
              const SizedBox(height: 10),
              TextFormField(
                key: const Key('agent-mobile'),
                controller: _mobile,
                enabled: !_saving,
                keyboardType: TextInputType.phone,
                decoration: InputDecoration(
                  labelText: 'Mobile number',
                  hintText: '+91 98100 00001',
                  errorText: _serverError('mobile'),
                ),
                validator: (v) => _required(v, 'Mobile number'),
              ),
              const SizedBox(height: 10),
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Expanded(
                    child: InkWell(
                      key: const Key('agent-joined-on'),
                      onTap: _saving ? null : _pickJoinedOn,
                      child: InputDecorator(
                        decoration: InputDecoration(
                          labelText: 'Joined on',
                          suffixIcon: const Icon(Icons.calendar_today_outlined),
                          errorText: _serverError('joined_on'),
                        ),
                        child: Text(_joinedOn == null ? 'Choose a date' : formatDate(_joinedOn!)),
                      ),
                    ),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: TextFormField(
                      key: const Key('agent-rate'),
                      controller: _rate,
                      enabled: !_saving,
                      keyboardType: const TextInputType.numberWithOptions(decimal: true),
                      decoration: InputDecoration(
                        labelText: 'Default commission (%)',
                        helperText: 'Copied to each school they are given.',
                        errorText: _serverError('default_commission_rate'),
                      ),
                      validator: _rateError,
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 10),
              TextFormField(
                key: const Key('agent-address'),
                controller: _address,
                enabled: !_saving,
                maxLength: 500,
                decoration: InputDecoration(labelText: 'Address (optional)', errorText: _serverError('address')),
              ),
              TextFormField(
                key: const Key('agent-notes'),
                controller: _notes,
                enabled: !_saving,
                maxLength: 1000,
                maxLines: 2,
                decoration: InputDecoration(
                  labelText: 'Notes (optional)',
                  helperText: 'Only you see these - never the agent.',
                  errorText: _serverError('notes'),
                ),
              ),
              if (!_editing) ...[
                const SizedBox(height: 10),
                PasswordField(
                  key: const Key('agent-password'),
                  controller: _password,
                  label: 'Password (optional)',
                  helperText: 'Leave empty and the agent is emailed a link to set their own.',
                  validator: (v) => (v ?? '').isNotEmpty && v!.length < 8 ? 'At least 8 characters' : null,
                ),
              ],
              if (_error != null) ...[
                const SizedBox(height: 10),
                Text(
                  _error!,
                  key: const Key('agent-form-error'),
                  style: TextStyle(color: colors.danger),
                ),
              ],
            ],
          ),
        ),
      ),
      actions: [
        TextButton(onPressed: _saving ? null : () => Navigator.of(context).pop(), child: const Text('Cancel')),
        FilledButton(
          key: const Key('agent-save'),
          onPressed: _saving ? null : _save,
          child: _saving
              ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2))
              : Text(_editing ? 'Save changes' : 'Add agent'),
        ),
      ],
    );
  }
}
