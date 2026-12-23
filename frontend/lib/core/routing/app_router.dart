import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../models/user_role.dart';
import '../../features/auth/presentation/school_code_gate.dart';
import '../../features/maps/presentation/map_cover.dart';
import '../../features/setup_guide/presentation/setup_guide_screen.dart';
import '../../features/academic_years/presentation/academic_year_list_screen.dart';
import '../../features/assessments/presentation/assessment_list_screen.dart';
import '../../features/grade_scales/presentation/grade_scale_list_screen.dart';
import '../../features/attendance/presentation/attendance_screen.dart';
import '../../features/audit/presentation/audit_log_screen.dart';
import '../../features/auth/application/auth_notifier.dart';
import '../../features/auth/application/reset_code_notifier.dart';
import '../../features/auth/data/models/authenticated_user.dart';
import '../../features/auth/presentation/attendant_login_screen.dart';
import '../../features/announcements/presentation/announcement_screen.dart';
import '../../features/auth/presentation/change_password_screen.dart';
import '../../features/auth/presentation/forgot_password_screen.dart';
import '../../features/auth/presentation/login_screen.dart';
import '../../features/auth/presentation/my_account_screen.dart';
import '../../features/auth/presentation/reset_password_screen.dart';
import '../../features/classes/presentation/class_list_screen.dart';
import '../../features/communication/presentation/communication_screen.dart';
import '../../features/communication/presentation/inbox_screen.dart';
import '../../features/dashboard/presentation/dashboard_screen.dart';
import '../../features/demo_requests/presentation/demo_request_screen.dart';
import '../../features/early_access/presentation/early_access_screen.dart';
import '../../features/offline_fees/presentation/offline_fee_counter_view.dart';
import '../../features/offline_fees/presentation/offline_payments_screen.dart';
import '../../features/agent_portal/presentation/portal_notices_screen.dart';
import '../../features/agent_portal/presentation/portal_payouts_screen.dart';
import '../../features/agent_portal/presentation/portal_screens.dart';
import '../../features/agents/presentation/payout_requests_screen.dart';
import '../../features/agents/application/agents_providers.dart';
import '../../features/agents/presentation/agent_detail_screen.dart';
import '../../features/agents/presentation/agent_home_screen.dart';
import '../../features/agents/presentation/agents_screen.dart';
import '../../features/fees/presentation/fee_discounts_screen.dart';
import '../../features/reports/application/report_link.dart';
import '../../features/fees/presentation/fee_receipts_screen.dart';
import '../../features/fees/presentation/fee_setup_screen.dart';
import '../../features/fees/presentation/student_fees_screen.dart';
import '../../features/errors/presentation/maintenance_screen.dart';
import '../../features/errors/presentation/not_found_screen.dart';
import '../../features/departments/presentation/department_list_screen.dart';
import '../../features/hod/presentation/hod_report_screen.dart';
import '../../features/holidays/presentation/holiday_list_screen.dart';
import '../../features/company_details/presentation/company_details_screen.dart';
import '../../features/mail_settings/presentation/mail_settings_screen.dart';
import '../../features/my_trip/presentation/my_trip_screen.dart';
import '../../features/marketing/presentation/marketing_content_screen.dart';
import '../../features/marketing/presentation/marketing_screen.dart';
import '../../features/payments/presentation/payment_list_screen.dart';
import '../../features/payroll/presentation/my_payslips_screen.dart';
import '../../features/payroll/presentation/payroll_screen.dart';
import '../../features/platform_messaging/presentation/platform_messaging_screen.dart';
import '../../features/profile/presentation/profile_screen.dart';
import '../../features/school_logo/presentation/school_profile_screen.dart';
import '../../features/reports/presentation/reports_screen.dart';
import '../../features/analytics/data/models/early_warning.dart';
import '../../features/analytics/presentation/analytics_screen.dart';
import '../../features/analytics/presentation/early_warning_screen.dart';
import '../../features/biometric/presentation/device_list_screen.dart';
import '../../features/examinations/presentation/examination_detail_screen.dart';
import '../../features/examinations/presentation/examination_list_screen.dart';
import '../../features/schools/presentation/school_detail_screen.dart';
import '../../features/schools/presentation/school_list_screen.dart';
import '../../features/site_pages/presentation/site_page_screen.dart';
import '../../features/site_pages/data/models/site_page.dart';
import '../../features/site_pages/presentation/site_pages_screen.dart';
import '../../features/staff/presentation/staff_list_screen.dart';
import '../../features/staff_attendance/presentation/staff_attendance_screen.dart';
import '../../features/staff_leave/presentation/staff_leave_screen.dart';
import '../../features/promotion/presentation/promotion_screen.dart';
import '../../features/students/presentation/student_list_screen.dart';
import '../../features/students/presentation/student_record_screen.dart';
import '../../features/staff/presentation/staff_record_screen.dart';
import '../../features/subjects/presentation/subject_list_screen.dart';
import '../../features/syllabus/presentation/syllabus_screen.dart';
import '../../features/teaching_reports/presentation/teaching_report_screen.dart';
import '../../features/timetable/presentation/timetable_screen.dart';
import '../../features/transport/presentation/crew_list_screen.dart';
import '../../features/transport/presentation/bus_stop_list_screen.dart';
import '../../features/transport/presentation/route_list_screen.dart';
import '../../features/transport/presentation/trip_screen.dart';
import '../../features/transport/presentation/vehicle_list_screen.dart';
import '../../features/users/presentation/user_list_screen.dart';
import '../network/maintenance_notifier.dart';
import '../../features/module_settings/presentation/module_settings_screen.dart';
import '../../features/permissions/presentation/permissions_screen.dart';
import '../../features/absence_notes/presentation/absence_notes_screen.dart';
import '../../features/guardian_invites/presentation/guardian_invites_screen.dart';
import '../../features/call_requests/call_requests.dart';
import '../../features/gallery/presentation/gallery_screens.dart';
import '../../features/offline_records/presentation/offline_records_views.dart';
import '../../features/ptm/presentation/ptm_meetings_screen.dart';
import '../../features/ptm/presentation/ptm_slots_screen.dart';
import '../widgets/app_shell.dart';
import '../../features/signups/application/signups_notifier.dart';
import '../../features/signups/presentation/signup_screen.dart';
import '../../features/signups/presentation/signup_verify_screen.dart';
import '../../features/signups/presentation/signups_screen.dart';
import '../../features/tenants/presentation/tenants_screen.dart';
import '../widgets/splash_screen.dart';
import 'app_nav.dart';

/// Routes reachable without an active session - rendered full-screen,
/// outside the sidebar shell. '/' is the public marketing homepage (see
/// MarketingScreen); the authenticated landing screen lives at /dashboard.
///
/// '/privacy' has to be here rather than merely routed: Play's reviewer, a
/// parent and a school's lawyer all open it without an account, and a
/// privacy policy that answers "please sign in" is no policy at all
/// (docs/driver-app.md, D6.1). The same goes for every website page under
/// /pages/ - see [isPublicPath].
const _publicPaths = {
  '/',
  '/privacy',
  '/terms',
  '/about',
  '/login',
  '/attendant-login',
  '/forgot-password',
  '/reset-password',
  // A school signing itself up (docs/multi-tenant.md, "Website sign-up").
  '/signup',
  '/signup/verify',
};

/// A website page the Super Admin wrote (docs/site-pages.md). Whether that
/// page exists is the page's own question: an unknown one says "not
/// available" rather than being turned into a 404 or a sign-in here.
final _websitePage = RegExp(r'^/pages/[a-z0-9]+(-[a-z0-9]+)*$');

/// Reachable without an account.
bool isPublicPath(String location) => _publicPaths.contains(location) || _websitePage.hasMatch(location);

/// The public pages that ask for a password - pointless, and confusing, to
/// somebody already signed in. Held behind the splash screen until the saved
/// session has been checked (see the redirect below).
const _signInPaths = {'/login', '/attendant-login'};

/// Where a signed-in user lands: a bus attendant on their trip, everybody
/// else on the dashboard.
String landingPathFor(AuthenticatedUser user) => switch (user.role) {
  UserRole.agent => '/agent',
  _ when user.role.isCrew => '/my-trip',
  _ => '/dashboard',
};

/// The only screens an agent opens: the Agent Portal and their own account.
/// The API refuses them everything else (docs/agents.md); this keeps them
/// from landing on a page that could only show an error.
const agentPaths = {
  '/agent',
  '/agent/schools',
  '/agent/commission',
  '/agent/summary',
  '/agent/payouts',
  '/agent/reports',
  '/agent/notices',
  '/agent/details',
  '/profile',
  '/change-password',
};

bool isAgentPath(String location) =>
    agentPaths.contains(location) || RegExp(r'^/agent/schools/\d+$').hasMatch(location);

/// Every path this router actually serves.
///
/// Used to tell "you need to sign in" apart from "there is no such page": an
/// address that is not in here is a 404 and goes to [NotFoundScreen],
/// whoever is asking.
///
/// A route added below and forgotten here would quietly 404, so
/// app_router_test.dart walks the router's own configuration and fails if
/// the two ever disagree.
/// Routes with an id in them, which [appRoutePaths] cannot hold because it
/// matches exactly. Kept beside it so the two are read together: a route
/// missing from both is treated as a mistyped address, and a *private* route
/// missing from both sends a signed-out visitor to a 404 instead of the
/// login screen they came for.
final _appRoutePatterns = [
  RegExp(r'^/schools/\d+$'),
  RegExp(r'^/examinations/\d+$'),
  RegExp(r'^/meetings/\d+/classes/\d+$'),
  RegExp(r'^/gallery/\d+$'),
  // A student's or a staff member's record (docs/navigation-tabs.md, N3).
  RegExp(r'^/students/\d+$'),
  RegExp(r'^/staff/\d+$'),
  RegExp(r'^/agents/\d+$'),
  RegExp(r'^/agent/schools/\d+$'),
  _websitePage,
];

/// Whether this address is a route of this app at all - mistyped or not,
/// signed in or not.
bool isAppRoute(String location) {
  return appRoutePaths.contains(location) || _appRoutePatterns.any((pattern) => pattern.hasMatch(location));
}

const appRoutePaths = {
  '/',
  '/splash',
  '/privacy',
  '/terms',
  '/about',
  '/login',
  '/attendant-login',
  '/forgot-password',
  '/reset-password',
  '/change-password',
  '/maintenance',
  '/dashboard',
  '/setup-guide',
  '/users',
  '/schools',
  '/early-access',
  '/signups',
  '/tenants',
  '/signup',
  '/signup/verify',
  '/demo-requests',
  '/payments',
  '/academic-years',
  '/assessments',
  '/examinations',
  '/grade-scales',
  '/holidays',
  '/departments',
  '/subjects',
  '/promotion',
  '/classes',
  '/timetable',
  '/staff',
  '/students',
  '/attendance',
  '/absence-notes',
  '/guardian-requests',
  '/call-requests',
  '/meetings',
  '/gallery',
  '/staff-attendance',
  '/biometric-devices',
  '/leaves',
  '/teaching-reports',
  '/syllabus',
  '/hod-reports',
  '/transport/vehicles',
  '/transport/drivers',
  '/transport/bus-stops',
  '/transport/routes',
  '/transport/trips',
  '/my-trip',
  '/communication',
  '/announcements',
  '/inbox',
  '/reports',
  '/analytics',
  '/early-warning',
  '/payroll',
  '/fee-setup',
  '/student-fees',
  '/fee-receipts',
  '/fee-discounts',
  '/agents',
  '/agent-payouts',
  '/agent',
  '/agent/payouts',
  '/agent/schools',
  '/agent/commission',
  '/agent/summary',
  '/agent/reports',
  '/agent/notices',
  '/agent/details',
  '/offline-payments',
  '/my-payslips',
  '/audit-log',
  '/company-details',
  '/mail-settings',
  '/messaging-settings',
  '/homepage-content',
  '/site-pages',
  '/profile',
  '/account',
  '/module-settings',
  '/school-profile',
  '/permissions',
};

final routerProvider = Provider<GoRouter>((ref) {
  final refreshNotifier = _AuthRefreshNotifier(ref);
  ref.onDispose(refreshNotifier.dispose);

  return GoRouter(
    // Deliberately no `initialLocation` override - go_router derives the
    // first route from the actual browser URL on web (window.location),
    // which is what lets a hard reload on e.g. /timetable stay on
    // /timetable instead of always restarting at '/'. An explicit
    // `initialLocation` here would replace that with a hardcoded value on
    // every single launch, including reloads.
    refreshListenable: refreshNotifier,
    // Lets a map ignore clicks meant for a dialog drawn over it.
    observers: [MapCover.instance],
    routes: [
      GoRoute(
        path: '/',
        builder: (context, state) =>
            MarketingScreen(section: state.uri.queryParameters['section'], open: state.uri.queryParameters['open']),
      ),
      GoRoute(path: '/splash', builder: (context, state) => const SplashScreen()),
      // Public, like the homepage: it has to be readable by a parent, a
      // Play reviewer or a school's lawyer, none of whom have an account
      // (docs/driver-app.md, D6.1).
      GoRoute(
        path: '/privacy',
        builder: (context, state) => const SitePageScreen(slug: 'privacy'),
      ),
      // Short addresses for the other two built-in pages; every page also
      // has its long one under /pages/ (docs/site-pages.md).
      GoRoute(
        path: '/terms',
        builder: (context, state) => const SitePageScreen(slug: 'terms'),
      ),
      GoRoute(
        path: '/about',
        builder: (context, state) => const SitePageScreen(slug: 'about'),
      ),
      GoRoute(
        path: '/pages/:slug',
        builder: (context, state) => SitePageScreen(slug: state.pathParameters['slug']!),
      ),
      GoRoute(
        path: '/login',
        builder: (context, state) => const SchoolCodeGate(child: LoginScreen()),
      ),
      GoRoute(
        path: '/attendant-login',
        builder: (context, state) => const SchoolCodeGate(child: AttendantLoginScreen()),
      ),
      // Outside the shell on purpose: an account still holding a temporary
      // password has no business reaching the sidebar behind it.
      GoRoute(path: '/change-password', builder: (context, state) => const ChangePasswordScreen()),
      // Where the whole app waits out a maintenance window. Reachable signed
      // in or out - the API being down does not care which.
      GoRoute(path: '/maintenance', builder: (context, state) => const MaintenanceScreen()),
      GoRoute(path: '/forgot-password', builder: (context, state) => const ForgotPasswordScreen()),
      GoRoute(path: '/signup', builder: (context, state) => const SignupScreen()),
      GoRoute(
        path: '/signup/verify',
        // The emailed link's token, held in memory and taken out of the
        // address, the same as the set-password code below.
        redirect: (context, state) {
          final token = state.uri.queryParameters['token'];
          if (token == null || token.isEmpty) return null;

          ref.read(signupTokenProvider.notifier).hold(token);
          return '/signup/verify';
        },
        builder: (context, state) => SignupVerifyScreen(token: ref.read(signupTokenProvider) ?? ''),
      ),
      GoRoute(
        path: '/reset-password',
        // The link carries a one-time code. Kept in memory and taken out of
        // the address before anything is shown, so it is not left in the
        // browser's history; the same page, without it, is where this lands.
        redirect: (context, state) {
          final code = state.uri.queryParameters['token'];
          if (code == null || code.isEmpty) return null;

          ref.read(resetCodeProvider.notifier).hold(code);
          final email = state.uri.queryParameters['email'];

          return Uri(path: '/reset-password', queryParameters: email == null ? null : {'email': email}).toString();
        },
        builder: (context, state) => ResetPasswordScreen(
          email: state.uri.queryParameters['email'] ?? '',
          token: ref.read(resetCodeProvider) ?? '',
        ),
      ),
      ShellRoute(
        builder: (context, state, child) => AppShell(child: child),
        routes: [
          GoRoute(path: '/dashboard', builder: (context, state) => const DashboardScreen()),
          GoRoute(path: '/setup-guide', builder: (context, state) => const SetupGuideScreen()),
          GoRoute(path: '/users', builder: (context, state) => const UserListScreen()),
          GoRoute(path: '/schools', builder: (context, state) => const SchoolListScreen()),
          GoRoute(
            path: '/schools/:id',
            builder: (context, state) {
              final id = int.tryParse(state.pathParameters['id'] ?? '');

              // Not a number is not a school. Falls through to the same
              // not-found page a mistyped address gets, rather than asking
              // the server about it.
              return id == null ? NotFoundScreen(location: state.uri.toString()) : SchoolDetailScreen(schoolId: id);
            },
          ),
          GoRoute(path: '/early-access', builder: (context, state) => const EarlyAccessScreen()),
          GoRoute(path: '/signups', builder: (context, state) => const SignupsScreen()),
          GoRoute(path: '/tenants', builder: (context, state) => const TenantsScreen()),
          GoRoute(path: '/demo-requests', builder: (context, state) => const DemoRequestScreen()),
          GoRoute(path: '/payments', builder: (context, state) => const PaymentListScreen()),
          GoRoute(path: '/academic-years', builder: (context, state) => const AcademicYearListScreen()),
          GoRoute(path: '/assessments', builder: (context, state) => const AssessmentListScreen()),
          GoRoute(path: '/examinations', builder: (context, state) => const ExaminationListScreen()),
          GoRoute(
            path: '/examinations/:id',
            builder: (context, state) => ExaminationDetailScreen(examId: int.parse(state.pathParameters['id']!)),
          ),
          GoRoute(path: '/grade-scales', builder: (context, state) => const GradeScaleListScreen()),
          GoRoute(path: '/holidays', builder: (context, state) => const HolidayListScreen()),
          GoRoute(path: '/departments', builder: (context, state) => const DepartmentListScreen()),
          GoRoute(path: '/subjects', builder: (context, state) => const SubjectListScreen()),
          GoRoute(path: '/promotion', builder: (context, state) => const PromotionScreen()),
          GoRoute(path: '/classes', builder: (context, state) => const ClassListScreen()),
          GoRoute(path: '/timetable', builder: (context, state) => const TimetableScreen()),
          // Offline, a trusted computer shows its copy (docs/offline-web.md, O2).
          GoRoute(
            path: '/staff',
            builder: (context, state) => OfflineAware(
              online: const StaffListScreen(),
              offline: (snapshot) =>
                  snapshot.staff == null ? const StaffListScreen() : OfflineStaffView(snapshot: snapshot),
            ),
          ),
          GoRoute(
            path: '/students',
            builder: (context, state) => OfflineAware(
              online: const StudentListScreen(),
              offline: (snapshot) => OfflineFeeCounterView(snapshot: snapshot),
            ),
          ),
          // One member of staff's record, in tabs (docs/navigation-tabs.md, N3).
          GoRoute(
            path: '/staff/:id',
            builder: (context, state) => StaffRecordScreen(
              staffProfileId: int.parse(state.pathParameters['id']!),
              initialTab: state.uri.queryParameters['tab'],
            ),
          ),
          // One student's record, in tabs (docs/navigation-tabs.md, N3).
          GoRoute(
            path: '/students/:id',
            builder: (context, state) => StudentRecordScreen(
              studentId: int.parse(state.pathParameters['id']!),
              initialTab: state.uri.queryParameters['tab'],
            ),
          ),
          GoRoute(path: '/attendance', builder: (context, state) => const AttendanceScreen()),
          GoRoute(path: '/absence-notes', builder: (context, state) => const AbsenceNotesScreen()),
          GoRoute(path: '/guardian-requests', builder: (context, state) => const GuardianInvitesScreen()),
          GoRoute(path: '/call-requests', builder: (context, state) => const CallRequestsScreen()),
          GoRoute(path: '/meetings', builder: (context, state) => const PtmMeetingsScreen()),
          GoRoute(path: '/gallery', builder: (context, state) => const GalleryEventsScreen()),
          GoRoute(
            path: '/gallery/:id',
            builder: (context, state) => GalleryEventScreen(eventId: int.parse(state.pathParameters['id']!)),
          ),
          GoRoute(
            path: '/meetings/:id/classes/:sectionId',
            builder: (context, state) => PtmSlotsScreen(
              meetingId: int.parse(state.pathParameters['id']!),
              sectionId: int.parse(state.pathParameters['sectionId']!),
            ),
          ),
          GoRoute(path: '/staff-attendance', builder: (context, state) => const StaffAttendanceScreen()),
          GoRoute(path: '/biometric-devices', builder: (context, state) => const DeviceListScreen()),
          GoRoute(path: '/leaves', builder: (context, state) => const StaffLeaveScreen()),
          GoRoute(path: '/teaching-reports', builder: (context, state) => const TeachingReportScreen()),
          GoRoute(path: '/syllabus', builder: (context, state) => const SyllabusScreen()),
          GoRoute(path: '/hod-reports', builder: (context, state) => const HodReportScreen()),
          GoRoute(path: '/transport/vehicles', builder: (context, state) => const VehicleListScreen()),
          GoRoute(path: '/transport/drivers', builder: (context, state) => const CrewListScreen()),
          GoRoute(path: '/transport/bus-stops', builder: (context, state) => const BusStopListScreen()),
          GoRoute(path: '/transport/routes', builder: (context, state) => const RouteListScreen()),
          GoRoute(path: '/transport/trips', builder: (context, state) => const TripScreen()),
          GoRoute(path: '/my-trip', builder: (context, state) => const MyTripScreen()),
          GoRoute(path: '/communication', builder: (context, state) => const CommunicationScreen()),
          GoRoute(path: '/announcements', builder: (context, state) => const AnnouncementScreen()),
          GoRoute(path: '/inbox', builder: (context, state) => const InboxScreen()),
          // Opened from the dashboard already set up (docs/dashboard.md):
          // /reports?report=fee-collection&from=...&to=...&received_by=...
          GoRoute(
            path: '/reports',
            builder: (context, state) => ReportsScreen(link: ReportLink.fromQuery(state.uri.queryParameters)),
          ),
          GoRoute(
            path: '/early-warning',
            builder: (context, state) => EarlyWarningScreen(
              initialLevel: switch (state.uri.queryParameters['level']) {
                null => null,
                final level => EarlyWarningLevel.fromApi(level),
              },
              initialSchoolId: int.tryParse(state.uri.queryParameters['school_id'] ?? ''),
            ),
          ),
          GoRoute(
            path: '/analytics',
            builder: (context, state) => AnalyticsScreen(
              initialMeasure: state.uri.queryParameters['measure'],
              initialSchoolId: int.tryParse(state.uri.queryParameters['school_id'] ?? ''),
            ),
          ),
          GoRoute(path: '/payroll', builder: (context, state) => const PayrollScreen()),
          GoRoute(path: '/fee-setup', builder: (context, state) => const FeeSetupScreen()),
          GoRoute(path: '/fee-receipts', builder: (context, state) => const FeeReceiptsScreen()),
          GoRoute(path: '/fee-discounts', builder: (context, state) => const FeeDiscountsScreen()),
          GoRoute(path: '/agents', builder: (context, state) => const AgentsScreen()),
          GoRoute(
            path: '/agents/:id',
            builder: (context, state) {
              final id = int.tryParse(state.pathParameters['id'] ?? '');
              return id == null ? NotFoundScreen(location: state.uri.toString()) : AgentDetailScreen(agentId: id);
            },
          ),
          GoRoute(path: '/agent', builder: (context, state) => const PortalDashboardScreen()),
          GoRoute(path: '/agent/schools', builder: (context, state) => const PortalSchoolsScreen()),
          GoRoute(
            path: '/agent/schools/:id',
            builder: (context, state) {
              final id = int.tryParse(state.pathParameters['id'] ?? '');
              return id == null ? NotFoundScreen(location: state.uri.toString()) : PortalSchoolScreen(schoolId: id);
            },
          ),
          GoRoute(path: '/agent/commission', builder: (context, state) => const PortalCommissionScreen()),
          GoRoute(path: '/agent/summary', builder: (context, state) => const PortalSummaryScreen()),
          GoRoute(path: '/agent/payouts', builder: (context, state) => const PortalPayoutsScreen()),
          GoRoute(path: '/agent-payouts', builder: (context, state) => const PayoutRequestsScreen()),
          GoRoute(
            path: '/agent/reports',
            builder: (context, state) => Consumer(
              builder: (context, ref, _) =>
                  PortalReportsScreen(owner: ref.watch(myAgentProvider).value?.code ?? 'agent'),
            ),
          ),
          GoRoute(path: '/agent/notices', builder: (context, state) => const PortalNoticesScreen()),
          GoRoute(path: '/agent/details', builder: (context, state) => const AgentHomeScreen()),
          GoRoute(
            path: '/student-fees',
            builder: (context, state) => OfflineAware(
              online: StudentFeesScreen(studentId: int.tryParse(state.uri.queryParameters['student'] ?? '')),
              offline: (snapshot) => OfflineFeeCounterView(snapshot: snapshot),
            ),
          ),
          GoRoute(path: '/offline-payments', builder: (context, state) => const OfflinePaymentsScreen()),
          GoRoute(path: '/my-payslips', builder: (context, state) => const MyPayslipsScreen()),
          GoRoute(path: '/audit-log', builder: (context, state) => const AuditLogScreen()),
          GoRoute(path: '/company-details', builder: (context, state) => const CompanyDetailsScreen()),
          GoRoute(path: '/mail-settings', builder: (context, state) => const MailSettingsScreen()),
          GoRoute(path: '/messaging-settings', builder: (context, state) => const PlatformMessagingScreen()),
          GoRoute(path: '/homepage-content', builder: (context, state) => const MarketingContentScreen()),
          GoRoute(
            path: '/site-pages',
            builder: (context, state) => SitePagesScreen(
              editing: state.uri.queryParameters['page'],
              creating: state.uri.queryParameters['new'] != null,
              // ?new=post or ?new=help starts on that kind; ?new=1 on a page.
              newKind: SitePageKind.fromApiValue(state.uri.queryParameters['new']),
            ),
          ),
          GoRoute(path: '/profile', builder: (context, state) => const ProfileScreen()),
          GoRoute(path: '/account', builder: (context, state) => const MyAccountScreen()),
          GoRoute(path: '/school-profile', builder: (context, state) => const SchoolProfileScreen()),
          GoRoute(path: '/module-settings', builder: (context, state) => const ModuleSettingsScreen()),
          GoRoute(path: '/permissions', builder: (context, state) => const PermissionsScreen()),
        ],
      ),
    ],
    // Anything that matches no route at all. Reached by a stale bookmark or a
    // hand-edited address; the redirect below deliberately lets an unknown
    // path through so it lands here rather than being bounced to /login.
    errorBuilder: (context, state) => NotFoundScreen(location: state.uri.toString()),
    redirect: (context, state) {
      final authState = ref.read(authNotifierProvider);
      final location = state.matchedLocation;

      // A maintenance window is every screen at once, so it outranks every
      // other rule here - including the session, which cannot be restored
      // while the API is down anyway.
      if (ref.read(maintenanceProvider)) {
        return location == '/maintenance' ? null : '/maintenance';
      }

      // And once it is over, nobody should be left sitting on that page.
      if (location == '/maintenance') {
        final user = authState.value;
        return user != null ? landingPathFor(user) : '/';
      }

      if (authState.isLoading) {
        // A public destination renders the same regardless of how the
        // still-resolving session turns out, so there's no wrong content to
        // flash - only gate protected destinations behind the splash screen
        // while we find out. (Otherwise a fresh, logged-out visit to '/'
        // would bounce through the non-public '/splash' and land on
        // /login instead of ever showing the marketing homepage.)
        //
        // The sign-in screens are the exception: they are only right for
        // somebody who turns out to be signed out. A signed-in user who
        // presses "Login" on the homepage while the session is still being
        // checked would otherwise be asked for a password for a few seconds
        // and then whisked off to the dashboard - so they wait on the splash
        // screen too, and go wherever the answer sends them.
        if (_signInPaths.contains(location)) {
          return Uri(path: '/splash', queryParameters: {'from': location}).toString();
        }
        if (isPublicPath(location) || location == '/splash') {
          return null;
        }
        // Carry the originally-requested destination through the splash
        // gate as a query param, so a hard reload on e.g. /timetable lands
        // back on /timetable once the session resolves, instead of always
        // bouncing to /dashboard once the location has already become
        // '/splash' below.
        return Uri(path: '/splash', queryParameters: {'from': state.uri.toString()}).toString();
      }

      final user = authState.value;
      final isLoggedIn = user != null;

      if (!isLoggedIn) {
        // An address that is not a route at all is a 404, not a locked door:
        // bouncing it to /login would tell somebody who mistyped a path that
        // they need an account, which is both wrong and confusing. Let it
        // fall through to errorBuilder.
        if (!isAppRoute(location)) return null;

        // Back from the splash gate signed out: to the sign-in screen they
        // asked for (the attendant one included), not always /login.
        if (location == '/splash') {
          final from = state.uri.queryParameters['from'];
          return from != null && _signInPaths.contains(from) ? from : '/login';
        }

        return isPublicPath(location) ? null : '/login';
      }

      // An account created by a bulk import was handed a generated password
      // that whoever ran the import has seen. Nothing else opens until it
      // has been replaced.
      if (user.mustChangePassword && location != '/change-password') {
        return '/change-password';
      }

      // Once logged in, the marketing homepage/login/splash are all behind
      // them - send them to their actual landing screen instead, or back to
      // whatever destination the splash gate above was carrying, if any
      // (the role/permission check further down still applies to it, via
      // this same redirect running again for the new location).
      final landing = landingPathFor(user);

      if (location == '/' || location == '/login' || location == '/attendant-login' || location == '/splash') {
        final from = state.uri.queryParameters['from'];
        if (from != null && from.isNotEmpty && !isPublicPath(from) && from != '/splash') {
          return from;
        }
        return landing;
      }

      // Every shell route's access is driven by AppNav - the same config
      // that builds the sidebar - so the menu and the guard can never
      // drift apart: the role, the permissions matrix and whether the
      // module is switched on for the school. A route not listed there
      // needs no check.
      //
      // A user turned away goes to their landing page - unless that is the
      // page turning them away (an attendant whose school has transport
      // switched off), where the screen itself says why.
      if (user.role == UserRole.agent && !isAgentPath(location)) return landing;

      final navItem = AppNav.findByPath(location);
      if (navItem != null && !navItem.allows(user) && location != landing) {
        return landing;
      }

      return null;
    },
  );
});

/// Bridges Riverpod changes to go_router's [Listenable]-based refresh
/// mechanism, so navigation redirects re-run whenever the session state
/// changes (login, logout, restore) or the API goes into - or comes out of -
/// a maintenance window.
class _AuthRefreshNotifier extends ChangeNotifier {
  _AuthRefreshNotifier(Ref ref) {
    _subscriptions = [
      ref.listen<AsyncValue<Object?>>(authNotifierProvider, (previous, next) => notifyListeners()),
      ref.listen<bool>(maintenanceProvider, (previous, next) => notifyListeners()),
    ];
  }

  late final List<ProviderSubscription<Object?>> _subscriptions;

  @override
  void dispose() {
    for (final subscription in _subscriptions) {
      subscription.close();
    }
    super.dispose();
  }
}
