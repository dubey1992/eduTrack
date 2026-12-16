import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/utils/date_format.dart';
import '../../attendance/data/attendance_repository.dart';
import '../../attendance/data/models/attendance_record.dart';
import '../data/models/student.dart';
import '../data/student_repository.dart';

/// One student, for their record page (docs/navigation-tabs.md, N3).
final studentRecordProvider = FutureProvider.autoDispose.family<Student, int>(
  (ref, studentId) => ref.watch(studentRepositoryProvider).get(studentId),
);

/// How many days back the Attendance tab looks.
const studentAttendanceDays = 90;

/// The student's register marks for the last [studentAttendanceDays] days,
/// newest first, as the server orders them. The server decides who may read
/// them, exactly as it does for the attendance screen.
final studentAttendanceProvider = FutureProvider.autoDispose.family<List<AttendanceRecord>, int>((ref, studentId) {
  final from = DateTime.now().subtract(const Duration(days: studentAttendanceDays));
  return ref.watch(attendanceRepositoryProvider).list(studentId: studentId, dateFrom: apiDate(from));
});
