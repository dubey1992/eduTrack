import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/theme/app_colors.dart';
import '../../../core/utils/date_format.dart';
import '../../../core/widgets/async_value_view.dart';
import '../application/agents_providers.dart';
import '../data/agent.dart';

/// Where an agent lands after signing in (docs/agents.md). For now their own
/// record; their schools, commission and payouts arrive with AG3 onwards.
class AgentHomeScreen extends ConsumerWidget {
  const AgentHomeScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    return AsyncValueView<Agent>(
      value: ref.watch(myAgentProvider),
      onRetry: () => ref.invalidate(myAgentProvider),
      data: (context, agent) {
        final muted = context.appColors.muted;
        final theme = Theme.of(context);

        return ListView(
          padding: const EdgeInsets.all(20),
          children: [
            Text('Welcome, ${agent.firstName}', style: theme.textTheme.headlineSmall),
            const SizedBox(height: 4),
            Text(
              'Your schools, the commission they earn you and your payout requests will appear here.',
              style: TextStyle(color: muted),
            ),
            const SizedBox(height: 16),
            Card(
              key: const Key('agent-home-details'),
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text('Your details', style: theme.textTheme.titleMedium),
                    const SizedBox(height: 12),
                    for (final (label, value) in [
                      ('Agent number', agent.code),
                      ('Name', agent.name),
                      ('Email', agent.email),
                      ('Mobile', agent.mobile),
                      ('Address', agent.address ?? ''),
                      ('Joined', formatIsoDate(agent.joinedOn)),
                      ('Standard commission', agent.rateLabel),
                    ])
                      if (value.isNotEmpty)
                        Padding(
                          padding: const EdgeInsets.only(bottom: 6),
                          child: Row(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              SizedBox(
                                width: 170,
                                child: Text(label, style: TextStyle(color: muted)),
                              ),
                              Expanded(child: Text(value)),
                            ],
                          ),
                        ),
                    const SizedBox(height: 4),
                    Text(
                      'Each school can carry its own rate. To change your details, contact School365AI.',
                      style: TextStyle(color: muted, fontSize: 12),
                    ),
                  ],
                ),
              ),
            ),
          ],
        );
      },
    );
  }
}
