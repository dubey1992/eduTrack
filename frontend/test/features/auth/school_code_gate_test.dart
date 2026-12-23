import 'package:edutrack_app/core/errors/failure.dart';
import 'package:edutrack_app/core/network/dio_client.dart';
import 'package:edutrack_app/core/network/school_address.dart';
import 'package:edutrack_app/core/storage/key_value_store.dart';
import 'package:edutrack_app/core/theme/app_theme.dart';
import 'package:edutrack_app/features/auth/data/school_at_address_repository.dart';
import 'package:edutrack_app/features/auth/presentation/school_code_gate.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/in_memory_key_value_store.dart';

/// The school code the phone apps ask for once (docs/multi-tenant.md, T7).

const riverbend = SchoolAtAddress(
  name: 'Riverbend Demo School',
  subdomain: 'riverbend',
  portalUrl: 'https://riverbend.school365ai.com',
);

class FakeSchoolLookup implements SchoolAtAddressRepository {
  final asked = <String>[];
  Failure? failWith;

  @override
  Future<SchoolAtAddress?> current() async => riverbend;

  @override
  Future<SchoolAtAddress?> lookUp(String code) async {
    asked.add(code);
    if (failWith != null) throw failWith!;
    if (code != 'riverbend') {
      throw const Failure(code: 'SCHOOL_NOT_FOUND', message: 'No school uses that address.');
    }
    return riverbend;
  }
}

Widget wrap({required InMemoryKeyValueStore store, required FakeSchoolLookup lookup, bool asks = true}) {
  return ProviderScope(
    overrides: [
      asksForSchoolCodeProvider.overrideWithValue(asks),
      keyValueStoreProvider.overrideWithValue(store),
      schoolAtAddressRepositoryProvider.overrideWithValue(lookup),
    ],
    child: MaterialApp(
      theme: AppTheme.light(),
      home: const SchoolCodeGate(child: Scaffold(body: Text('The sign-in form'))),
    ),
  );
}

Future<void> enterCode(WidgetTester tester, String code) async {
  await tester.enterText(find.byKey(const Key('school-code-field')), code);
  await tester.tap(find.byKey(const Key('school-code-continue')));
  await tester.pumpAndSettle();
}

void main() {
  group('a typed school code', () {
    test('is the first part of the address, whatever way it is typed', () {
      expect(normaliseSchoolCode('riverbend'), 'riverbend');
      expect(normaliseSchoolCode('  RiverBend '), 'riverbend');
      expect(normaliseSchoolCode('riverbend.school365ai.com'), 'riverbend');
      expect(normaliseSchoolCode('https://riverbend.school365ai.com/#/login'), 'riverbend');
      expect(normaliseSchoolCode('riverbend-demo-school'), 'riverbend-demo-school');
    });

    test('is refused when it cannot be one', () {
      expect(normaliseSchoolCode(''), isNull);
      expect(normaliseSchoolCode('ab'), isNull);
      expect(normaliseSchoolCode('-river'), isNull);
      expect(normaliseSchoolCode('river--bend'), isNull);
      expect(normaliseSchoolCode('river bend'), isNull);
      expect(normaliseSchoolCode('riverbend.example.com'), isNull);
      expect(normaliseSchoolCode('a' * 31), isNull);
    });
  });

  testWidgets('a phone with no code asks which school before the sign-in', (tester) async {
    await tester.pumpWidget(wrap(store: InMemoryKeyValueStore(), lookup: FakeSchoolLookup()));
    await tester.pumpAndSettle();

    expect(find.text('Which school?'), findsOneWidget);
    expect(find.text('The sign-in form'), findsNothing);
  });

  testWidgets('an empty or malformed code is refused without asking the server', (tester) async {
    final lookup = FakeSchoolLookup();
    await tester.pumpWidget(wrap(store: InMemoryKeyValueStore(), lookup: lookup));
    await tester.pumpAndSettle();

    await enterCode(tester, '');
    expect(find.text('Enter your school code.'), findsOneWidget);

    await enterCode(tester, 'a b');
    expect(find.textContaining('3-30 letters, numbers or hyphens'), findsOneWidget);
    expect(lookup.asked, isEmpty);
  });

  testWidgets('a code no school uses says so and keeps nothing', (tester) async {
    final store = InMemoryKeyValueStore();
    await tester.pumpWidget(wrap(store: store, lookup: FakeSchoolLookup()));
    await tester.pumpAndSettle();

    await enterCode(tester, 'nowhere');

    expect(find.text('No school uses this code. Check it with your school office.'), findsOneWidget);
    expect(store.values, isEmpty);
    expect(find.text('The sign-in form'), findsNothing);
  });

  testWidgets('no signal says so, and the code can be tried again', (tester) async {
    final lookup = FakeSchoolLookup()..failWith = Failure.network();
    await tester.pumpWidget(wrap(store: InMemoryKeyValueStore(), lookup: lookup));
    await tester.pumpAndSettle();

    await enterCode(tester, 'riverbend');
    expect(find.text(Failure.network().message), findsOneWidget);

    lookup.failWith = null;
    await enterCode(tester, 'riverbend');
    expect(find.text('The sign-in form'), findsOneWidget);
  });

  testWidgets('a known code is kept and the sign-in opens under the school name', (tester) async {
    final store = InMemoryKeyValueStore();
    final lookup = FakeSchoolLookup();
    await tester.pumpWidget(wrap(store: store, lookup: lookup));
    await tester.pumpAndSettle();

    await enterCode(tester, 'Riverbend.school365ai.com');

    expect(lookup.asked, ['riverbend']);
    expect(store.values[schoolCodeKey], 'riverbend');
    expect(find.text('The sign-in form'), findsOneWidget);
    expect(find.text('School: Riverbend Demo School'), findsOneWidget);
  });

  testWidgets('a saved code goes straight to the sign-in', (tester) async {
    final store = InMemoryKeyValueStore()..values[schoolCodeKey] = 'riverbend';
    await tester.pumpWidget(wrap(store: store, lookup: FakeSchoolLookup()));
    await tester.pumpAndSettle();

    expect(find.text('Which school?'), findsNothing);
    expect(find.text('The sign-in form'), findsOneWidget);
  });

  testWidgets('Change school forgets the code and asks again', (tester) async {
    final store = InMemoryKeyValueStore()..values[schoolCodeKey] = 'riverbend';
    await tester.pumpWidget(wrap(store: store, lookup: FakeSchoolLookup()));
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const Key('school-code-change')));
    await tester.pumpAndSettle();

    expect(store.values, isEmpty);
    expect(find.text('Which school?'), findsOneWidget);
  });

  testWidgets('the web app never asks: its school is its address', (tester) async {
    await tester.pumpWidget(wrap(store: InMemoryKeyValueStore(), lookup: FakeSchoolLookup(), asks: false));
    await tester.pumpAndSettle();

    expect(find.text('The sign-in form'), findsOneWidget);
    expect(find.byKey(const Key('school-code-current')), findsNothing);
  });

  test('every call from the phone names the saved school', () async {
    final store = InMemoryKeyValueStore()..values[schoolCodeKey] = 'riverbend';
    final container = ProviderContainer(
      overrides: [asksForSchoolCodeProvider.overrideWithValue(true), keyValueStoreProvider.overrideWithValue(store)],
    );
    addTearDown(container.dispose);

    await container.read(schoolCodeProvider.future);

    expect(container.read(schoolSubdomainProvider), 'riverbend');
    expect(container.read(dioClientProvider).options.headers[schoolSubdomainHeader], 'riverbend');
  });

  test('a phone told it is at the wrong school is given the right code', () {
    expect(
      wrongSchoolOnPhone({'portal_url': 'https://greenfield.school365ai.com'}),
      'This account belongs to another school. Tap "Change school" and enter the code greenfield.',
    );
    expect(wrongSchoolOnPhone({'portal_url': null}), contains('not for this school'));
  });
}
