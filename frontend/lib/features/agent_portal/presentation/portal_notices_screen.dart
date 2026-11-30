import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../core/errors/failure.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/utils/date_format.dart';
import '../../../core/widgets/async_value_view.dart';
import '../../../core/widgets/pagination_controls.dart';
import '../data/portal_models.dart';
import '../data/portal_repository.dart';

final portalNoticesProvider = FutureProvider.autoDispose.family<NoticesPage, int>(
  (ref, page) => ref.watch(portalRepositoryProvider).notices(page: page),
);

/// "2 new notices" at the top of the dashboard, when there are any.
class UnreadNoticesBanner extends ConsumerWidget {
  const UnreadNoticesBanner({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final unread = ref.watch(portalNoticesProvider(1)).value?.unread ?? 0;
    if (unread == 0) return const SizedBox.shrink();
    final colors = context.appColors;

    return Padding(
      padding: const EdgeInsets.only(bottom: 12),
      child: Material(
        color: colors.infoContainer,
        borderRadius: BorderRadius.circular(8),
        child: ListTile(
          key: const Key('portal-unread-notices'),
          leading: Icon(Icons.notifications_active_outlined, color: colors.info),
          title: Text('$unread new notice${unread == 1 ? '' : 's'}'),
          trailing: const Icon(Icons.chevron_right),
          onTap: () => context.go('/agent/notices'),
        ),
      ),
    );
  }
}

/// Everything the agent was told, newest first.
class PortalNoticesScreen extends ConsumerStatefulWidget {
  const PortalNoticesScreen({super.key});

  @override
  ConsumerState<PortalNoticesScreen> createState() => _PortalNoticesScreenState();
}

class _PortalNoticesScreenState extends ConsumerState<PortalNoticesScreen> {
  int _page = 1;

  Future<void> _readAll() async {
    try {
      await ref.read(portalRepositoryProvider).markNoticesRead();
      ref.invalidate(portalNoticesProvider);
    } on Failure catch (failure) {
      if (mounted) ScaffoldMessenger.maybeOf(context)?.showSnackBar(SnackBar(content: Text(failure.message)));
    }
  }

  @override
  Widget build(BuildContext context) {
    final colors = context.appColors;

    return AsyncValueView<NoticesPage>(
      value: ref.watch(portalNoticesProvider(_page)),
      onRetry: () => ref.invalidate(portalNoticesProvider(_page)),
      data: (context, data) => ListView(
        padding: const EdgeInsets.all(20),
        children: [
          Row(
            children: [
              Expanded(
                child: Text(
                  data.unread == 0 ? 'Nothing new.' : '${data.unread} new',
                  style: Theme.of(context).textTheme.titleMedium,
                ),
              ),
              if (data.unread > 0)
                TextButton(
                  key: const Key('portal-notices-read'),
                  onPressed: _readAll,
                  child: const Text('Mark all read'),
                ),
            ],
          ),
          const SizedBox(height: 8),
          if (data.page.items.isEmpty)
            Text(
              'No notices yet. You are told here, and by email, when a school is given to you, commission becomes '
              'available, or a payout request moves on.',
              style: TextStyle(color: colors.muted),
            )
          else
            Card(
              child: Column(
                children: [
                  for (final notice in data.page.items)
                    ListTile(
                      key: Key('portal-notice-${notice.id}'),
                      leading: Icon(
                        notice.read ? Icons.notifications_none : Icons.notifications_active,
                        color: notice.read ? colors.muted : colors.info,
                      ),
                      title: Text(
                        notice.title,
                        style: TextStyle(fontWeight: notice.read ? FontWeight.normal : FontWeight.w700),
                      ),
                      subtitle: Text('${notice.body}\n${formatDateTime(notice.createdAt)}'),
                      isThreeLine: true,
                      onTap: notice.link == null ? null : () => context.go(notice.link!),
                    ),
                  PaginationControls(
                    currentPage: data.page.currentPage,
                    lastPage: data.page.lastPage,
                    total: data.page.total,
                    perPage: data.page.perPage,
                    onPageChanged: (value) => setState(() => _page = value),
                    onPerPageChanged: (_) {},
                  ),
                ],
              ),
            ),
        ],
      ),
    );
  }
}
