import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'api.dart';
import 'cars_tab.dart';
import 'widgets.dart';

/// My Car Search: the owner's own saved searches (stored on the server, run daily). Matches form a separate,
/// unlimited list; Auckland, the colour rule and "verified currently advertised" always apply.
class MySearchTab extends StatefulWidget {
  const MySearchTab({super.key, required this.api, required this.launcher, required this.onUnauthorized});
  final ApiClient api;
  final LinkLauncher launcher;
  final Future<void> Function() onUnauthorized;

  @override
  State<MySearchTab> createState() => _MySearchTabState();
}

class _MySearchTabState extends State<MySearchTab> {
  List<SavedSearch>? _searches;
  List<Car> _matches = const [];
  Catalog? _catalog;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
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
        title: const Text('Delete search?'),
        content: Text('"${s.name}" will be deleted.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
          FilledButton(
            key: const Key('confirm-delete'),
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('Delete'),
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
    String range(int? a, int? b, String Function(int) f) =>
        a == null && b == null ? 'Any' : '${a == null ? 'Any' : f(a)} – ${b == null ? 'Any' : f(b)}';
    final label = {
      for (final c in [...?cat?.bodies, ...?cat?.fuels]) c.id: c.label,
    };
    return [
      switch (s.condition) {
        'used' => 'Used',
        'new' => 'New',
        _ => 'New & Used',
      },
      [s.make ?? 'Any make', if (s.model != null) s.model!].join(' '),
      'Year ${range(s.yearMin, s.yearMax, (v) => '$v')}',
      'Price ${range(s.priceMin, s.priceMax, formatNzd)}',
      'Km ${range(s.kmMin, s.kmMax, (v) => formatThousands(v))}',
      'Body ${s.body.isEmpty ? 'Any' : s.body.map((b) => label[b] ?? b).join(', ')}',
      'Fuel ${s.fuel.isEmpty ? 'Any' : s.fuel.map((b) => label[b] ?? b).join(', ')}',
    ].join(' · ');
  }

  Future<void> _open(Car c) async {
    final ok = await widget.launcher.open(c.url);
    if (!ok && mounted) {
      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Could not open the listing link.')));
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
        label: const Text('New search'),
      ),
      body: RefreshIndicator(
        onRefresh: _load,
        child: ListView(
          padding: const EdgeInsets.only(bottom: 88),
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 12, 16, 4),
              child: Text(
                'Your own searches, like Trade Me filters. They run with the daily search and Refresh Now; matches are '
                'listed separately (no limit). Always applied: Auckland, no black or blue cars, verified listing.',
                style: Theme.of(context).textTheme.bodySmall,
              ),
            ),
            if (_error != null)
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: 16),
                child: Text(_error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
              ),
            if (list.isEmpty)
              const Padding(padding: EdgeInsets.all(16), child: Text('No saved searches yet. Tap "New search".')),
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
                        tooltip: 'Delete',
                        icon: const Icon(Icons.delete_outline),
                        onPressed: () => _delete(s),
                      ),
                    ],
                  ),
                ),
              ),
            sectionTitle(
              context,
              'My Car Search Matches',
              _matches.isEmpty ? 'No verified matches right now' : '${_matches.length} verified listing(s)',
              key: const Key('ms-tab-title'),
            ),
            for (final c in _matches)
              CarCard(key: Key('mst-${c.id}'), car: c, onOpen: _open, viewKey: 'mst-view-${c.id}'),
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
      if (mounted) setState(() => _error = 'Saving failed: ${e.message}');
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
          hintText: 'Any',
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
          const DropdownMenuItem<int?>(value: null, child: Text('Any')),
          for (final y in years) DropdownMenuItem<int?>(value: y, child: Text('$y')),
        ],
        onChanged: (x) => setState(() => on(x)),
      ),
    );
    const gap = SizedBox(height: 12);
    return Scaffold(
      appBar: AppBar(title: Text(widget.initial?.id == null ? 'New search' : 'Edit search')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          TextField(
            key: const Key('s-name'),
            controller: _name,
            maxLength: 60,
            decoration: const InputDecoration(labelText: 'Search name', border: OutlineInputBorder(), isDense: true),
          ),
          SegmentedButton<String>(
            key: const Key('s-condition'),
            segments: const [
              ButtonSegment(value: 'any', label: Text('New & Used')),
              ButtonSegment(value: 'used', label: Text('Used')),
              ButtonSegment(value: 'new', label: Text('New')),
            ],
            selected: {s.condition},
            onSelectionChanged: (v) => setState(() => s.condition = v.first),
          ),
          gap,
          DropdownButtonFormField<String?>(
            key: const Key('s-make'),
            initialValue: s.make,
            isExpanded: true,
            decoration: const InputDecoration(labelText: 'Make', border: OutlineInputBorder(), isDense: true),
            items: [
              const DropdownMenuItem<String?>(value: null, child: Text('Any make')),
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
              labelText: 'Model',
              border: const OutlineInputBorder(),
              isDense: true,
              helperText: s.make == null ? 'Choose a make first' : null,
            ),
            items: [
              const DropdownMenuItem<String?>(value: null, child: Text('Any model')),
              for (final m in models) DropdownMenuItem<String?>(value: m, child: Text(m)),
            ],
            onChanged: s.make == null ? null : (v) => setState(() => s.model = v),
          ),
          gap,
          Row(
            children: [
              year('Year from', s.yearMin, (v) => s.yearMin = v, 's-year-min'),
              const SizedBox(width: 8),
              year('Year to', s.yearMax, (v) => s.yearMax = v, 's-year-max'),
            ],
          ),
          gap,
          Row(
            children: [
              num('Price from', _pMin, 's-price-min', prefix: '\$'),
              const SizedBox(width: 8),
              num('Price to', _pMax, 's-price-max', prefix: '\$'),
            ],
          ),
          gap,
          Row(children: [num('Km from', _kMin, 's-km-min'), const SizedBox(width: 8), num('Km to', _kMax, 's-km-max')]),
          gap,
          MultiSelectField(
            key: const Key('s-body'),
            label: 'Body style',
            choices: widget.catalog.bodies,
            selected: s.body,
            anyWhenEmpty: true,
            onChanged: (v) => setState(() => s.body = v),
          ),
          gap,
          MultiSelectField(
            key: const Key('s-fuel'),
            label: 'Fuel type',
            choices: widget.catalog.fuels,
            selected: s.fuel,
            anyWhenEmpty: true,
            onChanged: (v) => setState(() => s.fuel = v),
          ),
          SwitchListTile(
            key: const Key('s-enabled'),
            contentPadding: EdgeInsets.zero,
            title: const Text('Enabled'),
            value: s.enabled,
            onChanged: (v) => setState(() => s.enabled = v),
          ),
          Text(
            'Location is always Auckland. Black and blue cars are never shown. Current sources list used cars only.',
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
            child: Text(_saving ? 'Saving…' : 'Save search'),
          ),
        ],
      ),
    );
  }
}
