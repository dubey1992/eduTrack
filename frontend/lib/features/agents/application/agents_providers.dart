import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/network/paginated_response.dart';
import '../data/agent.dart';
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

/// The signed-in agent's own record (the Agent Portal).
final myAgentProvider = FutureProvider.autoDispose<Agent>((ref) => ref.watch(agentsRepositoryProvider).me());
