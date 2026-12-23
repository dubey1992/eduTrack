import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/failure.dart';
import '../application/tenants_notifier.dart';
import '../data/models/tenant.dart';

Future<void> showSwitchTenant(BuildContext context, Tenant tenant) {
  return showDialog<void>(
    context: context,
    builder: (_) => SwitchTenantDialog(tenant: tenant),
  );
}

/// Switching a school address off - or back on - with an optional reason
/// (docs/multi-tenant.md, T4). Off means nobody at the school or its branches
/// can sign in, and everybody signed in is signed out at once.
class SwitchTenantDialog extends ConsumerStatefulWidget {
  const SwitchTenantDialog({super.key, required this.tenant});

  final Tenant tenant;

  @override
  ConsumerState<SwitchTenantDialog> createState() => _SwitchTenantDialogState();
}

class _SwitchTenantDialogState extends ConsumerState<SwitchTenantDialog> {
  final _reason = TextEditingController();
  bool _busy = false;

  bool get _turningOn => !widget.tenant.isActive;

  @override
  void dispose() {
    _reason.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (_busy) return;
    setState(() => _busy = true);
    final navigator = Navigator.of(context);
    final messenger = ScaffoldMessenger.maybeOf(context);
    final reason = _reason.text.trim();
    try {
      final message = await ref
          .read(tenantsNotifierProvider.notifier)
          .switchTo(widget.tenant, on: _turningOn, reason: reason.isEmpty ? null : reason);
      navigator.pop();
      messenger?.showSnackBar(SnackBar(content: Text(message)));
    } on Failure catch (failure) {
      messenger?.showSnackBar(SnackBar(content: Text(failure.message)));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final tenant = widget.tenant;
    final branches = tenant.branches == 0
        ? ''
        : ' and its ${tenant.branches} branch${tenant.branches == 1 ? '' : 'es'}';
    final message = _turningOn
        ? 'Everybody at ${tenant.name}$branches can sign in again.'
        : 'Nobody at ${tenant.name}$branches can sign in, and everybody signed in now is signed out at once - '
              'staff, bus crew and families. Nothing is deleted; you can switch it back on.';

    return AlertDialog(
      title: Text(_turningOn ? 'Switch ${tenant.name} back on?' : 'Switch ${tenant.name} off?'),
      content: SizedBox(
        width: 480,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(message),
            const SizedBox(height: 16),
            TextField(
              key: const Key('tenant-switch-reason'),
              controller: _reason,
              maxLength: 500,
              maxLines: 3,
              decoration: const InputDecoration(
                labelText: 'Reason (optional)',
                helperText: 'Kept in the audit log for the team.',
              ),
            ),
          ],
        ),
      ),
      actions: [
        TextButton(onPressed: _busy ? null : () => Navigator.of(context).pop(), child: const Text('Cancel')),
        FilledButton(
          key: const Key('tenant-switch-confirm'),
          style: _turningOn ? null : FilledButton.styleFrom(backgroundColor: Theme.of(context).colorScheme.error),
          onPressed: _busy ? null : _submit,
          child: _busy
              ? const SizedBox.square(dimension: 16, child: CircularProgressIndicator(strokeWidth: 2))
              : Text(_turningOn ? 'Switch back on' : 'Switch off'),
        ),
      ],
    );
  }
}
