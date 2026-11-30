import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/network/paginated_response.dart';
import '../data/agent.dart';
import '../data/commission.dart';
import '../data/payout.dart';
import '../data/agents_repository.dart';

typedef AgentsQuery = ({String search, AgentStatus? status, int page, int perPage});

/// One page of the Super Admin's agent list.
final agentsProvider = FutureProvider.autoDispose.family<PaginatedResponse<Agent>, AgentsQuery>(
  (ref, query) => ref
      .watch(agentsRepositoryProvider)
      .list(search: query.search, status: query.status, page: query.page, perPage: query.perPage),
);

/// The platform's commission rules.
final agentSettingsProvider = FutureProvider.autoDispose<AgentSettings>(
  (ref) => ref.watch(agentsRepositoryProvider).settings(),
);

/// Every agent, for the pickers (assigning a school).
final activeAgentsProvider = FutureProvider.autoDispose<List<Agent>>((ref) async {
  final page = await ref.watch(agentsRepositoryProvider).list(status: AgentStatus.active, perPage: 100);
  return page.items;
});

/// A school's periods with agents, newest first.
final schoolAgentProvider = FutureProvider.autoDispose.family<List<AgentAssignment>, int>(
  (ref, schoolId) => ref.watch(agentsRepositoryProvider).schoolAgent(schoolId),
);

/// One agent, for their page.
final agentProvider = FutureProvider.autoDispose.family<Agent, int>(
  (ref, agentId) => ref.watch(agentsRepositoryProvider).get(agentId),
);

final agentSchoolsProvider = FutureProvider.autoDispose.family<List<AgentAssignment>, int>(
  (ref, agentId) => ref.watch(agentsRepositoryProvider).agentSchools(agentId),
);

typedef CommissionQuery = ({int agentId, CommissionStatus? status, int page, int perPage});

final agentCommissionsProvider = FutureProvider.autoDispose.family<PaginatedResponse<CommissionLine>, CommissionQuery>(
  (ref, query) => ref
      .watch(agentsRepositoryProvider)
      .commissions(query.agentId, status: query.status, page: query.page, perPage: query.perPage),
);

final agentCommissionSummaryProvider = FutureProvider.autoDispose.family<List<CommissionTotals>, int>(
  (ref, agentId) => ref.watch(agentsRepositoryProvider).commissionSummary(agentId),
);

/// The Super Admin's cards: agents, schools, commission, payout requests.
final agentsDashboardProvider = FutureProvider.autoDispose<AgentsDashboard>(
  (ref) => ref.watch(agentsRepositoryProvider).dashboard(),
);

/// The signed-in agent's own record (the Agent Portal).
final myAgentProvider = FutureProvider.autoDispose<Agent>((ref) => ref.watch(agentsRepositoryProvider).me());
