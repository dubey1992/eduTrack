import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../../core/errors/failure.dart';
import '../../../../core/theme/app_colors.dart';
import '../../../../core/utils/date_format.dart';
import '../../../../core/widgets/async_value_view.dart';
import '../../../../core/widgets/status_badge.dart';
import '../../application/school_provisioning_provider.dart';
import '../../data/models/school_provisioning.dart';
import '../../data/school_repository.dart';

/// How far a school's set-up has got (docs/multi-tenant.md, T3): its address,
/// its database, its first School Admin, each with what happened. A failed
/// step can be run again once its cause is fixed. The Super Admin's only;
/// a branch has none, being set up with its group.
class SchoolProvisioningCard extends ConsumerStatefulWidget {
  const SchoolProvisioningCard({super.key, required this.schoolId});

  final int schoolId;

  @override
  ConsumerState<SchoolProvisioningCard> createState() => _SchoolProvisioningCardState();
}

class _SchoolProvisioningCardState extends ConsumerState<SchoolProvisioningCard> {
  bool _retrying = false;

  Future<void> _retry() async {
    if (_retrying) return;
    setState(() => _retrying = true);

    final messenger = ScaffoldMessenger.maybeOf(context);
    try {
      await ref.read(schoolRepositoryProvider).retryProvisioning(widget.schoolId);
      ref.invalidate(schoolProvisioningProvider(widget.schoolId));
      messenger?.showSnackBar(
        const SnackBar(content: Text('Set-up started again. Refresh in a minute to see how it went.')),
      );
    } on Failure catch (failure) {
      messenger?.showSnackBar(SnackBar(content: Text(failure.message)));
    } finally {
      if (mounted) setState(() => _retrying = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final value = ref.watch(schoolProvisioningProvider(widget.schoolId));

    // Nothing to show for a branch: its set-up is its group's.
    if (value.value?.isBranch ?? false) return const SizedBox.shrink();

    final theme = Theme.of(context);

    return Card(
      key: const Key('school-provisioning-card'),
      child: Padding(
        padding: const EdgeInsets.all(18),
        child: AsyncValueView<SchoolProvisioning>(
          value: value,
          onRetry: () => ref.invalidate(schoolProvisioningProvider(widget.schoolId)),
          data: (context, setUp) => Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            mainAxisSize: MainAxisSize.min,
            children: [
              Row(
                children: [
                  Expanded(child: Text('Set-up', style: theme.textTheme.titleMedium)),
                  _OverallBadge(status: setUp.status),
                  const SizedBox(width: 8),
                  IconButton(
                    key: const Key('school-provisioning-refresh'),
                    tooltip: 'Refresh',
                    onPressed: () => ref.invalidate(schoolProvisioningProvider(widget.schoolId)),
                    icon: const Icon(Icons.refresh, size: 20),
                  ),
                ],
              ),
              const SizedBox(height: 8),
              for (final step in setUp.steps) _StepRow(step: step),
              if (setUp.hasFailed) ...[
                const SizedBox(height: 12),
                FilledButton.icon(
                  key: const Key('school-provisioning-retry'),
                  onPressed: _retrying ? null : _retry,
                  icon: _retrying
                      ? const SizedBox.square(dimension: 16, child: CircularProgressIndicator(strokeWidth: 2))
                      : const Icon(Icons.replay, size: 18),
                  label: const Text('Retry failed steps'),
                ),
              ],
            ],
          ),
        ),
      ),
    );
  }
}

class _OverallBadge extends StatelessWidget {
  const _OverallBadge({required this.status});

  final String status;

  @override
  Widget build(BuildContext context) {
    final (label, tone) = switch (status) {
      SchoolProvisioning.ready => ('Ready', BadgeTone.success),
      SchoolProvisioning.failed => ('Needs attention', BadgeTone.danger),
      _ => ('Setting up', BadgeTone.info),
    };
    return StatusBadge(label: label, tone: tone);
  }
}

class _StepRow extends StatelessWidget {
  const _StepRow({required this.step});

  final ProvisioningStep step;

  @override
  Widget build(BuildContext context) {
    final colors = context.appColors;
    final (icon, colour, label) = switch (step.status) {
      ProvisioningStep.done => (Icons.check_circle, colors.success, 'Done'),
      ProvisioningStep.skipped => (Icons.remove_circle_outline, colors.muted, 'Not needed'),
      ProvisioningStep.failed => (Icons.error, colors.danger, 'Failed'),
      ProvisioningStep.running => (Icons.autorenew, colors.info, 'Running'),
      _ => (Icons.schedule, colors.muted, 'Waiting'),
    };
    final finished = step.finishedAt;

    return Padding(
      key: Key('school-provisioning-step-${step.step}'),
      padding: const EdgeInsets.symmetric(vertical: 6),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(icon, size: 20, color: colour),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('${step.label} - $label', style: const TextStyle(fontWeight: FontWeight.w600)),
                if (step.detail != null)
                  Text(
                    step.detail!,
                    style: TextStyle(color: step.status == ProvisioningStep.failed ? colors.danger : colors.muted),
                  ),
                if (finished != null && step.status != ProvisioningStep.pending)
                  Text(
                    step.attempts > 1
                        ? '${formatDateTime(finished)} - attempt ${step.attempts}'
                        : formatDateTime(finished),
                    style: TextStyle(fontSize: 12, color: colors.muted),
                  ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
