import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:url_launcher/url_launcher.dart';

import 'api.dart';
import 'cars_tab.dart';
import 'guide_tab.dart';
import 'mysearch_tab.dart';
import 'storage.dart';
import 'widgets.dart';

export 'cars_tab.dart' show LinkLauncher, CarsTab, CarCard;
export 'guide_tab.dart' show GuideTab;
export 'mysearch_tab.dart' show MySearchTab, SearchEditor;

class UrlLauncherLinkLauncher implements LinkLauncher {
  const UrlLauncherLinkLauncher();
  @override
  Future<bool> open(String url) async {
    if (!isSafeListingUrl(url)) return false;
    return launchUrl(Uri.parse(url), mode: LaunchMode.externalApplication);
  }
}

// =================================================================================================
// Enrollment (first start): server address + one-time code -> device token in encrypted storage.
class EnrollScreen extends StatefulWidget {
  const EnrollScreen({super.key, required this.apiFactory, required this.onEnrolled});
  final ApiClient Function(String, String?) apiFactory;
  final Future<void> Function(String server, String token) onEnrolled;

  @override
  State<EnrollScreen> createState() => _EnrollScreenState();
}

class _EnrollScreenState extends State<EnrollScreen> {
  final _server = TextEditingController(text: kDefaultServer);
  final _code = TextEditingController();
  String? _error;
  bool _busy = false;

  Future<void> _submit() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final api = widget.apiFactory(_server.text, null);
      final token = await api.enroll(_code.text.trim(), 'Android phone');
      await widget.onEnrolled(api.baseUrl, token);
    } on ApiException catch (e) {
      setState(() => _error = e.status == 400 ? 'Invalid or expired code.' : e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Auckland Smart Car Finder')),
      body: ListView(
        padding: const EdgeInsets.all(20),
        children: [
          const Text('Connect this phone', style: TextStyle(fontSize: 20, fontWeight: FontWeight.w600)),
          const SizedBox(height: 8),
          const Text(
            'Enter the one-time enrollment code created on your server. '
            'The code works once and expires after 15 minutes.',
          ),
          const SizedBox(height: 16),
          TextField(
            key: const Key('server'),
            controller: _server,
            decoration: const InputDecoration(labelText: 'Server address', border: OutlineInputBorder()),
            keyboardType: TextInputType.url,
          ),
          const SizedBox(height: 12),
          TextField(
            key: const Key('code'),
            controller: _code,
            textCapitalization: TextCapitalization.characters,
            decoration: const InputDecoration(labelText: 'Enrollment code', border: OutlineInputBorder()),
          ),
          if (_error != null) ...[
            const SizedBox(height: 12),
            Text(_error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
          ],
          const SizedBox(height: 16),
          FilledButton(
            key: const Key('connect'),
            onPressed: _busy ? null : _submit,
            child: Text(_busy ? 'Connecting…' : 'Connect'),
          ),
        ],
      ),
    );
  }
}

// =================================================================================================
class HomeShell extends StatefulWidget {
  const HomeShell({
    super.key,
    required this.api,
    required this.launcher,
    required this.onUnauthorized,
    this.animateMarquee = true,
  });
  final ApiClient api;
  final LinkLauncher launcher;
  final Future<void> Function() onUnauthorized;
  final bool animateMarquee;

  @override
  State<HomeShell> createState() => _HomeShellState();
}

const kAuthorLine =
    'Auckland Smart Car Finder  ·  Developed by Johnny_Vu  ·  Verified used cars in Auckland from permitted sources  ·  '
    'Evidence-based matching, no fabricated data  ·  Daily search and email at your chosen time';

class _HomeShellState extends State<HomeShell> {
  int _tab = 0;

  @override
  Widget build(BuildContext context) {
    final pages = [
      CarsTab(api: widget.api, launcher: widget.launcher, onUnauthorized: widget.onUnauthorized),
      MySearchTab(api: widget.api, launcher: widget.launcher, onUnauthorized: widget.onUnauthorized),
      SettingsTab(api: widget.api, onUnauthorized: widget.onUnauthorized),
      HistoryTab(api: widget.api, onUnauthorized: widget.onUnauthorized),
      GuideTab(api: widget.api, onUnauthorized: widget.onUnauthorized),
    ];
    const titles = ['Cars', 'My Car Search', 'Settings', 'History', 'Guide'];
    return Scaffold(
      appBar: AppBar(
        title: Text('Smart Car Finder - ${titles[_tab]}'),
        bottom: PreferredSize(
          preferredSize: const Size.fromHeight(24),
          child: Marquee(text: kAuthorLine, animate: widget.animateMarquee),
        ),
      ),
      body: IndexedStack(index: _tab, children: pages),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _tab,
        labelBehavior: NavigationDestinationLabelBehavior.alwaysShow,
        onDestinationSelected: (i) => setState(() => _tab = i),
        destinations: const [
          NavigationDestination(
            icon: Icon(Icons.directions_car_outlined),
            selectedIcon: Icon(Icons.directions_car),
            label: 'Cars',
          ),
          NavigationDestination(
            icon: Icon(Icons.manage_search_outlined),
            selectedIcon: Icon(Icons.manage_search),
            label: 'My Search',
            key: Key('tab-mysearch'),
          ),
          NavigationDestination(
            icon: Icon(Icons.settings_outlined),
            selectedIcon: Icon(Icons.settings),
            label: 'Settings',
          ),
          NavigationDestination(icon: Icon(Icons.history), label: 'History'),
          NavigationDestination(
            icon: Icon(Icons.menu_book_outlined),
            selectedIcon: Icon(Icons.menu_book),
            label: 'Guide',
            key: Key('tab-guide'),
          ),
        ],
      ),
    );
  }
}

// =================================================================================================
class SettingsTab extends StatefulWidget {
  const SettingsTab({super.key, required this.api, required this.onUnauthorized});
  final ApiClient api;
  final Future<void> Function() onUnauthorized;

  @override
  State<SettingsTab> createState() => _SettingsTabState();
}

class _SettingsTabState extends State<SettingsTab> {
  final _formKey = GlobalKey<FormState>();
  final _price = TextEditingController();
  final List<TextEditingController> _emails = [];
  TimeOfDay _time = const TimeOfDay(hour: 8, minute: 0);
  bool _auto = true;
  bool _loading = true;
  bool _saving = false;
  String? _error;
  String? _next;
  bool _senderConfigured = true;

  @override
  void initState() {
    super.initState();
    _load();
  }

  void _apply(AppSettings s) {
    _price.text = s.maxPriceNzd.toString();
    final p = s.deliveryTime.split(':');
    _time = TimeOfDay(hour: int.parse(p[0]), minute: int.parse(p[1]));
    _auto = s.autoEnabled;
    for (final c in _emails) {
      c.dispose();
    }
    _emails
      ..clear()
      ..addAll(s.recipients.map((e) => TextEditingController(text: e)));
    _next = s.nextUpdateLocal;
    _senderConfigured = s.emailSenderConfigured;
  }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final s = await widget.api.settings();
      if (!mounted) return;
      setState(() {
        _apply(s);
        _error = null;
      });
    } on ApiException catch (e) {
      if (e.unauthorized) return widget.onUnauthorized();
      if (mounted) setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  String get _hhmm => '${_time.hour.toString().padLeft(2, '0')}:${_time.minute.toString().padLeft(2, '0')}';

  Future<void> _pickTime() async {
    final t = await showTimePicker(
      context: context,
      initialTime: _time,
      helpText: 'Daily Update Time (Pacific/Auckland)',
      builder: (ctx, child) =>
          MediaQuery(data: MediaQuery.of(ctx).copyWith(alwaysUse24HourFormat: true), child: child!),
    );
    if (t != null) setState(() => _time = t);
  }

  Future<void> _save() async {
    final emails = _emails.map((c) => c.text.trim()).toList();
    final dup = duplicateEmail(emails);
    if (!_formKey.currentState!.validate() || dup != null) {
      setState(() => _error = dup ?? 'Please fix the highlighted fields.');
      return;
    }
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      final saved = await widget.api.saveSettings(
        AppSettings(
          maxPriceNzd: int.parse(_price.text.trim()),
          deliveryTime: _hhmm,
          autoEnabled: _auto,
          recipients: emails,
        ),
      );
      if (!mounted) return;
      setState(() => _apply(saved));
      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Settings saved')));
    } on ApiException catch (e) {
      if (e.unauthorized) return widget.onUnauthorized();
      if (mounted) setState(() => _error = 'Saving failed: ${e.message}');
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (_loading && _price.text.isEmpty) return const Center(child: CircularProgressIndicator());
    if (_price.text.isEmpty && _error != null) return Center(child: errorBox(context, _error!, _load));
    return Form(
      key: _formKey,
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          TextFormField(
            key: const Key('price'),
            controller: _price,
            keyboardType: TextInputType.number,
            inputFormatters: [FilteringTextInputFormatter.digitsOnly],
            decoration: const InputDecoration(
              labelText: 'Maximum Car Price (NZD)',
              helperText: 'Advertised price; on-road costs are never added',
              border: OutlineInputBorder(),
            ),
            validator: (v) => validatePrice(v ?? ''),
          ),
          const SizedBox(height: 20),
          const Text('Daily Update Time', style: TextStyle(fontWeight: FontWeight.w600)),
          const SizedBox(height: 6),
          OutlinedButton.icon(
            key: const Key('time'),
            onPressed: _pickTime,
            icon: const Icon(Icons.schedule),
            label: Text(_hhmm),
          ),
          const Text('Time Zone: Pacific/Auckland'),
          const SizedBox(height: 20),
          const Text('Email Recipients', style: TextStyle(fontWeight: FontWeight.w600)),
          if (!_senderConfigured)
            const Padding(
              padding: EdgeInsets.only(top: 4),
              child: Text('Note: the email sender is not configured on the server yet.'),
            ),
          const SizedBox(height: 6),
          for (var i = 0; i < _emails.length; i++)
            Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: Row(
                children: [
                  Expanded(
                    child: TextFormField(
                      key: Key('email-$i'),
                      controller: _emails[i],
                      keyboardType: TextInputType.emailAddress,
                      decoration: const InputDecoration(border: OutlineInputBorder(), isDense: true),
                      validator: (v) => validateEmail(v ?? ''),
                    ),
                  ),
                  IconButton(
                    key: Key('remove-$i'),
                    tooltip: 'Remove',
                    icon: const Icon(Icons.close),
                    onPressed: () => setState(() => _emails.removeAt(i).dispose()),
                  ),
                ],
              ),
            ),
          Align(
            alignment: Alignment.centerLeft,
            child: TextButton.icon(
              key: const Key('add-email'),
              onPressed: _emails.length >= 20 ? null : () => setState(() => _emails.add(TextEditingController())),
              icon: const Icon(Icons.add),
              label: const Text('Add Email'),
            ),
          ),
          const SizedBox(height: 12),
          SwitchListTile(
            key: const Key('auto'),
            contentPadding: EdgeInsets.zero,
            title: const Text('Enable Daily Automatic Update and Email'),
            value: _auto,
            onChanged: (v) => setState(() => _auto = v),
          ),
          const SizedBox(height: 12),
          FilledButton(
            key: const Key('save'),
            onPressed: _saving ? null : _save,
            child: Text(_saving ? 'Saving…' : 'Save Settings'),
          ),
          if (_error != null)
            Padding(
              padding: const EdgeInsets.only(top: 12),
              child: Text(
                _error!,
                key: const Key('settings-error'),
                style: TextStyle(color: Theme.of(context).colorScheme.error),
              ),
            ),
          const SizedBox(height: 12),
          Text('Next Scheduled Update: ${_auto ? (_next ?? '-') : 'automatic updates off'}', key: const Key('next')),
        ],
      ),
    );
  }
}

// =================================================================================================
class HistoryTab extends StatefulWidget {
  const HistoryTab({super.key, required this.api, required this.onUnauthorized});
  final ApiClient api;
  final Future<void> Function() onUnauthorized;

  @override
  State<HistoryTab> createState() => _HistoryTabState();
}

class _HistoryTabState extends State<HistoryTab> {
  List<HistoryRun>? _runs;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final r = await widget.api.history();
      if (mounted) {
        setState(() {
          _runs = r;
          _error = null;
        });
      }
    } on ApiException catch (e) {
      if (e.unauthorized) return widget.onUnauthorized();
      if (mounted) setState(() => _error = e.message);
    }
  }

  @override
  Widget build(BuildContext context) {
    final runs = _runs;
    if (runs == null) {
      return _error == null
          ? const Center(child: CircularProgressIndicator())
          : Center(child: errorBox(context, _error!, _load));
    }
    return RefreshIndicator(
      onRefresh: _load,
      child: runs.isEmpty
          ? ListView(
              children: const [Padding(padding: EdgeInsets.all(24), child: Text('No collections yet.'))],
            )
          : ListView.separated(
              itemCount: runs.length,
              separatorBuilder: (_, _) => const Divider(height: 1),
              itemBuilder: (_, i) {
                final r = runs[i];
                return ListTile(
                  title: Text('${r.startedLocal}  ·  ${r.kindLabel}  ·  ${r.status}'),
                  subtitle: Text(
                    [
                      'Collected ${r.collected} · Confirmed ${r.matches} · Potential ${r.potential} · Removed ${r.removed}',
                      if (r.durationS != null)
                        'Took ${formatDuration(Duration(milliseconds: (r.durationS! * 1000).round()))}'
                            '${r.checked != null ? ' · checked ${r.checked}' : ''}${r.changed != null ? ' · changed ${r.changed}' : ''}',
                      'Email: ${r.emailStatus ?? '-'}',
                      if (r.error != null) 'Error: ${r.error}',
                    ].join('\n'),
                  ),
                  isThreeLine: true,
                );
              },
            ),
    );
  }
}
