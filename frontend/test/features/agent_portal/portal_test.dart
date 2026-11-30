import 'package:edutrack_app/core/errors/failure.dart';
import 'package:edutrack_app/core/network/paginated_response.dart';
import 'package:edutrack_app/core/theme/app_theme.dart';
import 'package:edutrack_app/features/agent_portal/data/portal_models.dart';
import 'package:edutrack_app/features/agent_portal/data/portal_repository.dart';
import 'package:edutrack_app/features/agent_portal/presentation/portal_screens.dart';
import 'package:edutrack_app/features/agent_portal/presentation/report_list.dart';
import 'package:edutrack_app/features/agent_portal/presentation/portal_notices_screen.dart';
import 'package:edutrack_app/features/agent_portal/presentation/portal_payouts_screen.dart';
import 'package:edutrack_app/features/agents/data/commission.dart';
import 'package:edutrack_app/features/agents/data/payout.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

/// The Agent Portal, phase AG3 (docs/agents.md): the dashboard with its
/// filters, the agent's schools and lines, and the monthly and annual
/// summaries.
OwnLine ownLine({int id = 1, double amount = 5000, CommissionStatus status = CommissionStatus.pending}) => OwnLine(
  id: id,
  isReversal: amount < 0,
  status: status,
  schoolId: 7,
  schoolName: 'Bright Future School',
  paymentDate: '2026-11-30',
  billingCycle: 'annual',
  paymentType: 'annual_maintenance',
  eligibleAmount: 50000,
  rate: '10.00',
  amount: amount,
  currencyCode: 'INR',
  availableOn: '2026-12-30',
  createdAt: DateTime(2026, 11, 30, 10),
);

OwnSchool ownSchool({int id = 7, bool current = true, Map<String, double> earned = const {'INR': 5000}}) => OwnSchool(
  id: id,
  name: id == 7 ? 'Bright Future School' : 'West Academy',
  city: 'Pune',
  billingCycle: 'annual',
  periods: [OwnPeriod(rate: '10.00', startsAt: DateTime(2026, 11, 1), isCurrent: current, isUpcoming: false)],
  isCurrent: current,
  earned: earned,
);

PayoutRequest payoutFixture({
  int id = 1,
  PayoutStatus status = PayoutStatus.requested,
  double amount = 3000,
  String? rejectionReason,
}) => PayoutRequest(
  id: id,
  code: 'PR-00000$id',
  agentId: 1,
  agentCode: 'AG-0001',
  agentName: 'Ravi Sharma',
  amount: amount,
  currencyCode: 'INR',
  balanceAtRequest: 5000,
  status: status,
  requestedAt: DateTime(2026, 11, 30, 10),
  rejectionReason: rejectionReason,
  availableNow: 2000,
);

class FakePortalRepository implements PortalRepository {
  PortalDashboard dashboardValue = const PortalDashboard(
    schoolsCount: 1,
    totals: [
      CommissionTotals(currencyCode: 'INR', pending: 3000, available: 2000, requested: 0, paid: 0, earned: 5000),
    ],
  );
  List<OwnSchool> schoolsValue = [ownSchool()];
  List<OwnLine> linesValue = [ownLine()];
  List<SummaryRow> summaryValue = const [
    SummaryRow(
      period: '2026-11',
      currencyCode: 'INR',
      earned: 5000,
      pending: 3000,
      available: 2000,
      requested: 0,
      paid: 0,
    ),
  ];
  Failure? failDashboardWith;
  final dashboardFilters = <PortalFilters>[];
  final lineFilters = <PortalFilters>[];
  final summaryPeriods = <String>[];
  final reportsAsked = <(String, String, PortalFilters)>[];
  Map<String, double> availableValue = {'INR': 5000};
  List<PayoutRequest> payoutsValue = [];
  ({String currency, String amount, String? remarks})? lastAsked;
  int? lastCancelled;
  List<AgentNotice> noticesValue = [];
  bool markedRead = false;

  @override
  Future<NoticesPage> notices({int page = 1, int perPage = 20}) async => NoticesPage(
    page: PaginatedResponse(
      items: noticesValue,
      currentPage: 1,
      lastPage: 1,
      total: noticesValue.length,
      perPage: perPage,
    ),
    unread: markedRead ? 0 : noticesValue.where((n) => !n.read).length,
  );

  @override
  Future<void> markNoticesRead() async => markedRead = true;
  Failure? failRequestWith;

  @override
  Future<PayoutsPage> payouts({int page = 1, int perPage = 20}) async => PayoutsPage(
    page: PaginatedResponse(
      items: payoutsValue,
      currentPage: 1,
      lastPage: 1,
      total: payoutsValue.length,
      perPage: perPage,
    ),
    available: availableValue,
    minimum: 100,
  );

  @override
  Future<PayoutRequest> requestPayout({required String currencyCode, required String amount, String? remarks}) async {
    if (failRequestWith != null) throw failRequestWith!;
    lastAsked = (currency: currencyCode, amount: amount, remarks: remarks);
    return payoutFixture(amount: double.parse(amount));
  }

  @override
  Future<PayoutRequest> cancelPayout(int id) async {
    lastCancelled = id;
    return payoutFixture(id: id, status: PayoutStatus.cancelled);
  }

  Failure? failReportWith;

  @override
  Future<List<int>> report(String kind, String format, PortalFilters filters) async {
    reportsAsked.add((kind, format, filters));
    if (failReportWith != null) throw failReportWith!;
    return [37, 80, 68, 70];
  }

  @override
  Future<PortalDashboard> dashboard(PortalFilters filters) async {
    dashboardFilters.add(filters);
    if (failDashboardWith != null) throw failDashboardWith!;
    return dashboardValue;
  }

  @override
  Future<List<OwnSchool>> schools() async => schoolsValue;

  @override
  Future<OwnSchool> school(int id) async => schoolsValue.firstWhere((school) => school.id == id);

  @override
  Future<PaginatedResponse<OwnLine>> commissions(PortalFilters filters, {int page = 1, int perPage = 20}) async {
    lineFilters.add(filters);
    final shown = [
      for (final line in linesValue)
        if (filters.status == null || line.status == filters.status) line,
    ];
    return PaginatedResponse(items: shown, currentPage: 1, lastPage: 1, total: shown.length, perPage: perPage);
  }

  @override
  Future<List<SummaryRow>> summary(String period, PortalFilters filters) async {
    summaryPeriods.add(period);
    return period == 'year'
        ? const [
            SummaryRow(
              period: '2026',
              currencyCode: 'INR',
              earned: 5000,
              pending: 3000,
              available: 2000,
              requested: 0,
              paid: 0,
            ),
          ]
        : summaryValue;
  }
}

void main() {
  late FakePortalRepository repository;

  setUp(() => repository = FakePortalRepository());

  Future<void> pump(WidgetTester tester, Widget child) async {
    tester.view.physicalSize = const Size(1400, 1400);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(
      ProviderScope(
        overrides: [portalRepositoryProvider.overrideWithValue(repository)],
        child: MaterialApp(
          theme: AppTheme.light(),
          home: Scaffold(body: child),
        ),
      ),
    );
    await tester.pumpAndSettle();
  }

  group('the dashboard', () {
    testWidgets('schools and money per currency, then the latest commission', (tester) async {
      await pump(tester, const PortalDashboardScreen());

      expect(find.text('Assigned schools'), findsOneWidget);
      expect(find.text('1'), findsOneWidget);
      expect(find.textContaining('5,000.00'), findsWidgets);
      expect(find.text('Available to request'), findsOneWidget);
      expect(find.textContaining('2,000.00'), findsOneWidget);
      expect(find.byKey(const Key('portal-line-1')), findsOneWidget);
    });

    testWidgets('a filter narrows the figures and the lines', (tester) async {
      await pump(tester, const PortalDashboardScreen());

      await tester.tap(find.byKey(const Key('portal-cycle')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Monthly').last);
      await tester.pumpAndSettle();

      expect(repository.dashboardFilters.last.billingCycle, 'monthly');
      expect(repository.lineFilters.last.billingCycle, 'monthly');
      expect(find.byKey(const Key('portal-clear')), findsOneWidget);

      await tester.tap(find.byKey(const Key('portal-clear')));
      await tester.pumpAndSettle();
      expect(repository.dashboardFilters.last.isEmpty, isTrue);
    });

    testWidgets('nothing yet says so', (tester) async {
      repository.dashboardValue = const PortalDashboard(schoolsCount: 0, totals: []);
      repository.linesValue = [];
      await pump(tester, const PortalDashboardScreen());

      expect(find.text('Nothing yet'), findsOneWidget);
      expect(find.textContaining('No commission yet'), findsOneWidget);
    });

    testWidgets('a failed load offers a retry', (tester) async {
      repository.failDashboardWith = Failure.network();
      await pump(tester, const PortalDashboardScreen());

      expect(find.textContaining('Could not reach the server'), findsOneWidget);
      repository.failDashboardWith = null;
      await tester.tap(find.text('Retry'));
      await tester.pumpAndSettle();
      expect(find.text('Assigned schools'), findsOneWidget);
    });

    testWidgets('a reversal reads as taken back, in red', (tester) async {
      repository.linesValue = [ownLine(), ownLine(id: 2, amount: -5000, status: CommissionStatus.available)];
      await pump(tester, const PortalDashboardScreen());

      expect(find.text('Bright Future School - taken back'), findsOneWidget);
    });
  });

  group('their schools', () {
    testWidgets('each with what it earned, current and earlier', (tester) async {
      repository.schoolsValue = [ownSchool(), ownSchool(id: 9, current: false, earned: const {})];
      await pump(tester, const PortalSchoolsScreen());

      expect(find.text('Bright Future School'), findsOneWidget);
      expect(find.text('Yours now'), findsOneWidget);
      expect(find.text('Earlier'), findsOneWidget);
      expect(find.text('Nothing earned yet'), findsOneWidget);
      expect(find.textContaining('Billed annually'), findsWidgets);
    });

    testWidgets('none yet says what happens next', (tester) async {
      repository.schoolsValue = [];
      await pump(tester, const PortalSchoolsScreen());

      expect(find.textContaining('No schools yet'), findsOneWidget);
    });

    testWidgets("one school: the agent's time with it, and only its commission", (tester) async {
      await pump(tester, const PortalSchoolScreen(schoolId: 7));

      expect(find.text('Your time with this school'), findsOneWidget);
      expect(find.textContaining('10% · from'), findsOneWidget);
      expect(find.textContaining('Earned: INR'), findsOneWidget);
      expect(repository.lineFilters.last.schoolId, 7);
      expect(find.byKey(const Key('portal-school')), findsNothing);
    });
  });

  group('the summaries', () {
    testWidgets('monthly by default, annual on request', (tester) async {
      await pump(tester, const PortalSummaryScreen());

      expect(find.text('November 2026'), findsOneWidget);
      expect(repository.summaryPeriods.last, 'month');

      await tester.tap(find.text('Annual'));
      await tester.pumpAndSettle();

      expect(repository.summaryPeriods.last, 'year');
      expect(find.text('2026'), findsOneWidget);
    });
  });

  group('reports', () {
    late List<(String, int, String)> saved;

    Future<void> reportsPage(WidgetTester tester) async {
      saved = [];
      tester.view.physicalSize = const Size(1400, 1400);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            portalRepositoryProvider.overrideWithValue(repository),
            reportSaverProvider.overrideWithValue((name, bytes, mime) => saved.add((name, bytes.length, mime))),
          ],
          child: MaterialApp(
            theme: AppTheme.light(),
            home: const Scaffold(body: PortalReportsScreen(owner: 'AG-0001')),
          ),
        ),
      );
      await tester.pumpAndSettle();
    }

    testWidgets('every report the brief lists, each as PDF and CSV', (tester) async {
      await reportsPage(tester);

      for (final kind in [
        'statement',
        'school-wise',
        'monthly',
        'annual',
        'date-range',
        'pending',
        'available',
        'requested',
        'paid',
      ]) {
        expect(find.byKey(Key('report-$kind-pdf')), findsOneWidget, reason: kind);
        expect(find.byKey(Key('report-$kind-csv')), findsOneWidget, reason: kind);
      }
    });

    testWidgets('the statement downloads with the filters chosen', (tester) async {
      await reportsPage(tester);

      await tester.tap(find.byKey(const Key('portal-cycle')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Annual').last);
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('report-statement-pdf')));
      await tester.pumpAndSettle();

      expect(repository.reportsAsked.single.$1, 'statement');
      expect(repository.reportsAsked.single.$2, 'pdf');
      expect(repository.reportsAsked.single.$3.billingCycle, 'annual');
      expect(saved.single, ('statement-ag-0001.pdf', 4, 'application/pdf'));
      expect(find.text('Downloaded statement-ag-0001.pdf.'), findsOneWidget);
    });

    testWidgets('a failed download says why', (tester) async {
      repository.failReportWith = const Failure(code: 'SERVER_ERROR', message: 'Something went wrong on our side.');
      await reportsPage(tester);

      await tester.tap(find.byKey(const Key('report-monthly-csv')));
      await tester.pumpAndSettle();

      expect(saved, isEmpty);
      expect(find.text('Something went wrong on our side.'), findsOneWidget);
    });
  });

  group('payouts', () {
    testWidgets('asks for what is available, checked before it is sent', (tester) async {
      await pump(tester, const PortalPayoutsScreen());

      expect(find.textContaining('5,000.00'), findsOneWidget);
      await tester.tap(find.byKey(const Key('payout-request-INR')));
      await tester.pumpAndSettle();

      await tester.enterText(find.byKey(const Key('payout-amount')), '50');
      await tester.tap(find.byKey(const Key('payout-save')));
      await tester.pumpAndSettle();
      expect(find.textContaining('At least'), findsOneWidget);

      await tester.enterText(find.byKey(const Key('payout-amount')), '6000');
      await tester.tap(find.byKey(const Key('payout-save')));
      await tester.pumpAndSettle();
      expect(find.textContaining('what you have available'), findsOneWidget);
      expect(repository.lastAsked, isNull);

      await tester.enterText(find.byKey(const Key('payout-amount')), '3000');
      await tester.enterText(find.byKey(const Key('payout-remarks')), 'For November');
      await tester.tap(find.byKey(const Key('payout-save')));
      await tester.pumpAndSettle();

      expect(repository.lastAsked, (currency: 'INR', amount: '3000.00', remarks: 'For November'));
      expect(find.textContaining('(PR-000001)'), findsOneWidget);
    });

    testWidgets("the server's refusal shows in the dialog", (tester) async {
      repository.failRequestWith = const Failure(
        code: 'VALIDATION_ERROR',
        message: 'The given data was invalid.',
        details: {
          'errors': {
            'amount': ['You have INR 2,000.00 available to ask for.'],
          },
        },
      );
      await pump(tester, const PortalPayoutsScreen());
      await tester.tap(find.byKey(const Key('payout-request-INR')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('payout-save')));
      await tester.pumpAndSettle();

      expect(find.text('You have INR 2,000.00 available to ask for.'), findsOneWidget);
    });

    testWidgets('below the minimum there is nothing to ask for yet', (tester) async {
      repository.availableValue = {'INR': 60};
      await pump(tester, const PortalPayoutsScreen());

      final button = tester.widget<FilledButton>(find.byKey(const Key('payout-request-INR')));
      expect(button.onPressed, isNull);
      expect(find.textContaining('You can ask once you have'), findsOneWidget);
    });

    testWidgets('their requests with where each stands; an undecided one can be cancelled', (tester) async {
      repository.payoutsValue = [
        payoutFixture(),
        payoutFixture(id: 2, status: PayoutStatus.rejected, rejectionReason: 'Bank details missing'),
      ];
      await pump(tester, const PortalPayoutsScreen());

      expect(find.text('Waiting'), findsOneWidget);
      expect(find.textContaining('Reason: Bank details missing'), findsOneWidget);
      expect(find.byKey(const Key('payout-cancel-2')), findsNothing);

      await tester.tap(find.byKey(const Key('payout-cancel-1')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Cancel request'));
      await tester.pumpAndSettle();

      expect(repository.lastCancelled, 1);
      expect(find.text('PR-000001 cancelled.'), findsOneWidget);
    });
  });

  group('notices', () {
    AgentNotice notice({int id = 1, bool read = false}) => AgentNotice(
      id: id,
      title: id == 1 ? 'Payout PR-000001 paid' : 'West Academy is now yours',
      body: 'INR 3,000.00 was paid on 11/30/2026, reference UTR-88121.',
      link: '/agent/payouts',
      read: read,
      createdAt: DateTime(2026, 11, 30, 10),
    );

    testWidgets('the dashboard says when something is new', (tester) async {
      repository.noticesValue = [notice(), notice(id: 2, read: true)];
      await pump(tester, const PortalDashboardScreen());

      expect(find.text('1 new notice'), findsOneWidget);
    });

    testWidgets('nothing new, no banner', (tester) async {
      repository.noticesValue = [notice(read: true)];
      await pump(tester, const PortalDashboardScreen());

      expect(find.byKey(const Key('portal-unread-notices')), findsNothing);
    });

    testWidgets('the notices, newest first, and all marked read', (tester) async {
      repository.noticesValue = [notice(), notice(id: 2, read: true)];
      await pump(tester, const PortalNoticesScreen());

      expect(find.text('1 new'), findsOneWidget);
      expect(find.text('Payout PR-000001 paid'), findsOneWidget);
      await tester.tap(find.byKey(const Key('portal-notices-read')));
      await tester.pumpAndSettle();

      expect(repository.markedRead, isTrue);
      expect(find.text('Nothing new.'), findsOneWidget);
    });

    testWidgets('none yet says what will appear', (tester) async {
      await pump(tester, const PortalNoticesScreen());

      expect(find.textContaining('No notices yet'), findsOneWidget);
    });
  });

  group('every line', () {
    testWidgets('filtered by status', (tester) async {
      repository.linesValue = [ownLine(), ownLine(id: 2, status: CommissionStatus.available)];
      await pump(tester, const PortalCommissionScreen());

      await tester.tap(find.byKey(const Key('portal-status')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Available').last);
      await tester.pumpAndSettle();

      expect(repository.lineFilters.last.status, CommissionStatus.available);
      expect(find.byKey(const Key('portal-line-2')), findsOneWidget);
      expect(find.byKey(const Key('portal-line-1')), findsNothing);
    });
  });
}
