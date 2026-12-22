import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../config/env.dart';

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

/// The subdomain the web app was opened at, or null. The phone apps have no
/// address of their own, so always null there.
final schoolSubdomainProvider = Provider<String?>((ref) => kIsWeb ? subdomainOfHost(Uri.base.host) : null);
