import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/failure.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/utils/currency_formatter.dart';
import '../../../core/utils/date_format.dart';
import '../../../core/widgets/async_value_view.dart';
import '../../../core/widgets/confirm_dialog.dart';
import '../../../core/widgets/dialog_message.dart';
import '../../../core/widgets/pagination_controls.dart';
import '../../../core/widgets/status_badge.dart';
import '../../agents/data/payout.dart';
import '../data/portal_repository.dart';

final portalPayoutsProvider = FutureProvider.autoDispose.family<PayoutsPage, int>(
  (ref, page) => ref.watch(portalRepositoryProvider).payouts(page: page),
);

BadgeTone payoutTone(PayoutStatus status) => switch (status) {
  PayoutStatus.requested => BadgeTone.warning,
  PayoutStatus.approved => BadgeTone.info,
  PayoutStatus.paid => BadgeTone.success,
  PayoutStatus.rejected => BadgeTone.danger,
  PayoutStatus.cancelled => BadgeTone.neutral,
};

/// The agent's payouts (docs/agents.md, AG5): what they may ask for in each
/// currency, asking for it, and every request with where it stands.
class PortalPayoutsScreen extends ConsumerStatefulWidget {
  const PortalPayoutsScreen({super.key});

  @override
  ConsumerState<PortalPayoutsScreen> createState() => _PortalPayoutsScreenState();
}

class _PortalPayoutsScreenState extends ConsumerState<PortalPayoutsScreen> {
  int _page = 1;

  void _done(String message) {
    ref.invalidate(portalPayoutsProvider);
    ScaffoldMessenger.maybeOf(context)?.showSnackBar(SnackBar(content: Text(message)));
  }

  @override
  Widget build(BuildContext context) {
    final muted = context.appColors.muted;

    return AsyncValueView<PayoutsPage>(
      value: ref.watch(portalPayoutsProvider(_page)),
      onRetry: () => ref.invalidate(portalPayoutsProvider(_page)),
      data: (context, data) => ListView(
        padding: const EdgeInsets.all(20),
        children: [
          Text('Available to request', style: Theme.of(context).textTheme.titleMedium),
          const SizedBox(height: 8),
          if (data.available.isEmpty)
            Text(
              'Nothing yet. Commission becomes available once its holding period is over.',
              style: TextStyle(color: muted),
            )
          else
            Wrap(
              spacing: 12,
              runSpacing: 12,
              children: [
                for (final entry in data.available.entries)
                  SizedBox(
                    width: 280,
                    child: Card(
                      key: Key('payout-available-${entry.key}'),
                      child: Padding(
                        padding: const EdgeInsets.all(16),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(formatCurrency(entry.value, entry.key), style: Theme.of(context).textTheme.titleLarge),
                            const SizedBox(height: 8),
                            FilledButton(
                              key: Key('payout-request-${entry.key}'),
                              onPressed: entry.value >= data.minimum
                                  ? () async {
                                      final asked = await showDialog<PayoutRequest>(
                                        context: context,
                                        builder: (_) => RequestPayoutDialog(
                                          currencyCode: entry.key,
                                          available: entry.value,
                                          minimum: data.minimum,
                                        ),
                                      );
                                      if (asked != null) {
                                        _done(
                                          'Asked for ${formatCurrency(asked.amount, asked.currencyCode)} '
                                          '(${asked.code}).',
                                        );
                                      }
                                    }
                                  : null,
                              child: const Text('Request payout'),
                            ),
                            if (entry.value < data.minimum)
                              Padding(
                                padding: const EdgeInsets.only(top: 6),
                                child: Text(
                                  'You can ask once you have ${formatCurrency(data.minimum, entry.key)}.',
                                  style: TextStyle(color: muted, fontSize: 12),
                                ),
                              ),
                          ],
                        ),
                      ),
                    ),
                  ),
              ],
            ),
          const SizedBox(height: 20),
          Text('Your requests', style: Theme.of(context).textTheme.titleMedium),
          const SizedBox(height: 8),
          if (data.page.items.isEmpty)
            Text('No payout requests yet.', style: TextStyle(color: muted))
          else
            Card(
              child: Column(
                children: [
                  for (final payout in data.page.items)
                    ListTile(
                      key: Key('payout-${payout.id}'),
                      title: Text('${payout.code} · ${formatCurrency(payout.amount, payout.currencyCode)}'),
                      subtitle: Text(
                        [
                          'asked ${formatDate(payout.requestedAt)}',
                          if (payout.paidOn != null) 'paid ${formatIsoDate(payout.paidOn!)}',
                          if (payout.paymentReference != null) 'ref. ${payout.paymentReference}',
                          if (payout.rejectionReason != null) 'Reason: ${payout.rejectionReason}',
                        ].join(' · '),
                        style: TextStyle(color: muted),
                      ),
                      trailing: Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          StatusBadge(label: payout.status.label, tone: payoutTone(payout.status)),
                          if (payout.status == PayoutStatus.requested) ...[
                            const SizedBox(width: 8),
                            TextButton(
                              key: Key('payout-cancel-${payout.id}'),
                              onPressed: () async {
                                final sure = await confirmDialog(
                                  context,
                                  title: 'Cancel ${payout.code}?',
                                  message: 'The amount goes back to what you can request.',
                                  confirmLabel: 'Cancel request',
                                  cancelLabel: 'Keep it',
                                );
                                if (!sure) return;
                                try {
                                  await ref.read(portalRepositoryProvider).cancelPayout(payout.id);
                                  _done('${payout.code} cancelled.');
                                } on Failure catch (failure) {
                                  if (context.mounted) {
                                    ScaffoldMessenger.maybeOf(context)
                                        ?.showSnackBar(SnackBar(content: Text(failure.message)));
                                  }
                                }
                              },
                              child: const Text('Cancel'),
                            ),
                          ],
                        ],
                      ),
                    ),
                  PaginationControls(
                    currentPage: data.page.currentPage,
                    lastPage: data.page.lastPage,
                    total: data.page.total,
                    perPage: data.page.perPage,
                    onPageChanged: (value) => setState(() => _page = value),
                    onPerPageChanged: (_) {},
                  ),
                ],
              ),
            ),
        ],
      ),
    );
  }
}

/// How much to ask for, at least the minimum and at most what is available.
class RequestPayoutDialog extends ConsumerStatefulWidget {
  const RequestPayoutDialog({super.key, required this.currencyCode, required this.available, required this.minimum});

  final String currencyCode;
  final double available;
  final double minimum;

  @override
  ConsumerState<RequestPayoutDialog> createState() => _RequestPayoutDialogState();
}

class _RequestPayoutDialogState extends ConsumerState<RequestPayoutDialog> {
  final _formKey = GlobalKey<FormState>();
  late final _amount = TextEditingController(text: widget.available.toStringAsFixed(2));
  final _remarks = TextEditingController();
  bool _saving = false;
  String? _error;

  @override
  void dispose() {
    _amount.dispose();
    _remarks.dispose();
    super.dispose();
  }

  String? _check(String? raw) {
    final text = (raw ?? '').trim();
    final amount = double.tryParse(text);
    if (amount == null) return 'Enter an amount';
    if (text.contains('.') && text.split('.').last.length > 2) return 'At most two decimal places';
    if (amount < widget.minimum) return 'At least ${formatCurrency(widget.minimum, widget.currencyCode)}';
    if (amount > widget.available + 0.004) {
      return 'At most ${formatCurrency(widget.available, widget.currencyCode)} - what you have available';
    }
    return null;
  }

  Future<void> _save() async {
    if (_saving || !_formKey.currentState!.validate()) return;
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      final remarks = _remarks.text.trim();
      final asked = await ref
          .read(portalRepositoryProvider)
          .requestPayout(
            currencyCode: widget.currencyCode,
            amount: double.parse(_amount.text.trim()).toStringAsFixed(2),
            remarks: remarks.isEmpty ? null : remarks,
          );
      if (mounted) Navigator.of(context).pop(asked);
    } on Failure catch (failure) {
      if (mounted) setState(() => _error = failure.validationErrors['amount']?.first ?? failure.message);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Request a payout'),
      content: SizedBox(
        width: 440,
        child: Form(
          key: _formKey,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              DialogMessage(
                'You have ${formatCurrency(widget.available, widget.currencyCode)} available. '
                'School365AI approves the request, then pays it.',
              ),
              const SizedBox(height: 12),
              TextFormField(
                key: const Key('payout-amount'),
                controller: _amount,
                enabled: !_saving,
                keyboardType: const TextInputType.numberWithOptions(decimal: true),
                decoration: InputDecoration(labelText: 'Amount (${widget.currencyCode})'),
                validator: _check,
              ),
              const SizedBox(height: 8),
              TextField(
                key: const Key('payout-remarks'),
                controller: _remarks,
                enabled: !_saving,
                maxLength: 500,
                decoration: const InputDecoration(labelText: 'Remarks (optional)'),
              ),
              if (_error != null)
                Text(
                  _error!,
                  key: const Key('payout-error'),
                  style: TextStyle(color: context.appColors.danger),
                ),
            ],
          ),
        ),
      ),
      actions: [
        TextButton(onPressed: _saving ? null : () => Navigator.of(context).pop(), child: const Text('Cancel')),
        FilledButton(
          key: const Key('payout-save'),
          onPressed: _saving ? null : _save,
          child: _saving
              ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2))
              : const Text('Request'),
        ),
      ],
    );
  }
}
