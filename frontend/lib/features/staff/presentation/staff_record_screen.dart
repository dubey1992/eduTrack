import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../core/models/module_access.dart';
import '../../../core/models/user_role.dart';
import '../../../core/routing/app_nav.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/utils/date_format.dart';
import '../../../core/widgets/async_value_view.dart';
import '../../../core/widgets/status_badge.dart';
import '../../../core/widgets/user_avatar.dart';
import '../../auth/application/auth_notifier.dart';
import '../../auth/data/models/authenticated_user.dart';
import '../../staff_attendance/data/models/staff_attendance_record.dart';
import '../../staff_attendance/data/models/staff_attendance_status.dart';
import '../../staff_leave/data/models/leave_status.dart';
import '../../staff_leave/data/models/staff_leave.dart';
import '../../timetable/data/models/timetable_entry.dart';
import '../../users/data/models/app_user.dart';
import '../application/staff_record_providers.dart';
import '../data/models/staff_profile.dart';
import 'edit_staff_profile_dialog.dart';

/// The tabs a staff member's record can have, in order. [key] is the `tab`
/// in the address, so `/staff/4?tab=leave` opens on Leave.
enum StaffTab {
  profile('profile', 'Profile'),
  attendance('attendance', 'Attendance'),
  leave('leave', 'Leave'),
  timetable('timetable', 'Timetable');

  const StaffTab(this.key, this.label);

  final String key;
  final String label;

  /// The tabs [viewer] may see about [member]. Each follows the rule of the
  /// screen it comes from - Staff Attendance, Staff Leave, Timetable - so
  /// the record never shows what the menu would not. Timetable is only for
  /// those who teach. The server checks every one of them again.
  static List<StaffTab> visibleTo(AuthenticatedUser viewer, StaffProfile member) {
    bool screen(String path) => AppNav.findByPath(path)?.allows(viewer) ?? false;
    final teaches = member.role == UserRole.teacher || member.role == UserRole.hod;

    return [
      profile,
      if (screen('/staff-attendance')) attendance,
      if (screen('/leaves')) leave,
      if (teaches && screen('/timetable')) timetable,
    ];
  }
}

/// One member of staff on a page of their own, with a tab for each part of
/// their record (docs/navigation-tabs.md, N3). Every tab reads an API the
/// app already used; nothing new is decided here.
///
/// Payslips are not a tab yet: the server lists them by payroll run only,
/// not by person.
class StaffRecordScreen extends ConsumerWidget {
  const StaffRecordScreen({super.key, required this.staffProfileId, this.initialTab});

  final int staffProfileId;

  /// A [StaffTab.key], from the address.
  final String? initialTab;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final viewer = ref.watch(authNotifierProvider).value;
    if (viewer == null) return const SizedBox.shrink();

    return AsyncValueView<StaffProfile>(
      value: ref.watch(staffRecordProvider(staffProfileId)),
      onRetry: () => ref.invalidate(staffRecordProvider(staffProfileId)),
      data: (context, profile) {
        final tabs = StaffTab.visibleTo(viewer, profile);
        final start = tabs.indexWhere((tab) => tab.key == initialTab);

        return DefaultTabController(
          length: tabs.length,
          initialIndex: start < 0 ? 0 : start,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              _Header(profile: profile, canManage: viewer.canManage(AppModules.staff)),
              TabBar(
                key: const Key('staff-record-tabs'),
                isScrollable: true,
                tabAlignment: TabAlignment.start,
                tabs: [for (final tab in tabs) Tab(key: Key('staff-tab-${tab.key}'), text: tab.label)],
              ),
              const Divider(height: 1),
              Expanded(
                child: TabBarView(
                  children: [
                    for (final tab in tabs)
                      switch (tab) {
                        StaffTab.profile => _Profile(profile: profile),
                        StaffTab.attendance => _Attendance(staffProfileId: profile.id),
                        StaffTab.leave => _Leave(staffProfileId: profile.id),
                        StaffTab.timetable => _Timetable(userId: profile.userId),
                      },
                  ],
                ),
              ),
            ],
          ),
        );
      },
    );
  }
}

class _Header extends ConsumerWidget {
  const _Header({required this.profile, required this.canManage});

  final StaffProfile profile;
  final bool canManage;

  Future<void> _edit(BuildContext context, WidgetRef ref) async {
    await showDialog<void>(
      context: context,
      builder: (_) => EditStaffProfileDialog(profile: profile),
    );
    ref.invalidate(staffRecordProvider(profile.id));
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final active = profile.status == UserStatus.active;

    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 12, 16, 8),
      child: Wrap(
        crossAxisAlignment: WrapCrossAlignment.center,
        spacing: 12,
        runSpacing: 8,
        children: [
          IconButton(
            key: const Key('staff-record-back'),
            tooltip: 'All staff',
            icon: const Icon(Icons.arrow_back),
            onPressed: () => context.go('/staff'),
          ),
          UserAvatar(photoUrl: profile.photoUrl, name: profile.name, radius: 24),
          Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(profile.name, key: const Key('staff-record-name'), style: Theme.of(context).textTheme.titleLarge),
              Text(
                [profile.employeeId, profile.designation ?? profile.role.label].join(' · '),
                style: TextStyle(color: context.appColors.muted),
              ),
            ],
          ),
          if (profile.isLocked)
            const StatusBadge(label: 'Locked', tone: BadgeTone.warning)
          else
            StatusBadge(label: active ? 'Active' : 'Inactive', tone: active ? BadgeTone.success : BadgeTone.danger),
          if (canManage)
            FilledButton.icon(
              key: const Key('staff-record-edit'),
              onPressed: () => _edit(context, ref),
              icon: const Icon(Icons.edit_outlined, size: 18),
              label: const Text('Edit'),
            ),
        ],
      ),
    );
  }
}

class _Profile extends StatelessWidget {
  const _Profile({required this.profile});

  final StaffProfile profile;

  @override
  Widget build(BuildContext context) {
    final rows = <(String, String?)>[
      ('Employee ID', profile.employeeId),
      ('Role', profile.role.label),
      ('Designation', profile.designation),
      ('Department', profile.departmentName),
      ('Class teacher of', profile.classTeacherOf.join(', ')),
      // A placeholder address for a Bus Attendant without one is never shown.
      ('Email', profile.hasEmail ? profile.email : null),
      ('Mobile', profile.mobile),
      ('Joined on', formatDate(profile.joiningDate)),
      ('Address', profile.address),
    ];

    return ListView(
      key: const Key('staff-profile'),
      padding: const EdgeInsets.all(16),
      children: [
        for (final (label, value) in rows)
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 6),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                SizedBox(
                  width: 170,
                  child: Text(label, style: TextStyle(color: context.appColors.muted)),
                ),
                Expanded(child: Text(value == null || value.isEmpty ? '-' : value)),
              ],
            ),
          ),
      ],
    );
  }
}

class _Attendance extends ConsumerWidget {
  const _Attendance({required this.staffProfileId});

  final int staffProfileId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    return AsyncValueView<List<StaffAttendanceRecord>>(
      value: ref.watch(staffRecordAttendanceProvider(staffProfileId)),
      onRetry: () => ref.invalidate(staffRecordAttendanceProvider(staffProfileId)),
      isEmpty: (records) => records.isEmpty,
      emptyBuilder: (context) => const Padding(
        padding: EdgeInsets.all(16),
        child: Text('No attendance marked in the last $staffAttendanceDays days.'),
      ),
      data: (context, records) {
        int count(StaffAttendanceStatus status) => records.where((record) => record.status == status).length;

        return ListView(
          key: const Key('staff-attendance'),
          padding: const EdgeInsets.all(16),
          children: [
            Text(
              'Last $staffAttendanceDays days: '
              '${count(StaffAttendanceStatus.present)} present, '
              '${count(StaffAttendanceStatus.halfDay)} half days, '
              '${count(StaffAttendanceStatus.absent)} absent, '
              '${count(StaffAttendanceStatus.leave)} on leave',
              key: const Key('staff-attendance-totals'),
              style: Theme.of(context).textTheme.titleSmall,
            ),
            const SizedBox(height: 8),
            for (final record in records)
              ListTile(
                dense: true,
                contentPadding: EdgeInsets.zero,
                title: Text(formatIsoDate(record.attendanceDate)),
                subtitle: record.checkIn == null
                    ? null
                    : Text(
                        'In ${formatClock(record.checkIn!)}'
                        '${record.checkOut == null ? '' : ' · Out ${formatClock(record.checkOut!)}'}',
                      ),
                trailing: StatusBadge(
                  label: record.status.label,
                  tone: switch (record.status) {
                    StaffAttendanceStatus.present => BadgeTone.success,
                    StaffAttendanceStatus.halfDay => BadgeTone.warning,
                    StaffAttendanceStatus.absent => BadgeTone.danger,
                    StaffAttendanceStatus.leave => BadgeTone.info,
                  },
                ),
              ),
          ],
        );
      },
    );
  }
}

class _Leave extends ConsumerWidget {
  const _Leave({required this.staffProfileId});

  final int staffProfileId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    return AsyncValueView<List<StaffLeave>>(
      value: ref.watch(staffRecordLeaveProvider(staffProfileId)),
      onRetry: () => ref.invalidate(staffRecordLeaveProvider(staffProfileId)),
      isEmpty: (leaves) => leaves.isEmpty,
      emptyBuilder: (context) => const Padding(padding: EdgeInsets.all(16), child: Text('No leave requests yet.')),
      data: (context, leaves) => ListView(
        key: const Key('staff-leave'),
        padding: const EdgeInsets.all(16),
        children: [
          for (final leave in leaves)
            ListTile(
              dense: true,
              contentPadding: EdgeInsets.zero,
              title: Text(
                leave.startDate == leave.endDate
                    ? '${leave.leaveType.label} · ${formatIsoDate(leave.startDate)}'
                    : '${leave.leaveType.label} · ${formatIsoDate(leave.startDate)} to ${formatIsoDate(leave.endDate)}',
              ),
              subtitle: Text(leave.reason, maxLines: 2, overflow: TextOverflow.ellipsis),
              trailing: StatusBadge(
                label: leave.status.label,
                tone: switch (leave.status) {
                  LeaveStatus.approved => BadgeTone.success,
                  LeaveStatus.pending => BadgeTone.warning,
                  LeaveStatus.rejected => BadgeTone.danger,
                  _ => BadgeTone.neutral,
                },
              ),
            ),
        ],
      ),
    );
  }
}

class _Timetable extends ConsumerWidget {
  const _Timetable({required this.userId});

  final int userId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    return AsyncValueView<List<TimetableEntry>>(
      value: ref.watch(staffRecordTimetableProvider(userId)),
      onRetry: () => ref.invalidate(staffRecordTimetableProvider(userId)),
      isEmpty: (entries) => entries.isEmpty,
      emptyBuilder: (context) =>
          const Padding(padding: EdgeInsets.all(16), child: Text('No periods on the timetable.')),
      data: (context, entries) {
        final sorted = [...entries]
          ..sort((a, b) {
            final byDay = a.dayOfWeek.index.compareTo(b.dayOfWeek.index);
            return byDay != 0 ? byDay : a.periodStartTime.compareTo(b.periodStartTime);
          });

        return ListView(
          key: const Key('staff-timetable'),
          padding: const EdgeInsets.all(16),
          children: [
            Text(
              '${entries.length} periods a week',
              key: const Key('staff-timetable-count'),
              style: Theme.of(context).textTheme.titleSmall,
            ),
            const SizedBox(height: 8),
            for (final entry in sorted)
              ListTile(
                dense: true,
                contentPadding: EdgeInsets.zero,
                leading: SizedBox(width: 92, child: Text(entry.dayOfWeek.label)),
                title: Text('${entry.subjectName ?? '-'} · ${entry.classSectionName ?? '-'}'),
                subtitle: Text(
                  '${entry.periodNumber == null ? '' : 'Period ${entry.periodNumber} · '}'
                  '${formatClock(entry.periodStartTime)} - ${formatClock(entry.periodEndTime)}',
                ),
              ),
          ],
        );
      },
    );
  }
}
