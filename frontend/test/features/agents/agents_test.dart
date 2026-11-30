import 'package:edutrack_app/core/errors/failure.dart';
import 'package:edutrack_app/core/models/user_role.dart';
import 'package:edutrack_app/core/network/paginated_response.dart';
import 'package:edutrack_app/core/routing/app_nav.dart';
import 'package:edutrack_app/core/routing/app_router.dart';
import 'package:edutrack_app/core/storage/key_value_store.dart';
import 'package:edutrack_app/core/theme/app_theme.dart';
import 'package:edutrack_app/features/agent_portal/data/portal_repository.dart';
import 'package:edutrack_app/features/agents/data/agent.dart';
import 'package:edutrack_app/features/agents/data/agents_repository.dart';
import 'package:edutrack_app/features/agents/data/commission.dart';
import 'package:edutrack_app/features/agents/data/payout.dart';
import 'package:edutrack_app/features/agents/presentation/payout_requests_screen.dart';
import 'package:edutrack_app/features/agent_portal/presentation/report_list.dart';
import 'package:edutrack_app/features/agents/presentation/agent_detail_screen.dart';
import 'package:edutrack_app/features/agents/presentation/school_agent_card.dart';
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
import '../agent_portal/portal_test.dart' show FakePortalRepository, payoutFixture;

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

  @override
  Future<Agent> get(int id) async => agents.firstWhere((agent) => agent.id == id);

  final reportsAsked = <String>[];
  List<PayoutRequest> payoutsValue = [];
  final decisions = <String>[];

  @override
  Future<PaginatedResponse<PayoutRequest>> payouts({PayoutStatus? status, int page = 1, int perPage = 20}) async {
    final shown = [
      for (final p in payoutsValue)
        if (status == null || p.status == status) p,
    ];
    return PaginatedResponse(items: shown, currentPage: 1, lastPage: 1, total: shown.length, perPage: perPage);
  }

  @override
  Future<PayoutRequest> payout(int id) async => payoutsValue.firstWhere((p) => p.id == id);

  @override
  Future<PayoutRequest> approvePayout(int id) async {
    decisions.add('approve:$id');
    return payoutFixture(id: id, status: PayoutStatus.approved);
  }

  @override
  Future<PayoutRequest> rejectPayout(int id, {required String reason}) async {
    decisions.add('reject:$id:$reason');
    return payoutFixture(id: id, status: PayoutStatus.rejected);
  }

  @override
  Future<PayoutRequest> payPayout(
    int id, {
    required String paidOn,
    required String mode,
    required String reference,
  }) async {
    decisions.add('pay:$id:$mode:$reference');
    return payoutFixture(id: id, status: PayoutStatus.paid);
  }

  @override
  Future<AgentsDashboard> dashboard() async => const AgentsDashboard(
    agents: 2,
    active: 1,
    disabled: 1,
    deactivated: 0,
    schoolsAssigned: 3,
    commission: [],
    requests: 4,
    waiting: 1,
    approved: 1,
    paid: 2,
  );

  @override
  Future<List<int>> agentReport(int agentId, String kind, String format) async {
    reportsAsked.add('$agentId:$kind:$format');
    return [1, 2, 3];
  }

  @override
  Future<List<int>> allAgentsReport(String format) async {
    reportsAsked.add('all:$format');
    return [1, 2];
  }

  // -- AG2 ----------------------------------------------------------------

  List<AgentAssignment> periods = [];
  List<CommissionLine> lines = [];
  List<CommissionTotals> totals = [];
  ({int schoolId, int agentId, String? rate, String? startsOn, String? reason})? lastAssigned;
  ({int schoolId, String? endsOn, String? reason})? lastEnded;
  CommissionStatus? lastStatusFilter;

  @override
  Future<List<AgentAssignment>> schoolAgent(int schoolId) async => periods;

  @override
  Future<List<AgentAssignment>> assignSchool(
    int schoolId, {
    required int agentId,
    String? rate,
    String? startsOn,
    String? reason,
  }) async {
    lastAssigned = (schoolId: schoolId, agentId: agentId, rate: rate, startsOn: startsOn, reason: reason);
    periods = [periodFixture(agentId: agentId, rate: rate ?? '10.00'), ...periods];
    return periods;
  }

  @override
  Future<List<AgentAssignment>> endSchoolAgent(int schoolId, {String? endsOn, String? reason}) async {
    lastEnded = (schoolId: schoolId, endsOn: endsOn, reason: reason);
    return periods;
  }

  @override
  Future<List<AgentAssignment>> agentSchools(int agentId) async => periods;

  @override
  Future<PaginatedResponse<CommissionLine>> commissions(
    int agentId, {
    CommissionStatus? status,
    int page = 1,
    int perPage = 20,
  }) async {
    lastStatusFilter = status;
    final shown = [
      for (final line in lines)
        if (status == null || line.status == status) line,
    ];
    return PaginatedResponse(items: shown, currentPage: 1, lastPage: 1, total: shown.length, perPage: perPage);
  }

  @override
  Future<List<CommissionTotals>> commissionSummary(int agentId) async => totals;
}

AgentAssignment periodFixture({
  int id = 1,
  int agentId = 1,
  String rate = '10.00',
  bool current = true,
  bool upcoming = false,
  String? endReason,
}) => AgentAssignment(
  id: id,
  agentId: agentId,
  agentCode: 'AG-000$agentId',
  agentName: agentId == 1 ? 'Ravi Sharma' : 'Meena Iyer',
  schoolId: 7,
  schoolName: 'Bright Future School',
  commissionRate: rate,
  startsAt: DateTime(2026, 11, 30),
  endsAt: current || upcoming ? null : DateTime(2026, 12, 15),
  endReason: endReason,
  isCurrent: current,
  isUpcoming: upcoming,
);

CommissionLine lineFixture({
  int id = 1,
  double amount = 5000,
  CommissionStatus status = CommissionStatus.pending,
  String? cycleNote,
}) => CommissionLine(
  id: id,
  isReversal: amount < 0,
  status: status,
  schoolName: 'Bright Future School',
  paymentId: 40 + id,
  paymentDate: '2026-11-30',
  paymentType: 'annual_maintenance',
  receivedTotal: 50000,
  baseAmount: amount * 10,
  rate: '10.00',
  amount: amount,
  currencyCode: 'INR',
  availableOn: '2026-12-30',
  cycleNote: cycleNote,
);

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
      expect(find.textContaining('0 schools'), findsWidgets);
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

    testWidgets('the commission report across every agent downloads', (tester) async {
      final saved = <String>[];
      tester.view.physicalSize = const Size(1400, 1100);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            agentsRepositoryProvider.overrideWithValue(repository),
            reportSaverProvider.overrideWithValue((name, bytes, mime) => saved.add(name)),
          ],
          child: MaterialApp(
            theme: AppTheme.light(),
            home: const Scaffold(body: AgentsScreen()),
          ),
        ),
      );
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('agents-commission-report')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Commission report (CSV)'));
      await tester.pumpAndSettle();

      expect(repository.reportsAsked, ['all:csv']);
      expect(saved, ['commission-all-agents.csv']);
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

  group('payout requests', () {
    testWidgets('a waiting request is approved after asking', (tester) async {
      repository.payoutsValue = [payoutFixture()];
      await pump(tester, const PayoutRequestsScreen());

      expect(find.textContaining('PR-000001'), findsOneWidget);
      expect(find.textContaining('available now'), findsOneWidget);
      await tester.tap(find.byKey(const Key('payout-approve-1')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Approve').last);
      await tester.pumpAndSettle();

      expect(repository.decisions, ['approve:1']);
      expect(find.text('PR-000001 approved.'), findsOneWidget);
    });

    testWidgets('rejecting needs a reason', (tester) async {
      repository.payoutsValue = [payoutFixture()];
      await pump(tester, const PayoutRequestsScreen());

      await tester.tap(find.byKey(const Key('payout-reject-1')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('payout-reject-save')));
      await tester.pumpAndSettle();
      expect(find.textContaining('Say why'), findsOneWidget);

      await tester.enterText(find.byKey(const Key('payout-reject-reason')), 'Bank details missing');
      await tester.tap(find.byKey(const Key('payout-reject-save')));
      await tester.pumpAndSettle();

      expect(repository.decisions, ['reject:1:Bank details missing']);
    });

    testWidgets('an approved request is recorded paid with its reference', (tester) async {
      repository.payoutsValue = [payoutFixture(status: PayoutStatus.approved)];
      await pump(tester, const PayoutRequestsScreen());

      await tester.tap(find.text('Approved').first);
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('payout-pay-1')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('payout-pay-save')));
      await tester.pumpAndSettle();
      expect(find.text('Enter the reference'), findsOneWidget);

      await tester.enterText(find.byKey(const Key('payout-reference')), 'UTR-88121');
      await tester.tap(find.byKey(const Key('payout-pay-save')));
      await tester.pumpAndSettle();

      expect(repository.decisions, ['pay:1:bank_transfer:UTR-88121']);
      expect(find.text('PR-000001 recorded as paid.'), findsOneWidget);
    });

    testWidgets('nothing waiting says so', (tester) async {
      await pump(tester, const PayoutRequestsScreen());

      expect(find.text('No request is waiting for a decision.'), findsOneWidget);
    });

    testWidgets('the Agents screen carries the dashboard cards', (tester) async {
      await pump(tester, const AgentsScreen());

      expect(find.textContaining('1 active · 1 disabled'), findsOneWidget);
      expect(find.text('1 waiting'), findsOneWidget);
      expect(find.text('Schools assigned'), findsOneWidget);
    });
  });

  group("a school's agent", () {
    Future<void> card(WidgetTester tester) async {
      await pump(
        tester,
        const SingleChildScrollView(child: SchoolAgentCard(schoolId: 7, schoolName: 'Bright Future School')),
      );
    }

    testWidgets('none yet: says what that means, and assigns at the agent\'s rate', (tester) async {
      await card(tester);
      expect(find.textContaining('earn no commission'), findsOneWidget);

      await tester.tap(find.byKey(const Key('school-agent-assign')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('assign-agent')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Ravi Sharma · AG-0001').last);
      await tester.pumpAndSettle();

      expect(find.widgetWithText(TextFormField, '10.00'), findsOneWidget);
      await tester.tap(find.byKey(const Key('assign-save')));
      await tester.pumpAndSettle();

      expect(repository.lastAssigned!.agentId, 1);
      expect(repository.lastAssigned!.rate, '10.00');
      expect(find.text('Agent saved for Bright Future School.'), findsOneWidget);
      expect(find.textContaining('Ravi Sharma · AG-0001 · 10%'), findsOneWidget);
    });

    testWidgets('no agent chosen, or a bad rate, is refused before anything is sent', (tester) async {
      await card(tester);
      await tester.tap(find.byKey(const Key('school-agent-assign')));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('assign-save')));
      await tester.pumpAndSettle();
      expect(find.text('Choose an agent'), findsOneWidget);

      await tester.tap(find.byKey(const Key('assign-agent')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Ravi Sharma · AG-0001').last);
      await tester.pumpAndSettle();
      await tester.enterText(find.byKey(const Key('assign-rate')), '0');
      await tester.tap(find.byKey(const Key('assign-save')));
      await tester.pumpAndSettle();

      expect(find.text('Between 0.01 and 100'), findsOneWidget);
      expect(repository.lastAssigned, isNull);
    });

    testWidgets('shows who has it now and who had it before, and ends it', (tester) async {
      repository.periods = [
        periodFixture(id: 2, agentId: 2, rate: '8.00'),
        periodFixture(current: false, endReason: 'Moved to the west team'),
      ];
      await card(tester);

      expect(find.textContaining('Meena Iyer · AG-0002 · 8%'), findsOneWidget);
      expect(find.text('Earlier (1)'), findsOneWidget);
      await tester.tap(find.text('Earlier (1)'));
      await tester.pumpAndSettle();
      expect(find.textContaining('Moved to the west team'), findsOneWidget);

      await tester.tap(find.byKey(const Key('school-agent-end')));
      await tester.pumpAndSettle();
      await tester.enterText(find.byKey(const Key('end-agent-reason')), 'Contract over');
      await tester.tap(find.byKey(const Key('end-agent-save')));
      await tester.pumpAndSettle();

      expect(repository.lastEnded!.schoolId, 7);
      expect(repository.lastEnded!.reason, 'Contract over');
    });
  });

  group("an agent's page", () {
    testWidgets('figures per currency, their schools, and every line - reversals and cycle notes too', (tester) async {
      repository.totals = const [
        CommissionTotals(currencyCode: 'INR', pending: 3000, available: 2000, requested: 0, paid: 0, earned: 5000),
      ];
      repository.periods = [periodFixture()];
      repository.lines = [
        lineFixture(),
        lineFixture(
          id: 2,
          amount: -2000,
          status: CommissionStatus.available,
          cycleNote: 'Annual maintenance from a school billed monthly.',
        ),
      ];
      await pump(tester, const AgentDetailScreen(agentId: 1));

      expect(find.text('Ravi Sharma · AG-0001'), findsOneWidget);
      expect(find.textContaining('5,000.00'), findsWidgets);
      expect(find.text('Bright Future School'), findsWidgets);
      expect(find.text('Bright Future School - reversed'), findsOneWidget);
      expect(find.text('Annual maintenance from a school billed monthly.'), findsOneWidget);

      await tester.tap(find.widgetWithText(SegmentedButton<CommissionStatus?>, 'Available'));
      await tester.pumpAndSettle();
      expect(repository.lastStatusFilter, CommissionStatus.available);
      expect(find.text('Bright Future School - reversed'), findsOneWidget);
    });

    testWidgets("the agent's reports download from their page", (tester) async {
      final saved = <String>[];
      tester.view.physicalSize = const Size(1400, 1400);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            agentsRepositoryProvider.overrideWithValue(repository),
            reportSaverProvider.overrideWithValue((name, bytes, mime) => saved.add(name)),
          ],
          child: MaterialApp(
            theme: AppTheme.light(),
            home: const Scaffold(body: AgentDetailScreen(agentId: 1)),
          ),
        ),
      );
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('agent-reports')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('report-statement-pdf')));
      await tester.pumpAndSettle();

      expect(repository.reportsAsked, ['1:statement:pdf']);
      expect(saved, ['statement-ag-0001.pdf']);
    });

    testWidgets('with nothing yet, it says so', (tester) async {
      await pump(tester, const AgentDetailScreen(agentId: 1));

      expect(find.text('No commission yet.'), findsOneWidget);
      expect(find.textContaining('No schools yet'), findsOneWidget);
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
            portalRepositoryProvider.overrideWithValue(FakePortalRepository()),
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
      expect(find.text('Assigned schools'), findsOneWidget);

      // Every page of the portal is theirs to open.
      for (final location in ['/agent/schools', '/agent/schools/7', '/agent/commission', '/agent/summary']) {
        container.read(routerProvider).go(location);
        await tester.pumpAndSettle();
        expect(path(container), location);
      }
      container.read(routerProvider).go('/agent/details');
      await tester.pumpAndSettle();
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

    testWidgets('the Super Admin opens Agents, and an agent\'s page from it', (tester) async {
      final container = await app(tester, sessionUser(UserRole.superAdmin));
      container.read(routerProvider).go('/agents');
      await tester.pumpAndSettle();

      expect(path(container), '/agents');
      await tester.tap(find.text('Ravi Sharma'));
      await tester.pumpAndSettle();

      expect(path(container), '/agents/1');
      expect(find.text('Ravi Sharma · AG-0001'), findsOneWidget);
    });

    testWidgets("an agent cannot open another agent's page", (tester) async {
      final container = await app(tester, agentUser());
      container.read(routerProvider).go('/agents/1');
      await tester.pumpAndSettle();

      expect(path(container), '/agent');
    });
  });
}
