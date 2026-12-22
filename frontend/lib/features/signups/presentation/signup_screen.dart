import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../core/errors/failure.dart';
import '../../../core/models/currency.dart';
import '../../auth/presentation/widgets/auth_card.dart';
import '../../auth/presentation/widgets/auth_palette.dart';
import '../../auth/presentation/widgets/brand_panel.dart';
import '../../schools/presentation/widgets/timezone_field.dart';
import '../data/signups_repository.dart';

/// A school signing itself up for a free trial (docs/multi-tenant.md,
/// "Website sign-up"). The form keeps the details and emails a link that
/// confirms the address and sets the password; a member of the School365AI
/// team then switches the school on.
class SignupScreen extends ConsumerStatefulWidget {
  const SignupScreen({super.key});

  @override
  ConsumerState<SignupScreen> createState() => _SignupScreenState();
}

class _SignupScreenState extends ConsumerState<SignupScreen> {
  final _formKey = GlobalKey<FormState>();
  final _fields = {
    for (final name in const [
      'school_name',
      'first_name',
      'last_name',
      'email',
      'phone',
      'address',
      'city',
      'state',
      'postal_code',
      'country',
    ])
      name: TextEditingController(),
  };
  String _currencyCode = Currency.common.first.code;
  String _timezone = 'UTC';

  bool _isSubmitting = false;
  String? _sent;
  Map<String, String> _serverErrors = const {};

  @override
  void dispose() {
    for (final controller in _fields.values) {
      controller.dispose();
    }
    super.dispose();
  }

  Future<void> _submit() async {
    if (_isSubmitting) return;
    setState(() => _serverErrors = const {});
    if (!_formKey.currentState!.validate()) return;

    setState(() => _isSubmitting = true);
    try {
      final message = await ref.read(signupsRepositoryProvider).submit({
        for (final entry in _fields.entries) entry.key: entry.value.text.trim(),
        'currency_code': _currencyCode,
        'timezone': _timezone,
      });
      if (mounted) setState(() => _sent = message);
    } on Failure catch (failure) {
      if (!mounted) return;
      final errors = {
        for (final entry in failure.validationErrors.entries)
          if (entry.value.isNotEmpty) entry.key: entry.value.first,
      };
      setState(() => _serverErrors = errors);
      // The field messages say what to fix; anything else is said here.
      if (errors.isEmpty || errors.keys.any((key) => !_fields.containsKey(key))) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(failure.message)));
      } else {
        _formKey.currentState!.validate();
      }
    } finally {
      if (mounted) setState(() => _isSubmitting = false);
    }
  }

  String? _required(String name, String? value, String label) {
    if (_serverErrors[name] != null) return _serverErrors[name];
    if (value == null || value.trim().isEmpty) return '$label is required';
    return null;
  }

  Widget _field(String name, String label, {TextInputType? keyboard, String? Function(String)? check, String? hint}) {
    return TextFormField(
      key: Key('signup-$name'),
      controller: _fields[name],
      keyboardType: keyboard,
      decoration: InputDecoration(labelText: label, helperText: hint, errorMaxLines: 3),
      textInputAction: TextInputAction.next,
      validator: (value) => _required(name, value, label) ?? (check == null ? null : check(value!.trim())),
    );
  }

  @override
  Widget build(BuildContext context) {
    final palette = AuthPalette.of(context);

    return Scaffold(
      backgroundColor: palette.background,
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.fromLTRB(20, 24, 20, 32),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 640),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  const Align(alignment: Alignment.centerLeft, child: BrandMark()),
                  const SizedBox(height: 18),
                  AuthCard(maxWidth: 640, child: _sent == null ? _form(palette) : _done(palette, _sent!)),
                  const SizedBox(height: 14),
                  TextButton(
                    key: const Key('signup-to-login'),
                    onPressed: () => context.go('/login'),
                    child: const Text('Already have an account? Sign in'),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }

  Widget _done(AuthPalette palette, String message) {
    return Column(
      key: const Key('signup-sent'),
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Icon(Icons.mark_email_read_outlined, size: 40, color: palette.primary),
        const SizedBox(height: 12),
        Text('Check your email', style: palette.heading(26)),
        const SizedBox(height: 8),
        Text(message, style: TextStyle(fontSize: 14, height: 1.4, color: palette.muted)),
        const SizedBox(height: 8),
        Text(
          'After that, our team checks the sign-up and switches your school on. We will email you when it is ready.',
          style: TextStyle(fontSize: 14, height: 1.4, color: palette.muted),
        ),
      ],
    );
  }

  Widget _form(AuthPalette palette) {
    const gap = SizedBox(height: 12, width: 12);
    Widget pair(Widget a, Widget b) => LayoutBuilder(
      builder: (context, box) => box.maxWidth < 480
          ? Column(children: [a, gap, b])
          : Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Expanded(child: a),
                gap,
                Expanded(child: b),
              ],
            ),
    );

    return Form(
      key: _formKey,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text('Start a free trial', style: palette.heading(28)),
          const SizedBox(height: 6),
          Text(
            'Tell us about your school. We will email you a link to confirm your address and choose a password.',
            style: TextStyle(fontSize: 14, height: 1.4, color: palette.muted),
          ),
          const SizedBox(height: 20),
          _field('school_name', 'School name'),
          gap,
          pair(_field('first_name', 'Your first name'), _field('last_name', 'Your last name')),
          gap,
          pair(
            _field(
              'email',
              'Email',
              keyboard: TextInputType.emailAddress,
              hint: 'You will sign in with this.',
              check: (value) => RegExp(r'^[^@\s]+@[^@\s]+\.[^@\s]+$').hasMatch(value) ? null : 'Enter a valid email',
            ),
            _field(
              'phone',
              'Phone',
              keyboard: TextInputType.phone,
              hint: 'With the country code, like +91 9876543210.',
            ),
          ),
          gap,
          _field('address', 'School address'),
          gap,
          pair(_field('city', 'City'), _field('state', 'State or region')),
          gap,
          pair(_field('postal_code', 'Postal code'), _field('country', 'Country')),
          gap,
          pair(
            DropdownButtonFormField<String>(
              key: const Key('signup-currency'),
              initialValue: _currencyCode,
              isExpanded: true,
              decoration: InputDecoration(
                labelText: 'Currency',
                errorText: _serverErrors['currency_code'],
                helperText: 'Fees and payments are recorded in it.',
              ),
              items: [
                for (final currency in Currency.common)
                  DropdownMenuItem(value: currency.code, child: Text(currency.label)),
              ],
              onChanged: (value) => setState(() => _currencyCode = value!),
            ),
            TimezoneField(value: _timezone, onChanged: (value) => setState(() => _timezone = value)),
          ),
          if (_serverErrors['timezone'] != null)
            Padding(
              padding: const EdgeInsets.only(top: 6),
              child: Text(_serverErrors['timezone']!, style: TextStyle(color: palette.danger, fontSize: 12)),
            ),
          const SizedBox(height: 22),
          FilledButton(
            key: const Key('signup-submit'),
            onPressed: _isSubmitting ? null : _submit,
            style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(48)),
            child: _isSubmitting
                ? const SizedBox.square(dimension: 18, child: CircularProgressIndicator(strokeWidth: 2))
                : const Text('Email me the link'),
          ),
        ],
      ),
    );
  }
}
