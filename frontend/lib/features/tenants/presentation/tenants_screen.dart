import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../core/network/paged_list.dart';
import '../../../core/widgets/async_value_view.dart';
import '../../../core/widgets/horizontal_scroll_table.dart';
import '../../../core/widgets/pagination_controls.dart';
import '../../../core/widgets/responsive.dart';
import '../../../core/widgets/section_header.dart';
import '../../../core/widgets/status_badge.dart';
import '../../schools/data/models/school.dart';
import '../application/tenants_notifier.dart';
import '../data/models/tenant.dart';
import 'switch_tenant_dialog.dart';

/// Every school address on the platform (docs/multi-tenant.md, T4): a
/// standalone school or a group with its branches counted in. Figures only -
/// the school's own records stay the school's.
class TenantsScreen extends ConsumerStatefulWidget {
  const TenantsScreen({super.key});

  @override
  ConsumerState<TenantsScreen> createState() => _TenantsScreenState();
}

class _TenantsScreenState extends ConsumerState<TenantsScreen> {
  final _search = TextEditingController();

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final notifier = ref.read(tenantsNotifierProvider.notifier);
    final state = ref.watch(tenantsNotifierProvider);

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        SectionHeader(
          title: 'Tenants',
          actions: [
            SizedBox(
              width: 180,
              child: DropdownButtonFormField<bool?>(
                key: const Key('tenants-status'),
                initialValue: null,
                isExpanded: true,
                decoration: const InputDecoration(labelText: 'Status', isDense: true),
                items: const [
                  DropdownMenuItem(value: null, child: Text('All')),
                  DropdownMenuItem(value: true, child: Text('On')),
                  DropdownMenuItem(value: false, child: Text('Switched off')),
                ],
                onChanged: notifier.setActive,
              ),
            ),
            SizedBox(
              width: 200,
              child: DropdownButtonFormField<TenantSetup?>(
                key: const Key('tenants-setup'),
                initialValue: null,
                isExpanded: true,
                decoration: const InputDecoration(labelText: 'Set-up', isDense: true),
                items: [
                  const DropdownMenuItem(value: null, child: Text('Any')),
                  for (final setup in TenantSetup.values) DropdownMenuItem(value: setup, child: Text(setup.label)),
                ],
                onChanged: notifier.setSetup,
              ),
            ),
          ],
        ),
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 20),
          child: SizedBox(
            width: 300,
            child: TextField(
              key: const Key('tenants-search'),
              controller: _search,
              decoration: const InputDecoration(
                labelText: 'Search school, address or city',
                prefixIcon: Icon(Icons.search, size: 20),
                isDense: true,
              ),
              onSubmitted: (value) => notifier.search(value.trim()),
            ),
          ),
        ),
        const SizedBox(height: 12),
        Expanded(
          child: AsyncValueView<PagedList<Tenant>>(
            value: state,
            onRetry: notifier.refresh,
            isEmpty: (page) => page.items.isEmpty,
            emptyBuilder: (context) => const Center(child: Text('No schools match.')),
            data: (context, page) => Column(
              children: [
                Expanded(
                  child: ResponsiveBuilder(
                    mobile: (context) => _Cards(tenants: page.items),
                    desktop: (context) => _Table(tenants: page.items),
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

class TenantSetupBadge extends StatelessWidget {
  const TenantSetupBadge({super.key, required this.setup});

  final TenantSetup setup;

  @override
  Widget build(BuildContext context) {
    return StatusBadge(
      label: setup.label,
      tone: switch (setup) {
        TenantSetup.ready => BadgeTone.success,
        TenantSetup.inProgress => BadgeTone.info,
        TenantSetup.failed => BadgeTone.danger,
      },
    );
  }
}

class TenantStatusBadge extends StatelessWidget {
  const TenantStatusBadge({super.key, required this.tenant});

  final Tenant tenant;

  @override
  Widget build(BuildContext context) {
    return StatusBadge(
      label: tenant.isActive ? 'On' : 'Switched off',
      tone: tenant.isActive ? BadgeTone.success : BadgeTone.neutral,
    );
  }
}

class _TypeCell extends StatelessWidget {
  const _TypeCell({required this.tenant});

  final Tenant tenant;

  @override
  Widget build(BuildContext context) {
    final note = tenant.trialNote;
    final ended = (tenant.trialDaysLeft ?? 0) < 0;
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisAlignment: MainAxisAlignment.center,
      children: [
        StatusBadge(
          label: tenant.category.label,
          tone: switch (tenant.category) {
            SchoolCategory.live => BadgeTone.info,
            SchoolCategory.trial => ended ? BadgeTone.danger : BadgeTone.warning,
            SchoolCategory.demo || SchoolCategory.testing => BadgeTone.neutral,
          },
        ),
        if (note != null) ...[
          const SizedBox(height: 2),
          Text(note, style: TextStyle(fontSize: 11, color: Theme.of(context).colorScheme.onSurfaceVariant)),
        ],
      ],
    );
  }
}

class _SwitchButton extends StatelessWidget {
  const _SwitchButton({required this.tenant});

  final Tenant tenant;

  @override
  Widget build(BuildContext context) {
    return TextButton(
      key: Key('tenant-switch-${tenant.id}'),
      style: tenant.isActive ? TextButton.styleFrom(foregroundColor: Theme.of(context).colorScheme.error) : null,
      onPressed: () => showSwitchTenant(context, tenant),
      child: Text(tenant.isActive ? 'Switch off' : 'Switch on'),
    );
  }
}

class _Table extends StatelessWidget {
  const _Table({required this.tenants});

  final List<Tenant> tenants;

  @override
  Widget build(BuildContext context) {
    final muted = TextStyle(fontSize: 12, color: Theme.of(context).colorScheme.onSurfaceVariant);
    return SingleChildScrollView(
      child: HorizontalScrollTable(
        child: DataTable(
          columnSpacing: 14,
          horizontalMargin: 20,
          dataRowMaxHeight: 64,
          columns: const [
            DataColumn(label: Text('School')),
            DataColumn(label: Text('Type')),
            DataColumn(label: Text('Status')),
            DataColumn(label: Text('Set-up')),
            DataColumn(label: Text('Branches'), numeric: true),
            DataColumn(label: Text('Students'), numeric: true),
            DataColumn(label: Text('Staff'), numeric: true),
            DataColumn(label: Text('Last sign-in')),
            DataColumn(label: Text('Action')),
          ],
          rows: [
            for (final tenant in tenants)
              DataRow(
                cells: [
                  DataCell(
                    Column(
                      mainAxisSize: MainAxisSize.min,
                      crossAxisAlignment: CrossAxisAlignment.start,
                      mainAxisAlignment: MainAxisAlignment.center,
                      children: [
                        Text(tenant.name),
                        Text('${tenant.address} - ${tenant.databaseLabel}', style: muted),
                      ],
                    ),
                    onTap: () => context.go('/schools/${tenant.id}'),
                  ),
                  DataCell(_TypeCell(tenant: tenant)),
                  DataCell(TenantStatusBadge(tenant: tenant)),
                  DataCell(TenantSetupBadge(setup: tenant.setup)),
                  DataCell(Text('${tenant.branches}')),
                  DataCell(Text('${tenant.students}')),
                  DataCell(Text('${tenant.staff}')),
                  DataCell(Text(tenant.lastSignIn)),
                  DataCell(_SwitchButton(tenant: tenant)),
                ],
              ),
          ],
        ),
      ),
    );
  }
}

class _Cards extends StatelessWidget {
  const _Cards({required this.tenants});

  final List<Tenant> tenants;

  @override
  Widget build(BuildContext context) {
    return ListView.builder(
      padding: const EdgeInsets.symmetric(horizontal: 20),
      itemCount: tenants.length,
      itemBuilder: (context, index) {
        final tenant = tenants[index];
        return Card(
          child: Padding(
            padding: const EdgeInsets.all(12),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Expanded(
                      child: InkWell(
                        onTap: () => context.go('/schools/${tenant.id}'),
                        child: Text(tenant.name, style: Theme.of(context).textTheme.titleSmall),
                      ),
                    ),
                    TenantStatusBadge(tenant: tenant),
                  ],
                ),
                Text(tenant.address),
                const SizedBox(height: 6),
                Wrap(
                  spacing: 8,
                  runSpacing: 4,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    _TypeCell(tenant: tenant),
                    TenantSetupBadge(setup: tenant.setup),
                  ],
                ),
                const SizedBox(height: 6),
                Text(
                  '${tenant.students} students - ${tenant.staff} staff - ${tenant.branches} ${tenant.branches == 1 ? 'branch' : 'branches'}\n'
                  'Last sign-in: ${tenant.lastSignIn}',
                ),
                Align(
                  alignment: Alignment.centerRight,
                  child: _SwitchButton(tenant: tenant),
                ),
              ],
            ),
          ),
        );
      },
    );
  }
}
