import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/network/dio_client.dart';
import '../../../core/network/paginated_response.dart';
import 'models/leave_taken.dart';
import 'models/leave_type.dart';
import 'models/staff_leave.dart';
import 'models/staff_leave_summary.dart';

final staffLeaveApiProvider = Provider<StaffLeaveApi>((ref) => StaffLeaveApi(ref.watch(dioClientProvider)));

class StaffLeaveApi {
  StaffLeaveApi(this._dio);

  final Dio _dio;

  Future<StaffLeave> apply({
    required LeaveType leaveType,
    required String startDate,
    required String endDate,
    required String reason,
  }) async {
    final response = await _dio.post(
      '/leaves',
      data: {'leave_type': leaveType.apiValue, 'start_date': startDate, 'end_date': endDate, 'reason': reason},
    );
    return StaffLeave.fromJson(response.data as Map<String, dynamic>);
  }

  Future<PaginatedResponse<StaffLeave>> list({
    int? schoolId,
    int? staffProfileId,
    int? departmentId,
    String? status,
    int? page,
    int? perPage,
    bool mine = false,
    bool toReview = false,
    String? dateFrom,
    String? dateTo,
  }) async {
    final response = await _dio.get(
      '/leaves',
      queryParameters: {
        // The caller's own requests only - the app's "My leave".
        if (mine) 'mine': 1,
        if (toReview) 'to_review': 1,
        'school_id': ?schoolId,
        // One person's requests - their record's Leave tab (N3).
        'staff_profile_id': ?staffProfileId,
        'department_id': ?departmentId,
        'status': ?status,
        'date_from': ?dateFrom,
        'date_to': ?dateTo,
        'page': ?page,
        'per_page': ?perPage,
      },
    );
    return PaginatedResponse.fromJson(response.data as Map<String, dynamic>, StaffLeave.fromJson);
  }

  Future<StaffLeaveSummary> summary({int? schoolId}) async {
    final response = await _dio.get('/leaves/summary', queryParameters: {'school_id': ?schoolId});
    return StaffLeaveSummary.fromJson(response.data as Map<String, dynamic>);
  }

  Future<StaffLeave> approve(int leaveId, {String? remarks, bool confirm = false}) async {
    final response = await _dio.patch(
      '/leaves/$leaveId/approve',
      data: {'remarks': remarks, if (confirm) 'confirm': true},
    );
    return StaffLeave.fromJson(response.data as Map<String, dynamic>);
  }

  Future<StaffLeave> reject(int leaveId, {String? remarks}) async {
    final response = await _dio.patch('/leaves/$leaveId/reject', data: {'remarks': remarks});
    return StaffLeave.fromJson(response.data as Map<String, dynamic>);
  }

  /// The applicant's own pending request, taken back.
  Future<StaffLeave> withdraw(int leaveId) async {
    final response = await _dio.patch('/leaves/$leaveId/withdraw');
    return StaffLeave.fromJson(response.data as Map<String, dynamic>);
  }

  Future<LeaveTaken> takenThisYear() async {
    final response = await _dio.get('/leaves/mine/taken');
    return LeaveTaken.fromJson(response.data as Map<String, dynamic>);
  }
}
