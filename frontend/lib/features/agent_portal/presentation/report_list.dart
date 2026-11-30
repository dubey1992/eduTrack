import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/failure.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/utils/file_saver.dart';

/// Hands a downloaded report to the person: the browser's download on the
/// web. Swappable in tests.
typedef ReportSaver = void Function(String fileName, List<int> bytes, String mimeType);

final reportSaverProvider = Provider<ReportSaver>(
  (ref) =>
      (fileName, bytes, mimeType) => saveBytes(fileName: fileName, bytes: bytes, mimeType: mimeType),
);

/// The commission reports (docs/agents.md, AG4 and AG5), in the order the
/// brief lists them.
const commissionReports = [
  (
    kind: 'statement',
    title: 'Commission statement',
    about: 'Everything in one document: by school, every line, payouts.',
  ),
  (
    kind: 'school-wise',
    title: 'School-wise',
    about: 'One row per school: earned, pending, available, requested, paid.',
  ),
  (kind: 'monthly', title: 'Monthly', about: 'Commission by month.'),
  (kind: 'annual', title: 'Annual', about: 'Commission by year.'),
  (kind: 'date-range', title: 'By date', about: 'Every line earned between the dates you choose.'),
  (kind: 'pending', title: 'Pending', about: 'Still in the holding period.'),
  (kind: 'available', title: 'Available', about: 'Past the holding period - yours to request.'),
  (kind: 'requested', title: 'Requested', about: 'In a payout request.'),
  (kind: 'approved', title: 'Approved', about: 'In a payout request that has been approved.'),
  (kind: 'paid', title: 'Paid', about: 'Already paid out to you.'),
  (kind: 'payouts', title: 'Payout history', about: 'Every payout request and what became of it.'),
];

/// Fetches one report: `kind`, as 'pdf' or 'csv'.
typedef ReportFetcher = Future<List<int>> Function(String kind, String format);

/// The list of reports, each with PDF and CSV buttons.
class ReportList extends ConsumerStatefulWidget {
  const ReportList({super.key, required this.fetch, required this.owner});

  final ReportFetcher fetch;

  /// Goes into each file's name: "AG-0001", "all-agents".
  final String owner;

  @override
  ConsumerState<ReportList> createState() => _ReportListState();
}

class _ReportListState extends ConsumerState<ReportList> {
  /// "statement:pdf" while that file is on its way - one at a time.
  String? _busy;

  Future<void> _download(String kind, String format) async {
    if (_busy != null) return;
    setState(() => _busy = '$kind:$format');
    try {
      final bytes = await widget.fetch(kind, format);
      final name = '$kind-${widget.owner}.$format'.toLowerCase();
      ref.read(reportSaverProvider)(name, bytes, format == 'pdf' ? 'application/pdf' : 'text/csv');
      if (mounted) {
        ScaffoldMessenger.maybeOf(context)?.showSnackBar(SnackBar(content: Text('Downloaded $name.')));
      }
    } on Failure catch (failure) {
      debugPrint('A commission report could not be downloaded: ${failure.code}');
      if (mounted) ScaffoldMessenger.maybeOf(context)?.showSnackBar(SnackBar(content: Text(failure.message)));
    } finally {
      if (mounted) setState(() => _busy = null);
    }
  }

  @override
  Widget build(BuildContext context) {
    final muted = context.appColors.muted;

    return Column(
      children: [
        for (final report in commissionReports)
          ListTile(
            key: Key('report-${report.kind}'),
            contentPadding: EdgeInsets.zero,
            title: Text(report.title),
            subtitle: Text(report.about, style: TextStyle(color: muted, fontSize: 12)),
            trailing: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                for (final format in const ['pdf', 'csv'])
                  Padding(
                    padding: const EdgeInsets.only(left: 8),
                    child: OutlinedButton(
                      key: Key('report-${report.kind}-$format'),
                      onPressed: _busy == null ? () => _download(report.kind, format) : null,
                      child: _busy == '${report.kind}:$format'
                          ? const SizedBox(width: 14, height: 14, child: CircularProgressIndicator(strokeWidth: 2))
                          : Text(format.toUpperCase()),
                    ),
                  ),
              ],
            ),
          ),
      ],
    );
  }
}
