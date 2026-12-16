import 'package:edutrack_app/core/errors/failure.dart';
import 'package:edutrack_app/core/network/paginated_response.dart';
import 'package:edutrack_app/features/staff_leave/data/models/leave_status.dart';
import 'package:edutrack_app/features/staff_leave/data/models/leave_taken.dart';
import 'package:edutrack_app/features/staff_leave/data/models/leave_type.dart';
import 'package:edutrack_app/features/staff_leave/data/models/staff_leave.dart';
import 'package:edutrack_app/features/staff_leave/data/models/staff_leave_summary.dart';
import 'package:edutrack_app/features/staff_leave/data/staff_leave_repository.dart';

class FakeStaffLeaveRepository implements StaffLeaveRepository {
  FakeStaffLeaveRepository({
    this.leaves = const [],
    this.summaryData = const StaffLeaveSummary(pending: 0, approvedThisMonth: 0, rejected: 0, onLeaveToday: 0),
    this.failApplyWith,
    this.failReviewWith,
    this.applyResultStatus = LeaveStatus.pending,
  });

  List<StaffLeave> leaves;
  StaffLeaveSummary summaryData;
  Failure? failApplyWith;
  Failure? failReviewWith;

  /// The status `apply()` returns the newly-created leave with - lets a
  /// test simulate a School Admin's auto-approved application (see
  /// StaffLeaveService::apply() on the backend) without a real backend.
  LeaveStatus applyResultStatus;

  Map<String, dynamic>? lastApplyPayload;

  /// The server's WORKED_ON_LEAVE_DAY: thrown by approve() until it is sent
  /// again with `confirm`.
  Failure? refuseUnconfirmedApproveWith;
  int approveCallCount = 0;
  bool? lastApproveConfirmed;

  /// Whether the last list() asked for the requests to decide (7.1).
  bool? lastListToReview;

  /// Whether the last list() asked for the caller's own requests only.
  bool? lastListMine;
  Failure? failListWith;
  int? lastApprovedId;
  int? lastRejectedId;

  /// The date range the last list asked for.
  (String?, String?)? lastListRange;

  /// The status the last list asked for.
  String? lastListStatus;

  @override
  Future<StaffLeave> apply({
    required LeaveType leaveType,
    required String startDate,
    required String endDate,
    required String reason,
  }) async {
    if (failApplyWith != null) throw failApplyWith!;
    lastApplyPayload = {
      'leave_type': leaveType.apiValue,
      'start_date': startDate,
      'end_date': endDate,
      'reason': reason,
    };
    final created = StaffLeave(
      id: leaves.length + 1,
      schoolId: 1,
      staffProfileId: 1,
      employeeId: 'EMP-001',
      staffName: 'Test Staff',
      departmentName: 'Mathematics',
      leaveType: leaveType,
      startDate: startDate,
      endDate: endDate,
      reason: reason,
      status: applyResultStatus,
      appliedByName: 'Test Staff',
      reviewedByName: applyResultStatus == LeaveStatus.pending ? null : 'Test Staff',
      reviewRemarks: applyResultStatus == LeaveStatus.pending
          ? null
          : 'Auto-approved - School Admin is the head of the school.',
    );
    leaves = [...leaves, created];
    return created;
  }

  /// The staff member the last list asked for, if any.
  int? lastListStaffProfileId;

  @override
  Future<PaginatedResponse<StaffLeave>> list({
    int? schoolId,
    int? staffProfileId,
    int? departmentId,
    String? status,
    required int page,
    required int perPage,
    bool mine = false,
    bool toReview = false,
    String? dateFrom,
    String? dateTo,
  }) async {
    lastListMine = mine;
    lastListRange = (dateFrom, dateTo);
    lastListStatus = status;
    lastListToReview = toReview;
    if (failListWith != null) throw failListWith!;
    // As the server: pending only - the fake has no other person to leave out.
    lastListStaffProfileId = staffProfileId;
    final mineOrAll = staffProfileId == null ? leaves : leaves.where((l) => l.staffProfileId == staffProfileId);
    final rows = (toReview ? mineOrAll.where((l) => l.status == LeaveStatus.pending) : mineOrAll).toList();
    return PaginatedResponse(items: rows, currentPage: page, lastPage: 1, total: rows.length, perPage: perPage);
  }

  @override
  Future<StaffLeaveSummary> summary({int? schoolId}) async => summaryData;

  @override
  Future<StaffLeave> approve(int leaveId, {String? remarks, bool confirm = false}) async {
    approveCallCount++;
    lastApproveConfirmed = confirm;
    if (failReviewWith != null) throw failReviewWith!;
    if (refuseUnconfirmedApproveWith != null && !confirm) throw refuseUnconfirmedApproveWith!;
    lastApprovedId = leaveId;
    return _reviewed(leaveId, LeaveStatus.approved, remarks);
  }

  @override
  Future<StaffLeave> reject(int leaveId, {String? remarks}) async {
    if (failReviewWith != null) throw failReviewWith!;
    lastRejectedId = leaveId;
    return _reviewed(leaveId, LeaveStatus.rejected, remarks);
  }

  Failure? failWithdrawWith;
  int? lastWithdrawnId;

  @override
  Future<StaffLeave> withdraw(int leaveId) async {
    if (failWithdrawWith != null) throw failWithdrawWith!;
    lastWithdrawnId = leaveId;
    return _reviewed(leaveId, LeaveStatus.withdrawn, null);
  }

  /// What GET /leaves/mine/taken answers.
  LeaveTaken taken = const LeaveTaken(
    label: '2026-27',
    from: '2026-04-01',
    to: '2027-03-31',
    days: {LeaveType.casual: 2, LeaveType.medical: 0, LeaveType.earned: 0, LeaveType.halfDay: 0.5},
    totalDays: 2.5,
    pendingRequests: 1,
  );
  Failure? failTakenWith;
  int takenCalls = 0;

  @override
  Future<LeaveTaken> takenThisYear() async {
    takenCalls++;
    if (failTakenWith != null) throw failTakenWith!;
    return taken;
  }

  StaffLeave _reviewed(int leaveId, LeaveStatus status, String? remarks) {
    final existing = leaves.firstWhere((l) => l.id == leaveId);
    final updated = StaffLeave(
      id: existing.id,
      schoolId: existing.schoolId,
      staffProfileId: existing.staffProfileId,
      employeeId: existing.employeeId,
      staffName: existing.staffName,
      departmentName: existing.departmentName,
      leaveType: existing.leaveType,
      startDate: existing.startDate,
      endDate: existing.endDate,
      reason: existing.reason,
      status: status,
      appliedByName: existing.appliedByName,
      reviewedByName: 'Reviewer',
      reviewRemarks: remarks,
    );
    leaves = [for (final l in leaves) l.id == leaveId ? updated : l];
    return updated;
  }
}
