import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../../../core/network/api_client.dart';
import '../../../../core/theme/theme.dart';

/// Two small forms for the profile screen: set/change the trading PIN and
/// change the account password. Both talk to the backend.

/// Sets or changes the 4 to 6 digit trading PIN. Needs the account password.
Future<void> showTradingPinDialog(BuildContext context) async {
  final done = await showDialog<bool>(
    context: context,
    builder: (_) => const _PinDialog(),
  );
  if (done == true && context.mounted) {
    ScaffoldMessenger.of(context).showSnackBar(
      const SnackBar(content: Text('Trading PIN saved.')),
    );
  }
}

/// Changes the account password. Other devices are signed out.
Future<void> showChangePasswordDialog(BuildContext context) async {
  final done = await showDialog<bool>(
    context: context,
    builder: (_) => const _PasswordDialog(),
  );
  if (done == true && context.mounted) {
    ScaffoldMessenger.of(context).showSnackBar(
      const SnackBar(content: Text('Password changed.')),
    );
  }
}

// ---------------------------------------------------------------------------

InputDecoration _field(String label) => InputDecoration(
      labelText: label,
      labelStyle: const TextStyle(color: AppColors.muted),
      enabledBorder: const OutlineInputBorder(
        borderSide: BorderSide(color: AppColors.border),
      ),
      focusedBorder: const OutlineInputBorder(
        borderSide: BorderSide(color: AppColors.brass),
      ),
    );

AlertDialog _shell({
  required String title,
  required List<Widget> body,
  required String? error,
  required bool busy,
  required VoidCallback onCancel,
  required VoidCallback onSave,
}) {
  return AlertDialog(
    backgroundColor: AppColors.surface,
    shape: RoundedRectangleBorder(
      borderRadius: BorderRadius.circular(18),
      side: const BorderSide(color: AppColors.border),
    ),
    title: Text(
      title,
      style: const TextStyle(color: AppColors.text, fontWeight: FontWeight.w600),
    ),
    content: SingleChildScrollView(
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          ...body,
          if (error != null) ...[
            const SizedBox(height: 12),
            Text(error, style: const TextStyle(color: AppColors.loss, fontSize: 13)),
          ],
        ],
      ),
    ),
    actions: [
      TextButton(
        onPressed: busy ? null : onCancel,
        child: const Text('Cancel', style: TextStyle(color: AppColors.muted)),
      ),
      TextButton(
        onPressed: busy ? null : onSave,
        child: Text(
          busy ? 'Saving...' : 'Save',
          style: const TextStyle(color: AppColors.brass),
        ),
      ),
    ],
  );
}

class _PinDialog extends StatefulWidget {
  const _PinDialog();

  @override
  State<_PinDialog> createState() => _PinDialogState();
}

class _PinDialogState extends State<_PinDialog> {
  final _password = TextEditingController();
  final _pin = TextEditingController();
  final _confirm = TextEditingController();
  bool _busy = false;
  String? _error;

  @override
  void dispose() {
    _password.dispose();
    _pin.dispose();
    _confirm.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    if (_password.text.isEmpty) {
      setState(() => _error = 'Enter your account password.');
      return;
    }
    if (!RegExp(r'^\d{4,6}$').hasMatch(_pin.text)) {
      setState(() => _error = 'The PIN must be 4 to 6 digits.');
      return;
    }
    if (_pin.text != _confirm.text) {
      setState(() => _error = 'The two PINs do not match.');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await ApiClient.instance.post(
        '/auth/pin/',
        body: {'password': _password.text, 'new_pin': _pin.text},
      );
      if (mounted) Navigator.pop(context, true);
    } on ApiException catch (e) {
      if (!mounted) return;
      setState(() {
        _busy = false;
        _error = e.message;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    return _shell(
      title: 'Trading PIN',
      busy: _busy,
      error: _error,
      onCancel: () => Navigator.pop(context, false),
      onSave: _save,
      body: [
        const Text(
          'You enter this PIN to approve every order.',
          style: TextStyle(color: AppColors.muted, height: 1.4),
        ),
        const SizedBox(height: 14),
        TextField(
          controller: _password,
          obscureText: true,
          style: const TextStyle(color: AppColors.text),
          decoration: _field('Account password'),
        ),
        const SizedBox(height: 12),
        TextField(
          controller: _pin,
          obscureText: true,
          keyboardType: TextInputType.number,
          maxLength: 6,
          inputFormatters: [FilteringTextInputFormatter.digitsOnly],
          style: const TextStyle(color: AppColors.text),
          decoration: _field('New PIN (4 to 6 digits)').copyWith(counterText: ''),
        ),
        const SizedBox(height: 12),
        TextField(
          controller: _confirm,
          obscureText: true,
          keyboardType: TextInputType.number,
          maxLength: 6,
          inputFormatters: [FilteringTextInputFormatter.digitsOnly],
          style: const TextStyle(color: AppColors.text),
          decoration: _field('Confirm PIN').copyWith(counterText: ''),
        ),
      ],
    );
  }
}

class _PasswordDialog extends StatefulWidget {
  const _PasswordDialog();

  @override
  State<_PasswordDialog> createState() => _PasswordDialogState();
}

class _PasswordDialogState extends State<_PasswordDialog> {
  final _current = TextEditingController();
  final _next = TextEditingController();
  final _confirm = TextEditingController();
  bool _busy = false;
  String? _error;

  @override
  void dispose() {
    _current.dispose();
    _next.dispose();
    _confirm.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    if (_current.text.isEmpty || _next.text.isEmpty) {
      setState(() => _error = 'Fill in all the fields.');
      return;
    }
    if (_next.text != _confirm.text) {
      setState(() => _error = 'The new passwords do not match.');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final api = ApiClient.instance;
      final json = await api.post(
        '/auth/password/',
        body: {
          'current_password': _current.text,
          'new_password': _next.text,
        },
      ) as Map<String, dynamic>;
      // The server signed out every other session and gave this one new tokens.
      api.tokens.access = json['access'] as String?;
      api.tokens.refresh = json['refresh'] as String?;
      if (mounted) Navigator.pop(context, true);
    } on ApiException catch (e) {
      if (!mounted) return;
      setState(() {
        _busy = false;
        _error = e.message;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    return _shell(
      title: 'Change password',
      busy: _busy,
      error: _error,
      onCancel: () => Navigator.pop(context, false),
      onSave: _save,
      body: [
        TextField(
          controller: _current,
          obscureText: true,
          style: const TextStyle(color: AppColors.text),
          decoration: _field('Current password'),
        ),
        const SizedBox(height: 12),
        TextField(
          controller: _next,
          obscureText: true,
          style: const TextStyle(color: AppColors.text),
          decoration: _field('New password'),
        ),
        const SizedBox(height: 12),
        TextField(
          controller: _confirm,
          obscureText: true,
          style: const TextStyle(color: AppColors.text),
          decoration: _field('Confirm new password'),
        ),
      ],
    );
  }
}
