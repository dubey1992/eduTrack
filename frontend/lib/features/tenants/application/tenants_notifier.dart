import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/network/paged_list.dart';
import '../data/models/tenant.dart';
import '../data/tenants_repository.dart';

final tenantsNotifierProvider = AsyncNotifierProvider.autoDispose<TenantsNotifier, PagedList<Tenant>>(
  TenantsNotifier.new,
);

/// The Super Admin's Tenants list (docs/multi-tenant.md, T4): every school
/// address, newest first, narrowed by status, set-up and a search.
class TenantsNotifier extends AsyncNotifier<PagedList<Tenant>> {
  bool? _active;
  TenantSetup? _setup;
  String _search = '';
  int _page = 1;
  int _perPage = 20;

  @override
  Future<PagedList<Tenant>> build() => _fetch();

  Future<PagedList<Tenant>> _fetch() async {
    final response = await ref
        .read(tenantsRepositoryProvider)
        .list(
          status: _active == null ? null : (_active! ? 'active' : 'inactive'),
          setup: _setup?.apiValue,
          search: _search,
          page: _page,
          perPage: _perPage,
        );

    return PagedList(
      items: response.items,
      currentPage: response.currentPage,
      lastPage: response.lastPage,
      total: response.total,
      perPage: response.perPage,
    );
  }

  Future<void> refresh() async {
    state = const AsyncLoading();
    state = await AsyncValue.guard(_fetch);
  }

  /// null = every school; true = switched on; false = switched off.
  Future<void> setActive(bool? active) async {
    _active = active;
    _page = 1;
    await refresh();
  }

  Future<void> setSetup(TenantSetup? setup) async {
    _setup = setup;
    _page = 1;
    await refresh();
  }

  Future<void> search(String term) async {
    _search = term;
    _page = 1;
    await refresh();
  }

  Future<void> goToPage(int page) async {
    _page = page;
    await refresh();
  }

  Future<void> setPerPage(int perPage) async {
    _perPage = perPage;
    _page = 1;
    await refresh();
  }

  /// Switches the school and its branches off or on; returns the message to
  /// show. The row changes in place, so the Super Admin sees it at once.
  Future<String> switchTo(Tenant tenant, {required bool on, String? reason}) async {
    final message = await ref.read(tenantsRepositoryProvider).switchTo(tenant.id, on: on, reason: reason);
    final current = state.value;
    if (current != null) {
      state = AsyncData(
        current.withItems([for (final row in current.items) row.id == tenant.id ? row.withActive(on) : row]),
      );
    }
    return message;
  }
}
