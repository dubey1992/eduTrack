import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../data/models/school_provisioning.dart';
import '../data/school_repository.dart';

/// A school's set-up steps (docs/multi-tenant.md, T3), for its page.
///
/// Not retried by itself: a refusal or a missing school stays that way, and
/// the card has its own Try again.
final schoolProvisioningProvider = FutureProvider.autoDispose.family<SchoolProvisioning, int>(
  (ref, schoolId) => ref.read(schoolRepositoryProvider).provisioning(schoolId),
  retry: (retryCount, error) => null,
);
