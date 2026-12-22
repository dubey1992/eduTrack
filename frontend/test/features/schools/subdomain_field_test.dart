import 'package:edutrack_app/core/errors/failure.dart';
import 'package:edutrack_app/core/theme/app_theme.dart';
import 'package:edutrack_app/features/maps/data/places_repository.dart';
import 'package:edutrack_app/features/schools/data/models/school.dart';
import 'package:edutrack_app/features/schools/data/school_repository.dart';
import 'package:edutrack_app/features/schools/presentation/add_school_dialog.dart';
import 'package:edutrack_app/features/schools/presentation/edit_school_dialog.dart';
import 'package:edutrack_app/features/schools/presentation/widgets/subdomain_field.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/fake_map.dart';
import '../../support/fake_places_repository.dart';
import '../../support/fake_school_repository.dart';

/// A school's own address on the school form (docs/multi-tenant.md, T1).

const _school = School(
  id: 7,
  name: 'Bright Future School',
  registrationNumber: null,
  email: 'admin@brightfuture.edu',
  phone: '+91 9876543210',
  address: '45 Park Avenue',
  city: 'Pune',
  state: 'Maharashtra',
  country: 'India',
  postalCode: '411001',
  currencyCode: 'INR',
  timezone: 'UTC',
  logoUrl: null,
  status: SchoolStatus.active,
  subdomain: 'bright-future',
  portalUrl: 'https://bright-future.school365ai.com',
);

const _group = School(
  id: 3,
  name: 'Mary Group',
  registrationNumber: null,
  email: 'office@mary.edu',
  phone: '+91 9876543211',
  address: '1 Road',
  city: 'Pune',
  state: 'Maharashtra',
  country: 'India',
  postalCode: '411001',
  currencyCode: 'INR',
  timezone: 'UTC',
  logoUrl: null,
  status: SchoolStatus.active,
  branchCount: 1,
  subdomain: 'mary-group',
);

const _branch = School(
  id: 8,
  name: 'Mary North',
  parentSchoolId: 3,
  parentSchoolName: 'Mary Group',
  registrationNumber: null,
  email: 'north@mary.edu',
  phone: '+91 9876543212',
  address: '2 Road',
  city: 'Pune',
  state: 'Maharashtra',
  country: 'India',
  postalCode: '411001',
  currencyCode: 'INR',
  timezone: 'UTC',
  logoUrl: null,
  status: SchoolStatus.active,
);

Widget _host(FakeSchoolRepository fake, Widget Function() dialog) {
  return ProviderScope(
    overrides: [
      schoolRepositoryProvider.overrideWithValue(fake),
      ...mapIsUnavailable(),
      placesRepositoryProvider.overrideWithValue(FakePlacesRepository()),
    ],
    child: MaterialApp(
      theme: AppTheme.light(),
      home: Scaffold(
        body: Builder(
          builder: (context) => ElevatedButton(
            onPressed: () => showDialog(context: context, builder: (_) => dialog()),
            child: const Text('Open'),
          ),
        ),
      ),
    ),
  );
}

Future<void> _open(WidgetTester tester) async {
  tester.view.physicalSize = const Size(1400, 2600);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
  await tester.tap(find.text('Open'));
  await tester.pumpAndSettle();
}

/// Past the field's pause, and the answer drawn.
Future<void> _afterThePause(WidgetTester tester) async {
  await tester.pump(const Duration(milliseconds: 650));
  await tester.pumpAndSettle();
}

final _address = find.byKey(const Key('school-subdomain'));

String _addressText(WidgetTester tester) => tester.widget<TextFormField>(_address).controller!.text;

Future<void> _fillTheRest(WidgetTester tester) async {
  await tester.tap(find.byKey(const Key('school-category')));
  await tester.pumpAndSettle();
  await tester.tap(find.text('Live').last);
  await tester.pumpAndSettle();
  await tester.enterText(find.widgetWithText(TextFormField, 'Email'), 'admin@brightfuture.edu');
  await tester.enterText(find.widgetWithText(TextFormField, 'Phone'), '9876543210');
  await tester.enterText(find.widgetWithText(TextFormField, 'Address'), '45 Park Avenue');
  await tester.enterText(find.widgetWithText(TextFormField, 'City'), 'Pune');
  await tester.enterText(find.widgetWithText(TextFormField, 'State'), 'Maharashtra');
  await tester.enterText(find.widgetWithText(TextFormField, 'Country'), 'India');
  await tester.enterText(find.widgetWithText(TextFormField, 'Postal code'), '411001');
  await tester.tap(find.byKey(const Key('school-create-admin')));
  await tester.pumpAndSettle();
}

void main() {
  group('subdomainProblem', () {
    test('a good address, in any case, has none', () {
      expect(subdomainProblem('bright-future-2'), isNull);
      expect(subdomainProblem('  Bright-Future  '), isNull);
    });

    test('blank is fine unless the school already has one', () {
      expect(subdomainProblem(''), isNull);
      expect(subdomainProblem('   ', required: true), contains('cannot be left empty'));
    });

    test('length, characters, the ends and double hyphens', () {
      expect(subdomainProblem('ab'), contains('3 to 30'));
      expect(subdomainProblem('a' * 31), contains('3 to 30'));
      expect(subdomainProblem('a' * 30), isNull);
      for (final bad in ['bright_future', 'bright.future', 'bright future', '-bright', 'bright-', 'brïght']) {
        expect(subdomainProblem(bad), contains('lower-case letters'), reason: bad);
      }
      expect(subdomainProblem('xn--bright'), contains('two hyphens'));
    });
  });

  group('Add School', () {
    testWidgets('fills the address from the name, and sends it', (tester) async {
      final fake = FakeSchoolRepository();
      await tester.pumpWidget(_host(fake, () => const AddSchoolDialog()));
      await _open(tester);

      expect(find.text("Left blank, it is made from the school's name."), findsOneWidget);
      await tester.enterText(find.widgetWithText(TextFormField, 'School name'), "St. Mary's School");
      await _afterThePause(tester);

      expect(_addressText(tester), 'st-marys-school');
      expect(find.textContaining('Made from the name: st-marys-school.school365ai.com'), findsOneWidget);

      await _fillTheRest(tester);
      await tester.tap(find.text('Create'));
      await tester.pumpAndSettle();

      expect(fake.lastCreateSubdomain, 'st-marys-school');
    });

    testWidgets('a suggestion skips an address another school has', (tester) async {
      final fake = FakeSchoolRepository()..takenSubdomains = {'greenfield'};
      await tester.pumpWidget(_host(fake, () => const AddSchoolDialog()));
      await _open(tester);

      await tester.enterText(find.widgetWithText(TextFormField, 'School name'), 'Greenfield');
      await _afterThePause(tester);

      expect(_addressText(tester), 'greenfield-2');
    });

    testWidgets('an address typed by hand is never replaced by the name', (tester) async {
      final fake = FakeSchoolRepository();
      await tester.pumpWidget(_host(fake, () => const AddSchoolDialog()));
      await _open(tester);

      await tester.enterText(_address, 'brightway');
      await _afterThePause(tester);
      await tester.enterText(find.widgetWithText(TextFormField, 'School name'), 'Bright Future School');
      await _afterThePause(tester);

      expect(_addressText(tester), 'brightway');
      expect(find.text('brightway.school365ai.com is free.'), findsOneWidget);
    });

    testWidgets('a taken address says so under the box', (tester) async {
      final fake = FakeSchoolRepository()..takenSubdomains = {'taken'};
      await tester.pumpWidget(_host(fake, () => const AddSchoolDialog()));
      await _open(tester);

      await tester.enterText(_address, 'taken');
      await _afterThePause(tester);

      expect(find.text('"taken.school365ai.com" is already used by another school.'), findsOneWidget);
    });

    testWidgets('a check that fails says it will be checked on save, and blocks nothing', (tester) async {
      final fake = FakeSchoolRepository()
        ..failCheckWith = const Failure(code: 'NETWORK_ERROR', message: 'No connection.');
      await tester.pumpWidget(_host(fake, () => const AddSchoolDialog()));
      await _open(tester);

      await tester.enterText(_address, 'brightway');
      await _afterThePause(tester);

      expect(find.textContaining("Couldn't check this address right now"), findsOneWidget);
    });

    testWidgets('a badly shaped address stops the save with the reason', (tester) async {
      final fake = FakeSchoolRepository();
      await tester.pumpWidget(_host(fake, () => const AddSchoolDialog()));
      await _open(tester);

      await tester.enterText(find.widgetWithText(TextFormField, 'School name'), 'Bright Future School');
      await _afterThePause(tester);
      await tester.enterText(_address, 'bright_future');
      await _fillTheRest(tester);
      await tester.tap(find.text('Create'));
      await tester.pumpAndSettle();

      expect(find.textContaining('Use only lower-case letters'), findsOneWidget);
      expect(fake.lastCreateCategory, isNull, reason: 'nothing was sent');
      // A shape the field already refuses is not asked about.
      expect(fake.subdomainChecks.where((check) => check.$1 == 'bright_future'), isEmpty);
    });

    testWidgets('fixing a refused address clears the message and checks the new one', (tester) async {
      final fake = FakeSchoolRepository();
      await tester.pumpWidget(_host(fake, () => const AddSchoolDialog()));
      await _open(tester);

      await tester.enterText(_address, 'Bright_Way');
      await tester.tap(find.text('Create'));
      await tester.pumpAndSettle();
      expect(find.textContaining('Use only lower-case letters'), findsOneWidget);

      await tester.enterText(_address, 'bright-way');
      await _afterThePause(tester);

      expect(find.textContaining('Use only lower-case letters'), findsNothing);
      expect(find.text('bright-way.school365ai.com is free.'), findsOneWidget);
    });

    testWidgets("shows the server's refusal beside the field", (tester) async {
      final fake = FakeSchoolRepository(
        failCreateWith: const Failure(
          code: 'VALIDATION_ERROR',
          message: 'The given data was invalid.',
          details: {
            'errors': {
              'subdomain': ['"www" is kept for School365AI itself. Choose another.'],
            },
          },
        ),
      );
      await tester.pumpWidget(_host(fake, () => const AddSchoolDialog()));
      await _open(tester);

      await tester.enterText(find.widgetWithText(TextFormField, 'School name'), 'Bright Future School');
      await _fillTheRest(tester);
      await tester.enterText(_address, 'www');
      await tester.tap(find.text('Create'));
      await tester.pumpAndSettle();

      expect(find.text('"www" is kept for School365AI itself. Choose another.'), findsWidgets);
      expect(find.byType(AddSchoolDialog), findsOneWidget);
    });

    testWidgets('a branch has no address box, and sends none', (tester) async {
      final fake = FakeSchoolRepository(schools: [_group]);
      await tester.pumpWidget(_host(fake, () => const AddSchoolDialog()));
      await _open(tester);

      await tester.tap(find.byType(DropdownButtonFormField<int?>));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Branch of Mary Group').last);
      await tester.pumpAndSettle();

      expect(_address, findsNothing);
      expect(find.byKey(const Key('school-subdomain-branch-note')), findsOneWidget);
    });
  });

  group('Edit School', () {
    testWidgets("shows the school's address, and does not check it just for opening", (tester) async {
      final fake = FakeSchoolRepository(schools: [_school]);
      await tester.pumpWidget(_host(fake, () => const EditSchoolDialog(school: _school)));
      await _open(tester);
      await _afterThePause(tester);

      expect(_addressText(tester), 'bright-future');
      expect(find.text('School address'), findsOneWidget);
      expect(fake.subdomainChecks, isEmpty);
    });

    testWidgets('renaming the school does not change its address', (tester) async {
      final fake = FakeSchoolRepository(schools: [_school]);
      await tester.pumpWidget(_host(fake, () => const EditSchoolDialog(school: _school)));
      await _open(tester);

      await tester.enterText(find.widgetWithText(TextFormField, 'School name'), 'Brighter Future School');
      await _afterThePause(tester);

      expect(_addressText(tester), 'bright-future');
      expect(fake.subdomainChecks, isEmpty);
    });

    testWidgets('a new address is checked against this school and saved', (tester) async {
      final fake = FakeSchoolRepository(schools: [_school]);
      await tester.pumpWidget(_host(fake, () => const EditSchoolDialog(school: _school)));
      await _open(tester);

      await tester.enterText(_address, 'Brightway');
      await _afterThePause(tester);

      expect(fake.subdomainChecks.last, ('brightway', null, 7));
      await tester.tap(find.text('Save'));
      await tester.pumpAndSettle();

      expect(fake.lastUpdateSubdomain, 'brightway');
      expect(find.text('School updated.'), findsOneWidget);
    });

    testWidgets('the address cannot be emptied', (tester) async {
      final fake = FakeSchoolRepository(schools: [_school]);
      await tester.pumpWidget(_host(fake, () => const EditSchoolDialog(school: _school)));
      await _open(tester);

      await tester.enterText(_address, '');
      await tester.tap(find.text('Save'));
      await tester.pumpAndSettle();

      expect(find.textContaining('cannot be left empty'), findsOneWidget);
      expect(fake.lastUpdateSubdomain, isNull, reason: 'nothing was sent');
    });

    testWidgets('a branch shows where its address is, and sends none', (tester) async {
      final fake = FakeSchoolRepository(schools: [_group, _branch]);
      await tester.pumpWidget(_host(fake, () => const EditSchoolDialog(school: _branch)));
      await _open(tester);

      expect(_address, findsNothing);
      expect(find.byKey(const Key('school-subdomain-branch-note')), findsOneWidget);

      await tester.tap(find.text('Save'));
      await tester.pumpAndSettle();

      expect(fake.lastUpdateSubdomain, isNull);
    });
  });
}
