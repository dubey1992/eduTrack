import 'package:edutrack_app/core/errors/failure.dart';
import 'package:edutrack_app/core/network/paginated_response.dart';
import 'package:edutrack_app/features/schools/data/models/school.dart';
import 'package:edutrack_app/features/tenants/data/models/tenant.dart';
import 'package:edutrack_app/features/tenants/data/tenants_repository.dart';

import 'fake_pagination.dart';

Tenant aTenant({
  int id = 1,
  String name = 'Greenfield Academy',
  String? subdomain = 'greenfield',
  bool isActive = true,
  SchoolCategory category = SchoolCategory.live,
  TenantSetup setup = TenantSetup.ready,
  int branches = 0,
  int? trialDaysLeft,
  DateTime? lastSignInAt,
}) {
  return Tenant(
    id: id,
    name: name,
    subdomain: subdomain,
    city: 'Lagos',
    country: 'Nigeria',
    isActive: isActive,
    category: category,
    setup: setup,
    branches: branches,
    students: 120,
    staff: 14,
    database: 'shared',
    trialDaysLeft: trialDaysLeft,
    trialEndsLabel: '01/21/2027',
    lastSignInAt: lastSignInAt,
  );
}

/// The Tenants list's server, in memory.
class FakeTenantsRepository implements TenantsRepository {
  FakeTenantsRepository({List<Tenant>? tenants}) : tenants = tenants ?? [aTenant()];

  final List<Tenant> tenants;

  final listAsked = <({String? status, String? setup, String? search, int page})>[];
  Failure? failListWith;
  final switched = <({int id, bool on, String? reason})>[];
  Failure? failSwitchWith;

  @override
  Future<PaginatedResponse<Tenant>> list({
    String? status,
    String? setup,
    String? search,
    int page = 1,
    int perPage = 20,
  }) async {
    listAsked.add((status: status, setup: setup, search: search, page: page));
    if (failListWith != null) throw failListWith!;
    final rows = [
      for (final tenant in tenants)
        if ((status == null || (tenant.isActive ? 'active' : 'inactive') == status) &&
            (setup == null || tenant.setup.apiValue == setup) &&
            (search == null || search.isEmpty || tenant.name.toLowerCase().contains(search.toLowerCase())))
          tenant,
    ];
    return paginateFake(rows, page: page, perPage: perPage);
  }

  @override
  Future<String> switchTo(int id, {required bool on, String? reason}) async {
    switched.add((id: id, on: on, reason: reason));
    if (failSwitchWith != null) throw failSwitchWith!;
    final index = tenants.indexWhere((tenant) => tenant.id == id);
    tenants[index] = tenants[index].withActive(on);
    return '${tenants[index].name} is switched ${on ? 'back on' : 'off'}.';
  }
}
