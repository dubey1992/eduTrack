import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/failure.dart';
import '../../../core/routing/app_nav.dart';
import '../../../core/routing/nav_groups.dart';
import '../../auth/application/auth_notifier.dart';
import '../../staff/data/models/staff_profile.dart';
import '../../staff/data/staff_repository.dart';
import '../../students/data/models/student.dart';
import '../../students/data/student_repository.dart';

/// A screen whose name matches, with the area it sits in.
class ScreenHit {
  const ScreenHit({required this.item, required this.area});

  final NavItem item;
  final String area;
}

/// What one search found (docs/navigation-tabs.md, "Search / Ctrl+K").
///
/// People come from the server's own list search, so they respect the same
/// permissions and school as the lists. Each source fails on its own: no
/// signal for students still shows the screens.
class SearchResults {
  const SearchResults({
    this.screens = const [],
    this.students = const [],
    this.staff = const [],
    this.problems = const [],
  });

  final List<ScreenHit> screens;
  final List<Student> students;
  final List<StaffProfile> staff;

  /// Why a source found nothing it should have, in the server's words.
  final List<String> problems;

  bool get isEmpty => screens.isEmpty && students.isEmpty && staff.isEmpty;

  /// Where each result leads, in the order they are shown - the first is
  /// what Enter opens.
  List<String> get paths => [
    for (final hit in screens) hit.item.path,
    for (final student in students) '/students/${student.id}',
    for (final member in staff) '/staff/${member.id}',
  ];
}

/// The shortest search sent to the server for people. One letter matches
/// half the school.
const minPeopleQuery = 2;

/// How many of each kind of person are shown.
const peopleShown = 5;

/// The screens matching [query] among [groups] that [allows] lets through.
/// Every word must appear in the screen's name, its title or its area.
@visibleForTesting
List<ScreenHit> matchScreens(String query, List<NavGroup> groups, bool Function(NavItem item) allows) {
  final words = query.toLowerCase().split(RegExp(r'\s+')).where((word) => word.isNotEmpty).toList();
  if (words.isEmpty) return const [];

  final seen = <String>{};
  return [
    for (final group in groups)
      for (final item in group.allItems)
        if (allows(item) &&
            seen.add(item.path) &&
            words.every((word) => '${item.label} ${item.pageTitle} ${group.label}'.toLowerCase().contains(word)))
          ScreenHit(item: item, area: group.label),
  ];
}

final appSearchProvider = FutureProvider.autoDispose.family<SearchResults, String>((ref, query) async {
  final user = ref.watch(authNotifierProvider).value;
  final trimmed = query.trim();
  if (user == null || trimmed.isEmpty) return const SearchResults();

  final screens = matchScreens(trimmed, ref.watch(navGroupsProvider), (item) => item.allows(user));
  bool mayOpen(String path) => AppNav.findByPath(path)?.allows(user) ?? false;
  final askServer = trimmed.length >= minPeopleQuery;
  final problems = <String>[];

  Future<List<T>> people<T>(bool allowed, Future<List<T>> Function() find) async {
    if (!askServer || !allowed) return const [];
    try {
      return await find();
    } catch (error) {
      problems.add(error is Failure ? error.message : error.toString());
      return const [];
    }
  }

  final (students, staff) = await (
    people(
      mayOpen('/students'),
      () async =>
          (await ref.read(studentRepositoryProvider).listPage(search: trimmed, page: 1, perPage: peopleShown)).items,
    ),
    people(
      mayOpen('/staff'),
      () async =>
          (await ref.read(staffRepositoryProvider).listPage(search: trimmed, page: 1, perPage: peopleShown)).items,
    ),
  ).wait;

  return SearchResults(screens: screens, students: students, staff: staff, problems: problems);
});
