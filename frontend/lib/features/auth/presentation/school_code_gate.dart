import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/config/env.dart';
import '../../../core/errors/failure.dart';
import '../../../core/network/school_address.dart';
import '../data/school_at_address_repository.dart';

/// Which school a phone signs in to (docs/multi-tenant.md, T7, D5).
///
/// The Staff, Driver and Family apps have no address of their own, so the
/// first time they are opened they ask for the school's code - the first part
/// of its address, `riverbend` for riverbend.school365ai.com - check it with
/// the server, and keep it. After that the sign-in screen opens as before,
/// under a line naming the school with a way to change it. On the web the
/// school comes from the address, and this shows [child] untouched.
class SchoolCodeGate extends ConsumerWidget {
  const SchoolCodeGate({super.key, required this.child});

  final Widget child;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    if (!ref.watch(asksForSchoolCodeProvider)) return child;

    final code = ref.watch(schoolCodeProvider);
    return switch (code) {
      AsyncData(value: final String _) => _WithSchool(child: child),
      AsyncData() || AsyncError() => const SchoolCodeScreen(),
      _ => const Scaffold(body: Center(child: CircularProgressIndicator())),
    };
  }
}

/// The sign-in screen under a line that names the school.
class _WithSchool extends ConsumerWidget {
  const _WithSchool({required this.child});

  final Widget child;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final theme = Theme.of(context);
    final school = ref.watch(schoolAtAddressProvider);
    final code = ref.watch(schoolCodeProvider).value ?? '';
    final name = school.value?.name ?? code;

    return Column(
      children: [
        Material(
          color: theme.colorScheme.surfaceContainerHighest,
          child: SafeArea(
            bottom: false,
            child: Padding(
              padding: const EdgeInsets.fromLTRB(16, 4, 4, 4),
              child: Row(
                children: [
                  Icon(Icons.school_outlined, size: 18, color: theme.colorScheme.onSurfaceVariant),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Text(
                      'School: $name',
                      key: const Key('school-code-current'),
                      overflow: TextOverflow.ellipsis,
                      style: theme.textTheme.bodyMedium,
                    ),
                  ),
                  TextButton(
                    key: const Key('school-code-change'),
                    onPressed: () => ref.read(schoolCodeProvider.notifier).forget(),
                    child: const Text('Change school'),
                  ),
                ],
              ),
            ),
          ),
        ),
        Expanded(
          // The sign-in screen's own safe area would pad the top again.
          child: MediaQuery.removePadding(context: context, removeTop: true, child: child),
        ),
      ],
    );
  }
}

/// Asks for the school code, checks it, and keeps it.
class SchoolCodeScreen extends ConsumerStatefulWidget {
  const SchoolCodeScreen({super.key});

  @override
  ConsumerState<SchoolCodeScreen> createState() => _SchoolCodeScreenState();
}

class _SchoolCodeScreenState extends ConsumerState<SchoolCodeScreen> {
  final _form = GlobalKey<FormState>();
  final _code = TextEditingController();
  String? _serverError;
  bool _busy = false;

  @override
  void dispose() {
    _code.dispose();
    super.dispose();
  }

  String? _validate(String? value) {
    if (value == null || value.trim().isEmpty) return 'Enter your school code.';
    if (normaliseSchoolCode(value) == null) {
      return 'A school code is 3-30 letters, numbers or hyphens, like riverbend.';
    }
    return _serverError;
  }

  Future<void> _submit() async {
    if (_busy) return;
    setState(() => _serverError = null);
    if (!_form.currentState!.validate()) return;

    final code = normaliseSchoolCode(_code.text)!;
    setState(() => _busy = true);
    try {
      final school = await ref.read(schoolAtAddressRepositoryProvider).lookUp(code);
      if (school == null) {
        _serverError = 'No school uses this code. Check it with your school office.';
      } else {
        await ref.read(schoolCodeProvider.notifier).save(school.subdomain);
        return;
      }
    } on Failure catch (failure) {
      _serverError = failure.code == 'SCHOOL_NOT_FOUND'
          ? 'No school uses this code. Check it with your school office.'
          : failure.message;
    } finally {
      if (mounted) setState(() => _busy = false);
    }
    _form.currentState?.validate();
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);

    return Scaffold(
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(24),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 420),
              child: Form(
                key: _form,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Icon(Icons.school_outlined, size: 40, color: theme.colorScheme.primary),
                    const SizedBox(height: 16),
                    Text('Which school?', style: theme.textTheme.headlineSmall, textAlign: TextAlign.center),
                    const SizedBox(height: 8),
                    Text(
                      'Enter your school code once. It is the first part of your school\'s address - '
                      'riverbend for riverbend.${Env.tenantBaseDomain}. Your school office can tell you.',
                      style: theme.textTheme.bodyMedium,
                      textAlign: TextAlign.center,
                    ),
                    const SizedBox(height: 24),
                    TextFormField(
                      key: const Key('school-code-field'),
                      controller: _code,
                      enabled: !_busy,
                      autocorrect: false,
                      enableSuggestions: false,
                      keyboardType: TextInputType.url,
                      textInputAction: TextInputAction.go,
                      decoration: const InputDecoration(
                        labelText: 'School code',
                        prefixIcon: Icon(Icons.apartment_outlined),
                      ),
                      validator: _validate,
                      onChanged: (_) => _serverError = null,
                      onFieldSubmitted: (_) => _submit(),
                    ),
                    const SizedBox(height: 16),
                    FilledButton(
                      key: const Key('school-code-continue'),
                      onPressed: _busy ? null : _submit,
                      child: _busy
                          ? const SizedBox.square(dimension: 18, child: CircularProgressIndicator(strokeWidth: 2))
                          : const Text('Continue'),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
