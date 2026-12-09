import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'api.dart';
import 'cars_tab.dart' show LinkLauncher;
import 'l10n.dart';
import 'shortlist.dart';

/// Same order as the Cars tab (owner 2026-12-09): new first, then name A–Z, newest year, lowest (entered) price.
List<MissingPrice> sortMissing(List<MissingPrice> l) {
  final idx = {for (var i = 0; i < l.length; i++) l[i].id: i};
  return [...l]..sort((a, b) {
    if (a.isNew != b.isNew) return a.isNew ? -1 : 1;
    final n = a.title.toLowerCase().compareTo(b.title.toLowerCase());
    if (n != 0) return n;
    final y = (b.year ?? 0).compareTo(a.year ?? 0);
    if (y != 0) return y;
    final p = (a.ownerPriceNzd ?? 1 << 30).compareTo(b.ownerPriceNzd ?? 1 << 30);
    return p != 0 ? p : idx[a.id]!.compareTo(idx[b.id]!);
  });
}

/// v3.3.2: Trade Me alert cars whose e-mail had no price. The owner opens the link (user click only; the server
/// never opens Trade Me pages), reads the price on Trade Me and types it in. A price in a later alert replaces it.
class MissingPricesScreen extends StatefulWidget {
  const MissingPricesScreen({super.key, required this.api, required this.launcher, this.shortlist});
  final ApiClient api;
  final LinkLauncher launcher;
  final ShortlistModel? shortlist; // tick box: moves the car to the Shortlist tab, as on the Cars tab

  @override
  State<MissingPricesScreen> createState() => _MissingPricesScreenState();
}

class _MissingPricesScreenState extends State<MissingPricesScreen> {
  List<MissingPrice>? _items;
  String? _error;
  final _ctl = <int, TextEditingController>{};
  final _saving = <int>{};

  @override
  void initState() {
    super.initState();
    widget.shortlist?.addListener(_onShortlist);
    _load();
  }

  void _onShortlist() {
    if (mounted) setState(() {});
  }

  @override
  void dispose() {
    widget.shortlist?.removeListener(_onShortlist);
    for (final c in _ctl.values) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _load() async {
    try {
      final items = await widget.api.missingPrices();
      if (!mounted) return;
      widget.shortlist?.syncMarks([for (final m in items) (m.id, m.shortlisted)]);
      setState(() {
        _items = items;
        _error = null;
        for (final m in items) {
          _ctl.putIfAbsent(m.id, () => TextEditingController()).text = m.ownerPriceNzd?.toString() ?? '';
        }
      });
    } catch (e) {
      if (mounted) setState(() => _error = '$e');
    }
  }

  void _snack(String msg) => ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(msg)));

  Future<void> _save(MissingPrice m, {bool clear = false}) async {
    final txt = _ctl[m.id]!.text.trim();
    final v = clear ? null : int.tryParse(txt);
    if (!clear && (v == null || v < 1000 || v > 1000000)) {
      _snack(L.t('Enter a price between 1,000 and 1,000,000 NZD.', 'Nhập giá từ 1.000 đến 1.000.000 NZD.'));
      return;
    }
    setState(() => _saving.add(m.id));
    try {
      final cls = await widget.api.setOwnerPrice(m.id, v);
      if (!mounted) return;
      _snack(
        clear
            ? L.t('Price removed.', 'Đã xoá giá.')
            : L.t(
                'Saved. The car is now evaluated with this price ($cls).',
                'Đã lưu. Xe được đánh giá lại với giá này ($cls).',
              ),
      );
      await _load();
    } catch (e) {
      if (mounted) _snack(L.t('Could not save: $e', 'Không lưu được: $e'));
    } finally {
      if (mounted) setState(() => _saving.remove(m.id));
    }
  }

  Future<void> _open(MissingPrice m) async {
    final ok = await widget.launcher.open(m.url);
    if (!ok && mounted) _snack(L.t('Could not open the listing link.', 'Không mở được đường link của tin.'));
  }

  /// Cars ticked into the Shortlist leave this list (as on the Cars tab); sorted like the Cars tab.
  List<MissingPrice> _visible(List<MissingPrice> items) => sortMissing([
    for (final m in items)
      if (!(widget.shortlist?.contains(m.id) ?? false)) m,
  ]);

  String _km(int? v) => v == null ? '? km' : '$v km';

  Widget _card(MissingPrice m) => Card(
    key: Key('mp-${m.id}'),
    margin: const EdgeInsets.fromLTRB(12, 6, 12, 6),
    child: Padding(
      padding: const EdgeInsets.all(12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Expanded(
                child: Text(
                  m.title,
                  key: m.isNew ? Key('mp-new-${m.id}') : null,
                  // new in the latest daily search: light-blue title only, as on the Cars tab
                  style: Theme.of(context).textTheme.titleSmall?.copyWith(color: m.isNew ? Colors.lightBlue : null),
                ),
              ),
              if (widget.shortlist != null) ShortlistBox(model: widget.shortlist!, id: m.id),
            ],
          ),
          const SizedBox(height: 2),
          Text(
            [
              if (m.year != null) '${m.year}',
              _km(m.odometerKm),
              if (m.fuel != null) m.fuel!,
              if (m.location != null) m.location!,
            ].join('  ·  '),
            style: Theme.of(context).textTheme.bodySmall,
          ),
          if (m.ownerPriceNzd != null)
            Padding(
              padding: const EdgeInsets.only(top: 4),
              child: Text(
                L.t('Your price: NZD ${m.ownerPriceNzd}', 'Giá bạn nhập: NZD ${m.ownerPriceNzd}'),
                key: Key('mp-current-${m.id}'),
              ),
            ),
          const SizedBox(height: 8),
          Row(
            children: [
              OutlinedButton.icon(
                key: Key('mp-open-${m.id}'),
                onPressed: () => _open(m),
                icon: const Icon(Icons.open_in_new, size: 18),
                label: Text(L.t('Open on Trade Me', 'Mở trên Trade Me')),
              ),
            ],
          ),
          const SizedBox(height: 8),
          Row(
            children: [
              Expanded(
                child: TextField(
                  key: Key('mp-price-${m.id}'),
                  controller: _ctl[m.id],
                  keyboardType: TextInputType.number,
                  inputFormatters: [FilteringTextInputFormatter.digitsOnly],
                  decoration: InputDecoration(
                    labelText: L.t('Price on Trade Me (NZD)', 'Giá trên Trade Me (NZD)'),
                    isDense: true,
                    border: const OutlineInputBorder(),
                  ),
                ),
              ),
              const SizedBox(width: 8),
              FilledButton(
                key: Key('mp-save-${m.id}'),
                onPressed: _saving.contains(m.id) ? null : () => _save(m),
                child: Text(L.t('Save', 'Lưu')),
              ),
              if (m.ownerPriceNzd != null)
                IconButton(
                  key: Key('mp-clear-${m.id}'),
                  tooltip: L.t('Remove my price', 'Xoá giá đã nhập'),
                  onPressed: _saving.contains(m.id) ? null : () => _save(m, clear: true),
                  icon: const Icon(Icons.clear),
                ),
            ],
          ),
        ],
      ),
    ),
  );

  @override
  Widget build(BuildContext context) {
    final items = _items;
    return Scaffold(
      appBar: AppBar(title: Text(L.t('Trade Me cars without a price', 'Xe Trade Me thiếu giá'))),
      body: RefreshIndicator(
        onRefresh: _load,
        child: ListView(
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 12, 16, 4),
              child: Text(
                L.t(
                  'These Trade Me alert e-mails had no price. Open the car on Trade Me, then type the price shown there. '
                      'The app never opens Trade Me by itself. Your price is marked "entered by you"; a price in a later '
                      'alert replaces it. Trade Me cars stay "potential" at most.',
                  'Email cảnh báo Trade Me của các xe này không có giá. Hãy mở xe trên Trade Me rồi nhập giá hiển thị ở đó. '
                      'App không bao giờ tự mở Trade Me. Giá bạn nhập được ghi là "do bạn nhập"; giá trong email cảnh báo '
                      'sau sẽ thay thế. Xe Trade Me tối đa chỉ ở mức "potential".',
                ),
                key: const Key('mp-hint'),
                style: Theme.of(context).textTheme.bodySmall,
              ),
            ),
            if (_error != null)
              Padding(
                padding: const EdgeInsets.all(16),
                child: Text(_error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
              )
            else if (items == null)
              const Center(
                child: Padding(padding: EdgeInsets.all(32), child: CircularProgressIndicator()),
              )
            else if (_visible(items).isEmpty)
              Padding(
                padding: const EdgeInsets.all(24),
                child: Text(
                  L.t('No Trade Me cars without a price right now.', 'Hiện không có xe Trade Me nào thiếu giá.'),
                  key: const Key('mp-empty'),
                  textAlign: TextAlign.center,
                ),
              )
            else
              for (final m in _visible(items)) _card(m),
            const SizedBox(height: 16),
          ],
        ),
      ),
    );
  }
}
