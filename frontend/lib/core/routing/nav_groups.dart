import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../features/auth/application/auth_notifier.dart';
import '../../features/setup_guide/application/setup_guide_notifier.dart';
import '../models/user_role.dart';
import 'app_nav.dart';

/// Whether the signed-in School Admin's Setup Guide is finished, which
/// moves the Academic Setup screens into Settings (docs/navigation-tabs.md,
/// "Setup screens step back").
///
/// Only a School Admin has a guide, so nobody else asks the server for one.
/// Until the guide has loaded - or when it cannot - the menu stays as it was.
final setupDoneProvider = Provider<bool>((ref) {
  final user = ref.watch(authNotifierProvider).value;
  if (user?.role != UserRole.schoolAdmin) return false;

  return ref.watch(setupGuideNotifierProvider).value?.finished ?? false;
});

/// The areas of the menu for whoever is signed in, in order.
final navGroupsProvider = Provider<List<NavGroup>>((ref) {
  final user = ref.watch(authNotifierProvider).value;
  if (user == null) return const [];

  return AppNav.groupsFor(user, setupDone: ref.watch(setupDoneProvider));
});
