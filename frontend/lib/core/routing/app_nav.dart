import 'package:flutter/material.dart';

import '../../features/auth/data/models/authenticated_user.dart';
import '../models/module_access.dart';
import '../models/permission_level.dart';
import '../models/user_role.dart';

/// A single navigation destination: the sidebar entry, the page title/
/// subtitle shown in the topbar, and who is allowed to see it - all in one
/// place, so the visible menu and the route access control can never drift
/// apart (this is the router's only source of truth for access gating on
/// these routes; see AppRouter's redirect).
class NavItem {
  const NavItem({
    required this.path,
    required this.label,
    required this.icon,
    required this.allowedRoles,
    required this.pageTitle,
    required this.pageSubtitle,
    this.module,
    this.requiredLevel = PermissionLevel.view,
    this.deniedRoles = const {},
    this.alsoNeedsModule,
  });

  final String path;
  final String label;
  final IconData icon;

  /// The roles the screen was built for. For an item with no [module] this
  /// is the whole rule; for a module item it is the fallback when a session
  /// carries no permissions map (see [allows]).
  final Set<UserRole> allowedRoles;
  final String pageTitle;
  final String pageSubtitle;

  /// The module this screen belongs to (an [AppModules] key), when it is one
  /// the permissions matrix and the school's module switches govern. Null
  /// for the platform's own screens and administration, which stay role-gated.
  final String? module;

  /// The level the matrix must grant on [module] for the item to show.
  /// [PermissionLevel.none] means no level is asked of the matrix at all -
  /// only that the module is on, plus [allowedRoles] - for a screen that is
  /// everybody's own business, like My Payslips.
  final PermissionLevel requiredLevel;

  /// Roles kept out whatever the matrix grants them. A Bus Attendant manages
  /// transport, but only through My Trip: the fleet and trip screens are
  /// refused to them by the API (TransportMasterPolicy).
  final Set<UserRole> deniedRoles;

  /// A second module the screen depends on, which must be switched on too -
  /// Guardian Requests come from the Family app (M8, 8.5).
  final String? alsoNeedsModule;

  /// Whether [user] may see this entry and open its route.
  ///
  /// A module item needs its module switched on for the user's school, and
  /// then the matrix decides: the user's level must reach [requiredLevel].
  /// A session that carries no matrix at all (an older payload, a role-only
  /// fixture) keeps the role set the screen was built with, so nothing
  /// changes for it.
  bool allows(AuthenticatedUser user) {
    if (deniedRoles.contains(user.role)) return false;

    final module = this.module;
    if (module == null) return allowedRoles.contains(user.role);

    if (!user.moduleOn(module)) return false;
    final also = alsoNeedsModule;
    if (also != null && !user.moduleOn(also)) return false;

    if (requiredLevel == PermissionLevel.none || !user.access.hasPermissions) {
      return allowedRoles.contains(user.role);
    }

    return user.level(module).atLeast(requiredLevel);
  }
}

/// One area of the app: an icon in the side strip, and the list of its
/// screens beside it (docs/navigation-tabs.md, S2 - chosen 2026-11-06).
class NavGroup {
  const NavGroup({required this.label, required this.icon, required this.items, this.tuckedIn = const []});

  final String label;
  final IconData icon;
  final List<NavItem> items;

  /// Whole areas listed under this one's own screens, each under its own
  /// heading: Academic Setup inside Settings once a school is set up
  /// (docs/navigation-tabs.md, "Setup screens step back").
  final List<NavGroup> tuckedIn;

  /// The screens [user] may open here, in menu order - this area's own.
  List<NavItem> itemsFor(AuthenticatedUser user) => items.where((item) => item.allows(user)).toList();

  /// Every screen listed here, the tucked-in areas' included.
  List<NavItem> get allItems => [...items, for (final group in tuckedIn) ...group.items];

  bool holds(String path) => allItems.any((item) => item.path == path);

  /// Whether [user] has anything to open here.
  bool shownTo(AuthenticatedUser user) => allItems.any((item) => item.allows(user));
}

/// The app's navigation structure: about a dozen areas, each holding the
/// screens that belong together, in the order a school uses them. Who sees
/// a screen is still each [NavItem]'s own rule; an area simply disappears
/// when none of its screens is left for the user.
class AppNav {
  const AppNav._();

  /// The areas [user] has at least one screen in.
  ///
  /// With [setupDone] - the school's Setup Guide finished - the year-once
  /// Academic Setup screens step back into Settings, for whoever has
  /// Settings. Their addresses and who may open them do not change.
  static List<NavGroup> groupsFor(AuthenticatedUser user, {bool setupDone = false}) {
    final shown = groups.where((group) => group.shownTo(user)).toList();
    final settingsAt = shown.indexWhere((group) => group.label == settings.label);
    if (!setupDone || settingsAt < 0 || !shown.contains(academicSetup)) return shown;

    shown[settingsAt] = settingsWithSetup;
    return shown..remove(academicSetup);
  }

  /// Settings with Academic Setup tucked in below its own screens.
  static final settingsWithSetup = NavGroup(
    label: settings.label,
    icon: settings.icon,
    items: settings.items,
    tuckedIn: const [academicSetup],
  );

  /// The area holding [path], or null for a page outside the menu. Looked
  /// up in [within] (what [groupsFor] gave) when given, else the full list.
  static NavGroup? groupOf(String path, {List<NavGroup>? within}) {
    final listed = _listOf(path);
    for (final group in within ?? groups) {
      if (group.holds(listed)) return group;
    }
    return null;
  }

  static const _allRoles = {
    UserRole.superAdmin,
    UserRole.groupAdmin,
    UserRole.schoolAdmin,
    UserRole.hod,
    UserRole.teacher,
    UserRole.staff,
    UserRole.transportManager,
    UserRole.accountant,
  };

  /// Every role, the Bus Attendant included - for what is every signed-in
  /// person's own: the landing page and their inbox.
  static const _everyone = {..._allRoles, UserRole.busAttendant, UserRole.driver};

  static const _transportViewerRoles = {
    UserRole.superAdmin,
    UserRole.groupAdmin,
    UserRole.schoolAdmin,
    UserRole.hod,
    UserRole.teacher,
    UserRole.transportManager,
  };

  /// Transport's fleet and trip screens are the office's; the bus crew run
  /// their own routes from My Trip instead.
  static const _notAttendants = {UserRole.busAttendant, UserRole.driver};

  static const dashboard = NavGroup(
    label: 'Dashboard',
    icon: Icons.dashboard_outlined,
    items: [
      NavItem(
        path: '/dashboard',
        label: 'Dashboard',
        icon: Icons.dashboard_outlined,
        allowedRoles: _everyone,
        pageTitle: 'Dashboard',
        pageSubtitle: 'Daily school operations overview',
      ),
      // A new school's six setup steps (docs/onboarding.md, O4). Always here,
      // so a guide hidden from the dashboard can be found again.
      NavItem(
        path: '/setup-guide',
        label: 'Setup Guide',
        icon: Icons.checklist_outlined,
        allowedRoles: {UserRole.schoolAdmin},
        pageTitle: 'Setup Guide',
        pageSubtitle: 'Get your school ready, step by step',
      ),
    ],
  );

  static const platformSchools = NavGroup(
    label: 'Schools',
    icon: Icons.apartment_outlined,
    items: [
      NavItem(
        path: '/schools',
        label: 'Schools',
        icon: Icons.apartment_outlined,
        allowedRoles: {UserRole.superAdmin},
        pageTitle: 'Schools',
        pageSubtitle: 'Onboard and manage schools on the platform',
      ),
      NavItem(
        path: '/tenants',
        label: 'Tenants',
        icon: Icons.dns_outlined,
        // One row per school address, with figures only, and switching a
        // whole school off (docs/multi-tenant.md, T4).
        allowedRoles: {UserRole.superAdmin},
        pageTitle: 'Tenants',
        pageSubtitle: 'Every school address: set-up, figures, and switching a school off',
      ),
      NavItem(
        path: '/payments',
        label: 'Payments',
        icon: Icons.payments_outlined,
        allowedRoles: {UserRole.superAdmin},
        pageTitle: 'Payments',
        pageSubtitle: 'Payments received from schools',
      ),
      NavItem(
        path: '/early-access',
        label: 'Early Access',
        icon: Icons.mark_email_unread_outlined,
        // Schools asking to be let in - platform business, same as
        // onboarding and payments. See docs/early-access.md.
        allowedRoles: {UserRole.superAdmin},
        pageTitle: 'Early Access Requests',
        pageSubtitle: 'Schools that have asked to join the platform',
      ),
      NavItem(
        path: '/demo-requests',
        label: 'Demo Requests',
        icon: Icons.event_available_outlined,
        // Schools asking to be shown the product - platform business, the
        // same as early access.
        allowedRoles: {UserRole.superAdmin},
        pageTitle: 'Demo Requests',
        pageSubtitle: 'Schools that have asked for a demo',
      ),
      NavItem(
        path: '/signups',
        label: 'Sign-ups',
        icon: Icons.how_to_reg_outlined,
        // Schools that signed themselves up on the website; approving one
        // creates it (docs/multi-tenant.md, "Website sign-up").
        allowedRoles: {UserRole.superAdmin},
        pageTitle: 'Sign-ups',
        pageSubtitle: 'Schools that signed up for a free trial on the website',
      ),
    ],
  );

  static const insights = NavGroup(
    label: 'Insights',
    icon: Icons.insights_outlined,
    items: [
      NavItem(
        path: '/reports',
        module: AppModules.reports,
        label: 'Reports',
        icon: Icons.insights_outlined,
        // The roles ReportController lets through. A teacher sees their own
        // class on the attendance screen instead of a school-wide report; an
        // accountant reads staff attendance, which payroll is computed from.
        allowedRoles: {
          UserRole.superAdmin,
          UserRole.groupAdmin,
          UserRole.schoolAdmin,
          UserRole.hod,
          UserRole.transportManager,
          UserRole.accountant,
        },
        pageTitle: 'Reports',
        pageSubtitle: 'Attendance, teaching and transport over a period',
      ),
      NavItem(
        path: '/analytics',
        module: AppModules.reports,
        label: 'Analytics',
        icon: Icons.bar_chart_outlined,
        // Whoever reads the reports the charts come from (docs/analytics.md).
        allowedRoles: {
          UserRole.superAdmin,
          UserRole.groupAdmin,
          UserRole.schoolAdmin,
          UserRole.hod,
          UserRole.accountant,
          // Since A6: the route view (docs/analytics.md).
          UserRole.transportManager,
        },
        pageTitle: 'Analytics',
        pageSubtitle: 'How the figures move, week by week or month by month',
      ),
      NavItem(
        path: '/early-warning',
        module: AppModules.reports,
        label: 'Early Warning',
        icon: Icons.warning_amber_outlined,
        // Decided 2026-10-29 (docs/analytics.md, A3): admins see the school,
        // a class teacher their own class, a head of department the test
        // results in their subjects. A teacher's access is their class, not
        // the reports matrix, so only the Reports switch is asked of it.
        allowedRoles: {UserRole.superAdmin, UserRole.groupAdmin, UserRole.schoolAdmin, UserRole.hod, UserRole.teacher},
        requiredLevel: PermissionLevel.none,
        pageTitle: 'Early Warning',
        pageSubtitle: 'Students whose attendance or results are low or falling',
      ),
    ],
  );

  static const people = NavGroup(
    label: 'People',
    icon: Icons.groups_2_outlined,
    items: [
      NavItem(
        path: '/students',
        module: AppModules.students,
        label: 'Students',
        icon: Icons.school_outlined,
        allowedRoles: {UserRole.superAdmin, UserRole.groupAdmin, UserRole.schoolAdmin, UserRole.teacher},
        pageTitle: 'Student Management',
        pageSubtitle: 'Admissions, profiles and class assignments',
      ),
      NavItem(
        path: '/guardian-requests',
        module: AppModules.students,
        alsoNeedsModule: AppModules.familyApp,
        requiredLevel: PermissionLevel.manage,
        label: 'Guardian Requests',
        icon: Icons.person_add_alt_1_outlined,
        allowedRoles: {UserRole.superAdmin, UserRole.groupAdmin, UserRole.schoolAdmin},
        pageTitle: 'Guardian Requests',
        pageSubtitle: 'Parents asking to add another guardian',
      ),
      NavItem(
        path: '/staff',
        module: AppModules.staff,
        label: 'Teachers & Staff',
        icon: Icons.groups_2_outlined,
        allowedRoles: {UserRole.superAdmin, UserRole.groupAdmin, UserRole.schoolAdmin},
        pageTitle: 'Teachers & Staff',
        pageSubtitle: 'Employee records, departments and assignments',
      ),
    ],
  );

  static const attendance = NavGroup(
    label: 'Attendance',
    icon: Icons.fact_check_outlined,
    items: [
      NavItem(
        path: '/attendance',
        module: AppModules.attendance,
        label: 'Student Attendance',
        icon: Icons.fact_check_outlined,
        allowedRoles: {UserRole.superAdmin, UserRole.groupAdmin, UserRole.schoolAdmin, UserRole.teacher},
        pageTitle: 'Student Attendance',
        pageSubtitle: 'Daily class attendance register',
      ),
      NavItem(
        path: '/absence-notes',
        module: AppModules.attendance,
        label: 'Absence Notes',
        icon: Icons.mark_email_unread_outlined,
        // Who reads the register; a teacher sees their own classes' notes.
        allowedRoles: {UserRole.superAdmin, UserRole.groupAdmin, UserRole.schoolAdmin, UserRole.teacher},
        pageTitle: 'Absence Notes',
        pageSubtitle: 'Parents telling the school their child will be away',
      ),
      NavItem(
        path: '/staff-attendance',
        module: AppModules.staffAttendance,
        label: 'Staff Attendance',
        icon: Icons.badge_outlined,
        allowedRoles: {UserRole.superAdmin, UserRole.groupAdmin, UserRole.schoolAdmin, UserRole.hod},
        pageTitle: 'Staff Attendance',
        pageSubtitle: 'Daily teacher and staff attendance register',
      ),
      NavItem(
        path: '/leaves',
        module: AppModules.leave,
        label: 'Staff Leave',
        icon: Icons.event_busy_outlined,
        allowedRoles: {
          UserRole.superAdmin,
          UserRole.groupAdmin,
          UserRole.schoolAdmin,
          UserRole.hod,
          UserRole.teacher,
          UserRole.staff,
          UserRole.transportManager,
          UserRole.accountant,
          UserRole.busAttendant,
          UserRole.driver,
        },
        pageTitle: 'Staff Leave',
        pageSubtitle: 'Leave requests, approvals and attendance sync',
      ),
      NavItem(
        path: '/biometric-devices',
        module: AppModules.biometric,
        label: 'Biometric Devices',
        icon: Icons.fingerprint,
        // Its own module, switched off until a school asks for it: a school
        // with no readers on the wall would find screens that can only ever
        // be empty. An HOD marks the staff register but does not buy the
        // hardware, which is why this is not the register's own row.
        allowedRoles: {UserRole.superAdmin, UserRole.groupAdmin, UserRole.schoolAdmin},
        pageTitle: 'Biometric Devices',
        pageSubtitle: 'Fingerprint readers, and which staff are enrolled on them',
      ),
    ],
  );

  static const teaching = NavGroup(
    label: 'Teaching',
    icon: Icons.menu_book_outlined,
    items: [
      NavItem(
        path: '/timetable',
        module: AppModules.timetable,
        label: 'Timetable',
        icon: Icons.calendar_view_week_outlined,
        allowedRoles: _allRoles,
        pageTitle: 'Timetable',
        pageSubtitle: 'Class schedules and period management',
      ),
      NavItem(
        path: '/teaching-reports',
        module: AppModules.teachingReports,
        label: 'Teaching Reports',
        icon: Icons.fact_check_outlined,
        allowedRoles: {UserRole.superAdmin, UserRole.groupAdmin, UserRole.schoolAdmin, UserRole.hod, UserRole.teacher},
        pageTitle: 'Daily Teaching Reports',
        pageSubtitle: 'Scheduled periods, filed reports and HOD review',
      ),
      NavItem(
        path: '/syllabus',
        module: AppModules.syllabus,
        label: 'Syllabus',
        icon: Icons.menu_book_outlined,
        allowedRoles: {UserRole.superAdmin, UserRole.groupAdmin, UserRole.schoolAdmin, UserRole.hod, UserRole.teacher},
        pageTitle: 'Syllabus Tracking',
        pageSubtitle: 'Curriculum outline and per-class coverage',
      ),
      NavItem(
        path: '/assessments',
        module: AppModules.assessments,
        label: 'Class Tests',
        icon: Icons.fact_check_outlined,
        // The roles the API lets in. A teacher sees the tests of the classes
        // the timetable gives them, an HOD their department's subjects - the
        // narrowing is the server's, not this menu's.
        allowedRoles: {UserRole.superAdmin, UserRole.groupAdmin, UserRole.schoolAdmin, UserRole.hod, UserRole.teacher},
        pageTitle: 'Class Tests',
        pageSubtitle: 'Tests, assignments and quizzes',
      ),
      NavItem(
        path: '/examinations',
        module: AppModules.assessments,
        label: 'Examinations',
        icon: Icons.badge_outlined,
        // Read by whoever reads class tests; set up and published by the
        // school's administrators - the API's ExaminationPolicy decides.
        allowedRoles: {UserRole.superAdmin, UserRole.groupAdmin, UserRole.schoolAdmin, UserRole.hod, UserRole.teacher},
        pageTitle: 'Examinations',
        pageSubtitle: 'Date sheets and admit cards',
      ),
      NavItem(
        path: '/hod-reports',
        module: AppModules.hod,
        label: 'HOD Reports',
        icon: Icons.insights_outlined,
        allowedRoles: {UserRole.superAdmin, UserRole.groupAdmin, UserRole.schoolAdmin, UserRole.hod},
        pageTitle: 'HOD / Staff Reports',
        pageSubtitle: 'Attendance and teaching performance by department',
      ),
    ],
  );

  static const academicSetup = NavGroup(
    label: 'Academic Setup',
    icon: Icons.school_outlined,
    items: [
      NavItem(
        path: '/classes',
        module: AppModules.academics,
        label: 'Classes & Sections',
        icon: Icons.school_outlined,
        allowedRoles: _allRoles,
        pageTitle: 'Classes & Sections',
        pageSubtitle: 'Class structure and teacher assignment',
      ),
      NavItem(
        path: '/subjects',
        module: AppModules.academics,
        label: 'Subjects',
        icon: Icons.menu_book_outlined,
        allowedRoles: _allRoles,
        pageTitle: 'Subjects',
        pageSubtitle: 'Subject setup and lead teacher assignment',
      ),
      NavItem(
        path: '/departments',
        module: AppModules.academics,
        label: 'Departments',
        icon: Icons.corporate_fare_outlined,
        allowedRoles: _allRoles,
        pageTitle: 'Departments',
        pageSubtitle: 'Academic departments and HOD assignment',
      ),
      NavItem(
        path: '/academic-years',
        module: AppModules.academics,
        label: 'Academic Years',
        icon: Icons.calendar_today_outlined,
        allowedRoles: _allRoles,
        pageTitle: 'Academic Years',
        pageSubtitle: 'Academic year setup and rollover',
      ),
      NavItem(
        path: '/holidays',
        module: AppModules.academics,
        label: 'Holidays',
        icon: Icons.beach_access_outlined,
        allowedRoles: _allRoles,
        pageTitle: 'Holiday Calendar',
        pageSubtitle: 'School holidays and breaks that pause attendance, leave and teaching',
      ),
      NavItem(
        path: '/grade-scales',
        module: AppModules.academics,
        label: 'Grade Scales',
        icon: Icons.workspace_premium_outlined,
        // Every role reads them: a teacher entering marks needs to know what
        // an 81 will be called. Only an administrator may write one, which
        // the screen and the API both enforce.
        allowedRoles: _allRoles,
        pageTitle: 'Grade Scales',
        pageSubtitle: 'How a percentage becomes a grade',
      ),
      NavItem(
        path: '/promotion',
        module: AppModules.academics,
        // Deciding that a child repeats a year is staff work, so the API
        // refuses everyone else - including the Super Admin, who is not a
        // member of staff (docs/promotion.md).
        requiredLevel: PermissionLevel.manage,
        deniedRoles: {UserRole.superAdmin},
        label: 'Class Promotion',
        icon: Icons.move_up_outlined,
        allowedRoles: {UserRole.groupAdmin, UserRole.schoolAdmin},
        pageTitle: 'Class Promotion',
        pageSubtitle: 'Move a class into the next academic year',
      ),
    ],
  );

  static const fees = NavGroup(
    label: 'Fees',
    icon: Icons.request_quote_outlined,
    items: [
      NavItem(
        path: '/student-fees',
        module: AppModules.fees,
        requiredLevel: PermissionLevel.view,
        label: 'Student Fees',
        icon: Icons.receipt_long_outlined,
        // What each student owes - the same people as Fee Setup.
        allowedRoles: {UserRole.superAdmin, UserRole.groupAdmin, UserRole.schoolAdmin, UserRole.accountant},
        pageTitle: 'Student Fees',
        pageSubtitle: 'What each student has been charged, has paid and still owes',
      ),
      NavItem(
        path: '/fee-receipts',
        module: AppModules.fees,
        requiredLevel: PermissionLevel.view,
        label: 'Receipts',
        icon: Icons.receipt_outlined,
        // Every receipt the school has issued - the same people as Fee Setup.
        allowedRoles: {UserRole.superAdmin, UserRole.groupAdmin, UserRole.schoolAdmin, UserRole.accountant},
        pageTitle: 'Receipts',
        pageSubtitle: 'Every fee payment recorded, with its receipt',
      ),
      NavItem(
        path: '/offline-payments',
        module: AppModules.fees,
        requiredLevel: PermissionLevel.manage,
        deniedRoles: {UserRole.superAdmin},
        label: 'Offline Payments',
        icon: Icons.cloud_off_outlined,
        // Fees taken while the internet was down (docs/offline-web.md, O4);
        // settled by an Accountant or School Admin.
        allowedRoles: {UserRole.groupAdmin, UserRole.schoolAdmin, UserRole.accountant},
        pageTitle: 'Offline Payments',
        pageSubtitle: 'Fees taken while the internet was down, and what became of each',
      ),
      NavItem(
        path: '/fee-discounts',
        module: AppModules.fees,
        requiredLevel: PermissionLevel.view,
        label: 'Discounts',
        icon: Icons.percent,
        // Every discount the school has given - the same people as Fee Setup.
        allowedRoles: {UserRole.superAdmin, UserRole.groupAdmin, UserRole.schoolAdmin, UserRole.accountant},
        pageTitle: 'Discounts',
        pageSubtitle: 'Discounts given on student fees, and why',
      ),
      NavItem(
        path: '/fee-setup',
        module: AppModules.fees,
        requiredLevel: PermissionLevel.view,
        label: 'Fee Setup',
        icon: Icons.request_quote_outlined,
        // The roles with fees in the default matrix - only consulted when
        // the session carries no matrix at all; otherwise the matrix decides,
        // so a school that gives its front desk fees sees them here. A Super
        // Admin reads; the screen offers changes only at "manage".
        allowedRoles: {UserRole.superAdmin, UserRole.groupAdmin, UserRole.schoolAdmin, UserRole.accountant},
        pageTitle: 'Fee Setup',
        pageSubtitle: 'Fee types, class and bus route fees, and installments',
      ),
    ],
  );

  static const payroll = NavGroup(
    label: 'Payroll',
    icon: Icons.account_balance_wallet_outlined,
    items: [
      NavItem(
        path: '/payroll',
        module: AppModules.payroll,
        requiredLevel: PermissionLevel.manage,
        label: 'Payroll',
        icon: Icons.account_balance_wallet_outlined,
        // Run by an Accountant or an admin; a Super Admin reads it. See
        // docs/payroll.md - served by the Python backend only.
        allowedRoles: {UserRole.superAdmin, UserRole.groupAdmin, UserRole.schoolAdmin, UserRole.accountant},
        pageTitle: 'Payroll',
        pageSubtitle: 'Salaries, monthly runs and payslips',
      ),
      NavItem(
        path: '/my-payslips',
        module: AppModules.payroll,
        requiredLevel: PermissionLevel.none,
        label: 'My Payslips',
        icon: Icons.receipt_long_outlined,
        // Everybody employed by a school - never the Super Admin, who is not.
        // Their own payslips, so no level on payroll is asked: it shows
        // whenever the school has payroll on.
        allowedRoles: {
          UserRole.groupAdmin,
          UserRole.schoolAdmin,
          UserRole.hod,
          UserRole.teacher,
          UserRole.staff,
          UserRole.transportManager,
          UserRole.accountant,
          UserRole.busAttendant,
          UserRole.driver,
        },
        pageTitle: 'My Payslips',
        pageSubtitle: 'Your finalized payslips',
      ),
    ],
  );

  static const transport = NavGroup(
    label: 'Transport',
    icon: Icons.directions_bus_outlined,
    items: [
      NavItem(
        path: '/my-trip',
        module: AppModules.transport,
        // Their own routes, and only theirs - the API scopes it, so no level
        // is asked of the matrix beyond the module being on.
        requiredLevel: PermissionLevel.none,
        label: 'My Trip',
        icon: Icons.directions_bus_filled,
        allowedRoles: {UserRole.busAttendant, UserRole.driver},
        pageTitle: 'My Trip',
        pageSubtitle: "Today's trips on your routes",
      ),
      NavItem(
        path: '/transport/trips',
        module: AppModules.transport,
        deniedRoles: _notAttendants,
        label: 'Trips',
        icon: Icons.route_outlined,
        allowedRoles: _transportViewerRoles,
        pageTitle: 'School Transport',
        pageSubtitle: 'Live bus operations and student trip events',
      ),
      NavItem(
        path: '/transport/routes',
        module: AppModules.transport,
        deniedRoles: _notAttendants,
        label: 'Routes',
        icon: Icons.alt_route_outlined,
        allowedRoles: _transportViewerRoles,
        pageTitle: 'Routes & Stops',
        pageSubtitle: 'Bus routes, stops and the students riding them',
      ),
      NavItem(
        path: '/transport/bus-stops',
        module: AppModules.transport,
        deniedRoles: _notAttendants,
        label: 'Bus Stops',
        icon: Icons.location_on_outlined,
        allowedRoles: _transportViewerRoles,
        pageTitle: 'Bus Stops',
        // The places, as opposed to one route calling at one of them -
        // which is what Routes & Stops below is about (docs/maps.md).
        pageSubtitle: 'The places the buses stop at',
      ),
      NavItem(
        path: '/transport/vehicles',
        module: AppModules.transport,
        deniedRoles: _notAttendants,
        label: 'Vehicles',
        icon: Icons.directions_bus_outlined,
        allowedRoles: _transportViewerRoles,
        pageTitle: 'Vehicles',
        pageSubtitle: 'School buses and their seating capacity',
      ),
      NavItem(
        path: '/transport/drivers',
        module: AppModules.transport,
        deniedRoles: _notAttendants,
        label: 'Crew',
        icon: Icons.badge_outlined,
        allowedRoles: _transportViewerRoles,
        pageTitle: 'Bus crew',
        pageSubtitle: 'Drivers and attendants, their licences and their phones',
      ),
    ],
  );

  static const messages = NavGroup(
    label: 'Messages',
    icon: Icons.forum_outlined,
    items: [
      NavItem(
        path: '/inbox',
        label: 'My Inbox',
        icon: Icons.inbox_outlined,
        allowedRoles: _everyone,
        pageTitle: 'My Inbox',
        pageSubtitle: 'Messages the school sent you',
      ),
      NavItem(
        path: '/announcements',
        module: AppModules.announcements,
        label: 'Announcements',
        icon: Icons.campaign_outlined,
        allowedRoles: {UserRole.superAdmin, UserRole.groupAdmin, UserRole.schoolAdmin, UserRole.hod},
        pageTitle: 'Announcements',
        pageSubtitle: 'Notices published to the school',
      ),
      NavItem(
        path: '/call-requests',
        // No module of its own: a teacher with no say over Communication still
        // gets asked to call parents. The API scopes it - a teacher's own, or
        // the school's for its admins.
        label: 'Call Requests',
        icon: Icons.phone_callback_outlined,
        allowedRoles: {UserRole.superAdmin, UserRole.groupAdmin, UserRole.schoolAdmin, UserRole.hod, UserRole.teacher},
        pageTitle: 'Call Requests',
        pageSubtitle: 'Parents asking the school to call them',
      ),
      NavItem(
        path: '/meetings',
        // Like Call Requests, no module of its own: the API scopes it - the
        // school's meetings for its admins, a class teacher's own classes.
        label: 'Parent Meetings',
        icon: Icons.groups_2_outlined,
        allowedRoles: {UserRole.superAdmin, UserRole.groupAdmin, UserRole.schoolAdmin, UserRole.hod, UserRole.teacher},
        pageTitle: 'Parent-Teacher Meetings',
        pageSubtitle: 'Meeting days, times and who booked',
      ),
      NavItem(
        path: '/gallery',
        // The API scopes it: admins post to the school or a class, a class
        // teacher to their own class (M12, 8.6).
        label: 'Events & Photos',
        icon: Icons.photo_library_outlined,
        allowedRoles: {UserRole.superAdmin, UserRole.groupAdmin, UserRole.schoolAdmin, UserRole.hod, UserRole.teacher},
        pageTitle: 'Events & Photos',
        pageSubtitle: 'Photos for parents in the Family app',
      ),
      NavItem(
        path: '/communication',
        module: AppModules.communication,
        requiredLevel: PermissionLevel.manage,
        label: 'Communication',
        icon: Icons.forum_outlined,
        allowedRoles: {UserRole.superAdmin, UserRole.groupAdmin, UserRole.schoolAdmin},
        pageTitle: 'Communication',
        pageSubtitle: 'SMS, alerts and announcements',
      ),
    ],
  );

  static const website = NavGroup(
    label: 'Website',
    icon: Icons.web_outlined,
    items: [
      NavItem(
        path: '/homepage-content',
        label: 'Homepage Content',
        icon: Icons.web_outlined,
        // The words on the product's public front page, not any school's.
        allowedRoles: {UserRole.superAdmin},
        pageTitle: 'Homepage Content',
        pageSubtitle: 'The words visitors read on the public homepage',
      ),
      NavItem(
        path: '/site-pages',
        label: 'Website Pages',
        icon: Icons.article_outlined,
        // About Us, the privacy policy, the terms - the product's, not a
        // school's (docs/site-pages.md).
        allowedRoles: {UserRole.superAdmin},
        pageTitle: 'Website Pages',
        pageSubtitle: 'About, privacy, terms and other public pages',
      ),
    ],
  );

  /// The people who sign schools up, and their commission (docs/agents.md).
  static const agents = NavGroup(
    label: 'Agents',
    icon: Icons.handshake_outlined,
    items: [
      NavItem(
        path: '/agents',
        label: 'Agents',
        icon: Icons.handshake_outlined,
        allowedRoles: {UserRole.superAdmin},
        pageTitle: 'Agents',
        pageSubtitle: 'The people who sign schools up, and their commission',
      ),
      NavItem(
        path: '/agent-payouts',
        label: 'Payout requests',
        icon: Icons.payments_outlined,
        allowedRoles: {UserRole.superAdmin},
        pageTitle: 'Payout requests',
        pageSubtitle: 'Agents asking to be paid: approve, reject, record paid',
      ),
    ],
  );

  /// An agent's own area - the only one they have.
  static const agentPortal = NavGroup(
    label: 'My Commission',
    icon: Icons.account_balance_wallet_outlined,
    items: [
      NavItem(
        path: '/agent',
        label: 'Dashboard',
        icon: Icons.space_dashboard_outlined,
        allowedRoles: {UserRole.agent},
        pageTitle: 'Agent Portal',
        pageSubtitle: 'Your schools and your commission',
      ),
      NavItem(
        path: '/agent/schools',
        label: 'My Schools',
        icon: Icons.apartment_outlined,
        allowedRoles: {UserRole.agent},
        pageTitle: 'My Schools',
        pageSubtitle: 'The schools you have, and had',
      ),
      NavItem(
        path: '/agent/commission',
        label: 'Commission',
        icon: Icons.receipt_long_outlined,
        allowedRoles: {UserRole.agent},
        pageTitle: 'Commission',
        pageSubtitle: 'Every commission line, and where it stands',
      ),
      NavItem(
        path: '/agent/summary',
        label: 'Summary',
        icon: Icons.calendar_month_outlined,
        allowedRoles: {UserRole.agent},
        pageTitle: 'Summary',
        pageSubtitle: 'Your commission by month and by year',
      ),
      NavItem(
        path: '/agent/payouts',
        label: 'Payouts',
        icon: Icons.payments_outlined,
        allowedRoles: {UserRole.agent},
        pageTitle: 'Payouts',
        pageSubtitle: 'Ask to be paid, and follow your requests',
      ),
      NavItem(
        path: '/agent/reports',
        label: 'Reports',
        icon: Icons.download_outlined,
        allowedRoles: {UserRole.agent},
        pageTitle: 'Reports',
        pageSubtitle: 'Your commission reports and statement, as PDF or CSV',
      ),
      NavItem(
        path: '/agent/notices',
        label: 'Notices',
        icon: Icons.notifications_none,
        allowedRoles: {UserRole.agent},
        pageTitle: 'Notices',
        pageSubtitle: 'What School365AI has told you',
      ),
      NavItem(
        path: '/agent/details',
        label: 'My Details',
        icon: Icons.badge_outlined,
        allowedRoles: {UserRole.agent},
        pageTitle: 'My Details',
        pageSubtitle: 'Your agent number and details',
      ),
    ],
  );

  static const platform = NavGroup(
    label: 'Platform',
    icon: Icons.tune,
    items: [
      NavItem(
        path: '/company-details',
        label: 'Company Details',
        icon: Icons.business_outlined,
        // School365ai as a business - the issuer on its own receipts.
        allowedRoles: {UserRole.superAdmin},
        pageTitle: 'Company Details',
        pageSubtitle: 'Who issues the receipts schools get for paying the platform',
      ),
      NavItem(
        path: '/mail-settings',
        label: 'Email Settings',
        icon: Icons.outgoing_mail,
        // The platform's own SMTP server, not any one school's.
        allowedRoles: {UserRole.superAdmin},
        pageTitle: 'Email Settings',
        pageSubtitle: 'The SMTP server the platform sends through',
      ),
      NavItem(
        path: '/messaging-settings',
        label: 'Messaging',
        icon: Icons.sms_outlined,
        // School365ai's own Twilio account, which sends every school's SMS
        // and WhatsApp (docs/platform-messaging.md). Schools only switch
        // channels on or off.
        allowedRoles: {UserRole.superAdmin},
        pageTitle: 'Messaging',
        pageSubtitle: "SMS and WhatsApp for every school, through School365ai's Twilio account",
      ),
    ],
  );

  static const settings = NavGroup(
    label: 'Settings',
    icon: Icons.settings_outlined,
    items: [
      NavItem(
        path: '/school-profile',
        label: 'School Profile',
        icon: Icons.school_outlined,
        // The school's own administrators; a Super Admin sets a school's
        // logo on its page under Schools (docs/school-logo.md).
        allowedRoles: {UserRole.groupAdmin, UserRole.schoolAdmin},
        pageTitle: 'School Profile',
        pageSubtitle: 'Your school\'s logo, shown to all your staff',
      ),
      NavItem(
        path: '/users',
        label: 'Admin Users',
        icon: Icons.group_outlined,
        allowedRoles: {UserRole.superAdmin, UserRole.groupAdmin, UserRole.schoolAdmin},
        pageTitle: 'Admin Users',
        pageSubtitle: 'School admin accounts and access',
      ),
      NavItem(
        path: '/permissions',
        label: 'Permissions',
        icon: Icons.admin_panel_settings_outlined,
        // The Super Admin edits the matrix; every administrator reads it.
        allowedRoles: {UserRole.superAdmin, UserRole.groupAdmin, UserRole.schoolAdmin},
        pageTitle: 'Roles & Permissions',
        pageSubtitle: 'What each role may see and do',
      ),
      NavItem(
        path: '/module-settings',
        label: 'Module Settings',
        icon: Icons.tune,
        // A Super Admin grants a module to a school; a School Admin keeps it
        // on and tunes its settings. See docs/settings.md.
        allowedRoles: {UserRole.superAdmin, UserRole.groupAdmin, UserRole.schoolAdmin},
        pageTitle: 'Module Settings',
        pageSubtitle: 'Which modules this school uses, and their settings',
      ),
      NavItem(
        path: '/audit-log',
        label: 'Audit Log',
        icon: Icons.history,
        // The roles the audit-log API lets through. A Super Admin reads every
        // school's trail and the platform's own; an admin reads their school's
        // (or their group's).
        allowedRoles: {UserRole.superAdmin, UserRole.groupAdmin, UserRole.schoolAdmin},
        pageTitle: 'Audit Log',
        pageSubtitle: 'Who changed what, and when',
      ),
      NavItem(
        path: '/account',
        label: 'My Account',
        icon: Icons.manage_accounts_outlined,
        // The account's own actions, moved off the top bar (2026-11-21). The
        // roles that have Settings; everyone has them under their name too.
        allowedRoles: {UserRole.superAdmin, UserRole.groupAdmin, UserRole.schoolAdmin},
        pageTitle: 'My Account',
        pageSubtitle: 'Signed-in devices, your password and logging out',
      ),
    ],
  );

  static const groups = [
    dashboard,
    platformSchools,
    agents,
    agentPortal,
    insights,
    people,
    attendance,
    teaching,
    academicSetup,
    fees,
    payroll,
    transport,
    messages,
    website,
    platform,
    settings,
  ];

  static List<NavItem> get allItems => groups.expand((g) => g.items).toList();

  static NavItem? findByPath(String path) {
    final listed = _listOf(path);
    for (final item in allItems) {
      if (item.path == listed) return item;
    }
    return null;
  }

  /// A page about one record answers to its list's entry - its title, its
  /// area, and its access rule: /examinations/12 is under Examinations.
  static String _listOf(String path) {
    if (RegExp(r'^/examinations/\d+$').hasMatch(path)) return '/examinations';
    if (RegExp(r'^/students/\d+$').hasMatch(path)) return '/students';
    if (RegExp(r'^/staff/\d+$').hasMatch(path)) return '/staff';
    if (RegExp(r'^/meetings/\d+/classes/\d+$').hasMatch(path)) return '/meetings';
    if (RegExp(r'^/gallery/\d+$').hasMatch(path)) return '/gallery';
    if (RegExp(r'^/agents/\d+$').hasMatch(path)) return '/agents';
    if (RegExp(r'^/agent/schools/\d+$').hasMatch(path)) return '/agent/schools';
    return path;
  }

  /// Pages every signed-in user has, reached from the header rather than the
  /// sidebar. They carry a title for the topbar but no [NavItem], so the
  /// router puts no role or module gate on them.
  static const _headerPages = {'/profile': (title: 'My Profile', subtitle: 'Your details, sign-in email and photo')};

  /// The topbar's title and subtitle for [path], or null for a path that has
  /// neither a sidebar entry nor a header page.
  static ({String title, String subtitle})? headingFor(String path) {
    final item = findByPath(path);
    if (item != null) return (title: item.pageTitle, subtitle: item.pageSubtitle);
    return _headerPages[path];
  }
}
