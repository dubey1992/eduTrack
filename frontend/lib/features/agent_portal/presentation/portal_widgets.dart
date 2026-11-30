import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/network/paginated_response.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/utils/currency_formatter.dart';
import '../../../core/utils/date_format.dart';
import '../../../core/widgets/async_value_view.dart';
import '../../../core/widgets/date_range_picker.dart';
import '../../../core/widgets/pagination_controls.dart';
import '../../../core/widgets/status_badge.dart';
import '../../agents/data/commission.dart';
import '../application/portal_providers.dart';
import '../data/portal_models.dart';

/// Date range, school and billing cycle - and, where [showStatus], the
/// commission status - for the portal's pages.
class PortalFilterBar extends ConsumerWidget {
  const PortalFilterBar({
    super.key,
    required this.filters,
    required this.onChanged,
    this.showSchool = true,
    this.showStatus = true,
  });

  final PortalFilters filters;
  final ValueChanged<PortalFilters> onChanged;
  final bool showSchool;
  final bool showStatus;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final schools = ref.watch(portalSchoolsProvider).value ?? const <OwnSchool>[];
    final range = filters.from != null && filters.to != null
        ? '${formatDate(filters.from!)} - ${formatDate(filters.to!)}'
        : 'Any date';

    return Wrap(
      spacing: 12,
      runSpacing: 12,
      crossAxisAlignment: WrapCrossAlignment.center,
      children: [
        OutlinedButton.icon(
          key: const Key('portal-dates'),
          icon: const Icon(Icons.date_range_outlined, size: 18),
          label: Text(range),
          onPressed: () async {
            final now = DateTime.now();
            final picked = await pickDateRange(
              context,
              firstDate: DateTime(2026),
              lastDate: DateTime(now.year + 1, 12, 31),
              initialDateRange: filters.from != null && filters.to != null
                  ? DateTimeRange(start: filters.from!, end: filters.to!)
                  : null,
              helpText: 'When the commission was earned',
            );
            if (picked != null) onChanged(filters.copyWith(from: () => picked.start, to: () => picked.end));
          },
        ),
        if (showSchool)
          SizedBox(
            width: 260,
            child: DropdownButtonFormField<int?>(
              key: const Key('portal-school'),
              initialValue: filters.schoolId,
              isExpanded: true,
              decoration: const InputDecoration(labelText: 'School', isDense: true),
              items: [
                const DropdownMenuItem<int?>(value: null, child: Text('All schools')),
                for (final school in schools) DropdownMenuItem<int?>(value: school.id, child: Text(school.name)),
              ],
              onChanged: (id) => onChanged(filters.copyWith(schoolId: () => id)),
            ),
          ),
        SizedBox(
          width: 190,
          child: DropdownButtonFormField<String?>(
            key: const Key('portal-cycle'),
            initialValue: filters.billingCycle,
            isExpanded: true,
            decoration: const InputDecoration(labelText: 'Billing cycle', isDense: true),
            items: const [
              DropdownMenuItem<String?>(value: null, child: Text('Any cycle')),
              DropdownMenuItem<String?>(value: 'monthly', child: Text('Monthly')),
              DropdownMenuItem<String?>(value: 'annual', child: Text('Annual')),
            ],
            onChanged: (cycle) => onChanged(filters.copyWith(billingCycle: () => cycle)),
          ),
        ),
        if (showStatus)
          SizedBox(
            width: 170,
            child: DropdownButtonFormField<CommissionStatus?>(
              key: const Key('portal-status'),
              initialValue: filters.status,
              isExpanded: true,
              decoration: const InputDecoration(labelText: 'Status', isDense: true),
              items: [
                const DropdownMenuItem<CommissionStatus?>(value: null, child: Text('Any status')),
                for (final status in CommissionStatus.values)
                  DropdownMenuItem<CommissionStatus?>(value: status, child: Text(status.label)),
              ],
              onChanged: (status) => onChanged(filters.copyWith(status: () => status)),
            ),
          ),
        if (!filters.isEmpty)
          TextButton(
            key: const Key('portal-clear'),
            onPressed: () => onChanged(const PortalFilters()),
            child: const Text('Clear filters'),
          ),
      ],
    );
  }
}

/// The agent's commission lines for [filters], with pages.
class PortalLines extends ConsumerStatefulWidget {
  const PortalLines({super.key, required this.filters, this.showSchool = true});

  final PortalFilters filters;
  final bool showSchool;

  @override
  ConsumerState<PortalLines> createState() => _PortalLinesState();
}

class _PortalLinesState extends ConsumerState<PortalLines> {
  int _page = 1;
  int _perPage = 20;

  @override
  void didUpdateWidget(covariant PortalLines old) {
    super.didUpdateWidget(old);
    if (old.filters != widget.filters) _page = 1;
  }

  @override
  Widget build(BuildContext context) {
    final query = (filters: widget.filters, page: _page, perPage: _perPage);
    final muted = context.appColors.muted;

    return AsyncValueView<PaginatedResponse<OwnLine>>(
      value: ref.watch(portalLinesProvider(query)),
      onRetry: () => ref.invalidate(portalLinesProvider(query)),
      isEmpty: (page) => page.items.isEmpty,
      emptyBuilder: (context) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 16),
        child: Text(
          widget.filters.isEmpty
              ? 'No commission yet. It appears here when one of your schools pays its maintenance.'
              : 'No commission matches these filters.',
          style: TextStyle(color: muted),
        ),
      ),
      data: (context, page) => Column(
        children: [
          for (final line in page.items) PortalLineTile(line: line, showSchool: widget.showSchool),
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
    );
  }
}

class PortalLineTile extends StatelessWidget {
  const PortalLineTile({super.key, required this.line, this.showSchool = true});

  final OwnLine line;
  final bool showSchool;

  BadgeTone get _tone => switch (line.status) {
    CommissionStatus.pending => BadgeTone.warning,
    CommissionStatus.available => BadgeTone.success,
    CommissionStatus.requested => BadgeTone.info,
    CommissionStatus.paid => BadgeTone.neutral,
  };

  @override
  Widget build(BuildContext context) {
    final colors = context.appColors;
    final title = showSchool ? line.schoolName : line.maintenanceLabel;

    return ListTile(
      key: Key('portal-line-${line.id}'),
      contentPadding: EdgeInsets.zero,
      title: Text(
        line.isReversal ? '$title - taken back' : title,
        style: TextStyle(color: line.isReversal ? colors.danger : null),
      ),
      subtitle: Text(
        [
          if (showSchool) line.maintenanceLabel,
          'paid ${formatIsoDate(line.paymentDate)}',
          '${formatCurrency(line.eligibleAmount, line.currencyCode)} at ${percent(line.rate)}',
          if (line.status == CommissionStatus.pending) 'available ${formatIsoDate(line.availableOn)}',
        ].join(' · '),
        style: TextStyle(color: colors.muted, fontSize: 12),
      ),
      trailing: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          StatusBadge(label: line.status.label, tone: _tone),
          const SizedBox(width: 12),
          Text(
            formatCurrency(line.amount, line.currencyCode),
            style: Theme.of(context).textTheme.titleSmall?.copyWith(color: line.isReversal ? colors.danger : null),
          ),
        ],
      ),
    );
  }
}

/// One figure on the dashboard.
class PortalFigure extends StatelessWidget {
  const PortalFigure({super.key, required this.label, required this.value, this.note, this.accent});

  final String label;
  final String value;
  final String? note;
  final Color? accent;

  @override
  Widget build(BuildContext context) {
    final colors = context.appColors;

    return SizedBox(
      width: 190,
      child: Card(
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(label, style: TextStyle(color: colors.muted, fontSize: 13)),
              const SizedBox(height: 6),
              Text(value, style: Theme.of(context).textTheme.titleLarge?.copyWith(color: accent)),
              if (note != null) ...[
                const SizedBox(height: 4),
                Text(note!, style: TextStyle(color: colors.muted, fontSize: 12)),
              ],
            ],
          ),
        ),
      ),
    );
  }
}
