/// The server's answer about a school address (docs/multi-tenant.md, T1):
/// the address as it would be stored, whether it is free, and why not.
class SubdomainCheck {
  const SubdomainCheck({required this.subdomain, required this.available, this.message, this.portalUrl});

  factory SubdomainCheck.fromJson(Map<String, dynamic> json) {
    return SubdomainCheck(
      subdomain: json['subdomain'] as String,
      available: json['available'] as bool,
      message: json['message'] as String?,
      portalUrl: json['portal_url'] as String?,
    );
  }

  final String subdomain;
  final bool available;
  final String? message;
  final String? portalUrl;
}
