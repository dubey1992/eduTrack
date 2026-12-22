import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/network/paged_list.dart';
import '../../../core/widgets/async_value_view.dart';
import '../../../core/widgets/horizontal_scroll_table.dart';
import '../../../core/widgets/pagination_controls.dart';
import '../../../core/widgets/responsive.dart';
import '../../../core/widgets/section_header.dart';
import '../../../core/widgets/status_badge.dart';
import '../application/signups_notifier.dart';
import '../data/models/school_signup.dart';
import 'signup_review_dialog.dart';

/// Schools that signed themselves up on the website (docs/multi-tenant.md,
/// "Website sign-up"). Opens on the ones awaiting approval: approving one
/// creates the school, In Trial for 30 days.
class SignupsScreen extends ConsumerStatefulWidget {
  const SignupsScreen({super.key});

  @override
  ConsumerState<SignupsScreen> createState() => _SignupsScreenState();
}

class _SignupsScreenState extends ConsumerState<SignupsScreen> {
  final _search = TextEditingController();

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final notifier = ref.read(signupsNotifierProvider.notifier);
    final state = ref.watch(signupsNotifierProvider);

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        SectionHeader(
          title: 'Sign-ups',
          actions: [
            SizedBox(
              width: 220,
              child: DropdownButtonFormField<SignupStatus?>(
                key: const Key('signups-status'),
                initialValue: SignupStatus.awaitingApproval,
                isExpanded: true,
                decoration: const InputDecoration(labelText: 'Status', isDense: true),
                items: [
                  const DropdownMenuItem(value: null, child: Text('All confirmed')),
                  for (final status in SignupStatus.values) DropdownMenuItem(value: status, child: Text(status.label)),
                ],
                onChanged: notifier.setStatus,
              ),
            ),
          ],
        ),
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 20),
          child: SizedBox(
            width: 280,
            child: TextField(
              key: const Key('signups-search'),
              controller: _search,
              decoration: const InputDecoration(
                labelText: 'Search school, email or city',
                prefixIcon: Icon(Icons.search, size: 20),
                isDense: true,
              ),
              onSubmitted: (value) => notifier.search(value.trim()),
            ),
          ),
        ),
        const SizedBox(height: 12),
        Expanded(
          child: AsyncValueView<PagedList<SchoolSignup>>(
            value: state,
            onRetry: notifier.refresh,
            isEmpty: (page) => page.items.isEmpty,
            emptyBuilder: (context) => const Center(child: Text('No sign-ups here.')),
            data: (context, page) => Column(
              children: [
                Expanded(
                  child: ResponsiveBuilder(
                    mobile: (context) => _Cards(signups: page.items),
                    desktop: (context) => _Table(signups: page.items),
                  ),
                ),
                PaginationControls(
                  currentPage: page.currentPage,
                  lastPage: page.lastPage,
                  total: page.total,
                  perPage: page.perPage,
                  onPageChanged: notifier.goToPage,
                  onPerPageChanged: notifier.setPerPage,
                ),
              ],
            ),
          ),
        ),
      ],
    );
  }
}

class SignupStatusBadge extends StatelessWidget {
  const SignupStatusBadge({super.key, required this.status});

  final SignupStatus status;

  @override
  Widget build(BuildContext context) {
    return StatusBadge(
      label: status.label,
      tone: switch (status) {
        SignupStatus.awaitingApproval => BadgeTone.warning,
        SignupStatus.approved => BadgeTone.success,
        SignupStatus.rejected => BadgeTone.neutral,
        SignupStatus.emailUnverified => BadgeTone.info,
      },
    );
  }
}

class _Table extends StatelessWidget {
  const _Table({required this.signups});

  final List<SchoolSignup> signups;

  @override
  Widget build(BuildContext context) {
    return SingleChildScrollView(
      child: HorizontalScrollTable(
        child: DataTable(
          columnSpacing: 22,
          horizontalMargin: 20,
          columns: const [
            DataColumn(label: Text('School')),
            DataColumn(label: Text('Contact')),
            DataColumn(label: Text('Location')),
            DataColumn(label: Text('Received')),
            DataColumn(label: Text('Status')),
            DataColumn(label: Text('Action')),
          ],
          rows: [
            for (final signup in signups)
              DataRow(
                cells: [
                  DataCell(Text(signup.schoolName)),
                  DataCell(Text('${signup.contactName}\n${signup.email}')),
                  DataCell(Text(signup.location)),
                  DataCell(Text(signup.received)),
                  DataCell(SignupStatusBadge(status: signup.status)),
                  DataCell(
                    TextButton(
                      key: Key('signup-view-${signup.id}'),
                      onPressed: () => showSignupReview(context, signup),
                      child: Text(signup.isAwaitingApproval ? 'Review' : 'View'),
                    ),
                  ),
                ],
              ),
          ],
        ),
      ),
    );
  }
}

class _Cards extends StatelessWidget {
  const _Cards({required this.signups});

  final List<SchoolSignup> signups;

  @override
  Widget build(BuildContext context) {
    return ListView.builder(
      padding: const EdgeInsets.symmetric(horizontal: 20),
      itemCount: signups.length,
      itemBuilder: (context, index) {
        final signup = signups[index];
        return Card(
          child: ListTile(
            key: Key('signup-view-${signup.id}'),
            title: Text(signup.schoolName),
            subtitle: Text('${signup.contactName} - ${signup.location}\n${signup.received}'),
            isThreeLine: true,
            trailing: SignupStatusBadge(status: signup.status),
            onTap: () => showSignupReview(context, signup),
          ),
        );
      },
    );
  }
}
