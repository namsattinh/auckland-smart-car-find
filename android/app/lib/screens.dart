import 'dart:async';

import 'package:flutter/material.dart';
import 'package:url_launcher/url_launcher.dart';

import 'api.dart';
import 'app_update.dart';
import 'cars_tab.dart';
import 'l10n.dart';
import 'guide_tab.dart';
import 'mysearch_tab.dart';
import 'shortlist.dart';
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
      setState(
        () =>
            _error = e.status == 400 ? L.t('Invalid or expired code.', 'Mã không hợp lệ hoặc đã hết hạn.') : e.message,
      );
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
          Text(
            L.t('Connect this phone', 'Kết nối điện thoại này'),
            style: TextStyle(fontSize: 20, fontWeight: FontWeight.w600),
          ),
          const SizedBox(height: 8),
          Text(
            L.t(
              'Enter the one-time enrollment code created on your server. '
                  'The code works once and expires after 15 minutes.',
              'Nhập mã đăng ký dùng một lần tạo trên máy chủ. Mã chỉ dùng được một lần và hết hạn sau 15 phút.',
            ),
          ),
          const SizedBox(height: 16),
          TextField(
            key: const Key('server'),
            controller: _server,
            decoration: InputDecoration(
              labelText: L.t('Server address', 'Địa chỉ máy chủ'),
              border: OutlineInputBorder(),
            ),
            keyboardType: TextInputType.url,
          ),
          const SizedBox(height: 12),
          TextField(
            key: const Key('code'),
            controller: _code,
            textCapitalization: TextCapitalization.characters,
            decoration: InputDecoration(labelText: L.t('Enrollment code', 'Mã đăng ký'), border: OutlineInputBorder()),
          ),
          if (_error != null) ...[
            const SizedBox(height: 12),
            Text(_error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
          ],
          const SizedBox(height: 16),
          FilledButton(
            key: const Key('connect'),
            onPressed: _busy ? null : _submit,
            child: Text(_busy ? L.t('Connecting…', 'Đang kết nối…') : L.t('Connect', 'Kết nối')),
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

String get kAuthorLine => L.t(
  'Auckland Smart Car Finder  ·  Developed by Johnny_Vu  ·  Verified used cars in Auckland from permitted sources  ·  '
      'Evidence-based matching, no fabricated data  ·  Daily search and email at your chosen time',
  'Auckland Smart Car Finder  ·  Phát triển bởi Johnny_Vu  ·  Xe cũ đã xác minh tại Auckland từ các nguồn được phép  ·  '
      'Chọn xe dựa trên bằng chứng, không dữ liệu giả  ·  Tự tìm xe và gửi email hằng ngày theo giờ bạn chọn',
);

class _HomeShellState extends State<HomeShell> {
  int _tab = 0;
  late final ShortlistModel _shortlist = ShortlistModel(widget.api);

  @override
  void dispose() {
    _shortlist.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final pages = [
      CarsTab(api: widget.api, launcher: widget.launcher, onUnauthorized: widget.onUnauthorized, shortlist: _shortlist),
      MySearchTab(
        api: widget.api,
        launcher: widget.launcher,
        onUnauthorized: widget.onUnauthorized,
        shortlist: _shortlist,
      ),
      ShortlistTab(
        api: widget.api,
        model: _shortlist,
        launcher: widget.launcher,
        onUnauthorized: widget.onUnauthorized,
      ),
      SettingsTab(api: widget.api, launcher: widget.launcher, onUnauthorized: widget.onUnauthorized),
      HistoryTab(api: widget.api, onUnauthorized: widget.onUnauthorized),
      GuideTab(api: widget.api, onUnauthorized: widget.onUnauthorized),
    ];
    final titles = [
      L.t('Cars', 'Xe'),
      L.t('My Car Search', 'Tìm kiếm của tôi'),
      L.t('Shortlist', 'Xe đã chọn'),
      L.t('Settings', 'Cài đặt'),
      L.t('History', 'Lịch sử'),
      L.t('Guide', 'Hướng dẫn'),
    ];
    return Scaffold(
      appBar: AppBar(
        title: Text('Smart Car Finder - ${titles[_tab]}'),
        bottom: PreferredSize(
          preferredSize: const Size.fromHeight(24),
          child: Marquee(text: kAuthorLine, animate: widget.animateMarquee),
        ),
      ),
      body: Column(
        children: [
          if (!webMode) UpdateBanner(api: widget.api, launcher: widget.launcher), // the web is always current
          Expanded(
            // owner 2026-12-07: every text can be selected and copied (long-press on Android, drag on the web).
            // One SelectionArea per tab (owner 2026-12-11: Guide text could not be copied): with a single area around
            // the IndexedStack, the hidden tabs laid out underneath took part in the selection.
            child: IndexedStack(
              index: _tab,
              children: [for (final p in pages) SelectionArea(child: p)],
            ),
          ),
        ],
      ),
      // owner 2026-12-09: six labels on a phone must stay on one line and unclipped — fixed size (no system text
      // scaling), a compact font, tight spacing and non-breaking spaces inside each label.
      bottomNavigationBar: MediaQuery(
        data: MediaQuery.of(context).copyWith(textScaler: TextScaler.noScaling),
        child: NavigationBarTheme(
          data: const NavigationBarThemeData(
            height: 64,
            labelPadding: EdgeInsets.only(top: 3),
            labelTextStyle: WidgetStatePropertyAll(
              TextStyle(fontSize: 10.5, letterSpacing: -0.3, fontWeight: FontWeight.w500, height: 1.1),
            ),
          ),
          child: NavigationBar(
            selectedIndex: _tab,
            labelBehavior: NavigationDestinationLabelBehavior.alwaysShow,
            onDestinationSelected: (i) => setState(() => _tab = i),
            destinations: [
              NavigationDestination(
                icon: Icon(Icons.directions_car_outlined),
                selectedIcon: Icon(Icons.directions_car),
                label: L.t('Cars', 'Xe'),
              ),
              NavigationDestination(
                icon: Icon(Icons.manage_search_outlined),
                selectedIcon: Icon(Icons.manage_search),
                label: L.t('My\u00A0Search', 'Tìm\u00A0riêng'),
                key: Key('tab-mysearch'),
              ),
              NavigationDestination(
                icon: Icon(Icons.bookmark_border),
                selectedIcon: Icon(Icons.bookmark),
                label: L.t('Shortlist', 'Xe\u00A0đã\u00A0chọn'),
                key: Key('tab-shortlist'),
              ),
              NavigationDestination(
                icon: Icon(Icons.settings_outlined),
                selectedIcon: Icon(Icons.settings),
                label: L.t('Settings', 'Cài\u00A0đặt'),
              ),
              NavigationDestination(icon: const Icon(Icons.history), label: L.t('History', 'Lịch\u00A0sử')),
              NavigationDestination(
                icon: Icon(Icons.menu_book_outlined),
                selectedIcon: Icon(Icons.menu_book),
                label: L.t('Guide', 'Hướng\u00A0dẫn'),
                key: Key('tab-guide'),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

// =================================================================================================
class SettingsTab extends StatefulWidget {
  const SettingsTab({super.key, required this.api, required this.onUnauthorized, this.launcher});
  final ApiClient api;
  final LinkLauncher? launcher;
  final Future<void> Function() onUnauthorized;

  @override
  State<SettingsTab> createState() => _SettingsTabState();
}

class _SettingsTabState extends State<SettingsTab> {
  final _formKey = GlobalKey<FormState>();
  bool _loaded = false; // settings received from the server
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
    if (!webMode) _load(); // the web version has no e-mail/schedule settings (admin, enrolled phone only)
  }

  Widget _languagePicker() => SegmentedButton<String>(
    key: const Key('language'),
    segments: const [
      ButtonSegment(value: 'en', label: Text('English')),
      ButtonSegment(value: 'vi', label: Text('Tiếng Việt')),
    ],
    selected: {L.lang},
    onSelectionChanged: (v) => L.setLanguage(v.first),
  );

  /// Web version (no login): language only. E-mail recipients, the daily time and app updates stay on the phone.
  Widget _webSettings(BuildContext context) => ListView(
    padding: const EdgeInsets.all(16),
    children: [
      Text(L.t('Language', 'Ngôn ngữ'), style: const TextStyle(fontWeight: FontWeight.w600)),
      const SizedBox(height: 6),
      _languagePicker(),
      const SizedBox(height: 20),
      Text(
        L.t(
          'E-mail recipients, the daily update time and app updates are managed in the Android app.',
          'Người nhận email, giờ cập nhật hằng ngày và cập nhật app được chỉnh trong app Android.',
        ),
        key: const Key('web-settings-note'),
      ),
    ],
  );

  void _apply(AppSettings s) {
    _loaded = true;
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
      helpText: L.t('Daily Update Time (Pacific/Auckland)', 'Giờ cập nhật hằng ngày (giờ Auckland)'),
      builder: (ctx, child) =>
          MediaQuery(data: MediaQuery.of(ctx).copyWith(alwaysUse24HourFormat: true), child: child!),
    );
    if (t != null) setState(() => _time = t);
  }

  Future<void> _save() async {
    final emails = _emails.map((c) => c.text.trim()).toList();
    final dup = duplicateEmail(emails);
    if (!_formKey.currentState!.validate() || dup != null) {
      setState(() => _error = dup ?? L.t('Please fix the highlighted fields.', 'Vui lòng sửa các ô được đánh dấu.'));
      return;
    }
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      final saved = await widget.api.saveSettings(
        AppSettings(deliveryTime: _hhmm, autoEnabled: _auto, recipients: emails),
      );
      if (!mounted) return;
      setState(() => _apply(saved));
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(L.t('Settings saved', 'Đã lưu cài đặt'))));
    } on ApiException catch (e) {
      if (e.unauthorized) return widget.onUnauthorized();
      if (mounted) setState(() => _error = L.t('Saving failed: ${e.message}', 'Lưu thất bại: ${e.message}'));
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (webMode) return _webSettings(context);
    if (_loading && !_loaded) return const Center(child: CircularProgressIndicator());
    if (!_loaded && _error != null) return Center(child: errorBox(context, _error!, _load));
    return Form(
      key: _formKey,
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          AppUpdateCard(api: widget.api, launcher: widget.launcher ?? const UrlLauncherLinkLauncher()),
          const SizedBox(height: 16),
          Text(L.t('Language', 'Ngôn ngữ'), style: const TextStyle(fontWeight: FontWeight.w600)),
          const SizedBox(height: 6),
          _languagePicker(),
          const SizedBox(height: 20),
          Text(L.t('Daily Update Time', 'Giờ cập nhật hằng ngày'), style: TextStyle(fontWeight: FontWeight.w600)),
          const SizedBox(height: 6),
          OutlinedButton.icon(
            key: const Key('time'),
            onPressed: _pickTime,
            icon: const Icon(Icons.schedule),
            label: Text(_hhmm),
          ),
          Text(L.t('Time Zone: Pacific/Auckland', 'Múi giờ: Pacific/Auckland')),
          const SizedBox(height: 20),
          Text(L.t('Email Recipients', 'Người nhận email'), style: TextStyle(fontWeight: FontWeight.w600)),
          if (!_senderConfigured)
            Padding(
              padding: const EdgeInsets.only(top: 4),
              child: Text(
                L.t(
                  'Note: the email sender is not configured on the server yet.',
                  'Lưu ý: máy chủ chưa cấu hình tài khoản gửi email.',
                ),
              ),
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
                    tooltip: L.t('Remove', 'Xoá'),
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
              label: Text(L.t('Add Email', 'Thêm email')),
            ),
          ),
          const SizedBox(height: 12),
          SwitchListTile(
            key: const Key('auto'),
            contentPadding: EdgeInsets.zero,
            title: Text(L.t('Enable Daily Automatic Update and Email', 'Bật tự động tìm xe và gửi email hằng ngày')),
            value: _auto,
            onChanged: (v) => setState(() => _auto = v),
          ),
          const SizedBox(height: 12),
          FilledButton(
            key: const Key('save'),
            onPressed: _saving ? null : _save,
            child: Text(_saving ? L.t('Saving…', 'Đang lưu…') : L.t('Save Settings', 'Lưu cài đặt')),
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
  Diagnostics? _diag;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final r = await widget.api.history();
      Diagnostics? d;
      if (!webMode) {
        // source diagnostics are an admin view (enrolled phone only)
        try {
          d = await widget.api.diagnostics();
        } on ApiException catch (e) {
          if (e.unauthorized) rethrow;
          d = null; // an older server without /diagnostics: show the run list only
        }
      }
      if (mounted) {
        setState(() {
          _runs = r;
          _diag = d;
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
              children: [
                if (_diag != null) DiagnosticsCard(diag: _diag!),
                Padding(
                  padding: const EdgeInsets.all(24),
                  child: Text(L.t('No collections yet.', 'Chưa có lần thu thập nào.')),
                ),
              ],
            )
          : ListView.separated(
              itemCount: runs.length + (_diag != null ? 1 : 0),
              separatorBuilder: (_, _) => const Divider(height: 1),
              itemBuilder: (_, idx) {
                if (_diag != null && idx == 0) return DiagnosticsCard(diag: _diag!);
                final r = runs[idx - (_diag != null ? 1 : 0)];
                return ListTile(
                  title: Text('${r.timeRange}  ·  ${r.kindLabel}  ·  ${r.status}'),
                  subtitle: Text(
                    [
                      L.t(
                        'Collected ${r.collected} · Confirmed ${r.matches} · Potential ${r.potential} · Removed ${r.removed}',
                        'Thu thập ${r.collected} · Đạt ${r.matches} · Gần đạt ${r.potential} · Đã gỡ ${r.removed}',
                      ),
                      if (r.durationS != null)
                        '${L.t('Took ', 'Thời gian ')}${formatDuration(Duration(milliseconds: (r.durationS! * 1000).round()))}${r.checked != null ? '${L.t(' · checked ', ' · kiểm tra ')}${r.checked}' : ''}${r.changed != null ? '${L.t(' · changed ', ' · thay đổi ')}${r.changed}' : ''}',
                      'Email: ${r.emailStatus ?? '-'}',
                      if (r.error != null) L.t('Error: ', 'Lỗi: ') + r.error!,
                    ].join('\n'),
                  ),
                  isThreeLine: true,
                );
              },
            ),
    );
  }
}

/// Source diagnostics (owner v3.3.0): per-source last attempt/success and counts, Trade Me alert e-mails (incoming)
/// kept apart from the daily report (outgoing). Times are Pacific/Auckland as formatted by the server. No links.
class DiagnosticsCard extends StatelessWidget {
  const DiagnosticsCard({super.key, required this.diag});
  final Diagnostics diag;

  static String _v(Object? x) => x == null ? '-' : '$x';

  static Widget _source(Map<String, dynamic> s, TextStyle? small) {
    final last = s['last_run'] as Map<String, dynamic>?;
    return Padding(
      padding: const EdgeInsets.only(top: 8),
      child: Text(
        [
          '${s['name'] ?? s['id']}${s['availability'] != null ? ' (${s['availability']})' : ''}',
          if (last != null)
            L.t(
              'Last run ${_v(last['started_local'])}: found ${_v(last['total'])} · checked ${_v(last['done'])} · new ${_v(last['new'])} · changed ${_v(last['changed'])} · removed ${_v(last['expired'])} · unchanged ${_v(last['skipped_unchanged'])} · deferred ${_v(last['deferred'])} · errors ${_v(last['errors'])}',
              'Lần chạy ${_v(last['started_local'])}: tìm thấy ${_v(last['total'])} · đã kiểm tra ${_v(last['done'])} · mới ${_v(last['new'])} · thay đổi ${_v(last['changed'])} · đã gỡ ${_v(last['expired'])} · không đổi ${_v(last['skipped_unchanged'])} · hoãn ${_v(last['deferred'])} · lỗi ${_v(last['errors'])}',
            ),
          L.t(
            'Stored: ${_v(s['stored_total'])} total · ${_v(s['stored_active'])} active · ${_v(s['fresh_active'])} fresh (≤26 h) · ${_v(s['deduplicated'])} also on another source',
            'Đã lưu: ${_v(s['stored_total'])} tổng · ${_v(s['stored_active'])} còn bán · ${_v(s['fresh_active'])} mới (≤26 giờ) · ${_v(s['deduplicated'])} trùng với nguồn khác',
          ),
          L.t('Last success: ${_v(s['last_success_local'])}', 'Thành công gần nhất: ${_v(s['last_success_local'])}'),
          if (s['last_error'] != null)
            '${L.t('Last error', 'Lỗi gần nhất')} (${_v(s['last_error_local'])}): ${s['last_error']}',
        ].join('\n'),
        style: small,
      ),
    );
  }

  static Widget _tradeMe(Map<String, dynamic> tm, TextStyle? small) {
    final by = (tm['messages_by_status'] ?? const {}) as Map<String, dynamic>;
    final c = (tm['last_cleanup'] ?? const {}) as Map<String, dynamic>;
    return Padding(
      padding: const EdgeInsets.only(top: 12),
      child: Text(
        [
          L.t('Trade Me alert e-mails (incoming)', 'Email cảnh báo Trade Me (nhận vào)'),
          if (tm['configured'] != true) L.t('Not configured', 'Chưa cấu hình'),
          L.t(
            'Messages ${_v(tm['messages_total'])}: processed ${_v(by['processed'])} · no listings ${_v(by['empty'])} · failed ${_v(by['failed'])} · archived ${_v(tm['archived'])} · moved to Trash ${_v(tm['trashed'])}',
            'Thư ${_v(tm['messages_total'])}: đã xử lý ${_v(by['processed'])} · không có xe ${_v(by['empty'])} · lỗi ${_v(by['failed'])} · đã lưu trữ ${_v(tm['archived'])} · đã chuyển vào Thùng rác ${_v(tm['trashed'])}',
          ),
          L.t(
            'Saved searches ${_v(tm['saved_searches'])} · cars extracted ${_v(tm['listings_in_alerts'])} · unique ${_v(tm['unique_listings'])} · duplicates ${_v(tm['duplicates'])} · parsing failures ${_v(tm['parse_failures'])}',
            'Saved search ${_v(tm['saved_searches'])} · xe trích xuất ${_v(tm['listings_in_alerts'])} · xe khác nhau ${_v(tm['unique_listings'])} · trùng ${_v(tm['duplicates'])} · lỗi đọc ${_v(tm['parse_failures'])}',
          ),
          L.t('Latest alert: ${_v(tm['latest_alert_local'])}', 'Email mới nhất: ${_v(tm['latest_alert_local'])}'),
          if (tm['coverage'] == 'partial')
            L.t(
              'Coverage: partial (at most 10 cars per Trade Me e-mail)',
              'Phạm vi: một phần (tối đa 10 xe mỗi email Trade Me)',
            ),
          L.t(
            'Last cleanup ${_v(tm['last_cleanup_local'])}: archived ${_v(c['archived'])} · Trash mode ${_v(c['trash_mode'])} · due ${_v(c['trash_due'])}',
            'Dọn dẹp ${_v(tm['last_cleanup_local'])}: lưu trữ ${_v(c['archived'])} · chế độ Thùng rác ${_v(c['trash_mode'])} · đến hạn ${_v(c['trash_due'])}',
          ),
          L.t(
            'Last mailbox check: ${_v(tm['last_poll_local'])} (every ${_v(tm['poll_minutes'])} min, pending ${_v(tm['last_poll_pending'])})',
            'Kiểm tra hộp thư gần nhất: ${_v(tm['last_poll_local'])} (mỗi ${_v(tm['poll_minutes'])} phút, chờ ${_v(tm['last_poll_pending'])})',
          ),
          if (tm['last_poll_error'] != null) '${L.t('Mailbox error', 'Lỗi hộp thư')}: ${tm['last_poll_error']}',
        ].join('\n'),
        style: small,
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final tm = diag.tradeMe;
    final rep = diag.report;
    final small = Theme.of(context).textTheme.bodySmall;
    return Card(
      key: const Key('diagnostics'),
      margin: const EdgeInsets.all(8),
      child: ExpansionTile(
        title: Text(L.t('Source diagnostics', 'Chẩn đoán nguồn dữ liệu')),
        subtitle: Text(
          L.t(
            'Last run vs stored totals; incoming Trade Me e-mail vs outgoing report',
            'Lần chạy gần nhất so với tổng đã lưu; email Trade Me nhận vào so với báo cáo gửi đi',
          ),
          style: small,
        ),
        childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
        expandedCrossAxisAlignment: CrossAxisAlignment.start,
        children: [
          for (final s in diag.sources) _source(s, small),
          if (tm != null) _tradeMe(tm, small),
          if (rep != null)
            Padding(
              padding: const EdgeInsets.only(top: 12),
              child: Text(
                [
                  L.t('Daily report e-mail (outgoing)', 'Email báo cáo hằng ngày (gửi đi)'),
                  L.t(
                    'Last: ${_v(rep['date'])} · ${_v(rep['status'])} · ${_v(rep['updated_local'])}',
                    'Gần nhất: ${_v(rep['date'])} · ${_v(rep['status'])} · ${_v(rep['updated_local'])}',
                  ),
                  if (rep['note'] != null) '${rep['note']}',
                ].join('\n'),
                style: small,
              ),
            ),
        ],
      ),
    );
  }
}
