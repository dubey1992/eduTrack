import 'dart:async';

import 'package:edutrack_app/core/errors/failure.dart';
import 'package:edutrack_app/core/network/paginated_response.dart';
import 'package:edutrack_app/features/signups/data/models/school_signup.dart';
import 'package:edutrack_app/features/signups/data/signups_repository.dart';

import 'fake_pagination.dart';

SchoolSignup aSignup({
  int id = 1,
  String schoolName = 'Greenfield Academy',
  SignupStatus status = SignupStatus.awaitingApproval,
  String? rejectionReason,
}) {
  return SchoolSignup(
    id: id,
    schoolName: schoolName,
    firstName: 'Ada',
    lastName: 'Obi',
    email: 'ada@greenfield.test',
    phone: '+234 8012345678',
    address: '1 Test Road',
    city: 'Lagos',
    state: 'Lagos',
    postalCode: '100001',
    country: 'Nigeria',
    currencyCode: 'NGN',
    timezone: 'Africa/Lagos',
    status: status,
    createdAt: DateTime(2026, 12, 22, 9, 30),
    verifiedAt: DateTime(2026, 12, 22, 9, 45),
    rejectionReason: rejectionReason,
  );
}

/// The website sign-up's server, in memory.
class FakeSignupsRepository implements SignupsRepository {
  FakeSignupsRepository({List<SchoolSignup>? signups}) : signups = signups ?? [aSignup()];

  final List<SchoolSignup> signups;

  final submitted = <Map<String, dynamic>>[];
  Failure? failSubmitWith;
  Completer<void>? submitGate;

  /// What the link answers; null means it no longer works.
  SignupLink? linkAnswer = const SignupLink(
    schoolName: 'Greenfield Academy',
    firstName: 'Ada',
    email: 'ada@greenfield.test',
  );
  final linksAsked = <String>[];
  final confirmed = <({String token, String password})>[];
  Failure? failConfirmWith;

  final listAsked = <({String? status, String? search, int page})>[];
  Failure? failListWith;
  final approved = <int>[];
  final rejected = <({int id, String? reason})>[];
  Failure? failApproveWith;

  @override
  Future<String> submit(Map<String, dynamic> payload) async {
    submitted.add(payload);
    await submitGate?.future;
    if (failSubmitWith != null) throw failSubmitWith!;
    return 'We have sent a link to confirm your address and choose a password. '
        'It works for 24 hours.';
  }

  @override
  Future<SignupLink> link(String token) async {
    linksAsked.add(token);
    final answer = linkAnswer;
    if (answer == null) {
      throw const Failure(
        code: 'SIGNUP_LINK_INVALID',
        message: 'This link has expired or has already been used. Sign up again to be sent a new one.',
      );
    }
    return answer;
  }

  @override
  Future<String> confirm({required String token, required String password}) async {
    confirmed.add((token: token, password: password));
    if (failConfirmWith != null) throw failConfirmWith!;
    return 'Your email is confirmed. We will email you as soon as your school is switched on.';
  }

  @override
  Future<PaginatedResponse<SchoolSignup>> list({String? status, String? search, int page = 1, int perPage = 20}) async {
    listAsked.add((status: status, search: search, page: page));
    if (failListWith != null) throw failListWith!;
    final rows = [
      for (final signup in signups)
        if ((status == null || signup.status.apiValue == status) &&
            (search == null || search.isEmpty || signup.schoolName.toLowerCase().contains(search.toLowerCase())))
          signup,
    ];
    return paginateFake(rows, page: page, perPage: perPage);
  }

  @override
  Future<SchoolSignup> approve(int id) async {
    approved.add(id);
    if (failApproveWith != null) throw failApproveWith!;
    return _replace(id, SignupStatus.approved);
  }

  @override
  Future<SchoolSignup> reject(int id, {String? reason}) async {
    rejected.add((id: id, reason: reason));
    return _replace(id, SignupStatus.rejected, reason: reason);
  }

  SchoolSignup _replace(int id, SignupStatus status, {String? reason}) {
    final index = signups.indexWhere((signup) => signup.id == id);
    final updated = aSignup(id: id, schoolName: signups[index].schoolName, status: status, rejectionReason: reason);
    signups[index] = updated;
    return updated;
  }
}
