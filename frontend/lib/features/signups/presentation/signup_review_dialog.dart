import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/config/env.dart';
import '../../../core/errors/failure.dart';
import '../../../core/utils/date_format.dart';
import '../../../core/widgets/confirm_dialog.dart';
import '../application/signups_notifier.dart';
import '../data/models/school_signup.dart';
import 'signups_screen.dart';

Future<void> showSignupReview(BuildContext context, SchoolSignup signup) {
  return showDialog<void>(
    context: context,
    builder: (_) => SignupReviewDialog(signup: signup),
  );
}

/// Everything a school gave when it signed up, and the decision: approve -
/// which creates it In Trial for 30 days with this person as its School
/// Admin - or reject.
class SignupReviewDialog extends ConsumerStatefulWidget {
  const SignupReviewDialog({super.key, required this.signup});

  final SchoolSignup signup;

  @override
  ConsumerState<SignupReviewDialog> createState() => _SignupReviewDialogState();
}

class _SignupReviewDialogState extends ConsumerState<SignupReviewDialog> {
  final _reason = TextEditingController();
  bool _busy = false;
  bool _rejecting = false;

  @override
  void dispose() {
    _reason.dispose();
    super.dispose();
  }

  Future<void> _run(Future<SchoolSignup> Function() action, String done) async {
    if (_busy) return;
    setState(() => _busy = true);
    final navigator = Navigator.of(context);
    final messenger = ScaffoldMessenger.maybeOf(context);
    try {
      await action();
      navigator.pop();
      messenger?.showSnackBar(SnackBar(content: Text(done)));
    } on Failure catch (failure) {
      messenger?.showSnackBar(SnackBar(content: Text(failure.message)));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _approve() async {
    final signup = widget.signup;
    final sure = await confirmDialog(
      context,
      title: 'Approve ${signup.schoolName}?',
      message:
          'This creates the school In Trial for 30 days, with ${signup.contactName} (${signup.email}) as its '
          'School Admin. They are emailed that it is ready and sign in with the password they chose.',
      confirmLabel: 'Approve and create',
    );
    if (!sure || !mounted) return;

    await _run(
      () => ref.read(signupsNotifierProvider.notifier).approve(signup),
      '${signup.schoolName} is created and its School Admin has been emailed.',
    );
  }

  Future<void> _reject() async {
    final reason = _reason.text.trim();
    await _run(
      () => ref.read(signupsNotifierProvider.notifier).reject(widget.signup, reason: reason.isEmpty ? null : reason),
      'Sign-up rejected. Nothing was created.',
    );
  }

  @override
  Widget build(BuildContext context) {
    final signup = widget.signup;
    final theme = Theme.of(context);

    Widget row(String label, String? value) => Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SizedBox(width: 130, child: Text(label, style: theme.textTheme.bodySmall)),
          Expanded(child: SelectableText(value == null || value.isEmpty ? '-' : value)),
        ],
      ),
    );

    return AlertDialog(
      title: Row(
        children: [
          Expanded(child: Text(signup.schoolName)),
          SignupStatusBadge(status: signup.status),
        ],
      ),
      content: SizedBox(
        width: 520,
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              row('Contact', signup.contactName),
              row('Email', signup.email),
              row('Phone', signup.phone),
              row('Address', '${signup.address}\n${signup.location} ${signup.postalCode}'),
              row('Currency', signup.currencyCode),
              row('Timezone', signup.timezone),
              row('Signed up', signup.received),
              row('Email confirmed', signup.verifiedAt == null ? null : formatDateTime(signup.verifiedAt!)),
              if (signup.reviewedAt != null)
                row('Decided', '${formatDateTime(signup.reviewedAt!)} by ${signup.reviewedBy ?? '-'}'),
              if (signup.rejectionReason != null) row('Reason', signup.rejectionReason),
              if (signup.schoolSubdomain != null)
                row('School address', '${signup.schoolSubdomain}.${Env.tenantBaseDomain}'),
              if (_rejecting) ...[
                const SizedBox(height: 12),
                TextField(
                  key: const Key('signup-reject-reason'),
                  controller: _reason,
                  maxLength: 500,
                  maxLines: 3,
                  decoration: const InputDecoration(
                    labelText: 'Reason (optional)',
                    helperText: 'Kept for the team. The person is not emailed.',
                  ),
                ),
              ],
            ],
          ),
        ),
      ),
      actions: [
        TextButton(onPressed: _busy ? null : () => Navigator.of(context).pop(), child: const Text('Close')),
        if (signup.isAwaitingApproval && !_rejecting)
          TextButton(
            key: const Key('signup-reject'),
            onPressed: _busy ? null : () => setState(() => _rejecting = true),
            child: const Text('Reject'),
          ),
        if (signup.isAwaitingApproval && _rejecting)
          FilledButton.tonal(
            key: const Key('signup-reject-confirm'),
            onPressed: _busy ? null : _reject,
            child: const Text('Reject sign-up'),
          ),
        if (signup.isAwaitingApproval && !_rejecting)
          FilledButton(
            key: const Key('signup-approve'),
            onPressed: _busy ? null : _approve,
            child: _busy
                ? const SizedBox.square(dimension: 16, child: CircularProgressIndicator(strokeWidth: 2))
                : const Text('Approve'),
          ),
      ],
    );
  }
}
