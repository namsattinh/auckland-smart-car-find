import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'api.dart';
import 'storage.dart';
import 'l10n.dart';
import 'missing_prices.dart';
import 'shortlist.dart';
import 'widgets.dart';

abstract class LinkLauncher {
  Future<bool> open(String url);
}

/// Cars tab: owner filter (check-box lists + Update), Refresh Now with live progress/ETA, and the three lists
/// (Confirmed, My Car Search Matches, Closest Potential). Polling updates only the progress panel; the lists are
/// rebuilt only when their content actually changed (no full-screen flicker).
class CarsTab extends StatefulWidget {
  const CarsTab({
    super.key,
    required this.api,
    required this.launcher,
    required this.onUnauthorized,
    this.pollInterval = const Duration(seconds: 3),
    this.shortlist,
  });
  final ApiClient api;
  final LinkLauncher launcher;
  final Future<void> Function() onUnauthorized;
  final Duration pollInterval;
  final ShortlistModel? shortlist;

  @override
  State<CarsTab> createState() => _CarsTabState();
}

class _CarsTabState extends State<CarsTab> with WidgetsBindingObserver {
  CarsResponse? _data;

  /// Cars moved to the Shortlist leave these lists; removing them there brings them back to their place.
  /// Shown order (owner 2026-12-08): new cars first, then make/model A–Z, newest year, lowest price; only the cars
  /// that match the search box.
  List<Car> _v(List<Car>? l) => sortCars([
    for (final c in l ?? const <Car>[])
      if (!(widget.shortlist?.contains(c.id) ?? false) && carMatchesQuery(c, _query)) c,
  ]);
  String _query = '';
  final _search = TextEditingController();
  void _onShortlist() {
    if (mounted) setState(() {});
  }

  /// Distinct new cars shown (a car can be in two lists).
  int _newCount(CarsResponse? d) => {
    for (final l in [_v(d?.cars), _v(d?.mySearch), _v(d?.potential)])
      for (final c in l)
        if (c.isNew) c.id,
  }.length;

  String _sig = '';
  String? _error;
  bool _loading = true;
  final _job = ValueNotifier<RefreshJob?>(null);
  RefreshJob? _lastFinished;
  bool _reportNextRefresh = false; // the owner pressed Refresh Now: say whether it worked
  bool _requesting = false; // Refresh Now request in flight (the button shows "Running…")
  bool _refreshFinished = false; // owner 2026-12-07: "Finished" under the button after a successful Refresh Now
  Timer? _poll;
  bool _pollInFlight = false;
  // filter
  FilterInfo? _fi;
  OwnerFilters? _draft;
  bool _savingFilters = false;
  String? _filterMsg;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    widget.shortlist?.addListener(_onShortlist);
    widget.shortlist?.exclusions.addListener(_onExcluded); // names excluded or shown again in My Search
    _load();
    _loadFilters();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    widget.shortlist?.removeListener(_onShortlist);
    widget.shortlist?.exclusions.removeListener(_onExcluded);
    _poll?.cancel();
    _job.dispose();
    _search.dispose();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.inactive ||
        state == AppLifecycleState.paused ||
        state == AppLifecycleState.detached) {
      // Refresh work runs on the server. Stop foreground polling while Android backgrounds the app;
      // reconnect from the server's job state when the user returns.
      _poll?.cancel();
      _poll = null;
    } else if (state == AppLifecycleState.resumed) {
      _load();
    }
  }

  Future<bool> _guard(Future<void> Function() f, {bool showError = true}) async {
    try {
      await f();
      return true;
    } on ApiException catch (e) {
      if (e.unauthorized) {
        await widget.onUnauthorized();
        return false;
      }
      if (showError && mounted) setState(() => _error = e.message);
      return false;
    }
  }

  static String _signature(CarsResponse d) => [
    d.lastSuccessLocal,
    d.lastFullSearchLocal,
    d.nextUpdateLocal,
    d.autoEnabled,
    d.lastRunStatus,
    d.lastRunError,
    d.confirmedTotal,
    d.potentialTotal,
    for (final l in [d.cars, d.mySearch, d.potential, d.unverified, d.availabilityUnknown]) l.map((c) => c.signature).join(';'),
  ].join('#');

  void _onExcluded() => _load();

  Future<void> _load() async {
    if (_data == null) setState(() => _loading = true);
    await _guard(() async {
      final d = await widget.api.cars();
      if (!mounted) return;
      widget.shortlist?.syncFrom([...d.cars, ...d.mySearch, ...d.potential, ...d.unverified, ...d.availabilityUnknown]);
      final sig = _signature(d);
      if (sig != _sig || _error != null || _data == null) {
        setState(() {
          _data = d;
          _sig = sig;
          _error = null;
        });
      }
      final r = d.refresh;
      if (r != null && !r.finished && _poll == null) {
        _startPolling(r); // reconnect to a running job after resume/reopen
      } else if (r != null && r.finished) {
        _poll?.cancel();
        _poll = null;
        _job.value = r;
        _lastFinished = r;
      }
    });
    if (mounted && _loading) setState(() => _loading = false);
  }

  void _startPolling(RefreshJob job) {
    _job.value = job;
    _poll?.cancel();
    _poll = Timer.periodic(widget.pollInterval, (_) async {
      if (_pollInFlight) return;
      _pollInFlight = true;
      try {
        // A single timeout while the phone sleeps or changes networks must not abandon the job.
        // Keep polling; the next tick retries. Hide transient poll errors from the main screen.
        await _guard(() async {
          final j = await widget.api.refreshStatus(job.jobId);
          if (!mounted) return;
          _job.value = j; // only the progress panel rebuilds
          if (j.finished) {
            _poll?.cancel();
            _poll = null;
            setState(() => _lastFinished = j);
            await _load();
            _reportRefresh(j);
          }
        }, showError: false);
      } finally {
        _pollInFlight = false;
      }
    });
  }

  Future<void> _refreshNow() async {
    _reportNextRefresh = true;
    setState(() {
      _refreshFinished = false;
      _requesting = true;
    });
    try {
      final RefreshJob j;
      try {
        j = await widget.api.refresh();
      } finally {
        if (mounted) setState(() => _requesting = false);
      }
      if (!mounted) return;
      if (_error != null) setState(() => _error = null);
      if (j.finished) {
        // v3.4.0 server: the filter is re-applied at once and the job comes back finished
        _job.value = j;
        setState(() => _lastFinished = j);
        await _load();
        _reportRefresh(j);
      } else {
        _startPolling(j);
      }
    } on ApiException catch (e) {
      if (e.unauthorized) {
        await widget.onUnauthorized();
        return;
      }
      _reportFailure(e.message);
    } catch (e) {
      _reportFailure('$e');
    }
  }

  /// Owner request 2026-12-07: every Refresh Now says whether it succeeded or failed.
  void _reportRefresh(RefreshJob j) {
    if (!_reportNextRefresh || !mounted) return;
    if (j.status != 'succeeded') {
      _reportFailure(j.error ?? j.status);
      return;
    }
    _reportNextRefresh = false;
    setState(() => _refreshFinished = true);
    final d = _data;
    final c = d?.cars.length ?? 0, p = d?.potential.length ?? 0;
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(
        SnackBar(
          key: const Key('refresh-result'),
          backgroundColor: Colors.green.shade700,
          content: Text(
            L.t(
              'Refresh Now succeeded: $c confirmed, $p potential.',
              'Refresh Now thành công: $c xe đạt, $p xe gần đạt.',
            ),
          ),
        ),
      );
  }

  void _reportFailure(String why) {
    _reportNextRefresh = false;
    if (!mounted) return;
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(
        SnackBar(
          key: const Key('refresh-result'),
          backgroundColor: Theme.of(context).colorScheme.error,
          duration: const Duration(seconds: 8),
          content: Text(L.t('Refresh Now failed: $why', 'Refresh Now thất bại: $why')),
        ),
      );
  }

  Future<void> _open(Car c) async {
    if (c.url.isEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(
            L.t(
              'Trade Me alert links open only in the Android app.',
              'Link từ email Trade Me chỉ mở được trong app Android.',
            ),
          ),
        ),
      );
      return;
    }
    final ok = await widget.launcher.open(c.url);
    if (!ok && mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(L.t('Could not open the listing link.', 'Không mở được đường link của tin.'))),
      );
    }
  }

  // ---- filter ---------------------------------------------------------------------------------------
  void _setDraft(OwnerFilters f) => _draft = f;

  Future<void> _loadFilters() async {
    try {
      final fi = await widget.api.filters();
      if (!mounted) return;
      setState(() {
        _fi = fi;
        _setDraft(fi.filters.copy());
      });
      // owner 2026-12-07: when the app opens (also after an app update) the saved filter is used again
      final saved = fi.saved;
      if (saved != null && !saved.sameAs(fi.filters)) {
        final applied = await widget.api.saveFilters(saved);
        if (!mounted) return;
        setState(() {
          _fi = applied;
          _setDraft(applied.filters.copy());
          _filterMsg = L.t('Using your saved filter.', 'Đang dùng bộ lọc đã lưu.');
        });
        await _load();
      }
    } on ApiException catch (e) {
      if (e.unauthorized) await widget.onUnauthorized();
      // an older server without /filters: the panel stays hidden
    }
  }

  Future<void> _update({bool keep = false}) async {
    final f = _draft!;
    final err = validateFilters(f, thisYear: DateTime.now().year);
    if (err != null) {
      setState(() => _filterMsg = err);
      return;
    }
    setState(() {
      _savingFilters = true;
      _filterMsg = null;
    });
    await _guard(() async {
      final fi = await widget.api.saveFilters(f, keep: keep);
      if (!mounted) return;
      // reload the list so the cars shown match the newly saved regions (before, the old list stayed on screen)
      await _load();
      if (!mounted) return;
      setState(() {
        _fi = fi;
        _setDraft(fi.filters.copy());
        final secs = fi.reevaluatedInS?.toStringAsFixed(1);
        _filterMsg = keep
            ? L.t(
                'Filter saved: it is used again when the app opens or after an update.',
                'Đã lưu bộ lọc: sẽ dùng lại khi mở app hoặc sau khi cập nhật.',
              )
            : L.t(
                'Applied. All stored listings were re-filtered${secs != null ? ' in $secs s' : ''} (no new search).',
                'Đã áp dụng. Toàn bộ tin đã lưu được lọc lại${secs != null ? ' trong $secs giây' : ''} (không tìm xe mới).',
              );
      });
      await _load();
      if (fi.job != null && !fi.job!.finished) _startPolling(fi.job!);
    });
    if (mounted) setState(() => _savingFilters = false);
  }

  /// Km entry in a small dialog (thousand km). Typing inside the scrolling filter list was unreliable on the
  /// owner's phone, so the number is entered in a focused dialog field instead. Empty = Any (Max) / 0 (Min).
  Future<int?> _askKm(
    String title,
    int? current, {
    required bool allowAny,
    bool price = false,
    int emptyValue = 0,
  }) async {
    final unit = price ? 1 : 1000;
    final out = await showDialog<String>(
      context: context,
      builder: (ctx) => _KmDialog(
        title: title,
        initial: current == null || (price && current == 0) ? '' : '${current ~/ unit}',
        allowAny: allowAny,
        price: price,
      ),
    );
    if (out == null) return current; // cancelled
    final v = out.trim();
    if (v.isEmpty) return allowAny ? null : emptyValue;
    return int.parse(v) * unit;
  }

  static const _colourVi = {
    'black': 'Đen',
    'white': 'Trắng',
    'grey': 'Xám / Bạc',
    'red': 'Đỏ',
    'blue': 'Xanh dương',
    'green': 'Xanh lá',
    'brown': 'Nâu / Be / Vàng',
  };

  /// Owner 2026-12-09: exterior colour — "Include" shows only cars of the ticked colours (Any = every colour),
  /// "Exclude" hides cars of the ticked colours. A colour covers every shade that names it (Light Blue is blue).
  Widget _colourFilter(FilterInfo fi, OwnerFilters f) {
    final include = f.colourMode == 'include';
    final choices = [
      if (include) Choice('any', L.t('Any (every colour)', 'Any (mọi màu)')),
      for (final c in fi.colours) Choice(c.id, L.vi ? (_colourVi[c.id] ?? c.label) : c.label),
    ];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(L.t('Exterior colour', 'Màu ngoại thất'), style: Theme.of(context).textTheme.labelLarge),
        const SizedBox(height: 8),
        SegmentedButton<String>(
          key: const Key('f-colour-mode'),
          showSelectedIcon: false,
          segments: [
            ButtonSegment(value: 'include', label: Text(L.t('Include', 'Chọn')), icon: const Icon(Icons.check)),
            ButtonSegment(value: 'exclude', label: Text(L.t('Exclude', 'Loại')), icon: const Icon(Icons.block)),
          ],
          selected: {f.colourMode},
          onSelectionChanged: (s) => setState(() {
            f.colourMode = s.first;
            if (f.colourMode == 'exclude') {
              f.colours = f.colours.where((c) => c != 'any').toList();
            } else if (f.colours.isEmpty) {
              f.colours = ['any'];
            }
          }),
        ),
        const SizedBox(height: 8),
        MultiSelectField(
          key: const Key('f-colour'),
          label: include ? L.t('Show only these colours', 'Chỉ hiện xe màu') : L.t('Hide these colours', 'Ẩn xe màu'),
          choices: choices,
          selected: f.colours,
          onChanged: (v) => setState(() {
            if (!include) {
              f.colours = v;
            } else if (v.contains('any') && !f.colours.contains('any')) {
              f.colours = ['any']; // Any ticked: every colour
            } else {
              final picked = v.where((c) => c != 'any').toList();
              f.colours = picked.isEmpty ? ['any'] : picked;
            }
          }),
        ),
      ],
    );
  }

  List<Choice> _tc(List<Choice> l) => [for (final c in l) Choice(c.id, L.choice(c.id, c.label))];

  Widget _filterPanel() {
    final fi = _fi, f = _draft;
    if (fi == null || f == null) return const SizedBox.shrink();
    final thisYear = DateTime.now().year;
    final years = [for (var y = thisYear + 1; y >= 1990; y--) y];
    final fr = fi.fixedRules;
    final any = L.t('Any', 'Bất kỳ');
    final price = fr['max_price_nzd'] is int ? formatNzd(fr['max_price_nzd'] as int) : 'Settings';
    Widget yearBox(String label, int? v, ValueChanged<int?> on, String key) => Expanded(
      child: DropdownButtonFormField<int?>(
        key: Key(key),
        initialValue: v,
        isDense: true,
        decoration: InputDecoration(labelText: label, border: const OutlineInputBorder(), isDense: true),
        items: [
          DropdownMenuItem<int?>(value: null, child: Text(any)),
          for (final y in years) DropdownMenuItem<int?>(value: y, child: Text('$y')),
        ],
        onChanged: (x) => setState(() => on(x)),
      ),
    );
    Widget priceField(String label, int? v, String title, bool allowAny, ValueChanged<int?> on, String key) => Expanded(
      child: InkWell(
        key: Key(key),
        onTap: () async {
          final r = await _askKm(title, v, allowAny: false, price: true, emptyValue: allowAny ? defaultPriceTo : 0);
          if (mounted) setState(() => on(r));
        },
        child: InputDecorator(
          decoration: InputDecoration(labelText: label, border: const OutlineInputBorder(), isDense: true),
          child: Text(
            v == null ? (allowAny ? price : '0') : formatNzd(v),
            key: Key('$key-value'),
            overflow: TextOverflow.ellipsis,
          ),
        ),
      ),
    );
    Widget kmField(String label, int? v, String title, bool allowAny, ValueChanged<int?> on, String key) => Expanded(
      child: InkWell(
        key: Key(key),
        onTap: () async {
          final r = await _askKm(title, v, allowAny: allowAny);
          if (mounted) setState(() => on(r));
        },
        child: InputDecorator(
          decoration: InputDecoration(
            labelText: label,
            border: const OutlineInputBorder(),
            isDense: true,
            // owner 2026-12-07: "000 km" instead of "thousand km" (Min shows 0 km)
            suffixText: v == null ? null : (v == 0 ? 'km' : '000 km'),
          ),
          child: Text(v == null ? any : '${v ~/ 1000}', key: Key('$key-value')),
        ),
      ),
    );
    const gap = SizedBox(height: 12);
    return Card(
      margin: const EdgeInsets.fromLTRB(12, 8, 12, 4),
      child: ExpansionTile(
        key: const Key('filters'),
        title: Text(L.t('Filters', 'Bộ lọc'), style: const TextStyle(fontWeight: FontWeight.w600)),
        // owner 2026-12-07: never cut the summary; it scrolls sideways at a readable speed when it does not fit
        subtitle: AutoScrollText(
          '${f.fuels.join('/')} · ${f.yearFrom ?? any}–${f.yearTo ?? any} · '
          '${f.kmFrom == null ? 0 : f.kmFrom! ~/ 1000}–${f.kmTo == null ? any : f.kmTo! ~/ 1000}k km · '
          '${(f.priceFrom ?? 0) == 0 ? r'$0' : formatNzd(f.priceFrom!)}–${f.priceTo == null ? price : formatNzd(f.priceTo!)}',
          key: const Key('filters-summary'),
        ),
        // top padding: the floating label of the first field ("Body") must not be clipped by the tile
        childrenPadding: const EdgeInsets.fromLTRB(12, 10, 12, 12),
        children: [
          MultiSelectField(
            key: const Key('f-body'),
            label: L.t('Body', 'Kiểu thân xe'),
            choices: _tc(fi.bodies),
            selected: f.bodies,
            onChanged: (v) => setState(() => f.bodies = v),
          ),
          gap,
          MultiSelectField(
            key: const Key('f-seats'),
            label: L.t('Seats', 'Số chỗ'),
            choices: fi.seats,
            selected: f.seats,
            onChanged: (v) => setState(() => f.seats = v),
          ),
          gap,
          Row(
            children: [
              yearBox(L.t('Year from', 'Năm từ'), f.yearFrom, (v) => f.yearFrom = v, 'f-year-from'),
              const SizedBox(width: 8),
              yearBox(L.t('Year to', 'Năm đến'), f.yearTo, (v) => f.yearTo = v, 'f-year-to'),
            ],
          ),
          gap,
          MultiSelectField(
            key: const Key('f-fuel'),
            label: L.t('Fuel', 'Nhiên liệu'),
            choices: _tc(fi.fuels),
            selected: f.fuels,
            onChanged: (v) => setState(() => f.fuels = v),
          ),
          gap,
          MultiSelectField(
            key: const Key('f-options'),
            label: L.t('Options (all selected are required)', 'Trang bị (mục chọn là bắt buộc)'),
            choices: _tc(fi.options),
            selected: f.options,
            anyWhenEmpty: true,
            onChanged: (v) => setState(() => f.options = v),
          ),
          gap,
          MultiSelectField(
            key: const Key('f-origin'),
            label: L.t('Country of origin (brand)', 'Nước sản xuất (theo hãng)'),
            choices: _tc(fi.origins),
            selected: f.origins,
            onChanged: (v) => setState(() => f.origins = v),
          ),
          gap,
          MultiSelectField(
            key: const Key('f-region'),
            label: L.t('Region (Auckland by default)', 'Vùng (mặc định Auckland)'),
            choices: _tc(fi.regions),
            selected: f.regions,
            onChanged: (v) => setState(() => f.regions = v),
          ),
          gap,
          MultiSelectField(
            key: const Key('f-engine'),
            label: L.t('Engine size (this size or larger)', 'Dung tích động cơ (từ mức này trở lên)'),
            choices: _tc(fi.engineSizes),
            selected: [if (f.engineMinL != null) f.engineMinL!],
            single: true,
            anyWhenEmpty: true,
            onChanged: (v) => setState(() => f.engineMinL = v.isEmpty ? null : v.first),
          ),
          if (fi.colours.isNotEmpty) ...[gap, _colourFilter(fi, f)],
          gap,
          Text(L.t('Kms', 'Số km'), style: Theme.of(context).textTheme.labelLarge),
          const SizedBox(height: 8),
          Row(
            children: [
              kmField('Min:', f.kmFrom, L.t('Kms — Min', 'Số km — Min'), false, (v) => f.kmFrom = v ?? 0, 'f-km-from'),
              const SizedBox(width: 8),
              kmField('Max:', f.kmTo, L.t('Kms — Max', 'Số km — Max'), true, (v) => f.kmTo = v, 'f-km-to'),
            ],
          ),
          gap,
          Text(L.t('Advertised price (NZD)', 'Giá rao (NZD)'), style: Theme.of(context).textTheme.labelLarge),
          const SizedBox(height: 8),
          Row(
            children: [
              priceField(
                L.t('From:', 'Từ:'),
                f.priceFrom,
                L.t('Price — From', 'Giá — Từ'),
                false,
                (v) => f.priceFrom = v ?? 0,
                'f-price-from',
              ),
              const SizedBox(width: 8),
              priceField(
                L.t('To:', 'Đến:'),
                f.priceTo,
                L.t('Price — To (empty = 35,000)', 'Giá — Đến (để trống = 35.000)'),
                true,
                (v) => f.priceTo = v,
                'f-price-to',
              ),
            ],
          ),
          const SizedBox(height: 8),
          Text(
            L.t(
              'Always applied: the regions ticked above · listing verified as currently advertised. '
                  'Price = the advertised price, whether or not it includes on-road costs.',
              'Luôn áp dụng: các vùng đã tick ở trên · tin đã xác minh còn đang rao. '
                  'Giá = giá rao, không phân biệt đã gồm phí lăn bánh hay chưa.',
            ),
            style: Theme.of(context).textTheme.bodySmall,
          ),
          const SizedBox(height: 8),
          Row(
            children: [
              TextButton(
                key: const Key('f-defaults'),
                // owner 2026-12-08: Defaults puts back the system defaults and applies them at once
                onPressed: _savingFilters
                    ? null
                    : () {
                        setState(() => _setDraft(fi.defaults.copy()));
                        if (!fi.defaults.sameAs(fi.filters)) _update();
                      },
                child: Text(L.t('Defaults', 'Mặc định')),
              ),
              const Spacer(),
              OutlinedButton.icon(
                key: const Key('f-save'),
                onPressed: (_savingFilters || (fi.saved != null && f.sameAs(fi.saved!)))
                    ? null
                    : () => _update(keep: true),
                icon: const Icon(Icons.save_outlined),
                label: Text(L.t('Save', 'Lưu')),
              ),
              const SizedBox(width: 8),
              FilledButton.icon(
                key: const Key('f-update'),
                onPressed: _savingFilters ? null : _update, // always enabled: reloads the list with the saved regions
                icon: _savingFilters
                    ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2))
                    : const Icon(Icons.filter_alt),
                label: Text(L.t('Update', 'Cập nhật')),
              ),
            ],
          ),
          if (_filterMsg != null)
            Padding(
              padding: const EdgeInsets.only(top: 6),
              child: Text(_filterMsg!, key: const Key('f-msg'), style: Theme.of(context).textTheme.bodySmall),
            ),
        ],
      ),
    );
  }

  // ---- header / status ------------------------------------------------------------------------------
  String _statusText(RefreshJob? j) {
    if (j != null && j.status == 'failed') {
      return L.t('Last refresh failed', 'Lần làm mới gần nhất bị lỗi') + (j.error != null ? ': ${j.error}' : '');
    }
    final lf = _lastFinished;
    if (lf != null && lf.jobId == j?.jobId) {
      final dur = lf.duration;
      final partial = lf.status == 'partial'
          ? L.t(' (some sources could not be checked)', ' (một số nguồn chưa kiểm tra được)')
          : '';
      final took = dur != null ? formatDuration(dur) : null;
      return L.t(
        'Refresh finished${took != null ? ' in $took' : ''}$partial · saved to History',
        'Làm mới xong${took != null ? ' trong $took' : ''}$partial · đã lưu vào Lịch sử',
      );
    }
    if (_data?.lastRunStatus == 'failed') {
      return L.t('Last collection failed', 'Lần thu thập gần nhất bị lỗi') +
          (_data?.lastRunError != null ? ': ${_data!.lastRunError}' : '');
    }
    return L.t('Up to date', 'Đã cập nhật');
  }

  Widget _header(CarsResponse? d) => Card(
    margin: const EdgeInsets.fromLTRB(12, 12, 12, 4),
    child: Padding(
      padding: const EdgeInsets.all(12),
      child: ValueListenableBuilder<RefreshJob?>(
        valueListenable: _job,
        builder: (context, j, _) {
          final running = _requesting || (j != null && !j.finished);
          return Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                L.t(
                  '${_v(d?.cars).length} confirmed · ${_v(d?.mySearch).length} My Car Search · ${_v(d?.potential).length} potential',
                  '${_v(d?.cars).length} đạt · ${_v(d?.mySearch).length} My Car Search · ${_v(d?.potential).length} gần đạt',
                ),
                key: const Key('count'),
                style: Theme.of(context).textTheme.titleMedium,
              ),
              if (_newCount(d) > 0)
                Padding(
                  padding: const EdgeInsets.only(top: 4),
                  child: Text(
                    L.t(
                      '${_newCount(d)} new in the latest daily search (light-blue title)',
                      '${_newCount(d)} xe mới trong lần quét hằng ngày gần nhất (tên màu xanh nhạt)',
                    ),
                    key: const Key('new-count'),
                    style: const TextStyle(color: Colors.lightBlue, fontWeight: FontWeight.w600),
                  ),
                ),
              if (d != null && d.unverified.isNotEmpty)
                Padding(
                  padding: const EdgeInsets.only(top: 4),
                  child: Text(
                    L.t(
                      '${d.unverified.length} listing(s) still tracked while awaiting verification',
                      '${d.unverified.length} tin vẫn được theo dõi trong khi chờ xác minh',
                    ),
                    key: const Key('unverified-count'),
                  ),
                ),
              const SizedBox(height: 4),
              Text(
                L.t('Last check: ', 'Kiểm tra gần nhất: ') + (d?.lastSuccessLocal ?? L.t('never', 'chưa có')),
                key: const Key('last-check'),
              ),
              Text(
                L.t('Last full search: ', 'Tìm kiếm đầy đủ gần nhất: ') +
                    (d?.lastFullSearchLocal ?? L.t('never', 'chưa có')),
                key: const Key('last-full-search'),
              ),
              Text(
                L.t('Next scheduled search: ', 'Lần tìm tự động tiếp theo: ') +
                    (d == null
                        ? '-'
                        : (d.autoEnabled
                              ? (d.nextUpdateLocal ?? '-')
                              : L.t('automatic updates off', 'đã tắt tự động'))),
              ),
              if (!running) Text('Status: ${_statusText(j)}', key: const Key('status')),
              if (running && j != null && !j.finished) ...[const SizedBox(height: 6), JobProgressPanel(job: j)],
              const SizedBox(height: 8),
              FilledButton.icon(
                key: const Key('refresh'),
                onPressed: running ? null : _refreshNow,
                icon: running
                    ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2))
                    : const Icon(Icons.refresh),
                label: Text(running ? 'Running…' : 'Refresh Now'),
              ),
              if (!running && _refreshFinished)
                const Padding(
                  padding: EdgeInsets.only(top: 4),
                  child: Text(
                    'Finished',
                    key: Key('refresh-finished'),
                    style: TextStyle(color: Colors.green, fontWeight: FontWeight.w600),
                  ),
                ),
              const SizedBox(height: 4),
              Text(
                L.t(
                  'Re-filters the stored cars in seconds; no email.',
                  'Lọc lại xe đã có trong vài giây, không gửi email.',
                ),
                key: const Key('refresh-hint'),
                style: Theme.of(context).textTheme.bodySmall,
              ),
              Text(
                L.t(
                  'Partial coverage: dealer sites + Trade Me alerts.',
                  'Nguồn một phần: web đại lý + email Trade Me.',
                ),
                key: const Key('coverage-note'),
                style: Theme.of(context).textTheme.bodySmall?.copyWith(fontStyle: FontStyle.italic),
              ),
              if (!webMode) // owner-entered prices are an admin function of the enrolled phone
                Align(
                  alignment: Alignment.centerLeft,
                  child: TextButton.icon(
                    key: const Key('missing-prices'),
                    onPressed: () => Navigator.of(context)
                        .push(
                          MaterialPageRoute<void>(
                            builder: (_) => MissingPricesScreen(
                              api: widget.api,
                              launcher: widget.launcher,
                              shortlist: widget.shortlist,
                            ),
                          ),
                        )
                        .then((_) => _load()),
                    icon: const Icon(Icons.price_change_outlined, size: 18),
                    label: Text(L.t('Trade Me cars without a price', 'Xe Trade Me thiếu giá')),
                  ),
                ),
            ],
          );
        },
      ),
    ),
  );

  @override
  Widget build(BuildContext context) {
    final d = _data;
    final children = <Widget>[
      _header(d),
      _filterPanel(),
      ListingLimitField(
        api: widget.api,
        onChanged: () {
          widget.shortlist?.exclusions.value++; // My Search and Shortlist reload too
          _load();
        },
      ),
      CarSearchField(controller: _search, onChanged: (v) => setState(() => _query = v)),
    ];
    if (_error != null && d != null) {
      children.add(
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
          child: Text(
            L.t(
              'Could not update: $_error. Showing the last loaded list.',
              'Không cập nhật được: $_error. Đang hiện danh sách tải lần trước.',
            ),
            style: TextStyle(color: Theme.of(context).colorScheme.error),
          ),
        ),
      );
    }
    if (_loading && d == null) {
      children.add(
        const Center(
          child: Padding(padding: EdgeInsets.all(32), child: CircularProgressIndicator()),
        ),
      );
    } else if (d == null) {
      children.add(errorBox(context, _error ?? L.t('Unable to load vehicles.', 'Không tải được danh sách xe.'), _load));
    } else if (_v(d.cars).isEmpty && _v(d.potential).isEmpty && _v(d.mySearch).isEmpty && _v(d.unverified).isEmpty && _v(d.availabilityUnknown).isEmpty) {
      children.add(
        Padding(
          padding: const EdgeInsets.all(24),
          child: Text(
            L.t(
              _query.trim().isNotEmpty
                  ? 'No car in the list matches "${_query.trim()}".'
                  : 'No matching vehicles right now. Only listings verified as currently advertised are shown.',
              _query.trim().isNotEmpty
                  ? 'Không có xe nào khớp "${_query.trim()}".'
                  : 'Hiện chưa có xe phù hợp. Chỉ hiện các tin đã xác minh còn đang rao.',
            ),
            textAlign: TextAlign.center,
          ),
        ),
      );
    } else {
      children.addAll([
        sectionTitle(
          context,
          L.t('Confirmed Matches', 'Xe đạt (Confirmed)'),
          L.t(
            'All currently verified qualifying cars — new first, then make A–Z, newest year, lowest price',
            'Tất cả xe đang được xác minh còn rao và đạt tiêu chí — xe mới trước, rồi hãng A–Z, năm mới nhất, giá thấp nhất',
          ),
          key: const Key('confirmed-title'),
          count: _v(d.cars).length,
          countKey: const Key('confirmed-count'),
        ),
        if (_v(d.cars).isEmpty)
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
            child: Text(L.t('No confirmed matches right now.', 'Hiện chưa có xe đạt đủ điều kiện.')),
          ),
        for (final c in _v(d.cars))
          CarCard(key: Key('car-${c.id}'), car: c, onOpen: _open, shortlist: widget.shortlist),
        if (_v(d.mySearch).isNotEmpty) ...[
          sectionTitle(
            context,
            L.t('My Car Search Matches', 'Xe khớp tìm kiếm riêng (My Car Search)'),
            L.t(
              'From your saved searches (My Car Search tab) — all ${_v(d.mySearch).length} shown',
              'Theo tìm kiếm bạn đã lưu (tab Tìm riêng) — hiện đủ ${_v(d.mySearch).length} xe',
            ),
            key: const Key('mysearch-title'),
            count: _v(d.mySearch).length,
          ),
          for (final c in _v(d.mySearch))
            CarCard(
              key: Key('ms-${c.id}'),
              car: c,
              onOpen: _open,
              viewKey: 'ms-view-${c.id}',
              shortlist: widget.shortlist,
            ),
        ],
        ...[
          sectionTitle(
            context,
            L.t('Closest Potential Matches', 'Xe gần đạt (Potential)'),
            L.t(
              'All currently verified potential matches — check the marked items with the seller',
              'Tất cả xe Potential đã được xác minh còn rao — hãy hỏi người bán các mục được đánh dấu',
            ),
            key: const Key('potential-title'),
            count: _v(d.potential).length,
            countKey: const Key('potential-count'),
          ),
          if (_v(d.potential).isEmpty)
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
              child: Text(L.t('No potential matches right now.', 'Hiện chưa có xe gần đạt.')),
            ),
          for (final c in _v(d.potential))
            CarCard(key: Key('car-${c.id}'), car: c, onOpen: _open, shortlist: widget.shortlist),
          // Same list, labelled: availability not yet confirmed. Never counted as confirmed or potential.
          for (final c in _v(d.availabilityUnknown)) ...[
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 4, 16, 0),
              child: Text(
                L.t('Availability unconfirmed', 'Chưa rõ còn bán'),
                key: Key('avail-unknown-label-${c.id}'),
                style: Theme.of(context).textTheme.labelMedium,
              ),
            ),
            CarCard(key: Key('avail-unknown-${c.id}'), car: c, onOpen: _open, shortlist: widget.shortlist),
          ],
        ],
        if (_v(d.unverified).isNotEmpty) ...[
          sectionTitle(
            context,
            L.t('Still tracking — awaiting verification', 'Vẫn theo dõi — đang chờ xác minh'),
            L.t(
              'These listings could not be checked temporarily. They are kept here and are not marked as sold.',
              'Các tin này tạm thời chưa kiểm tra được. Chúng vẫn được giữ ở đây và chưa bị đánh dấu là đã bán.',
            ),
            key: const Key('unverified-title'),
          ),
          for (final c in _v(d.unverified))
            CarCard(key: Key('unverified-${c.id}'), car: c, onOpen: _open, shortlist: widget.shortlist),
        ],
        const SizedBox(height: 16),
      ]);
    }
    return RefreshIndicator(
      onRefresh: _load,
      child: ListView(children: children),
    );
  }
}

Widget errorBox(BuildContext context, String msg, VoidCallback retry) => Padding(
  padding: const EdgeInsets.all(24),
  child: Column(
    mainAxisSize: MainAxisSize.min,
    children: [
      Icon(Icons.cloud_off, size: 40, color: Theme.of(context).colorScheme.error),
      const SizedBox(height: 8),
      Text(msg, textAlign: TextAlign.center),
      const SizedBox(height: 8),
      OutlinedButton(onPressed: retry, child: Text(L.t('Try again', 'Thử lại'))),
    ],
  ),
);

Widget sectionTitle(BuildContext context, String title, String subtitle, {Key? key, int? count, Key? countKey}) =>
    Padding(
      key: key,
      padding: const EdgeInsets.fromLTRB(16, 12, 16, 4),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(title, style: Theme.of(context).textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w700)),
          if (count != null)
            Text(
              L.t('Total: $count ${count == 1 ? 'car' : 'cars'}', 'Tổng số: $count xe'),
              key: countKey,
              style: Theme.of(context).textTheme.titleSmall?.copyWith(color: Theme.of(context).colorScheme.primary),
            ),
          Text(subtitle, style: Theme.of(context).textTheme.bodySmall),
        ],
      ),
    );

/// Default price "To" of the Cars filter (owner 2026-12-08).
const defaultPriceTo = 35000;

/// Display order (owner 2026-12-12): new cars first, then the cheapest compared with the market (lowest
/// price-vs-market %; cars without a market comparison after those with one), then make (and model) A–Z, newest year
/// first, lowest advertised price first; ties keep the server order.
///
/// Owner 2026-12-23: the Sort box under the search field can instead order by one key — cheapest vs market, newest
/// year, newest listed (first found by the server), lowest price or lowest km. Cars without that value go last; ties
/// keep the default order. The choice is shared by Cars, My Search and Shortlist.
final carSortMode = ValueNotifier<String>('default');

List<Car> sortCars(List<Car> l, [String? mode]) {
  final idx = {for (var i = 0; i < l.length; i++) l[i].id: i};
  int byDefault(Car a, Car b) {
    if (a.isNew != b.isNew) return a.isNew ? -1 : 1;
    if (a.marketPct != b.marketPct) {
      if (a.marketPct == null) return 1;
      if (b.marketPct == null) return -1;
      return a.marketPct!.compareTo(b.marketPct!);
    }
    final n = a.name.toLowerCase().compareTo(b.name.toLowerCase());
    if (n != 0) return n;
    final y = (b.year ?? 0).compareTo(a.year ?? 0);
    if (y != 0) return y;
    final p = (a.priceNzd ?? 1 << 30).compareTo(b.priceNzd ?? 1 << 30);
    return p != 0 ? p : idx[a.id]!.compareTo(idx[b.id]!);
  }

  // nulls last; `desc` puts the largest value first
  int key<T extends Comparable<Object>>(Car a, Car b, T? Function(Car) f, {bool desc = false}) {
    final x = f(a), y = f(b);
    if (x != y) {
      if (x == null) return 1;
      if (y == null) return -1;
      final c = x.compareTo(y);
      if (c != 0) return desc ? -c : c;
    }
    return byDefault(a, b);
  }

  final m = mode ?? carSortMode.value;
  final int Function(Car, Car) cmp = switch (m) {
    'market' => (a, b) => key<num>(a, b, (c) => c.marketPct),
    'year' => (a, b) => key<num>(a, b, (c) => c.year, desc: true),
    'listed' => (a, b) => key<String>(a, b, (c) => c.firstSeenAt, desc: true),
    'price' => (a, b) => key<num>(a, b, (c) => c.priceNzd),
    'km' => (a, b) => key<num>(a, b, (c) => c.odometerKm),
    _ => byDefault,
  };
  return [...l]..sort(cmp);
}

/// Sort choices (value, English, Vietnamese).
const carSortChoices = [
  ('default', 'Default (new first)', 'Mặc định (xe mới trước)'),
  ('market', 'Cheapest vs market', '% rẻ hơn thị trường'),
  ('year', 'Newest year', 'Năm sản xuất mới nhất'),
  ('listed', 'Newest listed', 'Tin đăng mới nhất'),
  ('price', 'Lowest price', 'Giá rao thấp nhất'),
  ('km', 'Lowest km', 'Km ít nhất'),
];

/// Search box (owner 2026-12-08): every word typed must appear in the car's name, year, fuel, source or price.
bool carMatchesQuery(Car c, String query) {
  final words = query.toLowerCase().split(RegExp(r'\s+')).where((w) => w.isNotEmpty);
  if (words.isEmpty) return true;
  final text = [
    c.name,
    c.year?.toString() ?? '',
    c.fuel ?? '',
    c.powertrain ?? '',
    c.sourceName ?? c.source ?? '',
    c.priceNzd?.toString() ?? '',
  ].join(' ').toLowerCase();
  return words.every(text.contains);
}

/// Owner 2026-12-09: "Listing limit: [30] days" between the filter and the search box. Cars first seen longer ago
/// are no longer shown (nor e-mailed) even while their advert is live. Stored on the server; default 30.
class ListingLimitField extends StatefulWidget {
  const ListingLimitField({super.key, required this.api, required this.onChanged});
  final ApiClient api;
  final VoidCallback onChanged;

  @override
  State<ListingLimitField> createState() => _ListingLimitFieldState();
}

class _ListingLimitFieldState extends State<ListingLimitField> {
  final _c = TextEditingController();
  final _focus = FocusNode();
  ListingLimit? _limit;
  String? _error;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    _focus.addListener(() {
      if (!_focus.hasFocus) _save();
    });
    _load();
  }

  @override
  void dispose() {
    _c.dispose();
    _focus.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    try {
      final l = await widget.api.listingLimit();
      if (!mounted) return;
      setState(() => _limit = l);
      _c.text = '${l.days}';
    } on ApiException {
      // an older server without the listing limit: the field stays hidden
    }
  }

  Future<void> _save() async {
    final cur = _limit;
    if (cur == null || _busy) return;
    final v = int.tryParse(_c.text.trim());
    if (v == null || v < 1 || v > cur.max) {
      setState(() => _error = L.t('1 to ${cur.max} days', 'Từ 1 đến ${cur.max} ngày'));
      return;
    }
    if (v == cur.days) {
      setState(() => _error = null);
      return;
    }
    setState(() => _busy = true);
    try {
      final l = await widget.api.setListingLimit(v);
      if (!mounted) return;
      setState(() {
        _limit = l;
        _error = null;
      });
      widget.onChanged();
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l = _limit;
    if (l == null) return const SizedBox.shrink();
    final small = Theme.of(context).textTheme.bodySmall;
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Text(L.t('Listing limit: ', 'Thời hạn tin: '), style: const TextStyle(fontWeight: FontWeight.w600)),
              SizedBox(
                width: 72,
                child: TextField(
                  key: const Key('age-days'),
                  controller: _c,
                  focusNode: _focus,
                  enabled: !_busy,
                  keyboardType: TextInputType.number,
                  textAlign: TextAlign.center,
                  textInputAction: TextInputAction.done,
                  inputFormatters: [FilteringTextInputFormatter.digitsOnly, LengthLimitingTextInputFormatter(4)],
                  onSubmitted: (_) => _save(),
                  decoration: const InputDecoration(isDense: true, border: OutlineInputBorder()),
                ),
              ),
              const SizedBox(width: 8),
              Text(L.t('days', 'ngày')),
            ],
          ),
          Padding(
            padding: const EdgeInsets.only(top: 2),
            child: Text(
              _error ??
                  L.t(
                    'Cars first found more than ${l.days} days ago are hidden (${l.hidden} now), then deleted from the '
                        'server. Shortlisted cars stay.',
                    'Xe được tìm thấy lần đầu quá ${l.days} ngày bị ẩn (hiện ${l.hidden} xe), rồi bị xoá khỏi máy chủ. '
                        'Xe đã chọn vẫn giữ.',
                  ),
              key: const Key('age-note'),
              style: _error == null ? small : small?.copyWith(color: Theme.of(context).colorScheme.error),
            ),
          ),
        ],
      ),
    );
  }
}

/// The search field shown above a list of cars.
class CarSearchField extends StatelessWidget {
  const CarSearchField({super.key, required this.controller, required this.onChanged, this.fieldKey = 'car-search'});
  final TextEditingController controller;
  final ValueChanged<String> onChanged;
  final String fieldKey;

  @override
  Widget build(BuildContext context) =>
      Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [_field(), _sort()]);

  /// Owner 2026-12-23: Sort box under the search field (shared by the three lists).
  Widget _sort() => Padding(
    padding: const EdgeInsets.fromLTRB(12, 4, 12, 4),
    child: ValueListenableBuilder<String>(
      valueListenable: carSortMode,
      builder: (context, mode, _) => DropdownButtonFormField<String>(
        key: Key('$fieldKey-sort'),
        initialValue: mode,
        isExpanded: true,
        decoration: InputDecoration(
          isDense: true,
          labelText: L.t('Sort', 'Sắp xếp'),
          prefixIcon: const Icon(Icons.sort),
          border: const OutlineInputBorder(),
        ),
        items: [for (final (v, en, vi) in carSortChoices) DropdownMenuItem(value: v, child: Text(L.t(en, vi)))],
        onChanged: (v) {
          if (v == null) return;
          carSortMode.value = v;
          onChanged(controller.text); // the list rebuilds in the new order
        },
      ),
    ),
  );

  Widget _field() => Padding(
    padding: const EdgeInsets.fromLTRB(12, 8, 12, 4),
    child: ListenableBuilder(
      listenable: controller,
      builder: (context, _) => TextField(
        key: Key(fieldKey),
        controller: controller,
        onChanged: onChanged,
        textInputAction: TextInputAction.search,
        decoration: InputDecoration(
          isDense: true,
          prefixIcon: const Icon(Icons.search),
          hintText: L.t('Search the list (e.g. Outlander 2021)', 'Tìm trong danh sách (vd. Outlander 2021)'),
          border: const OutlineInputBorder(),
          suffixIcon: controller.text.isEmpty
              ? null
              : IconButton(
                  key: Key('$fieldKey-clear'),
                  tooltip: L.t('Clear', 'Xoá'),
                  icon: const Icon(Icons.clear),
                  onPressed: () {
                    controller.clear();
                    onChanged('');
                  },
                ),
        ),
      ),
    ),
  );
}

/// One car. Owner 2026-12-09: compact by default — name, year, km, fuel, price, search source; the "+" at the end
/// shows the rest (status, score, matched searches, open items). Tapping the name opens the listing.
class CarCard extends StatefulWidget {
  const CarCard({super.key, required this.car, required this.onOpen, this.viewKey, this.shortlist, this.trailing});
  final Car car;
  final void Function(Car) onOpen;
  final String? viewKey;
  final ShortlistModel? shortlist; // shows the tick box that moves the car into the Shortlist tab
  final Widget? trailing; // instead of that box (the Shortlist tab's own selection box)

  @override
  State<CarCard> createState() => _CarCardState();
}

class _CarCardState extends State<CarCard> {
  bool _open = false;

  @override
  Widget build(BuildContext context) {
    final c = widget.car;
    final shortlist = widget.shortlist;
    final trailing = widget.trailing;
    // New in the latest daily search (owner 2026-12-07): only the title is light blue (readable in light and dark mode)
    final blue = c.isNew ? Colors.lightBlue : null;
    return Card(
      key: c.isNew ? Key('new-${c.id}') : null,
      margin: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Expanded(
                  child: Padding(
                    padding: EdgeInsets.only(top: shortlist == null && trailing == null ? 0 : 10),
                    // owner 2026-12-09: tapping the car's name opens the listing (no separate View Listing button)
                    child: InkWell(
                      key: Key(widget.viewKey ?? 'view-${c.id}'),
                      onTap: () => widget.onOpen(c),
                      child: Text(
                        c.name,
                        style: TextStyle(fontSize: 16, fontWeight: FontWeight.w600, color: blue),
                      ),
                    ),
                  ),
                ),
                if (trailing != null) trailing else if (shortlist != null) ShortlistBox(model: shortlist, id: c.id),
              ],
            ),
            const SizedBox(height: 4),
            Text(L.t('Year: ', 'Năm: ') + (c.year?.toString() ?? L.t('unknown', 'chưa rõ'))),
            Text(L.t('Odometer: ', 'Số km: ') + formatKm(c.odometerKm)),
            if (c.nzOwners != null) Text('${L.t('Owner: ', 'Owner: ')}${c.nzOwners}', key: Key('owners-${c.id}')),
            Text(L.t('Fuel: ', 'Nhiên liệu: ') + (c.fuel ?? L.t('unknown', 'chưa rõ'))),
            Text(L.t('Colour: ', 'Màu: ') + (c.colour ?? L.t('not stated', 'không ghi')), key: Key('colour-${c.id}')),
            Text(L.t('Price: ', 'Giá: ') + formatCarPrice(c)),
            if (formatMarket(c) case final m?)
              Text(
                m,
                key: Key('market-${c.id}'),
                style: TextStyle(
                  fontSize: 13,
                  // cheaper = green, dearer = red, about the same = default colour
                  color: c.marketPct! < -2 ? Colors.green.shade600 : (c.marketPct! > 2 ? Colors.red.shade400 : null),
                ),
              ),
            Row(
              children: [
                Expanded(
                  child: (c.sourceName ?? c.source)?.isNotEmpty == true
                      ? Text(
                          L.t('Search source: ', 'Nguồn tìm kiếm: ') + (c.sourceName ?? c.source!),
                          key: Key('source-name-${c.id}'),
                        )
                      : const SizedBox.shrink(),
                ),
                IconButton(
                  key: Key('more-${c.id}'),
                  tooltip: _open ? L.t('Less', 'Thu gọn') : L.t('More details', 'Xem thêm'),
                  visualDensity: VisualDensity.compact,
                  icon: Icon(_open ? Icons.remove_circle_outline : Icons.add_circle_outline),
                  onPressed: () => setState(() => _open = !_open),
                ),
              ],
            ),
            if (_open) ..._details(context, c),
          ],
        ),
      ),
    );
  }

  List<Widget> _details(BuildContext context, Car c) {
    final small = Theme.of(context).textTheme.bodySmall;
    return [
      if (c.status == 'temporarily_unavailable' || c.status == 'verification_failed' || c.status == 'unknown')
        Padding(
          padding: const EdgeInsets.only(bottom: 6),
          child: Row(
            children: [
              const Icon(Icons.cloud_off, size: 16),
              const SizedBox(width: 5),
              Expanded(
                child: Text(
                  L.t(
                    'Temporarily unverified — still tracked; not marked sold',
                    'Tạm thời chưa xác minh được — vẫn theo dõi, chưa đánh dấu đã bán',
                  ),
                  key: Key('tracking-status-${c.id}'),
                  style: small?.copyWith(fontWeight: FontWeight.w600),
                ),
              ),
            ],
          ),
        ),
      if (c.score != null || c.completeness != null)
        Text(
          [
            if (c.score != null) L.t('Score ${c.score!.round()}/100', 'Điểm ${c.score!.round()}/100'),
            if (c.completeness != null)
              L.t('evidence ${c.completeness!.round()}% complete', 'bằng chứng đầy đủ ${c.completeness!.round()}%'),
          ].join(' · '),
          key: Key('score-${c.id}'),
          style: small,
        ),
      if (c.matchedSearches.isNotEmpty)
        Text('Matches: ${c.matchedSearches.join(', ')}', key: Key('matched-${c.id}'), style: small),
      if (c.source == 'trademe_email')
        Text(
          L.t(
            'Source: Trade Me alert e-mail (partial coverage; availability not re-checked)',
            'Nguồn: email cảnh báo Trade Me (chỉ bao phủ một phần; chưa kiểm tra lại còn bán)',
          ),
          key: Key('tm-source-${c.id}'),
          style: small,
        ),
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
                  L.t('Not yet verified: ', 'Chưa xác minh: ') + c.uncertainties.map(L.server).join(', '),
                  style: small,
                ),
              ),
            ],
          ),
        ),
    ];
  }
}

/// Km entry dialog (thousand km). It owns its text controller, so the controller lives exactly as long as the dialog.
class _KmDialog extends StatefulWidget {
  const _KmDialog({required this.title, required this.initial, required this.allowAny, this.price = false});
  final String title;
  final String initial;
  final bool allowAny;
  final bool price; // NZD instead of thousand km

  @override
  State<_KmDialog> createState() => _KmDialogState();
}

class _KmDialogState extends State<_KmDialog> {
  late final _c = TextEditingController(text: widget.initial);

  @override
  void dispose() {
    _c.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: Text(widget.title),
    content: TextField(
      key: Key(widget.price ? 'price-input' : 'km-input'),
      controller: _c,
      autofocus: true,
      keyboardType: TextInputType.number,
      inputFormatters: [FilteringTextInputFormatter.digitsOnly, LengthLimitingTextInputFormatter(widget.price ? 7 : 4)],
      decoration: InputDecoration(
        prefixText: widget.price ? r'$ ' : null,
        suffixText: widget.price ? 'NZD' : '000 km',
        hintText: widget.allowAny ? L.t('Any', 'Bất kỳ') : '0',
        border: const OutlineInputBorder(),
      ),
      onSubmitted: (v) => Navigator.pop(context, v),
    ),
    actions: [
      TextButton(onPressed: () => Navigator.pop(context), child: Text(L.t('Cancel', 'Huỷ'))),
      FilledButton(
        key: Key(widget.price ? 'price-ok' : 'km-ok'),
        onPressed: () => Navigator.pop(context, _c.text),
        child: const Text('OK'),
      ),
    ],
  );
}
