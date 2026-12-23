import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../config/env.dart';
import '../storage/key_value_store.dart';

/// The header that tells the API which school's address the web app was
/// opened at, for when the API is on a host of its own (docs/multi-tenant.md,
/// T2). The server checks it; it never widens what an account may see.
const schoolSubdomainHeader = 'X-School-Subdomain';

/// The school's part of [host] - `abc` for `abc.school365ai.com` - or null
/// for the main address and anything that is not one label under
/// [baseDomain]. Reserved labels such as `www` and `app` are passed on: the
/// server, which keeps that list, ignores them.
String? subdomainOfHost(String host, {String baseDomain = Env.tenantBaseDomain}) {
  var name = host.trim().toLowerCase();
  if (name.endsWith('.')) name = name.substring(0, name.length - 1);

  final base = baseDomain.trim().toLowerCase();
  if (base.isEmpty || !name.endsWith('.$base')) return null;

  final label = name.substring(0, name.length - base.length - 1);
  if (label.isEmpty || label.contains('.')) return null;
  return label;
}

/// The school every call is for: on the web, the address the app was opened
/// at; on a phone, the school code the person typed once (T7). Null at the
/// main address, and on a phone before a code is saved.
final schoolSubdomainProvider = Provider<String?>(
  (ref) => kIsWeb ? subdomainOfHost(Uri.base.host) : ref.watch(schoolCodeProvider).value,
);

/// What a person may type as their school code - `riverbend`, `Riverbend `,
/// `riverbend.school365ai.com` or the whole link - made into the code, or
/// null when it cannot be one (docs/multi-tenant.md, T7). Whether a school
/// uses it is the server's to say.
String? normaliseSchoolCode(String input, {String baseDomain = Env.tenantBaseDomain}) {
  var text = input.trim().toLowerCase();
  text = text.replaceFirst(RegExp(r'^[a-z]+://'), '');
  text = text.split(RegExp(r'[/?#]')).first;
  if (text.endsWith('.')) text = text.substring(0, text.length - 1);

  final code = text.contains('.') ? subdomainOfHost(text, baseDomain: baseDomain) : text;
  if (code == null || !_codePattern.hasMatch(code) || code.contains('--')) return null;
  return code;
}

/// 3-30 characters, letters, digits and hyphens, no hyphen at either end -
/// the server's own rule for an address (school/subdomains.py).
final _codePattern = RegExp(r'^[a-z0-9](?:[a-z0-9-]{1,28})[a-z0-9]$');

/// The key the phone keeps its school code under.
const schoolCodeKey = 'school_code';

/// Whether this app asks for a school code before signing in: every phone
/// app, never the web, whose school comes from its address.
final asksForSchoolCodeProvider = Provider<bool>((ref) => !kIsWeb);

/// The school code saved on this phone, or null (docs/multi-tenant.md, T7).
/// Kept until the person changes it - signing out does not forget it.
final schoolCodeProvider = AsyncNotifierProvider<SchoolCodeNotifier, String?>(SchoolCodeNotifier.new);

class SchoolCodeNotifier extends AsyncNotifier<String?> {
  @override
  Future<String?> build() async {
    if (!ref.watch(asksForSchoolCodeProvider)) return null;
    try {
      return await ref.watch(keyValueStoreProvider).read(schoolCodeKey);
    } catch (error, stack) {
      // A phone whose storage cannot be read asks for the code again rather
      // than failing to start.
      debugPrint('Could not read the saved school code: $error\n$stack');
      return null;
    }
  }

  Future<void> save(String code) async {
    await ref.read(keyValueStoreProvider).write(schoolCodeKey, code);
    state = AsyncData(code);
  }

  Future<void> forget() async {
    await ref.read(keyValueStoreProvider).delete(schoolCodeKey);
    state = const AsyncData(null);
  }
}
