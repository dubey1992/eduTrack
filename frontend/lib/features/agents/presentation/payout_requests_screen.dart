import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/failure.dart';
import '../../../core/network/paginated_response.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/utils/currency_formatter.dart';
import '../../../core/utils/date_format.dart';
import '../../../core/widgets/async_value_view.dart';
import '../../../core/widgets/confirm_dialog.dart';
import '../../../core/widgets/dialog_message.dart';
import '../../../core/widgets/pagination_controls.dart';
import '../../../core/widgets/section_header.dart';
import '../../../core/widgets/status_badge.dart';
import '../../agent_portal/presentation/portal_payouts_screen.dart' show payoutTone;
import '../data/agents_repository.dart';
import '../data/payout.dart';

typedef PayoutQuery = ({PayoutStatus? status, int page, int perPage});

final payoutRequestsProvider = FutureProvider.autoDispose.family<PaginatedResponse<PayoutRequest>, PayoutQuery>(
  (ref, query) =>
      ref.watch(agentsRepositoryProvider).payouts(status: query.status, page: query.page, perPage: query.perPage),
);

final payoutDetailProvider = FutureProvider.autoDispose.family<PayoutRequest, int>(
  (ref, id) => ref.watch(agentsRepositoryProvider).payout(id),
);

/// Every agent's payout requests for the Super Admin (docs/agents.md, AG5):
/// approve or reject the waiting ones, then record the approved ones paid.
class PayoutRequestsScreen extends ConsumerStatefulWidget {
  const PayoutRequestsScreen({super.key});

  @override
  ConsumerState<PayoutRequestsScreen> createState() => _PayoutRequestsScreenState();
}

class _PayoutRequestsScreenState extends ConsumerState<PayoutRequestsScreen> {
  PayoutStatus? _status = PayoutStatus.requested;
  int _page = 1;
  int _perPage = 20;

  PayoutQuery get _query => (status: _status, page: _page, perPage: _perPage);

  void _done(String message) {
    ref.invalidate(payoutRequestsProvider);
    ScaffoldMessenger.maybeOf(context)?.showSnackBar(SnackBar(content: Text(message)));
  }

  @override
  Widget build(BuildContext context) {
    final muted = context.appColors.muted;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const SectionHeader(title: 'Payout requests'),
        Padding(
          padding: const EdgeInsets.fromLTRB(20, 0, 20, 12),
          child: Align(
            alignment: Alignment.centerLeft,
            child: SegmentedButton<PayoutStatus?>(
              segments: const [
                ButtonSegment(value: PayoutStatus.requested, label: Text('Waiting')),
                ButtonSegment(value: PayoutStatus.approved, label: Text('Approved')),
                ButtonSegment(value: PayoutStatus.paid, label: Text('Paid')),
                ButtonSegment(value: PayoutStatus.rejected, label: Text('Rejected')),
                ButtonSegment(value: null, label: Text('All')),
              ],
              selected: {_status},
              onSelectionChanged: (selected) => setState(() {
                _status = selected.first;
                _page = 1;
              }),
            ),
          ),
        ),
        Expanded(
          child: AsyncValueView<PaginatedResponse<PayoutRequest>>(
            value: ref.watch(payoutRequestsProvider(_query)),
            onRetry: () => ref.invalidate(payoutRequestsProvider(_query)),
            isEmpty: (page) => page.items.isEmpty,
            emptyBuilder: (context) => Center(
              child: Text(
                _status == PayoutStatus.requested ? 'No request is waiting for a decision.' : 'No requests here.',
                style: TextStyle(color: muted),
              ),
            ),
            data: (context, page) => Column(
              children: [
                Expanded(
                  child: ListView.separated(
                    padding: const EdgeInsets.fromLTRB(20, 0, 20, 12),
                    itemCount: page.items.length,
                    separatorBuilder: (_, _) => const SizedBox(height: 8),
                    itemBuilder: (context, index) => _RequestCard(payout: page.items[index], onDone: _done),
                  ),
                ),
                PaginationControls(
                  currentPage: page.currentPage,
                  lastPage: page.lastPage,
                  total: page.total,
                  perPage: page.perPage,
                  onPageChanged: (value) => setState(() => _page = value),
                  onPerPageChanged: (value) => setState(() {
                    _perPage = value;
                    _page = 1;
                  }),
                ),
              ],
            ),
          ),
        ),
      ],
    );
  }
}

class _RequestCard extends ConsumerWidget {
  const _RequestCard({required this.payout, required this.onDone});

  final PayoutRequest payout;
  final void Function(String message) onDone;

  Future<void> _run(BuildContext context, Future<PayoutRequest> Function() action, String done) async {
    try {
      await action();
      onDone(done);
    } on Failure catch (failure) {
      if (context.mounted) ScaffoldMessenger.maybeOf(context)?.showSnackBar(SnackBar(content: Text(failure.message)));
    }
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final muted = context.appColors.muted;
    final repository = ref.read(agentsRepositoryProvider);
    final money = formatCurrency(payout.amount, payout.currencyCode);

    return Card(
      key: Key('payout-request-${payout.id}'),
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Wrap(
          spacing: 16,
          runSpacing: 10,
          alignment: WrapAlignment.spaceBetween,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: [
            ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 600),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Wrap(
                    spacing: 8,
                    crossAxisAlignment: WrapCrossAlignment.center,
                    children: [
                      Text('${payout.code} · $money', style: Theme.of(context).textTheme.titleSmall),
                      StatusBadge(label: payout.status.label, tone: payoutTone(payout.status)),
                    ],
                  ),
                  const SizedBox(height: 4),
                  Text('${payout.agentName} · ${payout.agentCode}'),
                  Text(
                    [
                      'asked ${formatDate(payout.requestedAt)}',
                      'had ${formatCurrency(payout.balanceAtRequest, payout.currencyCode)} available',
                      if (payout.availableNow != null)
                        '${formatCurrency(payout.availableNow!, payout.currencyCode)} available now',
                    ].join(' · '),
                    style: TextStyle(color: muted, fontSize: 12),
                  ),
                  if ((payout.remarks ?? '').isNotEmpty)
                    Text('"${payout.remarks}"', style: TextStyle(color: muted, fontSize: 12)),
                  if (payout.status == PayoutStatus.paid)
                    Text(
                      'Paid ${formatIsoDate(payout.paidOn)} by ${payoutModes[payout.paymentMode] ?? payout.paymentMode} '
                      '· ref. ${payout.paymentReference}',
                      style: TextStyle(color: muted, fontSize: 12),
                    ),
                  if (payout.rejectionReason != null)
                    Text('Rejected: ${payout.rejectionReason}', style: TextStyle(color: muted, fontSize: 12)),
                ],
              ),
            ),
            Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                TextButton(
                  key: Key('payout-lines-${payout.id}'),
                  onPressed: () => showDialog<void>(
                    context: context,
                    builder: (_) => _LinesDialog(payoutId: payout.id),
                  ),
                  child: const Text('What it holds'),
                ),
                if (payout.status == PayoutStatus.requested) ...[
                  TextButton(
                    key: Key('payout-reject-${payout.id}'),
                    onPressed: () async {
                      final reason = await showDialog<String>(context: context, builder: (_) => const _RejectDialog());
                      if (reason != null && context.mounted) {
                        await _run(
                          context,
                          () => repository.rejectPayout(payout.id, reason: reason),
                          '${payout.code} rejected.',
                        );
                      }
                    },
                    child: const Text('Reject'),
                  ),
                  const SizedBox(width: 8),
                  FilledButton(
                    key: Key('payout-approve-${payout.id}'),
                    onPressed: () async {
                      final sure = await confirmDialog(
                        context,
                        title: 'Approve ${payout.code}?',
                        message: '$money for ${payout.agentName}. You record it paid once the money has gone.',
                        confirmLabel: 'Approve',
                      );
                      if (sure && context.mounted) {
                        await _run(context, () => repository.approvePayout(payout.id), '${payout.code} approved.');
                      }
                    },
                    child: const Text('Approve'),
                  ),
                ],
                if (payout.status == PayoutStatus.approved)
                  FilledButton(
                    key: Key('payout-pay-${payout.id}'),
                    onPressed: () async {
                      final paid = await showDialog<PayoutRequest>(
                        context: context,
                        builder: (_) => MarkPaidDialog(payout: payout),
                      );
                      if (paid != null) onDone('${payout.code} recorded as paid.');
                    },
                    child: const Text('Mark paid'),
                  ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class _RejectDialog extends StatefulWidget {
  const _RejectDialog();

  @override
  State<_RejectDialog> createState() => _RejectDialogState();
}

class _RejectDialogState extends State<_RejectDialog> {
  final _formKey = GlobalKey<FormState>();
  final _reason = TextEditingController();

  @override
  void dispose() {
    _reason.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Reject this request?'),
      content: SizedBox(
        width: 420,
        child: Form(
          key: _formKey,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              const DialogMessage('The amount goes back to what the agent can request. They see your reason.'),
              const SizedBox(height: 12),
              TextFormField(
                key: const Key('payout-reject-reason'),
                controller: _reason,
                maxLength: 500,
                decoration: const InputDecoration(labelText: 'Reason'),
                validator: (value) => (value ?? '').trim().length < 3 ? 'Say why - the agent will read it' : null,
              ),
            ],
          ),
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('Cancel')),
        FilledButton(
          key: const Key('payout-reject-save'),
          style: FilledButton.styleFrom(backgroundColor: Theme.of(context).colorScheme.error),
          onPressed: () {
            if (_formKey.currentState!.validate()) Navigator.of(context).pop(_reason.text.trim());
          },
          child: const Text('Reject'),
        ),
      ],
    );
  }
}

/// When, how, and the transaction's reference. Returns the paid request.
class MarkPaidDialog extends ConsumerStatefulWidget {
  const MarkPaidDialog({super.key, required this.payout});

  final PayoutRequest payout;

  @override
  ConsumerState<MarkPaidDialog> createState() => _MarkPaidDialogState();
}

class _MarkPaidDialogState extends ConsumerState<MarkPaidDialog> {
  final _formKey = GlobalKey<FormState>();
  final _reference = TextEditingController();
  String _mode = 'bank_transfer';
  DateTime _paidOn = DateUtils.dateOnly(DateTime.now());
  bool _saving = false;
  String? _error;

  @override
  void dispose() {
    _reference.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    if (_saving || !_formKey.currentState!.validate()) return;
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      final day =
          '${_paidOn.year}-${_paidOn.month.toString().padLeft(2, '0')}-${_paidOn.day.toString().padLeft(2, '0')}';
      final paid = await ref
          .read(agentsRepositoryProvider)
          .payPayout(widget.payout.id, paidOn: day, mode: _mode, reference: _reference.text.trim());
      if (mounted) Navigator.of(context).pop(paid);
    } on Failure catch (failure) {
      if (mounted) setState(() => _error = failure.message);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final payout = widget.payout;

    return AlertDialog(
      title: Text('Record ${payout.code} as paid'),
      content: SizedBox(
        width: 460,
        child: Form(
          key: _formKey,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              DialogMessage('${formatCurrency(payout.amount, payout.currencyCode)} to ${payout.agentName}.'),
              const SizedBox(height: 12),
              Row(
                children: [
                  Expanded(
                    child: InkWell(
                      key: const Key('payout-paid-on'),
                      onTap: _saving
                          ? null
                          : () async {
                              final picked = await showDatePicker(
                                context: context,
                                initialDate: _paidOn,
                                firstDate: DateTime(2026),
                                lastDate: DateUtils.dateOnly(DateTime.now()),
                              );
                              if (picked != null) setState(() => _paidOn = picked);
                            },
                      child: InputDecorator(
                        decoration: const InputDecoration(
                          labelText: 'Paid on',
                          suffixIcon: Icon(Icons.calendar_today_outlined),
                        ),
                        child: Text(formatDate(_paidOn)),
                      ),
                    ),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: DropdownButtonFormField<String>(
                      key: const Key('payout-mode'),
                      initialValue: _mode,
                      isExpanded: true,
                      decoration: const InputDecoration(labelText: 'Paid by'),
                      items: [
                        for (final entry in payoutModes.entries)
                          DropdownMenuItem(value: entry.key, child: Text(entry.value)),
                      ],
                      onChanged: _saving ? null : (mode) => setState(() => _mode = mode ?? _mode),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 12),
              TextFormField(
                key: const Key('payout-reference'),
                controller: _reference,
                enabled: !_saving,
                maxLength: 100,
                decoration: const InputDecoration(labelText: 'Transaction reference', hintText: 'UTR, cheque no.'),
                validator: (value) => (value ?? '').trim().isEmpty ? 'Enter the reference' : null,
              ),
              if (_error != null) Text(_error!, style: TextStyle(color: context.appColors.danger)),
            ],
          ),
        ),
      ),
      actions: [
        TextButton(onPressed: _saving ? null : () => Navigator.of(context).pop(), child: const Text('Cancel')),
        FilledButton(
          key: const Key('payout-pay-save'),
          onPressed: _saving ? null : _save,
          child: const Text('Record paid'),
        ),
      ],
    );
  }
}

class _LinesDialog extends ConsumerWidget {
  const _LinesDialog({required this.payoutId});

  final int payoutId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    return AlertDialog(
      title: const Text('What it holds'),
      content: SizedBox(
        width: 480,
        child: AsyncValueView<PayoutRequest>(
          value: ref.watch(payoutDetailProvider(payoutId)),
          onRetry: () => ref.invalidate(payoutDetailProvider(payoutId)),
          data: (context, payout) => Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              for (final line in payout.lines)
                ListTile(
                  dense: true,
                  contentPadding: EdgeInsets.zero,
                  title: Text(line.isReversal ? '${line.schoolName} - taken back' : line.schoolName),
                  trailing: Text(formatCurrency(line.amount, line.currencyCode)),
                ),
            ],
          ),
        ),
      ),
      actions: [TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('Close'))],
    );
  }
}
