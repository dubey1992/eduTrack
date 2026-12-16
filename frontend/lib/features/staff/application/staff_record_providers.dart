import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/utils/date_format.dart';
import '../../staff_attendance/data/models/staff_attendance_record.dart';
import '../../staff_attendance/data/staff_attendance_repository.dart';
import '../../staff_leave/data/models/staff_leave.dart';
import '../../staff_leave/data/staff_leave_repository.dart';
import '../../timetable/data/models/timetable_entry.dart';
import '../../timetable/data/timetable_repository.dart';
import '../data/models/staff_profile.dart';
import '../data/staff_repository.dart';

/// One member of staff, for their record page (docs/navigation-tabs.md, N3).
final staffRecordProvider = FutureProvider.autoDispose.family<StaffProfile, int>(
  (ref, staffProfileId) => ref.watch(staffRepositoryProvider).get(staffProfileId),
);

/// How many days back the Attendance tab looks.
const staffAttendanceDays = 90;

/// Their attendance for the last [staffAttendanceDays] days, newest first.
final staffRecordAttendanceProvider = FutureProvider.autoDispose.family<List<StaffAttendanceRecord>, int>((
  ref,
  staffProfileId,
) {
  final from = DateTime.now().subtract(const Duration(days: staffAttendanceDays));
  return ref.watch(staffAttendanceRepositoryProvider).list(staffProfileId: staffProfileId, dateFrom: apiDate(from));
});

/// How many of their leave requests the Leave tab lists, newest first.
const staffLeaveShown = 50;

/// Their leave requests, newest first.
final staffRecordLeaveProvider = FutureProvider.autoDispose.family<List<StaffLeave>, int>((ref, staffProfileId) async {
  final page = await ref
      .watch(staffLeaveRepositoryProvider)
      .list(staffProfileId: staffProfileId, page: 1, perPage: staffLeaveShown);
  return page.items;
});

/// The periods they teach in the week, by the user id the timetable keeps.
final staffRecordTimetableProvider = FutureProvider.autoDispose.family<List<TimetableEntry>, int>(
  (ref, userId) => ref.watch(timetableRepositoryProvider).grid(teacherId: userId),
);
