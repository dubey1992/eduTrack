import 'package:edutrack_app/core/errors/failure.dart';
import 'package:edutrack_app/core/models/user_role.dart';
import 'package:edutrack_app/core/network/paginated_response.dart';
import 'package:edutrack_app/core/routing/app_nav.dart';
import 'package:edutrack_app/core/routing/app_router.dart';
import 'package:edutrack_app/core/storage/key_value_store.dart';
import 'package:edutrack_app/core/theme/app_theme.dart';
import 'package:edutrack_app/features/agents/data/agent.dart';
import 'package:edutrack_app/features/agents/data/agents_repository.dart';
import 'package:edutrack_app/features/agents/presentation/agent_home_screen.dart';
import 'package:edutrack_app/features/agents/presentation/agents_screen.dart';
import 'package:edutrack_app/features/auth/data/auth_repository.dart';
import 'package:edutrack_app/features/auth/data/models/authenticated_user.dart';
import 'package:edutrack_app/features/dashboard/data/dashboard_repository.dart';
import 'package:edutrack_app/main.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/fake_auth_repository.dart';
import '../../support/fake_dashboard_repository.dart';
import '../../support/in_memory_key_value_store.dart';
import '../../support/session_users.dart';

/// Agents, phase AG1 (docs/agents.md): the Super Admin's list and forms, the
/// commission rules, and an agent who lands on their own portal and nowhere
/// else.
Agent agentFixture({int id = 1, AgentStatus status = AgentStatus.active, String name = 'Ravi Sharma'}) => Agent(
  id: id,
  code: 'AG-${id.toString().padLeft(4, '0')}',
  firstName: name.split(' ').first,
  lastName: name.split(' ').last,
  name: name,
  email: '${name.split(' ').first.toLowerCase()}@example.com',
  mobile: '+91 98100 0000$id',
  address: '12 MG Road, Pune',
  joinedOn: '2026-11-01',
  defaultCommissionRate: '10.00',
  status: status,
  notes: 'Covers Pune west',
);

class FakeAgentsRepository implements AgentsRepository {
  FakeAgentsRepository({List<Agent>? agents}) : agents = agents ?? [agentFixture()];

  List<Agent> agents;
  AgentSettings settingsValue = const AgentSettings(commissionHoldDays: 30, payoutMinimum: '100.00');
  Failure? failCreateWith;
  Failure? failListWith;
  AgentInput? lastCreated;
  AgentInput? lastUpdated;
  ({int id, AgentStatus status, String? reason})? lastStatus;

  @override
  Future<PaginatedResponse<Agent>> list({String? search, AgentStatus? status, int page = 1, int perPage = 20}) async {
    if (failListWith != null) throw failListWith!;
    final shown = [
      for (final agent in agents)
        if ((status == null || agent.status == status) &&
            (search == null || search.isEmpty || agent.name.toLowerCase().contains(search.toLowerCase())))
          agent,
    ];
    return PaginatedResponse(items: shown, currentPage: 1, lastPage: 1, total: shown.length, perPage: perPage);
  }

  @override
  Future<Agent> create(AgentInput input) async {
    if (failCreateWith != null) throw failCreateWith!;
    lastCreated = input;
    final agent = agentFixture(id: agents.length + 1, name: '${input.firstName} ${input.lastName}');
    agents = [...agents, agent];
    return agent;
  }

  @override
  Future<Agent> update(int id, AgentInput input) async {
    lastUpdated = input;
    return agentFixture(id: id, name: '${input.firstName} ${input.lastName}');
  }

  @override
  Future<Agent> setStatus(int id, AgentStatus status, {String? reason}) async {
    lastStatus = (id: id, status: status, reason: reason);
    return agentFixture(id: id, status: status);
  }

  @override
  Future<AgentSettings> settings() async => settingsValue;

  @override
  Future<AgentSettings> updateSettings({required int commissionHoldDays, required String payoutMinimum}) async {
    settingsValue = AgentSettings(commissionHoldDays: commissionHoldDays, payoutMinimum: payoutMinimum);
    return settingsValue;
  }

  @override
  Future<Agent> me() async => agentFixture();
}

void main() {
  late FakeAgentsRepository repository;

  setUp(() => repository = FakeAgentsRepository());

  Future<void> pump(WidgetTester tester, Widget child) async {
    tester.view.physicalSize = const Size(1400, 1100);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(
      ProviderScope(
        overrides: [agentsRepositoryProvider.overrideWithValue(repository)],
        child: MaterialApp(
          theme: AppTheme.light(),
          home: Scaffold(body: child),
        ),
      ),
    );
    await tester.pumpAndSettle();
  }

  group('the Super Admin\'s Agents screen', () {
    testWidgets('lists agents with their number, rate and status, and the commission rules', (tester) async {
      repository.agents = [agentFixture(), agentFixture(id: 2, name: 'Meena Iyer', status: AgentStatus.disabled)];
      await pump(tester, const AgentsScreen());

      expect(find.text('Ravi Sharma'), findsOneWidget);
      expect(find.text('AG-0001'), findsOneWidget);
      expect(find.textContaining('Default commission 10%'), findsWidgets);
      expect(find.text('Disabled'), findsWidgets);
      expect(find.textContaining('held 30 days'), findsOneWidget);
    });

    testWidgets('an empty list says what to do', (tester) async {
      repository.agents = [];
      await pump(tester, const AgentsScreen());

      expect(find.textContaining('No agents yet'), findsOneWidget);
    });

    testWidgets('a failed load offers a retry', (tester) async {
      repository.failListWith = Failure.network();
      await pump(tester, const AgentsScreen());

      expect(find.textContaining('Could not reach the server'), findsOneWidget);
      repository.failListWith = null;
      await tester.tap(find.text('Retry'));
      await tester.pumpAndSettle();
      expect(find.text('Ravi Sharma'), findsOneWidget);
    });

    testWidgets('filtering by status narrows the list', (tester) async {
      repository.agents = [agentFixture(), agentFixture(id: 2, name: 'Meena Iyer', status: AgentStatus.disabled)];
      await pump(tester, const AgentsScreen());

      await tester.tap(find.widgetWithText(SegmentedButton<AgentStatus?>, 'Disabled'));
      await tester.pumpAndSettle();

      expect(find.text('Meena Iyer'), findsOneWidget);
      expect(find.text('Ravi Sharma'), findsNothing);
    });

    testWidgets('adding refuses empty fields and a bad rate before anything is sent', (tester) async {
      await pump(tester, const AgentsScreen());
      await tester.tap(find.byKey(const Key('agents-add')));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('agent-save')));
      await tester.pumpAndSettle();
      expect(find.text('First name is required'), findsOneWidget);
      expect(find.text('Email is required'), findsOneWidget);
      expect(find.text('Mobile number is required'), findsOneWidget);
      expect(find.text('Commission rate is required'), findsOneWidget);

      // Put right, a field's message goes as it is typed in.
      await tester.enterText(find.byKey(const Key('agent-first-name')), 'Meena');
      await tester.pumpAndSettle();
      expect(find.text('First name is required'), findsNothing);

      await tester.enterText(find.byKey(const Key('agent-rate')), '120');
      await tester.enterText(find.byKey(const Key('agent-email')), 'not-an-address');
      await tester.tap(find.byKey(const Key('agent-save')));
      await tester.pumpAndSettle();
      expect(find.text('Between 0.01 and 100'), findsOneWidget);
      expect(find.text('Enter a valid email address'), findsOneWidget);
      expect(repository.lastCreated, isNull);
    });

    Future<void> fillIn(WidgetTester tester) async {
      await tester.enterText(find.byKey(const Key('agent-first-name')), 'Meena');
      await tester.enterText(find.byKey(const Key('agent-last-name')), 'Iyer');
      await tester.enterText(find.byKey(const Key('agent-email')), 'meena@example.com');
      await tester.enterText(find.byKey(const Key('agent-mobile')), '+91 98100 00002');
      await tester.enterText(find.byKey(const Key('agent-rate')), '12.5');
    }

    testWidgets('added: sent as typed, with no password, and confirmed', (tester) async {
      await pump(tester, const AgentsScreen());
      await tester.tap(find.byKey(const Key('agents-add')));
      await tester.pumpAndSettle();

      await fillIn(tester);
      await tester.tap(find.byKey(const Key('agent-save')));
      await tester.pumpAndSettle();

      expect(repository.lastCreated!.email, 'meena@example.com');
      expect(repository.lastCreated!.defaultCommissionRate, '12.5');
      expect(repository.lastCreated!.password, isNull);
      expect(find.textContaining('Meena Iyer added as AG-0002'), findsOneWidget);
      expect(find.text('Meena Iyer'), findsOneWidget);
    });

    testWidgets("the server's refusal shows on the field", (tester) async {
      repository.failCreateWith = const Failure(
        code: 'VALIDATION_ERROR',
        message: 'The email has already been taken.',
        details: {
          'errors': {
            'email': ['The email has already been taken.'],
          },
        },
      );
      await pump(tester, const AgentsScreen());
      await tester.tap(find.byKey(const Key('agents-add')));
      await tester.pumpAndSettle();

      await fillIn(tester);
      await tester.tap(find.byKey(const Key('agent-save')));
      await tester.pumpAndSettle();

      expect(find.text('The email has already been taken.'), findsWidgets);
      expect(find.byKey(const Key('agent-save')), findsOneWidget);
    });

    testWidgets('editing opens filled in and saves the change', (tester) async {
      await pump(tester, const AgentsScreen());
      await tester.tap(find.byKey(const Key('agent-actions-1')));
      await tester.pumpAndSettle();
      // The last "Edit" is the menu's; the first is the commission rules'.
      await tester.tap(find.text('Edit').last);
      await tester.pumpAndSettle();

      expect(find.widgetWithText(TextFormField, 'ravi@example.com'), findsOneWidget);
      expect(find.byKey(const Key('agent-password')), findsNothing);
      await tester.enterText(find.byKey(const Key('agent-rate')), '15');
      await tester.tap(find.byKey(const Key('agent-save')));
      await tester.pumpAndSettle();

      expect(repository.lastUpdated!.defaultCommissionRate, '15');
      expect(find.text('Ravi Sharma saved.'), findsOneWidget);
    });

    testWidgets('disabling asks first, takes a reason, and confirms', (tester) async {
      await pump(tester, const AgentsScreen());
      await tester.tap(find.byKey(const Key('agent-actions-1')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Disable'));
      await tester.pumpAndSettle();

      expect(find.textContaining('keep earning commission'), findsOneWidget);
      await tester.enterText(find.byKey(const Key('agent-status-reason')), 'Contract renewal');
      await tester.tap(find.byKey(const Key('agent-status-save')));
      await tester.pumpAndSettle();

      expect(repository.lastStatus, (id: 1, status: AgentStatus.disabled, reason: 'Contract renewal'));
      expect(find.textContaining('is now disabled'), findsOneWidget);
    });

    testWidgets('deactivating says it is permanent; cancelling sends nothing', (tester) async {
      await pump(tester, const AgentsScreen());
      await tester.tap(find.byKey(const Key('agent-actions-1')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Deactivate'));
      await tester.pumpAndSettle();

      expect(find.textContaining('This is permanent'), findsOneWidget);
      await tester.tap(find.text('Cancel'));
      await tester.pumpAndSettle();
      expect(repository.lastStatus, isNull);
    });

    testWidgets('a deactivated agent has no actions left', (tester) async {
      repository.agents = [agentFixture(status: AgentStatus.deactivated)];
      await pump(tester, const AgentsScreen());

      expect(find.byKey(const Key('agent-actions-1')), findsNothing);
    });

    testWidgets('the commission rules are edited and checked', (tester) async {
      await pump(tester, const AgentsScreen());
      await tester.tap(find.byKey(const Key('agents-rules-edit')));
      await tester.pumpAndSettle();

      await tester.enterText(find.byKey(const Key('agent-settings-days')), '400');
      await tester.tap(find.byKey(const Key('agent-settings-save')));
      await tester.pumpAndSettle();
      expect(find.text('Between 0 and 365'), findsOneWidget);

      await tester.enterText(find.byKey(const Key('agent-settings-days')), '15');
      await tester.tap(find.byKey(const Key('agent-settings-save')));
      await tester.pumpAndSettle();

      expect(repository.settingsValue.commissionHoldDays, 15);
      expect(find.textContaining('held 15 days'), findsOneWidget);
      expect(find.text('Commission rules saved.'), findsOneWidget);
    });
  });

  group("the agent's own home", () {
    testWidgets('shows their details, never the Super Admin\'s notes', (tester) async {
      await pump(tester, const AgentHomeScreen());

      expect(find.text('Welcome, Ravi'), findsOneWidget);
      expect(find.text('AG-0001'), findsOneWidget);
      expect(find.text('10%'), findsOneWidget);
      expect(find.text('Covers Pune west'), findsNothing);
    });
  });

  group('the menu and the router', () {
    AuthenticatedUser agentUser() => sessionUser(UserRole.agent, name: 'Ravi Sharma');

    test('Agents is the Super Admin\'s; the portal is the agent\'s alone', () {
      final root = sessionUser(UserRole.superAdmin);
      final agent = agentUser();
      final admin = sessionUser(UserRole.schoolAdmin);

      expect(AppNav.findByPath('/agents')!.allows(root), isTrue);
      expect(AppNav.findByPath('/agents')!.allows(admin), isFalse);
      expect(AppNav.findByPath('/agents')!.allows(agent), isFalse);
      expect(AppNav.findByPath('/agent')!.allows(agent), isTrue);
      expect(AppNav.findByPath('/agent')!.allows(root), isFalse);
      expect([for (final group in AppNav.groupsFor(agent)) group.label], ['My Commission']);
    });

    Future<ProviderContainer> app(WidgetTester tester, AuthenticatedUser user) async {
      tester.view.physicalSize = const Size(1400, 1100);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            authRepositoryProvider.overrideWithValue(FakeAuthRepository(sessionOnRestore: user)),
            dashboardRepositoryProvider.overrideWithValue(FakeDashboardRepository()),
            keyValueStoreProvider.overrideWithValue(InMemoryKeyValueStore()),
            agentsRepositoryProvider.overrideWithValue(repository),
          ],
          child: const EduTrackApp(),
        ),
      );
      await tester.pumpAndSettle();
      return ProviderScope.containerOf(tester.element(find.byType(MaterialApp)));
    }

    String path(ProviderContainer container) =>
        container.read(routerProvider).routerDelegate.currentConfiguration.uri.path;

    testWidgets('an agent lands on their portal and is turned back from everything else', (tester) async {
      final container = await app(tester, agentUser());
      container.read(routerProvider).go('/login');
      await tester.pumpAndSettle();
      expect(path(container), '/agent');
      expect(find.text('Welcome, Ravi'), findsOneWidget);

      for (final location in ['/dashboard', '/students', '/agents', '/schools', '/payments']) {
        container.read(routerProvider).go(location);
        await tester.pumpAndSettle();
        expect(path(container), '/agent', reason: location);
      }

      // Their own profile is theirs to open (its loading spinner never
      // settles here, with no profile API behind it).
      container.read(routerProvider).go('/profile');
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 300));
      expect(path(container), '/profile');
    });

    testWidgets('the Super Admin opens Agents', (tester) async {
      final container = await app(tester, sessionUser(UserRole.superAdmin));
      container.read(routerProvider).go('/agents');
      await tester.pumpAndSettle();

      expect(path(container), '/agents');
      expect(find.text('Ravi Sharma'), findsOneWidget);
    });
  });
}
