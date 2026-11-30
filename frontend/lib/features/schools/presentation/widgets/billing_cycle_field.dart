import 'package:flutter/material.dart';

import '../../data/models/school.dart';

/// How often the school pays its maintenance (docs/agents.md, AG1). "Not
/// set" is a real choice: the cycle is only a label for commission and
/// reports, and never decides what a school can use.
class BillingCycleField extends StatelessWidget {
  const BillingCycleField({super.key, required this.value, required this.onChanged, this.errorText});

  final BillingCycle? value;
  final ValueChanged<BillingCycle?> onChanged;
  final String? errorText;

  @override
  Widget build(BuildContext context) {
    return DropdownButtonFormField<BillingCycle?>(
      key: const Key('school-billing-cycle'),
      initialValue: value,
      isExpanded: true,
      decoration: InputDecoration(
        labelText: 'Billing cycle',
        helperText: 'How often the school pays maintenance. Used for agent commission.',
        errorText: errorText,
      ),
      items: [
        const DropdownMenuItem<BillingCycle?>(value: null, child: Text('Not set')),
        for (final cycle in BillingCycle.values)
          DropdownMenuItem<BillingCycle?>(value: cycle, child: Text(cycle.label)),
      ],
      onChanged: onChanged,
    );
  }
}
