import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:url_launcher/url_launcher.dart';

import 'api.dart';
import 'storage.dart';

abstract class LinkLauncher {
  Future<bool> open(String url);
}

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
  const HomeShell({super.key, required this.api, required this.launcher, required this.onUnauthorized});
  final ApiClient api;
  final LinkLauncher launcher;
  final Future<void> Function() onUnauthorized;

  @override
  State<HomeShell> createState() => _HomeShellState();
}

class _HomeShellState extends State<HomeShell> {
  int _tab = 0;

  @override
  Widget build(BuildContext context) {
    final pages = [
      CarsTab(api: widget.api, launcher: widget.launcher, onUnauthorized: widget.onUnauthorized),
      SettingsTab(api: widget.api, onUnauthorized: widget.onUnauthorized),
      HistoryTab(api: widget.api, onUnauthorized: widget.onUnauthorized),
      AboutTab(api: widget.api, onUnauthorized: widget.onUnauthorized),
    ];
    const titles = ['Cars', 'Settings', 'History', 'Giới thiệu'];
    return Scaffold(
      appBar: AppBar(title: Text('Smart Car Finder - ${titles[_tab]}')),
      body: IndexedStack(index: _tab, children: pages),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _tab,
        onDestinationSelected: (i) => setState(() => _tab = i),
        destinations: const [
          NavigationDestination(
            icon: Icon(Icons.directions_car_outlined),
            selectedIcon: Icon(Icons.directions_car),
            label: 'Cars',
          ),
          NavigationDestination(
            icon: Icon(Icons.settings_outlined),
            selectedIcon: Icon(Icons.settings),
            label: 'Settings',
          ),
          NavigationDestination(icon: Icon(Icons.history), label: 'History'),
          NavigationDestination(
            icon: Icon(Icons.info_outline),
            selectedIcon: Icon(Icons.info),
            label: 'Giới thiệu',
            key: Key('tab-about'),
          ),
        ],
      ),
    );
  }
}

Widget _errorBox(BuildContext context, String msg, VoidCallback retry) => Padding(
  padding: const EdgeInsets.all(24),
  child: Column(
    mainAxisSize: MainAxisSize.min,
    children: [
      Icon(Icons.cloud_off, size: 40, color: Theme.of(context).colorScheme.error),
      const SizedBox(height: 8),
      Text(msg, textAlign: TextAlign.center),
      const SizedBox(height: 8),
      OutlinedButton(onPressed: retry, child: const Text('Try again')),
    ],
  ),
);

// =================================================================================================
class CarsTab extends StatefulWidget {
  const CarsTab({
    super.key,
    required this.api,
    required this.launcher,
    required this.onUnauthorized,
    this.pollInterval = const Duration(seconds: 3),
  });
  final ApiClient api;
  final LinkLauncher launcher;
  final Future<void> Function() onUnauthorized;
  final Duration pollInterval;

  @override
  State<CarsTab> createState() => _CarsTabState();
}

class _CarsTabState extends State<CarsTab> {
  CarsResponse? _data;
  String? _error;
  bool _loading = true;
  RefreshJob? _job;
  Timer? _poll;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _poll?.cancel();
    super.dispose();
  }

  Future<void> _guard(Future<void> Function() f) async {
    try {
      await f();
    } on ApiException catch (e) {
      if (e.unauthorized) {
        await widget.onUnauthorized();
        return;
      }
      if (mounted) setState(() => _error = e.message);
    }
  }

  Future<void> _load() async {
    setState(() => _loading = true);
    await _guard(() async {
      final d = await widget.api.cars();
      if (!mounted) return;
      setState(() {
        _data = d;
        _error = null;
        if (d.refresh != null && !d.refresh!.finished) _startPolling(d.refresh!);
      });
    });
    if (mounted) setState(() => _loading = false);
  }

  void _startPolling(RefreshJob job) {
    _job = job;
    _poll?.cancel();
    _poll = Timer.periodic(
      widget.pollInterval,
      (_) => _guard(() async {
        final j = await widget.api.refreshStatus(job.jobId);
        if (!mounted) return;
        setState(() => _job = j);
        if (j.finished) {
          _poll?.cancel();
          await _load();
        }
      }),
    );
  }

  Future<void> _refreshNow() async {
    await _guard(() async {
      final j = await widget.api.refresh();
      if (!mounted) return;
      setState(() => _error = null);
      _startPolling(j);
    });
  }

  Future<void> _open(Car c) async {
    final ok = await widget.launcher.open(c.url);
    if (!ok && mounted) {
      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Could not open the listing link.')));
    }
  }

  String _statusText() {
    final j = _job;
    if (j != null && !j.finished) return 'Refreshing: ${j.progress ?? j.status}';
    if (j != null && j.status == 'failed') return 'Last refresh failed${j.error != null ? ': ${j.error}' : ''}';
    if (j != null && j.status == 'partial') return 'Last refresh finished with partial source coverage';
    if (_data?.lastRunStatus == 'failed') {
      return 'Last collection failed${_data?.lastRunError != null ? ': ${_data!.lastRunError}' : ''}';
    }
    return 'Up to date';
  }

  @override
  Widget build(BuildContext context) {
    final d = _data;
    final refreshing = _job != null && !_job!.finished;
    final header = Card(
      margin: const EdgeInsets.fromLTRB(12, 12, 12, 4),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              '${d?.cars.length ?? 0} confirmed · ${d?.potential.length ?? 0} potential',
              key: const Key('count'),
              style: Theme.of(context).textTheme.titleMedium,
            ),
            const SizedBox(height: 4),
            Text('Last check: ${d?.lastSuccessLocal ?? 'never'}', key: const Key('last-check')),
            Text('Last full search: ${d?.lastFullSearchLocal ?? 'never'}', key: const Key('last-full-search')),
            Text(
              'Next scheduled update: ${d == null ? '-' : (d.autoEnabled ? (d.nextUpdateLocal ?? '-') : 'automatic updates off')}',
            ),
            Text('Status: ${_statusText()}', key: const Key('status')),
            const SizedBox(height: 8),
            FilledButton.icon(
              key: const Key('refresh'),
              onPressed: refreshing ? null : _refreshNow,
              icon: refreshing
                  ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2))
                  : const Icon(Icons.refresh),
              label: Text(refreshing ? 'Refreshing…' : 'Refresh Now'),
            ),
            const SizedBox(height: 4),
            Text(
              'Refresh Now re-checks the cars shown here (about a minute). '
              'The full search of every listing runs automatically each morning.',
              key: const Key('refresh-hint'),
              style: Theme.of(context).textTheme.bodySmall,
            ),
          ],
        ),
      ),
    );
    Widget body;
    if (_loading && d == null) {
      body = const Center(
        child: Padding(padding: EdgeInsets.all(32), child: CircularProgressIndicator()),
      );
    } else if (d == null) {
      body = _errorBox(context, _error ?? 'Unable to load vehicles.', _load);
    } else if (d.cars.isEmpty && d.potential.isEmpty) {
      body = const Padding(
        padding: EdgeInsets.all(24),
        child: Text(
          'No matching vehicles right now. Only listings verified as currently advertised are shown.',
          textAlign: TextAlign.center,
        ),
      );
    } else {
      body = Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          _sectionTitle('Confirmed Matches', 'All mandatory requirements verified', key: const Key('confirmed-title')),
          if (d.cars.isEmpty)
            const Padding(padding: EdgeInsets.fromLTRB(16, 0, 16, 8), child: Text('No confirmed matches right now.')),
          for (final c in d.cars) _carCard(c),
          if (d.potential.isNotEmpty) ...[
            _sectionTitle(
              'Closest Potential Matches',
              d.potentialTotal > d.potential.length
                  ? 'The ${d.potential.length} closest of ${d.potentialTotal} — not fully verified; check the marked items with the seller'
                  : 'Not fully verified — check the items marked below with the seller',
              key: const Key('potential-title'),
            ),
            for (final c in d.potential) _carCard(c),
          ],
        ],
      );
    }
    return RefreshIndicator(
      onRefresh: _load,
      child: ListView(
        children: [
          header,
          if (_error != null && d != null)
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
              child: Text(
                'Could not update: $_error. Showing the last loaded list.',
                style: TextStyle(color: Theme.of(context).colorScheme.error),
              ),
            ),
          body,
        ],
      ),
    );
  }

  Widget _sectionTitle(String title, String subtitle, {Key? key}) => Padding(
    key: key,
    padding: const EdgeInsets.fromLTRB(16, 12, 16, 4),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(title, style: Theme.of(context).textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w700)),
        Text(subtitle, style: Theme.of(context).textTheme.bodySmall),
      ],
    ),
  );

  Widget _carCard(Car c) => Card(
    key: Key('car-${c.id}'),
    margin: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
    child: Padding(
      padding: const EdgeInsets.all(12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(c.name, style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w600)),
          const SizedBox(height: 4),
          Text('Year: ${c.year ?? 'unknown'}'),
          Text('Odometer: ${formatKm(c.odometerKm)}'),
          Text('Fuel: ${c.fuel ?? 'unknown'}'),
          Text('Price: ${formatCarPrice(c)}'),
          if (c.uncertainties.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 6),
              child: Row(
                key: Key('uncertain-${c.id}'),
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Icon(Icons.help_outline, size: 16, color: Theme.of(context).colorScheme.tertiary),
                  const SizedBox(width: 4),
                  Expanded(
                    child: Text(
                      'Not yet verified: ${c.uncertainties.join(', ')}',
                      style: Theme.of(context).textTheme.bodySmall,
                    ),
                  ),
                ],
              ),
            ),
          Align(
            alignment: Alignment.centerRight,
            child: TextButton.icon(
              key: Key('view-${c.id}'),
              onPressed: () => _open(c),
              icon: const Icon(Icons.open_in_new),
              label: const Text('View Listing'),
            ),
          ),
        ],
      ),
    ),
  );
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
    if (_price.text.isEmpty && _error != null) return Center(child: _errorBox(context, _error!, _load));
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
              helperText: 'Includes mandatory on-road costs',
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
          : Center(child: _errorBox(context, _error!, _load));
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
                  title: Text('${r.startedLocal}  ·  ${r.kind == 'quick' ? 'Quick check' : (r.kind == 'manual' ? 'Manual full search' : 'Daily')}  ·  ${r.status}'),
                  subtitle: Text(
                    [
                      'Collected ${r.collected} · Confirmed ${r.matches} · Potential ${r.potential} · Removed ${r.removed}',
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

// =================================================================================================
// About tab (owner request: Vietnamese explanation of what the app does, its sources and its rules).
const _sourceInfoVi = <String, String>{
  'twocheapcars':
      'Đại lý xe nhập từ Nhật (xe "Japanese import"). Ứng dụng đọc danh sách xe công khai trên website '
      'và trang chi tiết của từng xe.',
  'hyundainz':
      'Trang xe cũ chính thức của Hyundai New Zealand, chỉ lấy xe SUV của 4 đại lý Hyundai ở Auckland: '
      'North Harbour Hyundai, Winger Hyundai Greenlane, Winger West Auckland và Winger Pukekohe.',
  'andrewsimms':
      'Nhóm đại lý Andrew Simms (Kia và nhiều hãng khác) ở Newmarket, Botany và Manukau. '
      'Giá ở đây thường là giá lăn bánh (đã gồm phí lăn bánh) và có số VIN.',
};

const _unavailableReasonVi = <String, String>{
  'trademe':
      'không có cách lấy dữ liệu hợp lệ: API của Trade Me không dành cho mục đích cá nhân và website cấm '
      'thu thập tự động. Bạn có thể tự gửi link xe Trade Me để ứng dụng ghi nhận, nhưng ứng dụng không tự đọc Trade Me.',
};

String formatLocalTime(String? iso) {
  if (iso == null) return 'chưa có';
  final d = DateTime.tryParse(iso)?.toLocal();
  if (d == null) return iso;
  String two(int v) => v.toString().padLeft(2, '0');
  return '${two(d.day)}/${two(d.month)}/${d.year} ${two(d.hour)}:${two(d.minute)}';
}

class AboutTab extends StatefulWidget {
  const AboutTab({super.key, required this.api, required this.onUnauthorized});
  final ApiClient api;
  final Future<void> Function() onUnauthorized;

  @override
  State<AboutTab> createState() => _AboutTabState();
}

class _AboutTabState extends State<AboutTab> {
  AboutInfo? _info;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final r = await widget.api.about();
      if (mounted) {
        setState(() {
          _info = r;
          _error = null;
        });
      }
    } on ApiException catch (e) {
      if (e.unauthorized) return widget.onUnauthorized();
      if (mounted) setState(() => _error = e.message);
    }
  }

  Widget _h(String s) => Padding(
    padding: const EdgeInsets.fromLTRB(16, 16, 16, 6),
    child: Text(s, style: Theme.of(context).textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w700)),
  );
  Widget _p(String s) => Padding(padding: const EdgeInsets.fromLTRB(16, 2, 16, 6), child: Text(s));
  Widget _b(String s) => Padding(
    padding: const EdgeInsets.fromLTRB(20, 2, 16, 4),
    child: Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const Text('•  '),
        Expanded(child: Text(s)),
      ],
    ),
  );

  @override
  Widget build(BuildContext context) {
    final i = _info;
    if (i == null) {
      return _error == null
          ? const Center(child: CircularProgressIndicator())
          : Center(child: _errorBox(context, _error!, _load));
    }
    final price = i.maxPriceNzd == null ? 'mức bạn đặt trong Settings' : formatNzd(i.maxPriceNzd);
    final time = i.deliveryTime ?? '08:00';
    final working = i.sources.where((s) => s.working).toList();
    final unavailable = i.sources.where((s) => !s.working).toList();
    return RefreshIndicator(
      onRefresh: _load,
      child: ListView(
        key: const Key('about'),
        padding: const EdgeInsets.only(bottom: 24),
        children: [
          _h('Ứng dụng này làm gì?'),
          _p(
            'Mỗi ngày, ứng dụng tự động tìm các xe SUV đã qua sử dụng đang được rao bán ở Auckland, kiểm tra xem '
            'quảng cáo còn đang bán không, rồi chỉ giữ lại những xe đáp ứng điều kiện của bạn. Ứng dụng không mua bán '
            'xe và không tự liên hệ người bán.',
          ),
          _p(
            'Mỗi sáng, trước giờ gửi email, ứng dụng tìm lại toàn bộ xe trên các website (mất khoảng 25–30 phút vì '
            'chỉ đọc 1 trang mỗi 3 giây). Nút Refresh Now chỉ kiểm tra lại các xe đang hiện trong ứng dụng (khoảng 1 '
            'phút): xe còn bán không, giá và thông tin có đổi không; nếu một xe đã bán, xe kế tiếp cũng được kiểm tra. '
            'Nếu lần tìm toàn bộ gần nhất đã quá ${i.verifiedWithinHours.round()} giờ, Refresh Now sẽ tìm lại toàn bộ.',
          ),
          _h('Dữ liệu lấy từ đâu?'),
          _p('Hiện ứng dụng đọc ${working.length} nguồn:'),
          for (final s in working) ...[
            Padding(
              key: Key('source-${s.id}'),
              padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
              child: Text(
                '${s.name} — ${Uri.tryParse(s.baseUrl)?.host ?? s.baseUrl}',
                style: const TextStyle(fontWeight: FontWeight.w600),
              ),
            ),
            _p(_sourceInfoVi[s.id] ?? 'Nguồn công khai được phép đọc.'),
            _p(
              'Lần đọc thành công gần nhất: ${formatLocalTime(s.lastSuccessAt)}'
              '${s.lastListingCount == null ? '' : ' · ${s.lastListingCount} xe được kiểm tra'}',
            ),
          ],
          _p(
            'Cách lấy dữ liệu: chỉ đọc những trang công khai mà website cho phép (theo robots.txt và điều khoản của '
            'website), chậm rãi khoảng 1 trang mỗi 3 giây. Ứng dụng không vượt qua CAPTCHA, không đăng nhập thay bạn '
            'và không dùng dịch vụ trả phí.',
          ),
          if (unavailable.isNotEmpty) ...[
            _p('Các nguồn đã kiểm tra nhưng KHÔNG được phép hoặc không thể dùng:'),
            for (final s in unavailable)
              _b(
                '${s.name}: ${_unavailableReasonVi[s.id] ?? 'điều khoản của website cấm lấy dữ liệu tự động, hoặc cần xin phép trước.'}',
              ),
          ],
          _p('Vì vậy ứng dụng không bao quát toàn bộ thị trường xe ở Auckland.'),
          _h('Xe được chọn theo điều kiện nào?'),
          _b('Xe đang được bán ở Auckland.'),
          _b('Là xe SUV hoặc crossover.'),
          _b('Đời ${i.minYear} trở về sau.'),
          _b('Giá lăn bánh (giá xe + phí lăn bánh bắt buộc) không quá $price.'),
          _b('Có đủ 4 tính năng bắt buộc, mỗi tính năng phải có bằng chứng:'),
          _b('   1. Màn hình cảm ứng giải trí (Apple CarPlay hay bản đồ định vị KHÔNG được tính là màn hình cảm ứng).'),
          _b('   2. Ga tự động thích ứng — Adaptive Cruise Control (ga tự động thường KHÔNG được tính).'),
          _b('   3. Cảnh báo điểm mù — Blind Spot Monitoring (cảm biến đỗ xe KHÔNG được tính).'),
          _b('   4. Phanh khẩn cấp tự động — AEB (chỉ cảnh báo va chạm KHÔNG được tính).'),
          _b(
            'Quảng cáo phải còn đang bán, được kiểm tra trong vòng ${i.verifiedWithinHours.round()} giờ gần nhất, và '
            'được kiểm tra lại ngay trước khi gửi email.',
          ),
          _p(
            'Bằng chứng về tính năng lấy từ chính quảng cáo, hoặc từ tài liệu chính thức của đúng phiên bản xe (ví dụ '
            'brochure của Kia NZ, Hyundai NZ, Toyota, Mazda, báo cáo ANCAP). Không có thông tin không có nghĩa là xe '
            'thiếu tính năng. Ứng dụng không đánh giá xe theo hãng hay nước sản xuất.',
          ),
          _h('Ba mức kết quả'),
          _b('Đạt đủ (Confirmed): mọi điều kiện ở trên đều có bằng chứng.'),
          _b(
            'Gần đạt (Potential): điều kiện cơ bản đạt nhưng còn mục chưa xác minh được. Ứng dụng chỉ hiện '
            '${i.potentialShown} xe gần đạt nhất (ít mục chưa xác minh nhất); các mục cần hỏi người bán được ghi dưới mỗi xe.',
          ),
          _b(
            'Bị loại: có bằng chứng không đạt (quá giá, đời cũ, ngoài Auckland, không phải SUV, hoặc tài liệu chính '
            'thức cho thấy phiên bản đó không có tính năng bắt buộc). Xe bị loại không hiện trong ứng dụng.',
          ),
          _h('Email hằng ngày'),
          _p(
            i.emailOnlyWhenConfirmed
                ? 'Email được gửi lúc $time (giờ Auckland) CHỈ KHI có ít nhất một xe đạt đủ điều kiện. Ngày nào không có xe '
                      'đạt đủ thì không gửi email. Địa chỉ nhận email và giờ gửi chỉnh trong tab Settings.'
                : 'Email được gửi mỗi ngày lúc $time (giờ Auckland). Địa chỉ nhận email và giờ gửi chỉnh trong tab Settings.',
          ),
          _h('Lưu ý'),
          _p(
            'Thông tin có thể thay đổi bất cứ lúc nào. Hãy luôn kiểm tra lại tình trạng xe, trang bị và giá với người bán '
            'trước khi quyết định.',
          ),
        ],
      ),
    );
  }
}
