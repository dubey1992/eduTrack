import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../../core/config/env.dart';
import '../../data/school_repository.dart';

/// What is wrong with a typed school address, or null - the same shape rules
/// the server applies (school/subdomains.py), so a mistake shows before
/// saving. Reserved and taken addresses only the server knows; the field asks
/// it a moment after typing.
///
/// Blank is allowed unless [required]: the server then makes one from the
/// school's name.
String? subdomainProblem(String? value, {bool required = false}) {
  final address = (value ?? '').trim().toLowerCase();

  if (address.isEmpty) return required ? "Enter a subdomain. A school's address cannot be left empty." : null;
  if (address.length < 3 || address.length > 30) return 'A subdomain is 3 to 30 characters long.';
  if (!RegExp(r'^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$').hasMatch(address)) {
    return 'Use only lower-case letters, numbers and hyphens, starting and ending with a letter or number.';
  }
  if (address.contains('--')) return 'A subdomain cannot have two hyphens in a row.';

  return null;
}

/// The school's own address on the school form (docs/multi-tenant.md, T1):
/// a box for the `abc` of `abc.school365ai.com`.
///
/// A short pause after typing, it asks the server whether the address is
/// free, and says so under the box. Given [schoolName] (Add School), it fills
/// the box with a free address made from the name until somebody types their
/// own - the same rule as the postal code: it only replaces what it wrote.
class SubdomainField extends ConsumerStatefulWidget {
  const SubdomainField({
    super.key,
    required this.controller,
    this.schoolName,
    this.schoolId,
    this.required = false,
    this.errorText,
  });

  final TextEditingController controller;

  /// The name box to suggest an address from. Null when editing: an existing
  /// school's address is not changed by renaming it.
  final TextEditingController? schoolName;

  /// The school being edited, which may keep its own address.
  final int? schoolId;

  /// The school already has an address, so it cannot be emptied.
  final bool required;

  /// The server's refusal from the last save.
  final String? errorText;

  @override
  ConsumerState<SubdomainField> createState() => _SubdomainFieldState();
}

class _SubdomainFieldState extends ConsumerState<SubdomainField> {
  /// Long enough to ask once somebody stops typing, not once per letter.
  static const _pause = Duration(milliseconds: 600);

  Timer? _typing;
  Timer? _naming;
  bool _checking = false;
  String? _note;
  bool _noteIsProblem = false;

  /// What this field wrote itself, so a suggestion never replaces typing.
  String? _suggested;

  /// The address as it stood when the form opened: an existing school is
  /// not checked just by being edited. Set in [initState], not lazily - read
  /// lazily, it would be read after the first keystroke and the typed address
  /// would look like the one the form opened with.
  late final String _opening;

  @override
  void initState() {
    super.initState();
    _opening = widget.controller.text.trim().toLowerCase();
    widget.schoolName?.addListener(_nameChanged);
    if (widget.schoolName != null && widget.controller.text.trim().isEmpty) _nameChanged();
  }

  @override
  void dispose() {
    widget.schoolName?.removeListener(_nameChanged);
    _typing?.cancel();
    _naming?.cancel();
    super.dispose();
  }

  bool get _typedByHand {
    final current = widget.controller.text.trim();
    return current.isNotEmpty && current != _suggested;
  }

  void _nameChanged() {
    if (_typedByHand) return;
    _naming?.cancel();

    final name = widget.schoolName!.text.trim();
    if (name.isEmpty) return;

    _naming = Timer(_pause, () => _suggestFrom(name));
  }

  Future<void> _suggestFrom(String name) async {
    try {
      final answer = await ref.read(schoolRepositoryProvider).checkSubdomain(name: name);
      if (!mounted || _typedByHand || widget.schoolName!.text.trim() != name) return;

      _suggested = answer.subdomain;
      widget.controller.text = answer.subdomain;
      setState(() {
        _note = 'Made from the name: ${answer.subdomain}.${Env.tenantBaseDomain}. Change it if you like.';
        _noteIsProblem = false;
      });
    } catch (error) {
      // Not worth a red message: left blank, the server makes one on save.
      debugPrint('Could not suggest a subdomain: $error');
    }
  }

  void _changed(String value) {
    _typing?.cancel();
    final address = value.trim().toLowerCase();

    if (address.isEmpty || address == _opening || address == _suggested || subdomainProblem(address) != null) {
      if (_note != null || _checking) {
        setState(() {
          _note = null;
          _checking = false;
        });
      }
      return;
    }

    _typing = Timer(_pause, () => _check(address));
  }

  Future<void> _check(String address) async {
    setState(() {
      _checking = true;
      _note = null;
    });

    try {
      final answer = await ref
          .read(schoolRepositoryProvider)
          .checkSubdomain(subdomain: address, schoolId: widget.schoolId);
      if (!mounted || widget.controller.text.trim().toLowerCase() != address) return;

      setState(() {
        _checking = false;
        _noteIsProblem = !answer.available;
        _note = answer.available ? '${answer.subdomain}.${Env.tenantBaseDomain} is free.' : answer.message;
      });
    } catch (error) {
      debugPrint('Could not check a subdomain: $error');
      if (!mounted) return;
      setState(() {
        _checking = false;
        _noteIsProblem = false;
        _note = "Couldn't check this address right now. It is checked again when you save.";
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;

    return TextFormField(
      key: const Key('school-subdomain'),
      controller: widget.controller,
      autocorrect: false,
      enableSuggestions: false,
      decoration: InputDecoration(
        labelText: widget.required ? 'School address' : 'School address (optional)',
        suffixText: '.${Env.tenantBaseDomain}',
        errorText: widget.errorText,
        errorMaxLines: 3,
        helperText: _checking
            ? 'Checking this address...'
            : _note ?? (widget.required ? null : "Left blank, it is made from the school's name."),
        helperMaxLines: 3,
        helperStyle: _noteIsProblem && !_checking ? TextStyle(color: scheme.error) : null,
      ),
      onChanged: _changed,
      // Checked as somebody types, like the server's answer below it, so a
      // mistake fixed after a refused save clears at once rather than staying
      // red until the next save.
      autovalidateMode: AutovalidateMode.onUserInteraction,
      validator: (value) => subdomainProblem(value, required: widget.required),
    );
  }
}

/// Where a branch's address is: its group's (docs/multi-tenant.md, D4).
class BranchAddressNote extends StatelessWidget {
  const BranchAddressNote({super.key});

  @override
  Widget build(BuildContext context) {
    return Align(
      alignment: Alignment.centerLeft,
      child: Text(
        "A branch has no address of its own: it is reached through its group's.",
        key: const Key('school-subdomain-branch-note'),
        style: TextStyle(fontSize: 12, color: Theme.of(context).colorScheme.onSurfaceVariant),
      ),
    );
  }
}
