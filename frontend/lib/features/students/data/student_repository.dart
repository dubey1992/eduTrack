import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/network/dio_client.dart';
import '../../../core/network/paginated_response.dart';
import 'models/student.dart';
import 'models/student_class_group.dart';
import 'models/student_enrollment.dart';
import 'models/student_performance.dart';
import 'student_api.dart';

final studentRepositoryProvider = Provider<StudentRepository>(
  (ref) => StudentRepository(ref.watch(studentApiProvider)),
);

class StudentRepository {
  StudentRepository(this._api);

  final StudentApi _api;

  Future<List<Student>> list({int? schoolId, int? classSectionId, String? search}) async {
    try {
      final page = await _api.list(schoolId: schoolId, classSectionId: classSectionId, search: search);
      return page.items;
    } on DioException catch (e) {
      throw failureFromDioException(e);
    }
  }

  Future<PaginatedResponse<Student>> listPage({
    int? schoolId,
    int? academicYearId,
    int? classSectionId,
    String? search,
    String? status,
    required int page,
    required int perPage,
  }) async {
    try {
      return await _api.list(
        schoolId: schoolId,
        academicYearId: academicYearId,
        classSectionId: classSectionId,
        search: search,
        status: status,
        page: page,
        perPage: perPage,
      );
    } on DioException catch (e) {
      throw failureFromDioException(e);
    }
  }

  Future<Student> create({
    int? schoolId,
    required int classSectionId,
    required String admissionNumber,
    required String firstName,
    required String lastName,
    String? rollNumber,
    required String guardianName,
    String? guardianMobile,
    String? guardianEmail,
    String? studentMobile,
    String? studentEmail,
    String? gender,
    DateTime? admissionDate,
    String? address,
  }) async {
    try {
      return await _api.create(
        schoolId: schoolId,
        classSectionId: classSectionId,
        admissionNumber: admissionNumber,
        firstName: firstName,
        lastName: lastName,
        rollNumber: rollNumber,
        guardianName: guardianName,
        guardianMobile: guardianMobile,
        guardianEmail: guardianEmail,
        studentMobile: studentMobile,
        studentEmail: studentEmail,
        gender: gender,
        admissionDate: admissionDate,
        address: address,
      );
    } on DioException catch (e) {
      throw failureFromDioException(e);
    }
  }

  Future<Student> get(int studentId) async {
    try {
      return await _api.get(studentId);
    } on DioException catch (e) {
      throw failureFromDioException(e);
    }
  }

  Future<Student> update(
    int studentId, {
    int? classSectionId,
    String? admissionNumber,
    String? firstName,
    String? lastName,
    String? rollNumber,
    String? guardianName,
    String? guardianMobile,
    String? guardianEmail,
    String? studentMobile,
    String? studentEmail,
    String? gender,
    DateTime? admissionDate,
    String? address,
  }) async {
    try {
      return await _api.update(
        studentId,
        classSectionId: classSectionId,
        admissionNumber: admissionNumber,
        firstName: firstName,
        lastName: lastName,
        rollNumber: rollNumber,
        guardianName: guardianName,
        guardianMobile: guardianMobile,
        guardianEmail: guardianEmail,
        studentMobile: studentMobile,
        studentEmail: studentEmail,
        gender: gender,
        admissionDate: admissionDate,
        address: address,
      );
    } on DioException catch (e) {
      throw failureFromDioException(e);
    }
  }

  /// [routeId] null clears the student's transport; otherwise assigns (or
  /// re-assigns) them to that route and stop.
  Future<Student> setTransport(int studentId, {required int? routeId, required int? stopId}) async {
    try {
      if (routeId == null || stopId == null) return await _api.unassignTransport(studentId);
      return await _api.assignTransport(studentId, routeId: routeId, stopId: stopId);
    } on DioException catch (e) {
      throw failureFromDioException(e);
    }
  }

  Future<Student> uploadPhoto(int studentId, {required List<int> bytes, required String fileName}) async {
    try {
      return await _api.uploadPhoto(studentId, bytes: bytes, fileName: fileName);
    } on DioException catch (e) {
      throw failureFromDioException(e);
    }
  }

  Future<Student> removePhoto(int studentId) async {
    try {
      return await _api.removePhoto(studentId);
    } on DioException catch (e) {
      throw failureFromDioException(e);
    }
  }

  Future<Student> setActive(int studentId, bool active) async {
    try {
      return active ? await _api.activate(studentId) : await _api.deactivate(studentId);
    } on DioException catch (e) {
      throw failureFromDioException(e);
    }
  }

  Future<StudentPerformance> performance(int studentId, {int? academicTermId}) async {
    try {
      return await _api.performance(studentId, academicTermId: academicTermId);
    } on DioException catch (e) {
      throw failureFromDioException(e);
    }
  }

  Future<List<int>> progressReport(int studentId, {int? academicTermId}) async {
    try {
      return await _api.progressReport(studentId, academicTermId: academicTermId);
    } on DioException catch (e) {
      throw failureFromDioException(e);
    }
  }

  Future<void> sendProgressReport(int studentId, {int? academicTermId}) async {
    try {
      await _api.sendProgressReport(studentId, academicTermId: academicTermId);
    } on DioException catch (e) {
      throw failureFromDioException(e);
    }
  }

  Future<void> saveRemark(int studentId, {required int academicTermId, required String remark}) async {
    try {
      await _api.saveRemark(studentId, academicTermId: academicTermId, remark: remark);
    } on DioException catch (e) {
      throw failureFromDioException(e);
    }
  }

  Future<List<StudentEnrollment>> enrollments(int studentId) async {
    try {
      return await _api.enrollments(studentId);
    } on DioException catch (e) {
      throw failureFromDioException(e);
    }
  }

  Future<List<StudentClassGroup>> classes({int? schoolId, int? academicYearId}) async {
    try {
      return await _api.classes(schoolId: schoolId, academicYearId: academicYearId);
    } on DioException catch (e) {
      throw failureFromDioException(e);
    }
  }

  Future<int> renumber(int sectionId) async {
    try {
      return await _api.renumber(sectionId);
    } on DioException catch (e) {
      throw failureFromDioException(e);
    }
  }
}
