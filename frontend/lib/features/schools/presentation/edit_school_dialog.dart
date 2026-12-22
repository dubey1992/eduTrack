import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/failure.dart';
import '../../../core/models/currency.dart';
import '../../../core/theme/app_colors.dart';
import '../../maps/presentation/location_picker.dart';
import '../../../core/widgets/phone_number_field.dart';
import '../application/school_list_notifier.dart';
import 'widgets/coordinates_fields.dart';
import 'widgets/parent_school_field.dart';
import 'widgets/postal_code_field.dart';
import 'widgets/billing_cycle_field.dart';
import 'widgets/school_category_field.dart';
import 'widgets/subdomain_field.dart';
import 'widgets/timezone_field.dart';
import 'widgets/working_days_field.dart';
import '../data/models/school.dart';
import '../data/models/working_week.dart';

class EditSchoolDialog extends ConsumerStatefulWidget {
  const EditSchoolDialog({super.key, required this.school});

  final School school;

  @override
  ConsumerState<EditSchoolDialog> createState() => _EditSchoolDialogState();
}

class _EditSchoolDialogState extends ConsumerState<EditSchoolDialog> {
  final _formKey = GlobalKey<FormState>();
  late final _nameController = TextEditingController(text: widget.school.name);
  late final _registrationController = TextEditingController(text: widget.school.registrationNumber ?? '');
  late final _subdomainController = TextEditingController(text: widget.school.subdomain ?? '');
  late final _emailController = TextEditingController(text: widget.school.email);
  late final _phoneController = TextEditingController(text: widget.school.phone);
  late final _addressController = TextEditingController(text: widget.school.address);
  late final _cityController = TextEditingController(text: widget.school.city);
  late final _stateController = TextEditingController(text: widget.school.state);
  late final _countryController = TextEditingController(text: widget.school.country);
  late final _postalCodeController = TextEditingController(text: widget.school.postalCode);
  late final _latitudeController = TextEditingController(text: widget.school.latitude ?? '');
  late final _longitudeController = TextEditingController(text: widget.school.longitude ?? '');
  late String _currencyCode = widget.school.currencyCode;
  late String _timezone = widget.school.timezone;
  late WorkingWeek _workingDays = widget.school.workingDays;
  late int? _parentSchoolId = widget.school.parentSchoolId;
  late SchoolCategory _category = widget.school.category;
  late BillingCycle? _billingCycle = widget.school.billingCycle;
  late DateTime? _trialEndsOn = widget.school.trialEndsOn == null ? null : DateTime.parse(widget.school.trialEndsOn!);

  bool _isSubmitting = false;
  String? _errorMessage;
  Map<String, List<String>> _fieldErrors = const {};

  @override
  void dispose() {
    _nameController.dispose();
    _registrationController.dispose();
    _subdomainController.dispose();
    _emailController.dispose();
    _phoneController.dispose();
    _addressController.dispose();
    _cityController.dispose();
    _stateController.dispose();
    _countryController.dispose();
    _postalCodeController.dispose();
    _latitudeController.dispose();
    _longitudeController.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (_isSubmitting || !_formKey.currentState!.validate()) return;

    setState(() {
      _isSubmitting = true;
      _errorMessage = null;
      _fieldErrors = const {};
    });

    try {
      await ref
          .read(schoolPageNotifierProvider.notifier)
          .updateSchool(
            widget.school,
            name: _nameController.text.trim(),
            registrationNumber: _registrationController.text.trim().isEmpty
                ? null
                : _registrationController.text.trim(),
            email: _emailController.text.trim(),
            phone: _phoneController.text.trim(),
            address: _addressController.text.trim(),
            city: _cityController.text.trim(),
            state: _stateController.text.trim(),
            country: _countryController.text.trim(),
            postalCode: _postalCodeController.text.trim(),
            currencyCode: _currencyCode,
            timezone: _timezone,
            workingDays: _workingDays,
            // Only sent when it actually changed, so a plain edit never
            // pulls a branch out of its group by accident.
            changeParent: _parentSchoolId != widget.school.parentSchoolId,
            parentSchoolId: _parentSchoolId,
            latitude: _latitudeController.text.trim(),
            longitude: _longitudeController.text.trim(),
            category: _category,
            trialEndsOn: _trialEndsOn,
            setBillingCycle: true,
            billingCycle: _billingCycle,
            // Left out for a branch. Empty only for a branch leaving its
            // group, which the server then gives an address of its own.
            subdomain: _parentSchoolId != null ? null : _subdomainController.text.trim().toLowerCase(),
          );
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('School updated.')));
        Navigator.of(context).pop();
      }
    } catch (error) {
      final failure = error is Failure ? error : Failure.unknown(error.toString());
      if (mounted) {
        setState(() {
          _errorMessage = failure.message;
          _fieldErrors = failure.validationErrors;
        });
      }
    } finally {
      if (mounted) setState(() => _isSubmitting = false);
    }
  }

  String? _required(String? value, String label) =>
      (value == null || value.trim().isEmpty) ? '$label is required' : null;

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: Text('Edit ${widget.school.name}'),
      content: SizedBox(
        width: 480,
        child: SingleChildScrollView(
          child: Form(
            key: _formKey,
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                if (_errorMessage != null) ...[
                  Text(_errorMessage!, style: TextStyle(color: context.appColors.danger)),
                  const SizedBox(height: 12),
                ],
                TextFormField(
                  controller: _nameController,
                  decoration: const InputDecoration(labelText: 'School name'),
                  validator: (v) => _required(v, 'School name'),
                ),
                const SizedBox(height: 10),
                if (_parentSchoolId == null)
                  SubdomainField(
                    controller: _subdomainController,
                    schoolId: widget.school.id,
                    required: (widget.school.subdomain ?? '').isNotEmpty,
                    errorText: _fieldErrors['subdomain']?.first,
                  )
                else
                  const BranchAddressNote(),
                const SizedBox(height: 10),
                SchoolCategoryField(
                  category: _category,
                  trialEndsOn: _trialEndsOn,
                  onCategoryChanged: (value) => setState(() => _category = value),
                  onTrialEndsOnChanged: (value) => setState(() => _trialEndsOn = value),
                  categoryError: _fieldErrors['category']?.first,
                  trialEndsOnError: _fieldErrors['trial_ends_on']?.first,
                ),
                const SizedBox(height: 10),
                BillingCycleField(
                  value: _billingCycle,
                  onChanged: (value) => setState(() => _billingCycle = value),
                  errorText: _fieldErrors['billing_cycle']?.first,
                ),
                const SizedBox(height: 10),
                TextFormField(
                  controller: _registrationController,
                  decoration: const InputDecoration(labelText: 'Registration number (optional)'),
                ),
                const SizedBox(height: 10),
                TextFormField(
                  controller: _emailController,
                  keyboardType: TextInputType.emailAddress,
                  decoration: const InputDecoration(labelText: 'Email'),
                  validator: (v) => (v == null || !v.contains('@')) ? 'Enter a valid email' : null,
                ),
                const SizedBox(height: 10),
                PhoneNumberField(controller: _phoneController, label: 'Phone', required: true),
                const SizedBox(height: 10),
                TextFormField(
                  controller: _addressController,
                  decoration: const InputDecoration(labelText: 'Address'),
                  validator: (v) => _required(v, 'Address'),
                ),
                const SizedBox(height: 10),
                // Country and postal code first: a postal code fills in the
                // city, state and map pin below it (docs/maps.md), and the
                // country tells it which country's codes to look in.
                Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Expanded(
                      child: TextFormField(
                        controller: _countryController,
                        decoration: const InputDecoration(labelText: 'Country'),
                        validator: (v) => _required(v, 'Country'),
                      ),
                    ),
                    const SizedBox(width: 10),
                    Expanded(
                      child: PostalCodeField(
                        postalCode: _postalCodeController,
                        city: _cityController,
                        state: _stateController,
                        country: _countryController,
                        latitude: _latitudeController,
                        longitude: _longitudeController,
                        validator: (v) => _required(v, 'Postal code'),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 10),
                Row(
                  children: [
                    Expanded(
                      child: TextFormField(
                        controller: _cityController,
                        decoration: const InputDecoration(labelText: 'City'),
                        validator: (v) => _required(v, 'City'),
                      ),
                    ),
                    const SizedBox(width: 10),
                    Expanded(
                      child: TextFormField(
                        controller: _stateController,
                        decoration: const InputDecoration(labelText: 'State'),
                        validator: (v) => _required(v, 'State'),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 10),
                DropdownButtonFormField<String>(
                  initialValue: _currencyCode,
                  isExpanded: true,
                  decoration: const InputDecoration(labelText: 'Currency'),
                  items: [
                    for (final currency in Currency.common)
                      DropdownMenuItem(value: currency.code, child: Text(currency.label)),
                  ],
                  onChanged: (value) => setState(() => _currencyCode = value!),
                ),
                const SizedBox(height: 10),
                TimezoneField(value: _timezone, onChanged: (value) => setState(() => _timezone = value)),
                const SizedBox(height: 16),
                WorkingDaysField(value: _workingDays, onChanged: (value) => setState(() => _workingDays = value)),
                const SizedBox(height: 12),
                ParentSchoolField(
                  value: _parentSchoolId,
                  editing: widget.school,
                  onChanged: (value) => setState(() => _parentSchoolId = value),
                ),
                const SizedBox(height: 10),
                // The map fills the boxes in; the boxes are still what the
                // form sends, and still work with no map at all.
                LocationPicker(
                  latitude: _latitudeController,
                  longitude: _longitudeController,
                  child: CoordinatesFields(latitude: _latitudeController, longitude: _longitudeController),
                ),
              ],
            ),
          ),
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('Cancel')),
        FilledButton(
          onPressed: _isSubmitting ? null : _submit,
          child: _isSubmitting
              ? const SizedBox(
                  width: 16,
                  height: 16,
                  child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white),
                )
              : const Text('Save'),
        ),
      ],
    );
  }
}
