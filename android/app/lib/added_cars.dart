import 'package:flutter/material.dart';

import 'api.dart';
import 'cars_tab.dart';
import 'l10n.dart';

/// A car the owner added by hand (owner request 2026-12-10, "Thêm xe"): e.g. one seen on Facebook Marketplace.
/// The server stores what was typed; a link on a permitted dealer website is checked through that source, any
/// other link (Facebook, Trade Me, ...) is never opened by the server.
class AddedCar {
  AddedCar({
    required this.id,
    required this.url,
    required this.status,
    this.title,
    this.year,
    this.odometerKm,
    this.priceNzd,
    this.fuel,
    this.location,
    this.notes,
  });
  final int id;
  final String url;
  final String status;
  final String? title;
  final int? year;
  final int? odometerKm;
  final int? priceNzd;
  final String? fuel;
  final String? location;
  final String? notes;

  factory AddedCar.fromJson(Map<String, dynamic> j) {
    final d = (j['details'] ?? {}) as Map<String, dynamic>;
    return AddedCar(
      id: j['id'] as int,
      url: j['url'] as String,
      status: (j['status'] ?? '') as String,
      title: d['title'] as String?,
      year: d['year'] as int?,
      odometerKm: d['odometer_km'] as int?,
      priceNzd: d['price_nzd'] as int?,
      fuel: d['fuel'] as String?,
      location: d['location'] as String?,
      notes: d['notes'] as String?,
    );
  }

  String get host => Uri.tryParse(url)?.host.replaceFirst('www.', '') ?? url;
  bool get verified => status == 'verified_via_provider';
}

/// "Added cars" section with the "Add car" button (Android app only: imports are an admin function of the phone).
class AddedCarsSection extends StatefulWidget {
  const AddedCarsSection({super.key, required this.api, required this.launcher});
  final ApiClient api;
  final LinkLauncher launcher;

  @override
  State<AddedCarsSection> createState() => _AddedCarsSectionState();
}

class _AddedCarsSectionState extends State<AddedCarsSection> {
  List<AddedCar>? _cars;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final cars = await widget.api.addedCars();
      if (mounted) setState(() => (_cars = cars, _error = null));
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    }
  }

  void _snack(String text) => ScaffoldMessenger.of(context)
    ..clearSnackBars()
    ..showSnackBar(SnackBar(content: Text(text)));

  Future<void> _add() async {
    final body = await showDialog<Map<String, dynamic>>(context: context, builder: (_) => const AddCarDialog());
    if (body == null || !mounted) return;
    try {
      await widget.api.addCar(body);
      _snack(L.t('Car added', 'Đã thêm xe'));
      await _load();
    } on ApiException catch (e) {
      _snack(e.message);
    }
  }

  Future<void> _delete(AddedCar c) async {
    final yes = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(L.t('Delete this car?', 'Xoá xe này?')),
        content: Text(c.title ?? c.url),
        actions: [
          TextButton(
            key: const Key('added-del-no'),
            onPressed: () => Navigator.pop(ctx, false),
            child: Text(L.t('No', 'Không')),
          ),
          FilledButton(
            key: const Key('added-del-yes'),
            onPressed: () => Navigator.pop(ctx, true),
            child: Text(L.t('Yes', 'Có')),
          ),
        ],
      ),
    );
    if (yes != true || !mounted) return;
    try {
      await widget.api.deleteAddedCar(c.id);
      await _load();
    } on ApiException catch (e) {
      _snack(e.message);
    }
  }

  Future<void> _open(AddedCar c) async {
    if (!await widget.launcher.open(c.url)) {
      _snack(L.t('Could not open the listing link.', 'Không mở được đường link của tin.'));
    }
  }

  @override
  Widget build(BuildContext context) {
    final cars = _cars ?? const <AddedCar>[];
    final small = Theme.of(context).textTheme.bodySmall;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 0),
          child: Row(
            children: [
              Expanded(
                child: Text(
                  L.t('Added by you (${cars.length})', 'Xe tự thêm (${cars.length})'),
                  key: const Key('added-title'),
                  style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w600),
                ),
              ),
              FilledButton.icon(
                key: const Key('add-car'),
                onPressed: _add,
                icon: const Icon(Icons.add),
                label: Text(L.t('Add car', 'Thêm xe')),
              ),
            ],
          ),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 4, 16, 0),
          child: Text(
            L.t(
              'For cars found elsewhere (e.g. Facebook Marketplace): paste the link and the details you saw. '
                  'They are kept here only, not in the other lists or the e-mail.',
              'Dành cho xe bạn thấy ở nơi khác (ví dụ Facebook Marketplace): dán link và thông tin bạn thấy. '
                  'Xe chỉ nằm ở đây, không vào các danh sách khác hay e-mail.',
            ),
            style: small,
          ),
        ),
        if (_error != null)
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
            child: Text(_error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
          ),
        for (final c in cars)
          Card(
            key: Key('added-${c.id}'),
            margin: const EdgeInsets.fromLTRB(12, 8, 12, 0),
            child: Padding(
              padding: const EdgeInsets.fromLTRB(12, 8, 4, 8),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        InkWell(
                          key: Key('added-open-${c.id}'),
                          onTap: () => _open(c),
                          child: Text(
                            c.title ?? c.host,
                            style: TextStyle(
                              fontWeight: FontWeight.w600,
                              color: Theme.of(context).colorScheme.primary,
                              decoration: TextDecoration.underline,
                            ),
                          ),
                        ),
                        if (c.year != null) Text('${L.t('Year', 'Năm')}: ${c.year}'),
                        Text('${L.t('Odometer', 'Số km')}: ${formatKm(c.odometerKm)}'),
                        if (c.fuel != null) Text('${L.t('Fuel', 'Nhiên liệu')}: ${c.fuel}'),
                        Text('${L.t('Price', 'Giá')}: ${formatNzd(c.priceNzd)}'),
                        if (c.location != null) Text('${L.t('Location', 'Địa điểm')}: ${c.location}'),
                        Text('${L.t('Source', 'Nguồn')}: ${c.host}'),
                        if (c.notes != null) Text(c.notes!, style: small),
                        Text(
                          c.verified
                              ? L.t('Checked on the dealer website', 'Đã kiểm tra trên website đại lý')
                              : L.t('Entered by you, not checked', 'Do bạn nhập, chưa kiểm tra'),
                          style: small,
                        ),
                      ],
                    ),
                  ),
                  IconButton(
                    key: Key('added-del-${c.id}'),
                    tooltip: L.t('Delete', 'Xoá'),
                    icon: const Icon(Icons.delete_outline),
                    onPressed: () => _delete(c),
                  ),
                ],
              ),
            ),
          ),
      ],
    );
  }
}

/// The "Add car" form: the link is required, everything else optional. Returns the request body or null.
class AddCarDialog extends StatefulWidget {
  const AddCarDialog({super.key});

  @override
  State<AddCarDialog> createState() => _AddCarDialogState();
}

class _AddCarDialogState extends State<AddCarDialog> {
  final _form = GlobalKey<FormState>();
  final _c = {
    for (final k in ['url', 'title', 'year', 'km', 'price', 'fuel', 'location', 'notes']) k: TextEditingController(),
  };

  @override
  void dispose() {
    for (final c in _c.values) {
      c.dispose();
    }
    super.dispose();
  }

  int? _num(String k) => int.tryParse(_c[k]!.text.replaceAll(RegExp(r'[^0-9]'), ''));
  String? _txt(String k) => _c[k]!.text.trim().isEmpty ? null : _c[k]!.text.trim();

  Widget _field(String k, String label, {bool number = false, int lines = 1, String? Function(String?)? check}) =>
      Padding(
        padding: const EdgeInsets.only(bottom: 8),
        child: TextFormField(
          key: Key('add-$k'),
          controller: _c[k],
          keyboardType: number ? TextInputType.number : (lines > 1 ? TextInputType.multiline : TextInputType.text),
          maxLines: lines,
          decoration: InputDecoration(labelText: label, border: const OutlineInputBorder(), isDense: true),
          validator: check,
        ),
      );

  void _save() {
    if (!(_form.currentState?.validate() ?? false)) return;
    Navigator.pop(context, <String, dynamic>{
      'url': _c['url']!.text.trim(),
      if (_txt('title') != null) 'title': _txt('title'),
      if (_num('year') != null) 'year': _num('year'),
      if (_num('km') != null) 'odometer_km': _num('km'),
      if (_num('price') != null) 'price_nzd': _num('price'),
      if (_txt('fuel') != null) 'fuel': _txt('fuel'),
      if (_txt('location') != null) 'location': _txt('location'),
      if (_txt('notes') != null) 'notes': _txt('notes'),
    });
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: Text(L.t('Add car', 'Thêm xe')),
    content: SizedBox(
      width: 400,
      child: Form(
        key: _form,
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              _field(
                'url',
                L.t('Listing link (https://...)', 'Link tin rao (https://...)'),
                check: (v) {
                  final u = Uri.tryParse((v ?? '').trim());
                  return (u == null || u.scheme != 'https' || u.host.isEmpty || (v ?? '').trim().length < 10)
                      ? L.t('Paste a link starting with https://', 'Dán link bắt đầu bằng https://')
                      : null;
                },
              ),
              _field('title', L.t('Car name', 'Tên xe')),
              _field(
                'year',
                L.t('Year', 'Năm'),
                number: true,
                check: (v) {
                  final y = int.tryParse((v ?? '').trim());
                  return (v ?? '').trim().isEmpty || (y != null && y >= 1990 && y <= 2100)
                      ? null
                      : L.t('Year 1990–2100', 'Năm từ 1990 đến 2100');
                },
              ),
              _field('km', L.t('Odometer (km)', 'Số km'), number: true),
              _field('price', L.t('Price (NZD)', 'Giá (NZD)'), number: true),
              _field('fuel', L.t('Fuel', 'Nhiên liệu')),
              _field('location', L.t('Location', 'Địa điểm')),
              _field('notes', L.t('Notes', 'Ghi chú'), lines: 3),
            ],
          ),
        ),
      ),
    ),
    actions: [
      TextButton(
        key: const Key('add-cancel'),
        onPressed: () => Navigator.pop(context),
        child: Text(L.t('Cancel', 'Huỷ')),
      ),
      FilledButton(key: const Key('add-save'), onPressed: _save, child: Text(L.t('Save', 'Lưu'))),
    ],
  );
}
