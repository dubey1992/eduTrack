import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/network/paged_list.dart';
import '../data/models/school_signup.dart';
import '../data/signups_repository.dart';

final signupsNotifierProvider = AsyncNotifierProvider.autoDispose<SignupsNotifier, PagedList<SchoolSignup>>(
  SignupsNotifier.new,
);

/// The Super Admin's list of website sign-ups (docs/multi-tenant.md). With
/// no status chosen it shows every confirmed one; one not yet confirmed is
/// listed only when asked for.
class SignupsNotifier extends AsyncNotifier<PagedList<SchoolSignup>> {
  SignupStatus? _status = SignupStatus.awaitingApproval;
  String _search = '';
  int _page = 1;
  int _perPage = 20;

  SignupStatus? get status => _status;

  @override
  Future<PagedList<SchoolSignup>> build() => _fetch();

  Future<PagedList<SchoolSignup>> _fetch() async {
    final response = await ref
        .read(signupsRepositoryProvider)
        .list(status: _status?.apiValue, search: _search, page: _page, perPage: _perPage);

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

  Future<void> setStatus(SignupStatus? status) async {
    _status = status;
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

  Future<SchoolSignup> approve(SchoolSignup signup) async {
    final updated = await ref.read(signupsRepositoryProvider).approve(signup.id);
    _replace(updated);
    return updated;
  }

  Future<SchoolSignup> reject(SchoolSignup signup, {String? reason}) async {
    final updated = await ref.read(signupsRepositoryProvider).reject(signup.id, reason: reason);
    _replace(updated);
    return updated;
  }

  void _replace(SchoolSignup updated) {
    final current = state.value;
    if (current == null) return;
    state = AsyncData(current.withItems([for (final row in current.items) row.id == updated.id ? updated : row]));
  }
}

/// The emailed link's token, held in memory once the router has taken it out
/// of the address - the same as the set-password code (resetCodeProvider).
final signupTokenProvider = NotifierProvider<SignupTokenNotifier, String?>(SignupTokenNotifier.new);

class SignupTokenNotifier extends Notifier<String?> {
  @override
  String? build() => null;

  void hold(String token) => state = token;
}
