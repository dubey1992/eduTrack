import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../features/auth/application/auth_notifier.dart';
import '../../features/search/presentation/search_dialog.dart';
import '../routing/app_nav.dart';
import '../routing/nav_groups.dart';

/// One place on the phone's bottom bar.
class _Place {
  const _Place({required this.key, required this.label, required this.icon, required this.onTap, this.area});

  final String key;
  final String label;
  final IconData icon;
  final void Function(BuildContext context) onTap;

  /// The menu area this place stands for, when it is one.
  final NavGroup? area;
}

/// The bar along the foot of the web app on a phone (docs/navigation-tabs.md,
/// "Phone bottom bar"): Home, Attendance, Messages, Search and More, the way
/// phone users expect an app to work. More opens the full menu.
///
/// Attendance and Messages open the first screen in that area the person
/// may open, and are left out for those with none there, so the bar only
/// ever offers what the menu would.
class PhoneBottomBar extends ConsumerWidget {
  const PhoneBottomBar({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final user = ref.watch(authNotifierProvider).value;
    if (user == null) return const SizedBox.shrink();

    final groups = ref.watch(navGroupsProvider);
    final location = GoRouterState.of(context).matchedLocation;
    final current = AppNav.groupOf(location, within: groups);

    _Place? area(NavGroup group, String key, String label, IconData icon) {
      final shown = groups.where((candidate) => candidate.label == group.label).firstOrNull;
      final first = shown?.allItems.where((item) => item.allows(user)).firstOrNull;
      if (first == null) return null;

      return _Place(key: key, label: label, icon: icon, area: shown, onTap: (context) => context.go(first.path));
    }

    final places = [
      area(AppNav.dashboard, 'home', 'Home', Icons.home_outlined),
      area(AppNav.attendance, 'attendance', 'Attendance', Icons.fact_check_outlined),
      area(AppNav.messages, 'messages', 'Messages', Icons.forum_outlined),
      _Place(key: 'search', label: 'Search', icon: Icons.search, onTap: showAppSearch),
      _Place(key: 'more', label: 'More', icon: Icons.menu, onTap: (context) => Scaffold.of(context).openDrawer()),
    ].nonNulls.toList();

    // The page's own area when it has a place; anything else is under More.
    final here = places.indexWhere((place) => place.area != null && place.area!.label == current?.label);

    return NavigationBar(
      key: const Key('phone-bottom-bar'),
      height: 64,
      selectedIndex: here < 0 ? places.length - 1 : here,
      labelBehavior: NavigationDestinationLabelBehavior.alwaysShow,
      onDestinationSelected: (index) => places[index].onTap(context),
      destinations: [
        for (final place in places)
          NavigationDestination(key: Key('bottom-${place.key}'), icon: Icon(place.icon), label: place.label),
      ],
    );
  }
}
