import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../core/theme/app_colors.dart';
import '../../../core/widgets/user_avatar.dart';
import '../application/app_search.dart';

/// Opens search over the page (docs/navigation-tabs.md, "Search / Ctrl+K")
/// and goes wherever the chosen result leads.
Future<void> showAppSearch(BuildContext context) async {
  final router = GoRouter.of(context);
  final path = await showDialog<String>(context: context, builder: (_) => const SearchDialog());
  if (path != null) router.go(path);
}

/// One box that finds a screen, a student or a member of staff. Typing
/// waits a moment before asking the server, so a fast typist sends one
/// search, not one per letter. Enter opens the first result.
class SearchDialog extends ConsumerStatefulWidget {
  const SearchDialog({super.key});

  /// How long typing must pause before a search goes out.
  static const debounce = Duration(milliseconds: 300);

  @override
  ConsumerState<SearchDialog> createState() => _SearchDialogState();
}

class _SearchDialogState extends ConsumerState<SearchDialog> {
  final _field = TextEditingController();
  Timer? _timer;
  String _query = '';

  @override
  void dispose() {
    _timer?.cancel();
    _field.dispose();
    super.dispose();
  }

  void _changed(String text) {
    _timer?.cancel();
    _timer = Timer(SearchDialog.debounce, () {
      if (mounted) setState(() => _query = text.trim());
    });
  }

  void _openFirst() {
    final results = ref.read(appSearchProvider(_query)).value;
    final first = results?.paths.firstOrNull;
    if (first != null) Navigator.of(context).pop(first);
  }

  @override
  Widget build(BuildContext context) {
    final muted = context.appColors.muted;

    return Dialog(
      key: const Key('search-dialog'),
      alignment: Alignment.topCenter,
      insetPadding: const EdgeInsets.fromLTRB(16, 72, 16, 24),
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 620, maxHeight: 560),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Padding(
              padding: const EdgeInsets.all(12),
              child: TextField(
                key: const Key('search-field'),
                controller: _field,
                autofocus: true,
                textInputAction: TextInputAction.search,
                decoration: const InputDecoration(
                  prefixIcon: Icon(Icons.search),
                  hintText: 'Find a screen, a student or a member of staff',
                ),
                onChanged: _changed,
                onSubmitted: (_) => _openFirst(),
              ),
            ),
            const Divider(height: 1),
            Flexible(
              child: _query.isEmpty
                  ? Padding(
                      padding: const EdgeInsets.all(16),
                      child: Text(
                        'Type a name - "receipts", "Priya", "Grade 8". Ctrl + K opens this from any page.',
                        style: TextStyle(color: muted),
                      ),
                    )
                  : _Results(query: _query),
            ),
          ],
        ),
      ),
    );
  }
}

class _Results extends ConsumerWidget {
  const _Results({required this.query});

  final String query;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final muted = context.appColors.muted;
    final state = ref.watch(appSearchProvider(query));
    final results = state.value;

    if (results == null && state.hasError) {
      return Padding(
        padding: const EdgeInsets.all(16),
        child: Text('Search did not work. Try again in a moment.', key: const Key('search-failed')),
      );
    }
    if (results == null) {
      return const Padding(
        padding: EdgeInsets.all(24),
        child: Center(child: CircularProgressIndicator()),
      );
    }

    void open(String path) => Navigator.of(context).pop(path);

    return ListView(
      key: const Key('search-results'),
      shrinkWrap: true,
      padding: const EdgeInsets.symmetric(vertical: 8),
      children: [
        if (query.length < minPeopleQuery)
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 8, 16, 8),
            child: Text('Type one more letter to search people too.', style: TextStyle(color: muted)),
          ),
        if (results.isEmpty)
          Padding(
            padding: const EdgeInsets.all(16),
            child: Text('Nothing matches "$query".', key: const Key('search-nothing')),
          ),
        if (results.screens.isNotEmpty) ...[
          const _Heading('Screens'),
          for (final hit in results.screens)
            ListTile(
              key: Key('search-screen-${hit.item.path}'),
              leading: Icon(hit.item.icon),
              title: Text(hit.item.label),
              subtitle: Text(hit.area, style: TextStyle(color: muted)),
              onTap: () => open(hit.item.path),
            ),
        ],
        if (results.students.isNotEmpty) ...[
          const _Heading('Students'),
          for (final student in results.students)
            ListTile(
              key: Key('search-student-${student.id}'),
              leading: UserAvatar(photoUrl: student.photoUrl, name: student.name),
              title: Text(student.name),
              subtitle: Text(
                [student.admissionNumber, student.classSectionName ?? 'No class'].join(' · '),
                style: TextStyle(color: muted),
              ),
              onTap: () => open('/students/${student.id}'),
            ),
        ],
        if (results.staff.isNotEmpty) ...[
          const _Heading('Staff'),
          for (final member in results.staff)
            ListTile(
              key: Key('search-staff-${member.id}'),
              leading: UserAvatar(photoUrl: member.photoUrl, name: member.name),
              title: Text(member.name),
              subtitle: Text(
                [member.employeeId, member.designation ?? member.role.label].join(' · '),
                style: TextStyle(color: muted),
              ),
              onTap: () => open('/staff/${member.id}'),
            ),
        ],
        for (final problem in results.problems)
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 8, 16, 8),
            child: Text(
              'Some people could not be searched: $problem',
              style: TextStyle(color: Theme.of(context).colorScheme.error),
            ),
          ),
      ],
    );
  }
}

class _Heading extends StatelessWidget {
  const _Heading(this.label);

  final String label;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 10, 16, 4),
      child: Text(
        label.toUpperCase(),
        style: TextStyle(fontSize: 11, fontWeight: FontWeight.w700, letterSpacing: 1.4, color: context.appColors.muted),
      ),
    );
  }
}
