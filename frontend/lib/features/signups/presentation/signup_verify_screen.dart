import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../core/errors/failure.dart';
import '../../../core/widgets/password_field.dart';
import '../../auth/presentation/widgets/auth_card.dart';
import '../../auth/presentation/widgets/auth_palette.dart';
import '../../auth/presentation/widgets/brand_panel.dart';
import '../data/models/school_signup.dart';
import '../data/signups_repository.dart';

/// Reached from the sign-up email (docs/multi-tenant.md, "Website sign-up"):
/// confirms the address and chooses the password the School Admin will sign
/// in with. The link works once.
class SignupVerifyScreen extends ConsumerStatefulWidget {
  const SignupVerifyScreen({super.key, required this.token});

  final String token;

  @override
  ConsumerState<SignupVerifyScreen> createState() => _SignupVerifyScreenState();
}

class _SignupVerifyScreenState extends ConsumerState<SignupVerifyScreen> {
  final _formKey = GlobalKey<FormState>();
  final _password = TextEditingController();
  final _confirm = TextEditingController();

  late Future<SignupLink> _link;
  bool _isSubmitting = false;
  String? _error;
  String? _done;

  @override
  void initState() {
    super.initState();
    _link = _load();
  }

  Future<SignupLink> _load() {
    if (widget.token.isEmpty) {
      return Future.error(
        const Failure(
          code: 'SIGNUP_LINK_INVALID',
          message: 'This link has expired or has already been used. Sign up again to be sent a new one.',
        ),
      );
    }
    return ref.read(signupsRepositoryProvider).link(widget.token);
  }

  @override
  void dispose() {
    _password.dispose();
    _confirm.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (_isSubmitting || !_formKey.currentState!.validate()) return;
    setState(() {
      _isSubmitting = true;
      _error = null;
    });
    try {
      final message = await ref.read(signupsRepositoryProvider).confirm(token: widget.token, password: _password.text);
      if (mounted) setState(() => _done = message);
    } on Failure catch (failure) {
      if (mounted) setState(() => _error = failure.validationErrors['password']?.firstOrNull ?? failure.message);
    } finally {
      if (mounted) setState(() => _isSubmitting = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final palette = AuthPalette.of(context);

    return Scaffold(
      backgroundColor: palette.background,
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(20),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 440),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  const Align(alignment: Alignment.centerLeft, child: BrandMark()),
                  const SizedBox(height: 18),
                  AuthCard(
                    child: FutureBuilder<SignupLink>(
                      future: _link,
                      builder: (context, snapshot) {
                        if (snapshot.connectionState != ConnectionState.done) {
                          return const Padding(
                            padding: EdgeInsets.all(24),
                            child: Center(child: CircularProgressIndicator()),
                          );
                        }
                        if (snapshot.hasError) return _invalid(palette, snapshot.error);
                        if (_done != null) return _finished(palette, snapshot.data!, _done!);
                        return _form(palette, snapshot.data!);
                      },
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }

  Widget _invalid(AuthPalette palette, Object? error) {
    final failure = error is Failure ? error : Failure.unknown(error.toString());
    final expired = failure.code == 'SIGNUP_LINK_INVALID';

    return Column(
      key: const Key('signup-link-invalid'),
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(expired ? 'This link no longer works' : 'Could not open this link', style: palette.heading(24)),
        const SizedBox(height: 8),
        Text(failure.message, style: TextStyle(fontSize: 14, height: 1.4, color: palette.muted)),
        const SizedBox(height: 20),
        if (expired)
          FilledButton(
            key: const Key('signup-again'),
            onPressed: () => context.go('/signup'),
            child: const Text('Sign up again'),
          )
        else
          OutlinedButton(
            key: const Key('signup-link-retry'),
            onPressed: () => setState(() => _link = _load()),
            child: const Text('Try again'),
          ),
      ],
    );
  }

  Widget _finished(AuthPalette palette, SignupLink link, String message) {
    return Column(
      key: const Key('signup-confirmed'),
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Icon(Icons.check_circle_outline, size: 40, color: palette.primary),
        const SizedBox(height: 12),
        Text('Thank you, ${link.firstName}', style: palette.heading(26)),
        const SizedBox(height: 8),
        Text(message, style: TextStyle(fontSize: 14, height: 1.4, color: palette.muted)),
      ],
    );
  }

  Widget _form(AuthPalette palette, SignupLink link) {
    return Form(
      key: _formKey,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text('Choose your password', style: palette.heading(26)),
          const SizedBox(height: 6),
          Text(
            'For ${link.schoolName}. You will sign in as ${link.email}.',
            style: TextStyle(fontSize: 14, height: 1.4, color: palette.muted),
          ),
          const SizedBox(height: 20),
          if (_error != null) ...[
            Text(
              _error!,
              key: const Key('signup-verify-error'),
              style: TextStyle(color: palette.danger),
            ),
            const SizedBox(height: 12),
          ],
          PasswordField(controller: _password, label: 'Password', helperText: newPasswordHint),
          const SizedBox(height: 12),
          PasswordField(
            controller: _confirm,
            label: 'Confirm password',
            validator: (value) => value != _password.text ? 'Passwords do not match' : null,
          ),
          const SizedBox(height: 22),
          FilledButton(
            key: const Key('signup-verify-submit'),
            onPressed: _isSubmitting ? null : _submit,
            style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(48)),
            child: _isSubmitting
                ? const SizedBox.square(dimension: 18, child: CircularProgressIndicator(strokeWidth: 2))
                : const Text('Confirm and finish'),
          ),
        ],
      ),
    );
  }
}
