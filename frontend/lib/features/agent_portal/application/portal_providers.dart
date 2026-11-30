import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/network/paginated_response.dart';
import '../data/portal_models.dart';
import '../data/portal_repository.dart';

final portalDashboardProvider = FutureProvider.autoDispose.family<PortalDashboard, PortalFilters>(
  (ref, filters) => ref.watch(portalRepositoryProvider).dashboard(filters),
);

final portalSchoolsProvider = FutureProvider.autoDispose<List<OwnSchool>>(
  (ref) => ref.watch(portalRepositoryProvider).schools(),
);

final portalSchoolProvider = FutureProvider.autoDispose.family<OwnSchool, int>(
  (ref, id) => ref.watch(portalRepositoryProvider).school(id),
);

typedef PortalLinesQuery = ({PortalFilters filters, int page, int perPage});

final portalLinesProvider = FutureProvider.autoDispose.family<PaginatedResponse<OwnLine>, PortalLinesQuery>(
  (ref, query) =>
      ref.watch(portalRepositoryProvider).commissions(query.filters, page: query.page, perPage: query.perPage),
);

typedef PortalSummaryQuery = ({String period, PortalFilters filters});

final portalSummaryProvider = FutureProvider.autoDispose.family<List<SummaryRow>, PortalSummaryQuery>(
  (ref, query) => ref.watch(portalRepositoryProvider).summary(query.period, query.filters),
);
