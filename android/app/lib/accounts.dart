import 'package:flutter/material.dart';

import 'api.dart';
import 'l10n.dart';
import 'storage.dart';

/// Login page (owner 2026-12-07): shown before the main page on the web version, and available on the phone too.
/// "Remember me" keeps the sign-in in this browser until the user signs out; without it the sign-in lasts for this
/// visit only (the server also ends it after 12 hours).
class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key, required this.apiFactory, required this.onSignedIn, this.onUseCode});
  final ApiClient Function(String, String?) apiFactory;
  final Future<void> Function(String server, String token, bool remember) onSignedIn;
  final VoidCallback? onUseCode; // phone only: back to the one-time enrollment code

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final _user = TextEditingController();
  final _pass = TextEditingController();
  bool _remember = true;
  bool _busy = false;
  bool _show = false;
  String? _error;

  Future<void> _submit() async {
    if (_user.text.trim().isEmpty || _pass.text.isEmpty) {
      setState(() => _error = L.t('Enter your username and password.', 'Nhập tên tài khoản và mật khẩu.'));
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final api = widget.apiFactory(defaultServerUrl, null);
      final token = await api.login(
        _user.text.trim(),
        _pass.text,
        remember: _remember,
        deviceName: webMode ? 'Web browser' : 'Android phone',
      );
      await widget.onSignedIn(api.baseUrl, token, _remember);
    } on ApiException catch (e) {
      if (!mounted) return;
      setState(
        () => _error = e.status == 401
            ? L.t('Wrong username or password.', 'Sai tên tài khoản hoặc mật khẩu.')
            : e.status == 429
            ? L.t('Too many attempts. Try again later.', 'Thử quá nhiều lần. Vui lòng thử lại sau.')
            : e.message,
      );
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Auckland Smart Car Finder')),
      body: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 420),
          child: ListView(
            shrinkWrap: true,
            padding: const EdgeInsets.all(20),
            children: [
              Text(L.t('Sign in', 'Đăng nhập'), style: const TextStyle(fontSize: 22, fontWeight: FontWeight.w600)),
              const SizedBox(height: 16),
              TextField(
                key: const Key('login-user'),
                controller: _user,
                autofillHints: const [AutofillHints.username],
                decoration: InputDecoration(
                  labelText: L.t('Username', 'Tên tài khoản'),
                  border: const OutlineInputBorder(),
                ),
              ),
              const SizedBox(height: 12),
              TextField(
                key: const Key('login-pass'),
                controller: _pass,
                obscureText: !_show,
                autofillHints: const [AutofillHints.password],
                onSubmitted: (_) => _busy ? null : _submit(),
                decoration: InputDecoration(
                  labelText: L.t('Password', 'Mật khẩu'),
                  border: const OutlineInputBorder(),
                  suffixIcon: IconButton(
                    icon: Icon(_show ? Icons.visibility_off : Icons.visibility),
                    onPressed: () => setState(() => _show = !_show),
                  ),
                ),
              ),
              CheckboxListTile(
                key: const Key('login-remember'),
                contentPadding: EdgeInsets.zero,
                controlAffinity: ListTileControlAffinity.leading,
                value: _remember,
                onChanged: (v) => setState(() => _remember = v ?? false),
                title: Text(L.t('Remember me', 'Ghi nhớ đăng nhập')),
              ),
              if (_error != null) ...[
                Text(
                  _error!,
                  key: const Key('login-error'),
                  style: TextStyle(color: Theme.of(context).colorScheme.error),
                ),
                const SizedBox(height: 8),
              ],
              FilledButton(
                key: const Key('login-submit'),
                onPressed: _busy ? null : _submit,
                child: Text(_busy ? L.t('Signing in…', 'Đang đăng nhập…') : L.t('Sign in', 'Đăng nhập')),
              ),
              if (widget.onUseCode != null)
                TextButton(
                  key: const Key('use-code'),
                  onPressed: widget.onUseCode,
                  child: Text(L.t('Use a one-time enrollment code instead', 'Dùng mã đăng ký một lần')),
                ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Settings section: the existing accounts and a form to create a new one (owner 2026-12-07).
class AccountsCard extends StatefulWidget {
  const AccountsCard({super.key, required this.api, required this.onUnauthorized, this.onSignOut});
  final ApiClient api;
  final Future<void> Function() onUnauthorized;
  final Future<void> Function()? onSignOut;

  @override
  State<AccountsCard> createState() => _AccountsCardState();
}

class _AccountsCardState extends State<AccountsCard> {
  AccountsInfo? _info;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final i = await widget.api.accounts();
      if (mounted) {
        setState(() {
          _info = i;
          _error = null;
        });
      }
    } on ApiException catch (e) {
      if (e.unauthorized) return widget.onUnauthorized();
      if (mounted) setState(() => _error = e.message);
    }
  }

  Future<void> _create() async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (_) => _NewAccountDialog(api: widget.api),
    );
    if (ok == true) {
      await _load();
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(L.t('Account created.', 'Đã tạo tài khoản.'))));
      }
    }
  }

  String _date(String? iso) {
    final d = iso == null ? null : DateTime.tryParse(iso)?.toLocal();
    if (d == null) return '-';
    String two(int v) => v.toString().padLeft(2, '0');
    return '${d.year}-${two(d.month)}-${two(d.day)} ${two(d.hour)}:${two(d.minute)}';
  }

  @override
  Widget build(BuildContext context) {
    final i = _info;
    return Card(
      key: const Key('accounts-card'),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(L.t('Accounts', 'Tài khoản'), style: const TextStyle(fontWeight: FontWeight.w600)),
            const SizedBox(height: 4),
            Text(
              L.t(
                'Accounts sign in to the web version (and, if you like, the app). Everyone sees the same data.',
                'Tài khoản dùng để đăng nhập bản web (và app nếu muốn). Mọi tài khoản dùng chung một dữ liệu.',
              ),
              style: Theme.of(context).textTheme.bodySmall,
            ),
            const SizedBox(height: 8),
            if (_error != null) Text(_error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
            if (i == null && _error == null) const LinearProgressIndicator(),
            if (i != null && i.accounts.isEmpty)
              Text(L.t('No accounts yet.', 'Chưa có tài khoản nào.'), key: const Key('accounts-empty')),
            if (i != null)
              for (final a in i.accounts)
                ListTile(
                  key: Key('account-${a.username}'),
                  dense: true,
                  contentPadding: EdgeInsets.zero,
                  leading: const Icon(Icons.person_outline),
                  title: Text(a.username + (a.id == i.currentId ? L.t('  (you)', '  (đang dùng)') : '')),
                  subtitle: Text(
                    '${L.t('Created', 'Tạo')}: ${_date(a.createdAt)} · ${L.t('Last sign-in', 'Đăng nhập gần nhất')}: ${_date(a.lastLoginAt)}',
                  ),
                ),
            const SizedBox(height: 8),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                FilledButton.tonalIcon(
                  key: const Key('account-new'),
                  onPressed: _create,
                  icon: const Icon(Icons.person_add_alt_1),
                  label: Text(L.t('New account', 'Tạo tài khoản mới')),
                ),
                if (widget.onSignOut != null)
                  OutlinedButton.icon(
                    key: const Key('sign-out'),
                    onPressed: widget.onSignOut,
                    icon: const Icon(Icons.logout),
                    label: Text(L.t('Sign out', 'Đăng xuất')),
                  ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class _NewAccountDialog extends StatefulWidget {
  const _NewAccountDialog({required this.api});
  final ApiClient api;

  @override
  State<_NewAccountDialog> createState() => _NewAccountDialogState();
}

class _NewAccountDialogState extends State<_NewAccountDialog> {
  final _user = TextEditingController();
  final _pass = TextEditingController();
  final _pass2 = TextEditingController();
  String? _error;
  bool _busy = false;

  Future<void> _save() async {
    final u = _user.text.trim();
    String? err;
    if (!RegExp(r'^[A-Za-z0-9._-]{3,32}$').hasMatch(u)) {
      err = L.t(
        'Username: 3-32 letters, digits, dot, dash or underscore.',
        'Tên tài khoản: 3-32 ký tự gồm chữ không dấu, số, dấu chấm, gạch ngang hoặc gạch dưới.',
      );
    } else if (_pass.text.length < 8) {
      err = L.t('Password: at least 8 characters.', 'Mật khẩu: ít nhất 8 ký tự.');
    } else if (_pass.text != _pass2.text) {
      err = L.t('The passwords do not match.', 'Hai mật khẩu không giống nhau.');
    }
    if (err != null) return setState(() => _error = err);
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await widget.api.createAccount(u, _pass.text);
      if (mounted) Navigator.pop(context, true);
    } on ApiException catch (e) {
      if (mounted) {
        setState(() {
          _busy = false;
          _error = e.message;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: Text(L.t('New account', 'Tạo tài khoản mới')),
    content: SingleChildScrollView(
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          TextField(
            key: const Key('new-user'),
            controller: _user,
            decoration: InputDecoration(labelText: L.t('Username', 'Tên tài khoản')),
          ),
          TextField(
            key: const Key('new-pass'),
            controller: _pass,
            obscureText: true,
            decoration: InputDecoration(labelText: L.t('Password', 'Mật khẩu')),
          ),
          TextField(
            key: const Key('new-pass2'),
            controller: _pass2,
            obscureText: true,
            decoration: InputDecoration(labelText: L.t('Repeat password', 'Nhập lại mật khẩu')),
          ),
          if (_error != null) ...[
            const SizedBox(height: 8),
            Text(
              _error!,
              key: const Key('new-error'),
              style: TextStyle(color: Theme.of(context).colorScheme.error),
            ),
          ],
        ],
      ),
    ),
    actions: [
      TextButton(onPressed: () => Navigator.pop(context, false), child: Text(L.t('Cancel', 'Huỷ'))),
      FilledButton(key: const Key('new-save'), onPressed: _busy ? null : _save, child: Text(L.t('Create', 'Tạo'))),
    ],
  );
}
