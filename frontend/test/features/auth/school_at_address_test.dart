import 'dart:convert';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:edutrack_app/core/errors/failure.dart';
import 'package:edutrack_app/core/network/school_address.dart';
import 'package:edutrack_app/features/auth/data/school_at_address_repository.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

/// Answers every request with one canned response, and counts the asks.
class _CannedAdapter implements HttpClientAdapter {
  _CannedAdapter(this.status, this.body);

  final int status;
  final Map<String, dynamic> body;
  final asked = <RequestOptions>[];

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    asked.add(options);
    return ResponseBody.fromString(
      jsonEncode(body),
      status,
      headers: {
        Headers.contentTypeHeader: [Headers.jsonContentType],
      },
    );
  }

  @override
  void close({bool force = false}) {}
}

SchoolAtAddressRepository _repository(_CannedAdapter adapter) =>
    SchoolAtAddressRepository(Dio(BaseOptions(baseUrl: 'https://api.test/api/v1'))..httpClientAdapter = adapter);

void main() {
  test("reads the school at this address from GET /tenant", () async {
    final adapter = _CannedAdapter(200, {
      'school': {'name': 'Beacon High', 'subdomain': 'beacon', 'portal_url': 'https://beacon.school365ai.com'},
    });

    final school = await _repository(adapter).current();

    expect(adapter.asked.single.path, '/tenant');
    expect(school!.name, 'Beacon High');
    expect(school.subdomain, 'beacon');
    expect(school.portalUrl, 'https://beacon.school365ai.com');
  });

  test('the main address has no school', () async {
    expect(await _repository(_CannedAdapter(200, {'school': null})).current(), isNull);
  });

  test('an address no school uses is a SCHOOL_NOT_FOUND failure', () async {
    final adapter = _CannedAdapter(404, {
      'code': 'SCHOOL_NOT_FOUND',
      'message': 'No school uses nowhere.school365ai.com. Check the address.',
      'details': <String, dynamic>{},
    });

    await expectLater(
      _repository(adapter).current(),
      throwsA(isA<Failure>().having((f) => f.code, 'code', 'SCHOOL_NOT_FOUND')),
    );
  });

  test('without a school address the server is not asked', () async {
    final adapter = _CannedAdapter(200, {'school': null});
    final container = ProviderContainer(
      overrides: [
        schoolSubdomainProvider.overrideWithValue(null),
        schoolAtAddressRepositoryProvider.overrideWithValue(_repository(adapter)),
      ],
    );
    addTearDown(container.dispose);

    expect(await container.read(schoolAtAddressProvider.future), isNull);
    expect(adapter.asked, isEmpty);
  });

  test('with a school address the server is asked', () async {
    final adapter = _CannedAdapter(200, {
      'school': {'name': 'Beacon High', 'subdomain': 'beacon', 'portal_url': 'https://beacon.school365ai.com'},
    });
    final container = ProviderContainer(
      overrides: [
        schoolSubdomainProvider.overrideWithValue('beacon'),
        schoolAtAddressRepositoryProvider.overrideWithValue(_repository(adapter)),
      ],
    );
    addTearDown(container.dispose);

    expect((await container.read(schoolAtAddressProvider.future))!.name, 'Beacon High');
    expect(adapter.asked, hasLength(1));
  });
}
