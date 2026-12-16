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
import '../../attendance/data/models/attendance_record.dart';
import '../../attendance/data/models/attendance_status.dart';
import '../../auth/application/auth_notifier.dart';
import '../../auth/data/models/authenticated_user.dart';
import '../../fees/presentation/widgets/student_statement_view.dart';
import '../../guardians/presentation/guardians_dialog.dart';
import '../application/student_record_providers.dart';
import '../data/models/student.dart';
import 'edit_student_dialog.dart';
import 'student_history_dialog.dart';
import 'student_performance_dialog.dart';

/// The tabs a student's record can have, in order. [key] is the `tab` in
/// the address, so `/students/12?tab=fees` opens on Fees.
enum StudentTab {
  profile('profile', 'Profile'),
  attendance('attendance', 'Attendance'),
  results('results', 'Results'),
  fees('fees', 'Fees'),
  history('history', 'Class History');

  const StudentTab(this.key, this.label);

  final String key;
  final String label;

  /// The tabs [user] may see. Each follows the rule of the screen it comes
  /// from, so the record never shows what the menu would not: Attendance
  /// with the attendance screen, Fees with Student Fees, Results with class
  /// tests. Profile and Class History are open to whoever may see the
  /// student, as on the list. The server checks every one of them again.
  static List<StudentTab> visibleTo(AuthenticatedUser user) {
    bool screen(String path) => AppNav.findByPath(path)?.allows(user) ?? false;

    return [
      profile,
      if (screen('/attendance')) attendance,
      if (user.moduleOn(AppModules.assessments)) results,
      if (screen('/student-fees')) fees,
      history,
    ];
  }
}

/// One student on a page of their own, with a tab for each part of their
/// record (docs/navigation-tabs.md, N3). Every tab reuses what the app
/// already had - the performance and class-history dialogs, the fee
/// statement - so nothing new is decided here.
class StudentRecordScreen extends ConsumerWidget {
  const StudentRecordScreen({super.key, required this.studentId, this.initialTab});

  final int studentId;

  /// A [StudentTab.key], from the address.
  final String? initialTab;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final user = ref.watch(authNotifierProvider).value;
    if (user == null) return const SizedBox.shrink();

    return AsyncValueView<Student>(
      value: ref.watch(studentRecordProvider(studentId)),
      onRetry: () => ref.invalidate(studentRecordProvider(studentId)),
      data: (context, student) {
        final tabs = StudentTab.visibleTo(user);
        final start = tabs.indexWhere((tab) => tab.key == initialTab);

        return DefaultTabController(
          length: tabs.length,
          initialIndex: start < 0 ? 0 : start,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              _Header(student: student, canManage: user.canManage(AppModules.students)),
              TabBar(
                key: const Key('student-record-tabs'),
                isScrollable: true,
                tabAlignment: TabAlignment.start,
                tabs: [for (final tab in tabs) Tab(key: Key('student-tab-${tab.key}'), text: tab.label)],
              ),
              const Divider(height: 1),
              Expanded(
                child: TabBarView(
                  children: [
                    for (final tab in tabs)
                      switch (tab) {
                        StudentTab.profile => _Profile(student: student),
                        StudentTab.attendance => _Attendance(studentId: student.id),
                        StudentTab.results => StudentPerformanceDialog(student: student, embedded: true),
                        StudentTab.fees => StudentStatementView(
                          studentId: student.id,
                          // The matrix decides who takes money; a Super
                          // Admin only reads - as on Student Fees.
                          canManage: user.role != UserRole.superAdmin && user.canManage(AppModules.fees),
                        ),
                        StudentTab.history => StudentHistoryDialog(student: student, embedded: true),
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

/// The student's photo, name and class, with the actions the list offers.
class _Header extends ConsumerWidget {
  const _Header({required this.student, required this.canManage});

  final Student student;
  final bool canManage;

  Future<void> _edit(BuildContext context, WidgetRef ref) async {
    await showDialog<void>(
      context: context,
      builder: (_) => EditStudentDialog(student: student),
    );
    ref.invalidate(studentRecordProvider(student.id));
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final theme = Theme.of(context);
    const tones = {
      StudentStatus.active: BadgeTone.success,
      StudentStatus.inactive: BadgeTone.danger,
      StudentStatus.graduated: BadgeTone.info,
    };

    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 12, 16, 8),
      child: Wrap(
        crossAxisAlignment: WrapCrossAlignment.center,
        spacing: 12,
        runSpacing: 8,
        children: [
          IconButton(
            key: const Key('student-record-back'),
            tooltip: 'All students',
            icon: const Icon(Icons.arrow_back),
            onPressed: () => context.go('/students'),
          ),
          UserAvatar(photoUrl: student.photoUrl, name: student.name, radius: 24),
          Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(student.name, key: const Key('student-record-name'), style: theme.textTheme.titleLarge),
              Text(
                [student.admissionNumber, student.classSectionName ?? 'No class'].join(' · '),
                style: TextStyle(color: context.appColors.muted),
              ),
            ],
          ),
          StatusBadge(label: student.status.label, tone: tones[student.status] ?? BadgeTone.danger),
          if (canManage) ...[
            OutlinedButton.icon(
              key: const Key('student-record-guardians'),
              onPressed: () => showDialog<void>(
                context: context,
                builder: (_) => GuardiansDialog(studentId: student.id, studentName: student.name),
              ),
              icon: const Icon(Icons.family_restroom_outlined, size: 18),
              label: const Text('Guardians'),
            ),
            FilledButton.icon(
              key: const Key('student-record-edit'),
              onPressed: () => _edit(context, ref),
              icon: const Icon(Icons.edit_outlined, size: 18),
              label: const Text('Edit'),
            ),
          ],
        ],
      ),
    );
  }
}

/// Everything the school recorded about the student, transport included.
class _Profile extends StatelessWidget {
  const _Profile({required this.student});

  final Student student;

  @override
  Widget build(BuildContext context) {
    final transport = student.transport;
    final rows = <(String, String?)>[
      ('Admission number', student.admissionNumber),
      ('Roll number', student.rollNumber),
      ('Class', student.classSectionName),
      ('Admitted on', student.admissionDate == null ? null : formatDate(student.admissionDate!)),
      ('Gender', student.gender?.label),
      ('Guardian', student.guardianName),
      ("Guardian's mobile", student.guardianMobile),
      ("Guardian's email", student.guardianEmail),
      ("Student's mobile", student.studentMobile),
      ("Student's email", student.studentEmail),
      ('Address', student.address),
      ('Bus', transport == null ? 'Not on a bus' : '${transport.routeLabel} · ${transport.stopName}'),
    ];

    return ListView(
      key: const Key('student-profile'),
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

/// The student's register marks for the last few months: the totals, then
/// day by day.
class _Attendance extends ConsumerWidget {
  const _Attendance({required this.studentId});

  final int studentId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    return AsyncValueView<List<AttendanceRecord>>(
      value: ref.watch(studentAttendanceProvider(studentId)),
      onRetry: () => ref.invalidate(studentAttendanceProvider(studentId)),
      isEmpty: (records) => records.isEmpty,
      emptyBuilder: (context) => const Padding(
        padding: EdgeInsets.all(16),
        child: Text('No register marks in the last $studentAttendanceDays days.'),
      ),
      data: (context, records) {
        int count(AttendanceStatus status) => records.where((record) => record.status == status).length;

        return ListView(
          key: const Key('student-attendance'),
          padding: const EdgeInsets.all(16),
          children: [
            Text(
              'Last $studentAttendanceDays days: '
              '${count(AttendanceStatus.present)} present, '
              '${count(AttendanceStatus.absent)} absent, '
              '${count(AttendanceStatus.leave)} on leave',
              key: const Key('student-attendance-totals'),
              style: Theme.of(context).textTheme.titleSmall,
            ),
            const SizedBox(height: 8),
            for (final record in records)
              ListTile(
                dense: true,
                contentPadding: EdgeInsets.zero,
                title: Text(formatIsoDate(record.attendanceDate)),
                subtitle: record.remarks == null || record.remarks!.isEmpty ? null : Text(record.remarks!),
                trailing: StatusBadge(
                  label: record.status.label,
                  tone: switch (record.status) {
                    AttendanceStatus.present => BadgeTone.success,
                    AttendanceStatus.absent => BadgeTone.danger,
                    AttendanceStatus.leave => BadgeTone.info,
                  },
                ),
              ),
          ],
        );
      },
    );
  }
}
