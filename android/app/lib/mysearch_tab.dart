import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'api.dart';
import 'cars_tab.dart';
import 'l10n.dart';
import 'shortlist.dart';
import 'widgets.dart';

/// My Car Search: the owner's own saved searches (stored on the server, run daily). Matches form a separate,
/// unlimited list; Auckland, the colour rule and "verified currently advertised" always apply.
class MySearchTab extends StatefulWidget {
  const MySearchTab({
    super.key,
    required this.api,
    required this.launcher,
    required this.onUnauthorized,
    this.shortlist,
  });
  final ShortlistModel? shortlist;
  final ApiClient api;
  final LinkLauncher launcher;
  final Future<void> Function() onUnauthorized;

  @override
  State<MySearchTab> createState() => _MySearchTabState();
}

class _MySearchTabState extends State<MySearchTab> {
  List<SavedSearch>? _searches;
  List<Car> _matches = const [];
  List<Car> get _visible => sortCars([
    for (final c in _matches)
      if (!(widget.shortlist?.contains(c.id) ?? false) && carMatchesQuery(c, _query)) c,
  ]);
  String _query = '';
  final _search = TextEditingController();
  void _onShortlist() {
    if (mounted) setState(() {});
  }

  Catalog? _catalog;
  String? _error;

  @override
  void initState() {
    super.initState();
    widget.shortlist?.addListener(_onShortlist); // cars moved to the Shortlist leave this list
    _load();
  }

  @override
  void dispose() {
    widget.shortlist?.removeListener(_onShortlist);
    _search.dispose();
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
    await _guard(() async {
      final r = await Future.wait([widget.api.searches(), widget.api.cars()]);
      if (!mounted) return;
      widget.shortlist?.syncFrom((r[1] as CarsResponse).mySearch);
      setState(() {
        _searches = r[0] as List<SavedSearch>;
        _matches = (r[1] as CarsResponse).mySearch;
        _error = null;
      });
    });
  }

  Future<Catalog?> _cat() async {
    if (_catalog != null) return _catalog;
    await _guard(() async => _catalog = await widget.api.catalog());
    return _catalog;
  }

  Future<void> _edit(SavedSearch? s) async {
    final cat = await _cat();
    if (cat == null || !mounted) return;
    final saved = await Navigator.of(context).push<bool>(
      MaterialPageRoute(
        fullscreenDialog: true,
        builder: (_) => SearchEditor(api: widget.api, catalog: cat, initial: s?.copy()),
      ),
    );
    if (saved == true) await _load();
  }

  Future<void> _toggle(SavedSearch s, bool v) async {
    final c = s.copy()..enabled = v;
    await _guard(() async {
      await widget.api.saveSearch(c);
      await _load();
    });
  }

  Future<void> _delete(SavedSearch s) async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(L.t('Delete search?', 'Xoá tìm kiếm?')),
        content: Text(L.t('"${s.name}" will be deleted.', '"${s.name}" sẽ bị xoá.')),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: Text(L.t('Cancel', 'Huỷ'))),
          FilledButton(
            key: const Key('confirm-delete'),
            onPressed: () => Navigator.pop(ctx, true),
            child: Text(L.t('Delete', 'Xoá')),
          ),
        ],
      ),
    );
    if (ok != true) return;
    await _guard(() async {
      await widget.api.deleteSearch(s.id!);
      await _load();
    });
  }

  static String describe(SavedSearch s, Catalog? cat) {
    final any = L.t('Any', 'Bất kỳ');
    String range(int? a, int? b, String Function(int) f) =>
        a == null && b == null ? any : '${a == null ? any : f(a)} – ${b == null ? any : f(b)}';
    final label = {
      for (final c in [...?cat?.bodies, ...?cat?.fuels]) c.id: L.choice(c.id, c.label),
    };
    return [
      switch (s.condition) {
        'used' => L.t('Used', 'Xe cũ'),
        'new' => L.t('New', 'Xe mới'),
        _ => L.t('New & Used', 'Mới & cũ'),
      },
      [s.make ?? L.t('Any make', 'Mọi hãng'), if (s.model != null) s.model!].join(' '),
      '${L.t('Year ', 'Năm ')}${range(s.yearMin, s.yearMax, (v) => '$v')}',
      '${L.t('Price ', 'Giá ')}${range(s.priceMin, s.priceMax, formatNzd)}',
      '${L.t('Km ', 'Km ')}${range(s.kmMin, s.kmMax, (v) => formatThousands(v))}',
      '${L.t('Body ', 'Thân xe ')}${s.body.isEmpty ? any : s.body.map((b) => label[b] ?? b).join(', ')}',
      '${L.t('Fuel ', 'Nhiên liệu ')}${s.fuel.isEmpty ? any : s.fuel.map((b) => label[b] ?? b).join(', ')}',
    ].join(' · ');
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

  @override
  Widget build(BuildContext context) {
    final list = _searches;
    if (list == null) {
      return _error == null
          ? const Center(child: CircularProgressIndicator())
          : Center(child: errorBox(context, _error!, _load));
    }
    return Scaffold(
      floatingActionButton: FloatingActionButton.extended(
        key: const Key('add-search'),
        onPressed: list.length >= 20 ? null : () => _edit(null),
        icon: const Icon(Icons.add),
        label: Text(L.t('New search', 'Tìm kiếm mới')),
      ),
      body: RefreshIndicator(
        onRefresh: _load,
        child: ListView(
          padding: const EdgeInsets.only(bottom: 88),
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 12, 16, 4),
              child: Text(
                L.t(
                  'Your own searches, like Trade Me filters. They run with the daily search and Refresh Now; matches are '
                      'listed separately (no limit). Always applied: Auckland, no black or blue cars, verified listing.',
                  'Các tìm kiếm riêng của bạn, giống bộ lọc Trade Me. Chúng chạy cùng lần tìm hằng ngày và Refresh Now; '
                      'xe khớp được liệt kê riêng (không giới hạn). Luôn áp dụng: Auckland, không xe đen/xanh dương, tin đã xác minh.',
                ),
                style: Theme.of(context).textTheme.bodySmall,
              ),
            ),
            if (_error != null)
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: 16),
                child: Text(_error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
              ),
            if (list.isEmpty)
              Padding(
                padding: const EdgeInsets.all(16),
                child: Text(
                  L.t('No saved searches yet. Tap "New search".', 'Chưa có tìm kiếm nào. Nhấn "Tìm kiếm mới".'),
                ),
              ),
            for (final s in list)
              Card(
                key: Key('search-${s.id}'),
                margin: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
                child: ListTile(
                  title: Text(s.name),
                  subtitle: Text(describe(s, _catalog)),
                  isThreeLine: true,
                  onTap: () => _edit(s),
                  trailing: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Switch(key: Key('search-on-${s.id}'), value: s.enabled, onChanged: (v) => _toggle(s, v)),
                      IconButton(
                        key: Key('search-del-${s.id}'),
                        tooltip: L.t('Delete', 'Xoá'),
                        icon: const Icon(Icons.delete_outline),
                        onPressed: () => _delete(s),
                      ),
                    ],
                  ),
                ),
              ),
            if (_matches.isNotEmpty)
              CarSearchField(controller: _search, fieldKey: 'ms-search', onChanged: (v) => setState(() => _query = v)),
            sectionTitle(
              context,
              L.t('My Car Search Matches', 'Xe khớp tìm kiếm riêng'),
              _visible.isEmpty
                  ? L.t('No verified matches right now', 'Hiện chưa có xe khớp đã xác minh')
                  : L.t('${_visible.length} verified listing(s)', '${_visible.length} tin đã xác minh'),
              key: const Key('ms-tab-title'),
            ),
            for (final c in _visible)
              CarCard(
                key: Key('mst-${c.id}'),
                car: c,
                onOpen: _open,
                viewKey: 'mst-view-${c.id}',
                shortlist: widget.shortlist,
              ),
          ],
        ),
      ),
    );
  }
}

/// Add / edit one saved search (New & Used, Make, Model (by make), Year, Price, Km, Body, Fuel; no Location).
class SearchEditor extends StatefulWidget {
  const SearchEditor({super.key, required this.api, required this.catalog, this.initial});
  final ApiClient api;
  final Catalog catalog;
  final SavedSearch? initial;

  @override
  State<SearchEditor> createState() => _SearchEditorState();
}

class _SearchEditorState extends State<SearchEditor> {
  late final SavedSearch s = widget.initial ?? SavedSearch(name: '');
  late final _name = TextEditingController(text: s.name);
  late final _pMin = TextEditingController(text: s.priceMin?.toString() ?? '');
  late final _pMax = TextEditingController(text: s.priceMax?.toString() ?? '');
  late final _kMin = TextEditingController(text: s.kmMin?.toString() ?? '');
  late final _kMax = TextEditingController(text: s.kmMax?.toString() ?? '');
  String? _error;
  bool _saving = false;

  @override
  void dispose() {
    for (final c in [_name, _pMin, _pMax, _kMin, _kMax]) {
      c.dispose();
    }
    super.dispose();
  }

  int? _int(TextEditingController c) => c.text.trim().isEmpty ? null : int.tryParse(c.text.trim());

  Future<void> _save() async {
    s
      ..name = _name.text.trim()
      ..priceMin = _int(_pMin)
      ..priceMax = _int(_pMax)
      ..kmMin = _int(_kMin)
      ..kmMax = _int(_kMax);
    final err = validateSearch(s, thisYear: DateTime.now().year);
    if (err != null) {
      setState(() => _error = err);
      return;
    }
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      await widget.api.saveSearch(s);
      if (mounted) Navigator.pop(context, true);
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = L.t('Saving failed: ', 'Lưu thất bại: ') + e.message);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final thisYear = DateTime.now().year;
    final years = [for (var y = thisYear + 1; y >= 1980; y--) y];
    final makes = widget.catalog.makes.keys.toList();
    final models = s.make == null ? const <String>[] : (widget.catalog.makes[s.make] ?? const <String>[]);
    Widget num(String label, TextEditingController c, String key, {String? prefix}) => Expanded(
      child: TextField(
        key: Key(key),
        controller: c,
        keyboardType: TextInputType.number,
        inputFormatters: [FilteringTextInputFormatter.digitsOnly, LengthLimitingTextInputFormatter(7)],
        decoration: InputDecoration(
          labelText: label,
          prefixText: prefix,
          hintText: L.t('Any', 'Bất kỳ'),
          border: const OutlineInputBorder(),
          isDense: true,
        ),
      ),
    );
    Widget year(String label, int? v, ValueChanged<int?> on, String key) => Expanded(
      child: DropdownButtonFormField<int?>(
        key: Key(key),
        initialValue: v,
        decoration: InputDecoration(labelText: label, border: const OutlineInputBorder(), isDense: true),
        items: [
          DropdownMenuItem<int?>(value: null, child: Text(L.t('Any', 'Bất kỳ'))),
          for (final y in years) DropdownMenuItem<int?>(value: y, child: Text('$y')),
        ],
        onChanged: (x) => setState(() => on(x)),
      ),
    );
    const gap = SizedBox(height: 12);
    return Scaffold(
      appBar: AppBar(
        title: Text(
          widget.initial?.id == null ? L.t('New search', 'Tìm kiếm mới') : L.t('Edit search', 'Sửa tìm kiếm'),
        ),
      ),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          TextField(
            key: const Key('s-name'),
            controller: _name,
            maxLength: 60,
            decoration: InputDecoration(
              labelText: L.t('Search name', 'Tên tìm kiếm'),
              border: const OutlineInputBorder(),
              isDense: true,
            ),
          ),
          SegmentedButton<String>(
            key: const Key('s-condition'),
            segments: [
              ButtonSegment(value: 'any', label: Text(L.t('New & Used', 'Mới & cũ'))),
              ButtonSegment(value: 'used', label: Text(L.t('Used', 'Xe cũ'))),
              ButtonSegment(value: 'new', label: Text(L.t('New', 'Xe mới'))),
            ],
            selected: {s.condition},
            onSelectionChanged: (v) => setState(() => s.condition = v.first),
          ),
          gap,
          DropdownButtonFormField<String?>(
            key: const Key('s-make'),
            initialValue: s.make,
            isExpanded: true,
            decoration: InputDecoration(
              labelText: L.t('Make', 'Hãng'),
              border: const OutlineInputBorder(),
              isDense: true,
            ),
            items: [
              DropdownMenuItem<String?>(value: null, child: Text(L.t('Any make', 'Mọi hãng'))),
              for (final m in makes) DropdownMenuItem<String?>(value: m, child: Text(m)),
            ],
            onChanged: (v) => setState(() {
              s.make = v;
              s.model = null; // the model list depends on the make
            }),
          ),
          gap,
          DropdownButtonFormField<String?>(
            key: ValueKey('s-model-${s.make}'),
            initialValue: s.model,
            isExpanded: true,
            decoration: InputDecoration(
              labelText: L.t('Model', 'Dòng xe'),
              border: const OutlineInputBorder(),
              isDense: true,
              helperText: s.make == null ? L.t('Choose a make first', 'Chọn hãng trước') : null,
            ),
            items: [
              DropdownMenuItem<String?>(value: null, child: Text(L.t('Any model', 'Mọi dòng xe'))),
              for (final m in models) DropdownMenuItem<String?>(value: m, child: Text(m)),
            ],
            onChanged: s.make == null ? null : (v) => setState(() => s.model = v),
          ),
          gap,
          Row(
            children: [
              year(L.t('Year from', 'Năm từ'), s.yearMin, (v) => s.yearMin = v, 's-year-min'),
              const SizedBox(width: 8),
              year(L.t('Year to', 'Năm đến'), s.yearMax, (v) => s.yearMax = v, 's-year-max'),
            ],
          ),
          gap,
          Row(
            children: [
              num(L.t('Price from', 'Giá từ'), _pMin, 's-price-min', prefix: '\$'),
              const SizedBox(width: 8),
              num(L.t('Price to', 'Giá đến'), _pMax, 's-price-max', prefix: '\$'),
            ],
          ),
          gap,
          Row(
            children: [
              num(L.t('Km from', 'Km từ'), _kMin, 's-km-min'),
              const SizedBox(width: 8),
              num(L.t('Km to', 'Km đến'), _kMax, 's-km-max'),
            ],
          ),
          gap,
          MultiSelectField(
            key: const Key('s-body'),
            label: L.t('Body style', 'Kiểu thân xe'),
            choices: [for (final c in widget.catalog.bodies) Choice(c.id, L.choice(c.id, c.label))],
            selected: s.body,
            anyWhenEmpty: true,
            onChanged: (v) => setState(() => s.body = v),
          ),
          gap,
          MultiSelectField(
            key: const Key('s-fuel'),
            label: L.t('Fuel type', 'Nhiên liệu'),
            choices: [for (final c in widget.catalog.fuels) Choice(c.id, L.choice(c.id, c.label))],
            selected: s.fuel,
            anyWhenEmpty: true,
            onChanged: (v) => setState(() => s.fuel = v),
          ),
          SwitchListTile(
            key: const Key('s-enabled'),
            contentPadding: EdgeInsets.zero,
            title: Text(L.t('Enabled', 'Bật')),
            value: s.enabled,
            onChanged: (v) => setState(() => s.enabled = v),
          ),
          Text(
            L.t(
              'Location is always Auckland. Black and blue cars are never shown. Current sources list used cars only.',
              'Khu vực luôn là Auckland. Không bao giờ hiện xe màu đen/xanh dương. Các nguồn hiện tại chỉ có xe cũ.',
            ),
            style: Theme.of(context).textTheme.bodySmall,
          ),
          if (_error != null)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Text(
                _error!,
                key: const Key('s-error'),
                style: TextStyle(color: Theme.of(context).colorScheme.error),
              ),
            ),
          gap,
          FilledButton(
            key: const Key('s-save'),
            onPressed: _saving ? null : _save,
            child: Text(_saving ? L.t('Saving…', 'Đang lưu…') : L.t('Save search', 'Lưu tìm kiếm')),
          ),
        ],
      ),
    );
  }
}
