import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'api.dart';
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
  String _sig = '';
  String? _error;
  bool _loading = true;
  final _job = ValueNotifier<RefreshJob?>(null);
  RefreshJob? _lastFinished;
  Timer? _poll;
  // filter
  FilterInfo? _fi;
  OwnerFilters? _draft;
  bool _savingFilters = false;
  String? _filterMsg;
  final _kmFrom = TextEditingController();
  final _kmTo = TextEditingController();

  @override
  void initState() {
    super.initState();
    _load();
    _loadFilters();
  }

  @override
  void dispose() {
    _poll?.cancel();
    _job.dispose();
    _kmFrom.dispose();
    _kmTo.dispose();
    super.dispose();
  }

  Future<bool> _guard(Future<void> Function() f) async {
    try {
      await f();
      return true;
    } on ApiException catch (e) {
      if (e.unauthorized) {
        await widget.onUnauthorized();
        return false;
      }
      if (mounted) setState(() => _error = e.message);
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
    for (final l in [d.cars, d.mySearch, d.potential]) l.map((c) => c.signature).join(';'),
  ].join('#');

  Future<void> _load() async {
    if (_data == null) setState(() => _loading = true);
    await _guard(() async {
      final d = await widget.api.cars();
      if (!mounted) return;
      final sig = _signature(d);
      if (sig != _sig || _error != null || _data == null) {
        setState(() {
          _data = d;
          _sig = sig;
          _error = null;
        });
      }
      final r = d.refresh;
      if (r != null && !r.finished && _poll == null) _startPolling(r); // reconnect to a running job
    });
    if (mounted && _loading) setState(() => _loading = false);
  }

  void _startPolling(RefreshJob job) {
    _job.value = job;
    _poll?.cancel();
    _poll = Timer.periodic(widget.pollInterval, (_) async {
      final ok = await _guard(() async {
        final j = await widget.api.refreshStatus(job.jobId);
        if (!mounted) return;
        _job.value = j; // only the progress panel rebuilds
        if (j.finished) {
          _poll?.cancel();
          _poll = null;
          setState(() => _lastFinished = j);
          await _load();
        }
      });
      if (!ok) {
        _poll?.cancel();
        _poll = null;
      }
    });
  }

  Future<void> _refreshNow() async {
    await _guard(() async {
      final j = await widget.api.refresh();
      if (!mounted) return;
      if (_error != null) setState(() => _error = null);
      _startPolling(j);
    });
  }

  Future<void> _open(Car c) async {
    final ok = await widget.launcher.open(c.url);
    if (!ok && mounted) {
      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Could not open the listing link.')));
    }
  }

  // ---- filter ---------------------------------------------------------------------------------------
  void _setDraft(OwnerFilters f) {
    _draft = f;
    _kmFrom.text = f.kmFrom == null ? '' : (f.kmFrom! ~/ 1000).toString();
    _kmTo.text = f.kmTo == null ? '' : (f.kmTo! ~/ 1000).toString();
  }

  Future<void> _loadFilters() async {
    try {
      final fi = await widget.api.filters();
      if (!mounted) return;
      setState(() {
        _fi = fi;
        _setDraft(fi.filters.copy());
      });
    } on ApiException catch (e) {
      if (e.unauthorized) await widget.onUnauthorized();
      // an older server without /filters: the panel stays hidden
    }
  }

  int? _thousands(String s) => s.trim().isEmpty ? null : int.tryParse(s.trim())! * 1000;

  Future<void> _update() async {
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
      final fi = await widget.api.saveFilters(f);
      if (!mounted) return;
      setState(() {
        _fi = fi;
        _setDraft(fi.filters.copy());
        _filterMsg =
            'Saved. All stored listings were re-filtered${fi.reevaluatedInS != null ? ' in ${fi.reevaluatedInS!.toStringAsFixed(1)} s' : ''}; '
            'newly relevant listings are being re-checked now (no new search).';
      });
      await _load();
      if (fi.job != null && !fi.job!.finished) _startPolling(fi.job!);
    });
    if (mounted) setState(() => _savingFilters = false);
  }

  Widget _filterPanel() {
    final fi = _fi, f = _draft;
    if (fi == null || f == null) return const SizedBox.shrink();
    final thisYear = DateTime.now().year;
    final years = [for (var y = thisYear + 1; y >= 1990; y--) y];
    final changed = !f.sameAs(fi.filters);
    final fr = fi.fixedRules;
    final price = fr['max_price_nzd'] is int ? formatNzd(fr['max_price_nzd'] as int) : 'Settings';
    Widget yearBox(String label, int? v, ValueChanged<int?> on, String key) => Expanded(
      child: DropdownButtonFormField<int?>(
        key: Key(key),
        initialValue: v,
        isDense: true,
        decoration: InputDecoration(labelText: label, border: const OutlineInputBorder(), isDense: true),
        items: [
          const DropdownMenuItem<int?>(value: null, child: Text('Any')),
          for (final y in years) DropdownMenuItem<int?>(value: y, child: Text('$y')),
        ],
        onChanged: (x) => setState(() => on(x)),
      ),
    );
    Widget kmBox(String label, TextEditingController c, ValueChanged<int?> on, String key) => Expanded(
      child: TextField(
        key: Key(key),
        controller: c,
        keyboardType: TextInputType.number,
        inputFormatters: [FilteringTextInputFormatter.digitsOnly, LengthLimitingTextInputFormatter(4)],
        decoration: InputDecoration(
          labelText: label,
          suffixText: '× 1000 km',
          hintText: 'Any',
          border: const OutlineInputBorder(),
          isDense: true,
        ),
        onChanged: (s) => setState(() => on(_thousands(s))),
      ),
    );
    const gap = SizedBox(height: 10);
    return Card(
      margin: const EdgeInsets.fromLTRB(12, 8, 12, 4),
      child: ExpansionTile(
        key: const Key('filters'),
        title: const Text('Filters', style: TextStyle(fontWeight: FontWeight.w600)),
        subtitle: Text(
          '${f.fuels.join('/')} · ${f.yearFrom ?? 'Any'}–${f.yearTo ?? 'Any'} · '
          '${f.kmFrom == null ? 0 : f.kmFrom! ~/ 1000}–${f.kmTo == null ? 'Any' : f.kmTo! ~/ 1000}k km',
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
        ),
        childrenPadding: const EdgeInsets.fromLTRB(12, 0, 12, 12),
        children: [
          MultiSelectField(
            key: const Key('f-body'),
            label: 'Body',
            choices: fi.bodies,
            selected: f.bodies,
            onChanged: (v) => setState(() => f.bodies = v),
          ),
          gap,
          MultiSelectField(
            key: const Key('f-seats'),
            label: 'Seats',
            choices: fi.seats,
            selected: f.seats,
            onChanged: (v) => setState(() => f.seats = v),
          ),
          gap,
          Row(
            children: [
              yearBox('Year from', f.yearFrom, (v) => f.yearFrom = v, 'f-year-from'),
              const SizedBox(width: 8),
              yearBox('Year to', f.yearTo, (v) => f.yearTo = v, 'f-year-to'),
            ],
          ),
          gap,
          MultiSelectField(
            key: const Key('f-fuel'),
            label: 'Fuel',
            choices: fi.fuels,
            selected: f.fuels,
            onChanged: (v) => setState(() => f.fuels = v),
          ),
          gap,
          MultiSelectField(
            key: const Key('f-options'),
            label: 'Options (all selected are required)',
            choices: fi.options,
            selected: f.options,
            anyWhenEmpty: true,
            onChanged: (v) => setState(() => f.options = v),
          ),
          gap,
          MultiSelectField(
            key: const Key('f-origin'),
            label: 'Country of origin (brand)',
            choices: fi.origins,
            selected: f.origins,
            onChanged: (v) => setState(() => f.origins = v),
          ),
          gap,
          MultiSelectField(
            key: const Key('f-engine'),
            label: 'Engine size (this size or larger)',
            choices: fi.engineSizes,
            selected: [if (f.engineMinL != null) f.engineMinL!],
            single: true,
            anyWhenEmpty: true,
            onChanged: (v) => setState(() => f.engineMinL = v.isEmpty ? null : v.first),
          ),
          gap,
          Row(
            children: [
              kmBox('Kms from', _kmFrom, (v) => f.kmFrom = v ?? 0, 'f-km-from'),
              const SizedBox(width: 8),
              kmBox('Kms to', _kmTo, (v) => f.kmTo = v, 'f-km-to'),
            ],
          ),
          const SizedBox(height: 6),
          Text(
            'Always applied: Auckland · no black or blue cars · advertised price up to $price (Settings) · '
            'listing verified as currently advertised.',
            style: Theme.of(context).textTheme.bodySmall,
          ),
          const SizedBox(height: 8),
          Row(
            children: [
              TextButton(
                key: const Key('f-defaults'),
                onPressed: () => setState(() => _setDraft(fi.defaults.copy())),
                child: const Text('Defaults'),
              ),
              const Spacer(),
              FilledButton.icon(
                key: const Key('f-update'),
                onPressed: (!changed || _savingFilters) ? null : _update,
                icon: _savingFilters
                    ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2))
                    : const Icon(Icons.filter_alt),
                label: const Text('Update'),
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
    if (j != null && j.status == 'failed') return 'Last refresh failed${j.error != null ? ': ${j.error}' : ''}';
    final lf = _lastFinished;
    if (lf != null && lf.jobId == j?.jobId) {
      final dur = lf.duration;
      final partial = lf.status == 'partial' ? ' (some sources could not be checked)' : '';
      return 'Refresh finished${dur != null ? ' in ${formatDuration(dur)}' : ''}$partial · saved to History';
    }
    if (_data?.lastRunStatus == 'failed') {
      return 'Last collection failed${_data?.lastRunError != null ? ': ${_data!.lastRunError}' : ''}';
    }
    return 'Up to date';
  }

  Widget _header(CarsResponse? d) => Card(
    margin: const EdgeInsets.fromLTRB(12, 12, 12, 4),
    child: Padding(
      padding: const EdgeInsets.all(12),
      child: ValueListenableBuilder<RefreshJob?>(
        valueListenable: _job,
        builder: (context, j, _) {
          final running = j != null && !j.finished;
          return Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                '${d?.cars.length ?? 0} confirmed · ${d?.mySearch.length ?? 0} My Car Search · ${d?.potential.length ?? 0} potential',
                key: const Key('count'),
                style: Theme.of(context).textTheme.titleMedium,
              ),
              const SizedBox(height: 4),
              Text('Last check: ${d?.lastSuccessLocal ?? 'never'}', key: const Key('last-check')),
              Text('Last full search: ${d?.lastFullSearchLocal ?? 'never'}', key: const Key('last-full-search')),
              Text(
                'Next scheduled search: ${d == null ? '-' : (d.autoEnabled ? (d.nextUpdateLocal ?? '-') : 'automatic updates off')}',
              ),
              if (!running) Text('Status: ${_statusText(j)}', key: const Key('status')),
              if (running) ...[const SizedBox(height: 6), JobProgressPanel(job: j)],
              const SizedBox(height: 8),
              FilledButton.icon(
                key: const Key('refresh'),
                onPressed: running ? null : _refreshNow,
                icon: running
                    ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2))
                    : const Icon(Icons.refresh),
                label: Text(running ? 'Refreshing…' : 'Refresh Now'),
              ),
              const SizedBox(height: 4),
              Text(
                'Refresh Now re-checks every listing already being tracked (usually 1–5 minutes) and never sends email. '
                'New cars are found by the automatic daily search.',
                key: const Key('refresh-hint'),
                style: Theme.of(context).textTheme.bodySmall,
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
    final children = <Widget>[_header(d), _filterPanel()];
    if (_error != null && d != null) {
      children.add(
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
          child: Text(
            'Could not update: $_error. Showing the last loaded list.',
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
      children.add(errorBox(context, _error ?? 'Unable to load vehicles.', _load));
    } else if (d.cars.isEmpty && d.potential.isEmpty && d.mySearch.isEmpty) {
      children.add(
        const Padding(
          padding: EdgeInsets.all(24),
          child: Text(
            'No matching vehicles right now. Only listings verified as currently advertised are shown.',
            textAlign: TextAlign.center,
          ),
        ),
      );
    } else {
      children.addAll([
        sectionTitle(
          context,
          'Confirmed Matches',
          d.confirmedTotal > d.cars.length
              ? 'The best ${d.cars.length} of ${d.confirmedTotal} by score — all requirements verified'
              : 'All requirements verified, best score first',
          key: const Key('confirmed-title'),
        ),
        if (d.cars.isEmpty)
          const Padding(padding: EdgeInsets.fromLTRB(16, 0, 16, 8), child: Text('No confirmed matches right now.')),
        for (final c in d.cars) CarCard(key: Key('car-${c.id}'), car: c, onOpen: _open),
        if (d.mySearch.isNotEmpty) ...[
          sectionTitle(
            context,
            'My Car Search Matches',
            'From your saved searches (My Car Search tab) — all ${d.mySearch.length} shown',
            key: const Key('mysearch-title'),
          ),
          for (final c in d.mySearch)
            CarCard(key: Key('ms-${c.id}'), car: c, onOpen: _open, viewKey: 'ms-view-${c.id}'),
        ],
        if (d.potential.isNotEmpty) ...[
          sectionTitle(
            context,
            'Closest Potential Matches',
            d.potentialTotal > d.potential.length
                ? 'The ${d.potential.length} closest of ${d.potentialTotal} — not fully verified; check the marked items with the seller'
                : 'Not fully verified — check the items marked below with the seller',
            key: const Key('potential-title'),
          ),
          for (final c in d.potential) CarCard(key: Key('car-${c.id}'), car: c, onOpen: _open),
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
      OutlinedButton(onPressed: retry, child: const Text('Try again')),
    ],
  ),
);

Widget sectionTitle(BuildContext context, String title, String subtitle, {Key? key}) => Padding(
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

class CarCard extends StatelessWidget {
  const CarCard({super.key, required this.car, required this.onOpen, this.viewKey});
  final Car car;
  final void Function(Car) onOpen;
  final String? viewKey;

  @override
  Widget build(BuildContext context) {
    final c = car;
    final small = Theme.of(context).textTheme.bodySmall;
    return Card(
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
            if (c.score != null || c.completeness != null)
              Text(
                [
                  if (c.score != null) 'Score ${c.score!.round()}/100',
                  if (c.completeness != null) 'evidence ${c.completeness!.round()}% complete',
                ].join(' · '),
                key: Key('score-${c.id}'),
                style: small,
              ),
            if (c.matchedSearches.isNotEmpty)
              Text('Matches: ${c.matchedSearches.join(', ')}', key: Key('matched-${c.id}'), style: small),
            if (c.uncertainties.isNotEmpty)
              Padding(
                padding: const EdgeInsets.only(top: 6),
                child: Row(
                  key: Key('uncertain-${c.id}'),
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Icon(Icons.help_outline, size: 16, color: Theme.of(context).colorScheme.tertiary),
                    const SizedBox(width: 4),
                    Expanded(child: Text('Not yet verified: ${c.uncertainties.join(', ')}', style: small)),
                  ],
                ),
              ),
            Align(
              alignment: Alignment.centerRight,
              child: TextButton.icon(
                key: Key(viewKey ?? 'view-${c.id}'),
                onPressed: () => onOpen(c),
                icon: const Icon(Icons.open_in_new),
                label: const Text('View Listing'),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
