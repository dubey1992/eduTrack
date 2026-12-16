import 'package:dio/dio.dart';

import '../../../core/utils/date_format.dart';

import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/network/dio_client.dart';
import '../../../core/network/paginated_response.dart';
import 'models/student.dart';
import 'models/student_class_group.dart';
import 'models/student_enrollment.dart';
import 'models/student_performance.dart';

final studentApiProvider = Provider<StudentApi>((ref) => StudentApi(ref.watch(dioClientProvider)));

class StudentApi {
  StudentApi(this._dio);

  final Dio _dio;

  Future<PaginatedResponse<Student>> list({
    int? schoolId,
    int? academicYearId,
    int? classSectionId,
    String? search,
    String? status,
    int? page,
    int? perPage,
  }) async {
    final response = await _dio.get(
      '/students',
      queryParameters: {
        'school_id': ?schoolId,
        'academic_year_id': ?academicYearId,
        'class_section_id': ?classSectionId,
        'search': ?search,
        'status': ?status,
        'page': ?page,
        'per_page': ?perPage,
      },
    );
    return PaginatedResponse.fromJson(response.data as Map<String, dynamic>, Student.fromJson);
  }

  /// A year's classes and sections in class order, with counts - the
  /// current year's when [academicYearId] is not given.
  Future<List<StudentClassGroup>> classes({int? schoolId, int? academicYearId}) async {
    final response = await _dio.get(
      '/students/classes',
      queryParameters: {'school_id': ?schoolId, 'academic_year_id': ?academicYearId},
    );
    return [
      for (final row in (response.data as Map<String, dynamic>)['data'] as List)
        StudentClassGroup.fromJson(row as Map<String, dynamic>),
    ];
  }

  /// Roll numbers 1, 2, 3 ... in name order; how many students it numbered.
  Future<int> renumber(int sectionId) async {
    final response = await _dio.post('/sections/$sectionId/renumber');
    return (response.data as Map<String, dynamic>)['numbered'] as int;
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
    final response = await _dio.post(
      '/students',
      data: {
        'school_id': schoolId,
        'class_section_id': classSectionId,
        'admission_number': admissionNumber,
        'first_name': firstName,
        'last_name': lastName,
        'roll_number': rollNumber,
        'guardian_name': guardianName,
        'guardian_mobile': guardianMobile,
        'guardian_email': guardianEmail,
        'student_mobile': studentMobile,
        'student_email': studentEmail,
        // male, female or other; null clears it (docs/dashboard.md).
        'gender': gender,
        // Null clears it; the server then uses the day the record was added.
        'admission_date': admissionDate == null ? null : apiDate(admissionDate),
        'address': address,
      },
    );

    return Student.fromJson(response.data as Map<String, dynamic>);
  }

  /// One student, as the record page shows them (docs/navigation-tabs.md, N3).
  Future<Student> get(int studentId) async {
    final response = await _dio.get('/students/$studentId');
    return Student.fromJson(response.data as Map<String, dynamic>);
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
    final response = await _dio.patch(
      '/students/$studentId',
      data: {
        'class_section_id': classSectionId,
        'admission_number': ?admissionNumber,
        'first_name': ?firstName,
        'last_name': ?lastName,
        'roll_number': rollNumber,
        'guardian_name': ?guardianName,
        'guardian_mobile': guardianMobile,
        'guardian_email': guardianEmail,
        'student_mobile': studentMobile,
        'student_email': studentEmail,
        // male, female or other; null clears it (docs/dashboard.md).
        'gender': gender,
        // Null clears it; the server then uses the day the record was added.
        'admission_date': admissionDate == null ? null : apiDate(admissionDate),
        'address': address,
      },
    );

    return Student.fromJson(response.data as Map<String, dynamic>);
  }

  Future<Student> assignTransport(int studentId, {required int routeId, required int stopId}) async {
    final response = await _dio.put(
      '/students/$studentId/transport',
      data: {'route_id': routeId, 'transport_stop_id': stopId},
    );
    return Student.fromJson(response.data as Map<String, dynamic>);
  }

  Future<Student> unassignTransport(int studentId) async {
    final response = await _dio.delete('/students/$studentId/transport');
    return Student.fromJson(response.data as Map<String, dynamic>);
  }

  /// Adds or replaces the student's photo (docs/student-photos.md).
  Future<Student> uploadPhoto(int studentId, {required List<int> bytes, required String fileName}) async {
    final form = FormData.fromMap({'photo': MultipartFile.fromBytes(bytes, filename: fileName)});
    final response = await _dio.post('/students/$studentId/photo', data: form);
    return Student.fromJson(response.data as Map<String, dynamic>);
  }

  Future<Student> removePhoto(int studentId) async {
    final response = await _dio.delete('/students/$studentId/photo');
    return Student.fromJson(response.data as Map<String, dynamic>);
  }

  Future<Student> activate(int studentId) async {
    final response = await _dio.patch('/students/$studentId/activate');
    return Student.fromJson(response.data as Map<String, dynamic>);
  }

  Future<Student> deactivate(int studentId) async {
    final response = await _dio.patch('/students/$studentId/deactivate');
    return Student.fromJson(response.data as Map<String, dynamic>);
  }

  /// A student's year-by-year history. A plain list, not a page: it holds one
  /// row per academic year the school has run.
  /// What this student's marks add up to, one term at a time. Left without
  /// a term, the server picks the one being lived.
  Future<StudentPerformance> performance(int studentId, {int? academicTermId}) async {
    final response = await _dio.get(
      '/students/$studentId/performance',
      queryParameters: {'academic_term_id': ?academicTermId},
    );

    return StudentPerformance.fromJson(response.data as Map<String, dynamic>);
  }

  /// The same figures as a page to print or send home.
  ///
  /// Fetched through the authenticated client rather than by opening a URL:
  /// a token does not belong in a link, and this one would name a child.
  Future<List<int>> progressReport(int studentId, {int? academicTermId}) async {
    final response = await _dio.get<List<int>>(
      '/students/$studentId/progress-report',
      queryParameters: {'academic_term_id': ?academicTermId},
      options: Options(responseType: ResponseType.bytes),
    );

    return response.data ?? const [];
  }

  /// Asks the server to email the report to the student's guardian.
  ///
  /// The rendering and the mail happen on a queue, so this returns as soon
  /// as the message is recorded - the answer is "it is on its way", not
  /// "it has arrived".
  Future<void> sendProgressReport(int studentId, {int? academicTermId}) async {
    await _dio.post<dynamic>('/students/$studentId/progress-report/send', data: {'academic_term_id': ?academicTermId});
  }

  /// Saves the class teacher's remark for a term. Empty text removes it.
  Future<void> saveRemark(int studentId, {required int academicTermId, required String remark}) async {
    await _dio.put<dynamic>(
      '/students/$studentId/remark',
      data: {'academic_term_id': academicTermId, 'remark': remark},
    );
  }

  Future<List<StudentEnrollment>> enrollments(int studentId) async {
    final response = await _dio.get('/students/$studentId/enrollments');

    return [for (final row in response.data as List<dynamic>) StudentEnrollment.fromJson(row as Map<String, dynamic>)];
  }
}
