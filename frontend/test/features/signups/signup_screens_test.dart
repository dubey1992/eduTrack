import 'dart:async';

import 'package:edutrack_app/core/errors/failure.dart';
import 'package:edutrack_app/core/theme/app_theme.dart';
import 'package:edutrack_app/features/schools/data/school_repository.dart';
import 'package:edutrack_app/features/signups/data/signups_repository.dart';
import 'package:edutrack_app/features/signups/presentation/signup_screen.dart';
import 'package:edutrack_app/features/signups/presentation/signup_verify_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/fake_school_repository.dart';
import '../../support/fake_signups_repository.dart';

/// The website sign-up's two public pages (docs/multi-tenant.md).
Widget wrap(Widget page, FakeSignupsRepository fake) {
  return ProviderScope(
    overrides: [
      signupsRepositoryProvider.overrideWithValue(fake),
      // The time zone field's list.
      schoolRepositoryProvider.overrideWithValue(FakeSchoolRepository()),
    ],
    child: MaterialApp(theme: AppTheme.light(), home: page),
  );
}

void useDesktop(WidgetTester tester) {
  tester.view.physicalSize = const Size(1400, 1800);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
}

Future<void> fillIn(WidgetTester tester, {String email = 'ada@greenfield.test'}) async {
  final values = {
    'school_name': 'Greenfield Academy',
    'first_name': 'Ada',
    'last_name': 'Obi',
    'email': email,
    'phone': '+234 8012345678',
    'address': '1 Test Road',
    'city': 'Lagos',
    'state': 'Lagos',
    'postal_code': '100001',
    'country': 'Nigeria',
  };
  for (final entry in values.entries) {
    await tester.enterText(find.byKey(Key('signup-${entry.key}')), entry.value);
  }
}

void main() {
  group('the sign-up form', () {
    testWidgets('an empty form says what is missing and sends nothing', (tester) async {
      useDesktop(tester);
      final fake = FakeSignupsRepository();
      await tester.pumpWidget(wrap(const SignupScreen(), fake));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('signup-submit')));
      await tester.pump();

      expect(find.text('School name is required'), findsOneWidget);
      expect(find.text('Email is required'), findsOneWidget);
      expect(find.text('Country is required'), findsOneWidget);
      expect(fake.submitted, isEmpty);
    });

    testWidgets('a malformed email is refused before sending', (tester) async {
      useDesktop(tester);
      final fake = FakeSignupsRepository();
      await tester.pumpWidget(wrap(const SignupScreen(), fake));
      await tester.pumpAndSettle();

      await fillIn(tester, email: 'not-an-email');
      await tester.tap(find.byKey(const Key('signup-submit')));
      await tester.pump();

      expect(find.text('Enter a valid email'), findsOneWidget);
      expect(fake.submitted, isEmpty);
    });

    testWidgets('a filled form is sent once, however often it is tapped, then says to check email', (tester) async {
      useDesktop(tester);
      final gate = Completer<void>();
      final fake = FakeSignupsRepository()..submitGate = gate;
      await tester.pumpWidget(wrap(const SignupScreen(), fake));
      await tester.pumpAndSettle();

      await fillIn(tester);
      await tester.tap(find.byKey(const Key('signup-submit')));
      await tester.pump();
      await tester.tap(find.byKey(const Key('signup-submit')), warnIfMissed: false);
      await tester.pump();
      gate.complete();
      await tester.pumpAndSettle();

      expect(fake.submitted, hasLength(1));
      final sent = fake.submitted.single;
      expect(sent['school_name'], 'Greenfield Academy');
      expect(sent['email'], 'ada@greenfield.test');
      expect(sent['currency_code'], isNotEmpty);
      expect(sent['timezone'], isNotEmpty);
      expect(sent.containsKey('password'), isFalse);
      expect(find.byKey(const Key('signup-sent')), findsOneWidget);
      expect(find.text('Check your email'), findsOneWidget);
    });

    testWidgets("the server's word on a field is shown beside it", (tester) async {
      useDesktop(tester);
      final fake = FakeSignupsRepository()
        ..failSubmitWith = const Failure(
          code: 'VALIDATION_ERROR',
          message: 'Include the country code.',
          details: {
            'errors': {
              'phone': ['Include the country code, like +91 9876543210.'],
            },
          },
        );
      await tester.pumpWidget(wrap(const SignupScreen(), fake));
      await tester.pumpAndSettle();

      await fillIn(tester);
      await tester.tap(find.byKey(const Key('signup-submit')));
      await tester.pumpAndSettle();

      expect(find.text('Include the country code, like +91 9876543210.'), findsOneWidget);
      expect(find.byKey(const Key('signup-sent')), findsNothing);
    });

    testWidgets('a failure with no field says so and keeps the form', (tester) async {
      useDesktop(tester);
      final fake = FakeSignupsRepository()
        ..failSubmitWith = const Failure(code: 'THROTTLED', message: 'Too many tries. Wait a minute and try again.');
      await tester.pumpWidget(wrap(const SignupScreen(), fake));
      await tester.pumpAndSettle();

      await fillIn(tester);
      await tester.tap(find.byKey(const Key('signup-submit')));
      await tester.pumpAndSettle();

      expect(find.text('Too many tries. Wait a minute and try again.'), findsOneWidget);
      expect(find.byKey(const Key('signup-submit')), findsOneWidget);
    });
  });

  group('the emailed link', () {
    testWidgets("it names the school and the address they will sign in with", (tester) async {
      final fake = FakeSignupsRepository();
      await tester.pumpWidget(wrap(const SignupVerifyScreen(token: 'abc'), fake));
      await tester.pumpAndSettle();

      expect(fake.linksAsked, ['abc']);
      expect(find.text('Choose your password'), findsOneWidget);
      expect(find.text('For Greenfield Academy. You will sign in as ada@greenfield.test.'), findsOneWidget);
    });

    testWidgets('a used or expired link says so and offers to sign up again', (tester) async {
      final fake = FakeSignupsRepository()..linkAnswer = null;
      await tester.pumpWidget(wrap(const SignupVerifyScreen(token: 'old'), fake));
      await tester.pumpAndSettle();

      expect(find.text('This link no longer works'), findsOneWidget);
      expect(find.byKey(const Key('signup-again')), findsOneWidget);
      expect(find.text('Choose your password'), findsNothing);
    });

    testWidgets('no token at all is a link that does not work, without asking the server', (tester) async {
      final fake = FakeSignupsRepository();
      await tester.pumpWidget(wrap(const SignupVerifyScreen(token: ''), fake));
      await tester.pumpAndSettle();

      expect(fake.linksAsked, isEmpty);
      expect(find.byKey(const Key('signup-link-invalid')), findsOneWidget);
    });

    testWidgets('passwords that differ are caught before sending', (tester) async {
      final fake = FakeSignupsRepository();
      await tester.pumpWidget(wrap(const SignupVerifyScreen(token: 'abc'), fake));
      await tester.pumpAndSettle();

      await tester.enterText(find.widgetWithText(TextFormField, 'Password'), 'Greenfield1!');
      await tester.enterText(find.widgetWithText(TextFormField, 'Confirm password'), 'Different1!');
      await tester.tap(find.byKey(const Key('signup-verify-submit')));
      await tester.pump();

      expect(find.text('Passwords do not match'), findsOneWidget);
      expect(fake.confirmed, isEmpty);
    });

    testWidgets('a chosen password finishes it and says what happens next', (tester) async {
      final fake = FakeSignupsRepository();
      await tester.pumpWidget(wrap(const SignupVerifyScreen(token: 'abc'), fake));
      await tester.pumpAndSettle();

      await tester.enterText(find.widgetWithText(TextFormField, 'Password'), 'Greenfield1!');
      await tester.enterText(find.widgetWithText(TextFormField, 'Confirm password'), 'Greenfield1!');
      await tester.tap(find.byKey(const Key('signup-verify-submit')));
      await tester.pumpAndSettle();

      expect(fake.confirmed.single, (token: 'abc', password: 'Greenfield1!'));
      expect(find.text('Thank you, Ada'), findsOneWidget);
      expect(find.textContaining('switched on'), findsOneWidget);
    });

    testWidgets("the server's refusal of a password is shown on the form", (tester) async {
      final fake = FakeSignupsRepository()
        ..failConfirmWith = const Failure(
          code: 'VALIDATION_ERROR',
          message: 'The password is too common.',
          details: {
            'errors': {
              'password': ['The password is too common.'],
            },
          },
        );
      await tester.pumpWidget(wrap(const SignupVerifyScreen(token: 'abc'), fake));
      await tester.pumpAndSettle();

      await tester.enterText(find.widgetWithText(TextFormField, 'Password'), 'Password1!');
      await tester.enterText(find.widgetWithText(TextFormField, 'Confirm password'), 'Password1!');
      await tester.tap(find.byKey(const Key('signup-verify-submit')));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('signup-verify-error')), findsOneWidget);
      expect(find.text('The password is too common.'), findsOneWidget);
      expect(find.text('Choose your password'), findsOneWidget);
    });
  });
}
