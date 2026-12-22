/// A school's set-up, step by step (docs/multi-tenant.md, T3): its address,
/// its database, its first School Admin.
class SchoolProvisioning {
  const SchoolProvisioning({required this.status, required this.steps});

  factory SchoolProvisioning.fromJson(Map<String, dynamic> json) {
    return SchoolProvisioning(
      status: json['status'] as String,
      steps: [
        for (final step in (json['steps'] as List<dynamic>? ?? const []))
          ProvisioningStep.fromJson(step as Map<String, dynamic>),
      ],
    );
  }

  static const ready = 'ready';
  static const inProgress = 'in_progress';
  static const failed = 'failed';
  static const branch = 'branch';

  /// ready, in_progress, failed, or branch - a branch is set up with its group.
  final String status;
  final List<ProvisioningStep> steps;

  bool get isBranch => status == branch;
  bool get hasFailed => status == failed;
}

class ProvisioningStep {
  const ProvisioningStep({
    required this.step,
    required this.label,
    required this.status,
    this.detail,
    this.attempts = 0,
    this.finishedAt,
  });

  factory ProvisioningStep.fromJson(Map<String, dynamic> json) {
    final finished = json['finished_at'] as String?;
    return ProvisioningStep(
      step: json['step'] as String,
      label: json['label'] as String,
      status: json['status'] as String,
      detail: json['detail'] as String?,
      attempts: json['attempts'] as int? ?? 0,
      finishedAt: finished == null ? null : DateTime.tryParse(finished)?.toLocal(),
    );
  }

  static const pending = 'pending';
  static const running = 'running';
  static const done = 'done';
  static const skipped = 'skipped';
  static const failed = 'failed';

  final String step;
  final String label;

  /// pending, running, done, skipped or failed.
  final String status;

  /// What happened, in words: the address made, or why it failed.
  final String? detail;
  final int attempts;
  final DateTime? finishedAt;
}
