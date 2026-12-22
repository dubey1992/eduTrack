import 'package:edutrack_app/core/network/dio_client.dart';
import 'package:edutrack_app/core/network/school_address.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/fake_auth_token_storage.dart';

void main() {
  group('subdomainOfHost', () {
    test("a school's own address gives its subdomain", () {
      expect(subdomainOfHost('abc.school365ai.com', baseDomain: 'school365ai.com'), 'abc');
    });

    test('case and a trailing dot do not matter', () {
      expect(subdomainOfHost('ABC.School365AI.com.', baseDomain: 'school365ai.com'), 'abc');
    });

    test('the main address has no subdomain', () {
      expect(subdomainOfHost('school365ai.com', baseDomain: 'school365ai.com'), isNull);
    });

    test('two labels deep is not a school address', () {
      expect(subdomainOfHost('a.b.school365ai.com', baseDomain: 'school365ai.com'), isNull);
    });

    test('another domain is not a school address', () {
      expect(subdomainOfHost('abc.example.com', baseDomain: 'school365ai.com'), isNull);
      expect(subdomainOfHost('abcschool365ai.com', baseDomain: 'school365ai.com'), isNull);
    });

    test('an empty host or base domain gives nothing', () {
      expect(subdomainOfHost('', baseDomain: 'school365ai.com'), isNull);
      expect(subdomainOfHost('abc.school365ai.com', baseDomain: ''), isNull);
    });

    test('reserved labels are passed on for the server to ignore', () {
      expect(subdomainOfHost('www.school365ai.com', baseDomain: 'school365ai.com'), 'www');
    });

    test('works under localhost for local testing', () {
      expect(subdomainOfHost('abc.localhost', baseDomain: 'localhost'), 'abc');
    });
  });

  group('the API client', () {
    ProviderContainer container(String? subdomain) {
      final c = ProviderContainer(
        overrides: [
          authTokenStorageProvider.overrideWithValue(FakeAuthTokenStorage()),
          schoolSubdomainProvider.overrideWithValue(subdomain),
        ],
      );
      addTearDown(c.dispose);
      return c;
    }

    test("sends the school's address on every request when there is one", () {
      final dio = container('abc').read(dioClientProvider);
      expect(dio.options.headers[schoolSubdomainHeader], 'abc');
    });

    test('sends no address header at the main address', () {
      final dio = container(null).read(dioClientProvider);
      expect(dio.options.headers.containsKey(schoolSubdomainHeader), isFalse);
    });
  });

  test('outside a browser there is no school address', () {
    final c = ProviderContainer();
    addTearDown(c.dispose);
    expect(c.read(schoolSubdomainProvider), isNull);
  });
}
