import 'package:flutter/material.dart';

import 'added_cars.dart';
import 'api.dart';
import 'cars_tab.dart';
import 'l10n.dart';
import 'storage.dart';

/// Shortlist (owner request 2026-12-07): the viewer ticks a car in the results and it is kept in the Shortlist tab.
/// The list lives on the server, so the web and the Android app share it; the server re-checks these cars regularly.
class ShortlistModel extends ChangeNotifier {
  ShortlistModel(this.api);
  final ApiClient api;
  final Set<int> _ids = {};
  final Set<int> _pending = {}; // ticks not yet confirmed by the server keep their local state
  /// Counts the changes the server confirmed; the Shortlist tab reloads on each.
  final ValueNotifier<int> confirmed = ValueNotifier(0);

  /// Counts changes of the My Search exclusion list; the Cars and Shortlist tabs reload on each.
  final ValueNotifier<int> exclusions = ValueNotifier(0);

  bool contains(int id) => _ids.contains(id);
  Set<int> get ids => Set.unmodifiable(_ids);

  void _put(int id, bool on) => on ? _ids.add(id) : _ids.remove(id);

  /// Server truth from a results list: every car in it says whether it is shortlisted.
  void syncFrom(Iterable<Car> cars) => syncMarks([for (final c in cars) (c.id, c.shortlisted)]);

  /// Server truth for some listings: (id, shortlisted).
  void syncMarks(Iterable<(int, bool)> marks) {
    final before = Set.of(_ids);
    for (final (id, on) in marks) {
      if (!_pending.contains(id)) _put(id, on);
    }
    if (before.length != _ids.length || !before.containsAll(_ids)) notifyListeners();
  }

  /// The complete list from the Shortlist tab.
  void replaceAll(Iterable<int> ids) {
    final next = ids.toSet();
    for (final id in _pending) {
      _ids.contains(id) ? next.add(id) : next.remove(id);
    }
    if (next.length == _ids.length && next.containsAll(_ids)) return;
    _ids
      ..clear()
      ..addAll(next);
    notifyListeners();
  }

  /// Tick / untick. The box changes at once; on a server error it goes back and the error is thrown.
  Future<void> set(int id, bool on) async {
    if (on == _ids.contains(id)) return;
    _put(id, on);
    _pending.add(id);
    notifyListeners();
    try {
      on ? await api.addToShortlist(id) : await api.removeFromShortlist(id);
    } catch (_) {
      _put(id, !on);
      notifyListeners();
      rethrow;
    } finally {
      _pending.remove(id);
    }
    confirmed.value++;
  }

  @override
  void dispose() {
    confirmed.dispose();
    super.dispose();
  }
}

/// The tick box shown on every car card.
class ShortlistBox extends StatelessWidget {
  const ShortlistBox({super.key, required this.model, required this.id});
  final ShortlistModel model;
  final int id; // listing id

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: model,
    builder: (context, _) {
      final on = model.contains(id);
      return Tooltip(
        message: on
            ? L.t('Move back to the results', 'Chuyển về danh sách cũ')
            : L.t('Move to Shortlist', 'Chuyển vào Xe đã chọn'),
        child: Checkbox(
          key: Key('pick-$id'),
          value: on,
          onChanged: (v) async {
            final messenger = ScaffoldMessenger.of(context);
            // owner 2026-12-09: ticking asks first; the car moves only on "Yes"
            if (v ?? false) {
              final yes = await showDialog<bool>(
                context: context,
                builder: (ctx) => AlertDialog(
                  title: Text(L.t('Move to Shortlist?', 'Chuyển vào Xe đã chọn?')),
                  content: Text(
                    L.t(
                      'Do you want to move this car to the Shortlist?',
                      'Bạn có đồng ý chuyển xe này vào Xe đã chọn không?',
                    ),
                  ),
                  actions: [
                    TextButton(
                      key: const Key('pick-no'),
                      onPressed: () => Navigator.pop(ctx, false),
                      child: Text(L.t('No', 'Không')),
                    ),
                    FilledButton(
                      key: const Key('pick-yes'),
                      onPressed: () => Navigator.pop(ctx, true),
                      child: Text(L.t('Yes', 'Có')),
                    ),
                  ],
                ),
              );
              if (yes != true) return;
            }
            try {
              await model.set(id, v ?? false);
              messenger
                ..clearSnackBars()
                ..showSnackBar(
                  SnackBar(
                    duration: const Duration(seconds: 2),
                    content: Text(
                      (v ?? false)
                          ? L.t('Moved to Shortlist', 'Đã chuyển vào Xe đã chọn')
                          : L.t('Moved back to the results', 'Đã chuyển về danh sách cũ'),
                    ),
                  ),
                );
            } on ApiException catch (e) {
              messenger
                ..clearSnackBars()
                ..showSnackBar(SnackBar(content: Text(e.message)));
            }
          },
        ),
      );
    },
  );
}

class ShortlistTab extends StatefulWidget {
  const ShortlistTab({
    super.key,
    required this.api,
    required this.model,
    required this.launcher,
    required this.onUnauthorized,
  });
  final ApiClient api;
  final ShortlistModel model;
  final LinkLauncher launcher;
  final Future<void> Function() onUnauthorized;

  @override
  State<ShortlistTab> createState() => _ShortlistTabState();
}

class _ShortlistTabState extends State<ShortlistTab> {
  ShortlistInfo? _info;
  String? _error;
  final Set<int> _selected = {}; // ticked here for Delete (moves them back to the results)
  String _query = '';
  final _search = TextEditingController();

  /// Owner 2026-12-09: sorted like the Cars tab, narrowed by the search box; cars no longer advertised are not kept.
  List<Car> _shown(ShortlistInfo info) => sortCars([
    for (final c in info.items)
      if (c.availability != 'gone' && carMatchesQuery(c, _query)) c,
  ]);
  bool _deleting = false;

  Future<void> _deleteSelected() async {
    final ids = _selected.toList();
    if (ids.isEmpty) return;
    final messenger = ScaffoldMessenger.of(context);
    setState(() => _deleting = true);
    var moved = 0;
    String? failure;
    for (final id in ids) {
      try {
        await widget.model.set(id, false);
        moved++;
      } on ApiException catch (e) {
        failure = e.message;
      }
    }
    if (!mounted) return;
    setState(() {
      _deleting = false;
      _selected.removeAll(ids.where((id) => !widget.model.contains(id)));
    });
    messenger
      ..clearSnackBars()
      ..showSnackBar(
        SnackBar(
          content: Text(
            failure ?? L.t('$moved car(s) moved back to the results', 'Đã chuyển $moved xe về danh sách cũ'),
          ),
        ),
      );
  }

  @override
  void initState() {
    super.initState();
    widget.model.confirmed.addListener(_load); // a car ticked or unticked anywhere (Cars, My Search, here)
    widget.model.exclusions.addListener(_load); // names excluded or shown again in My Search
    _load();
  }

  @override
  void dispose() {
    widget.model.confirmed.removeListener(_load);
    widget.model.exclusions.removeListener(_load);
    _search.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    try {
      final info = await widget.api.shortlist();
      if (!mounted) return;
      setState(() {
        _info = info;
        _error = null;
        _selected.retainAll(info.items.map((c) => c.id)); // a selection never outlives its car
      });
      widget.model.replaceAll(info.items.map((c) => c.id));
    } on ApiException catch (e) {
      if (e.unauthorized) return widget.onUnauthorized();
      if (mounted) setState(() => _error = e.message);
    }
  }

  Future<void> _open(Car c) async {
    final messenger = ScaffoldMessenger.of(context);
    if (c.url.isEmpty) {
      messenger
        ..clearSnackBars()
        ..showSnackBar(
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
    if (!await widget.launcher.open(c.url)) {
      messenger
        ..clearSnackBars()
        ..showSnackBar(
          SnackBar(content: Text(L.t('Could not open the listing link.', 'Không mở được đường link của tin.'))),
        );
    }
  }

  @override
  Widget build(BuildContext context) {
    final info = _info;
    if (info == null) {
      return _error == null
          ? const Center(child: CircularProgressIndicator())
          : Center(child: errorBox(context, _error!, _load));
    }
    final shown = _shown(info);
    return RefreshIndicator(
      onRefresh: _load,
      child: ListView(
        padding: const EdgeInsets.only(bottom: 24),
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 12, 16, 4),
            child: Text(
              L.t('${info.items.length} saved', '${info.items.length} xe đã chọn'),
              key: const Key('sl-summary'),
              style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w600),
            ),
          ),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16),
            child: Text(
              L.t(
                'Tick a car in the results to move it here; tick cars here and press Delete to move them back. '
                    'Each daily search re-checks these cars; one no longer advertised leaves the list'
                    '${info.lastCheckLocal == null ? '' : ' (last: ${info.lastCheckLocal})'}'
                    '${info.nextCheckLocal == null ? '' : ' · next: ${info.nextCheckLocal}'}.',
                'Tích xe trong kết quả để chuyển vào đây; tích xe ở đây rồi nhấn Delete để chuyển về chỗ cũ. '
                    'Mỗi lần quét hằng ngày kiểm tra lại các xe này; xe không còn rao sẽ tự rời danh sách'
                    '${info.lastCheckLocal == null ? '' : ' (gần nhất: ${info.lastCheckLocal})'}'
                    '${info.nextCheckLocal == null ? '' : ' · lần tới: ${info.nextCheckLocal}'}.',
              ),
              key: const Key('sl-note'),
              style: Theme.of(context).textTheme.bodySmall,
            ),
          ),
          if (info.items.isNotEmpty)
            CarSearchField(controller: _search, fieldKey: 'sl-search', onChanged: (v) => setState(() => _query = v)),
          if (info.items.isNotEmpty)
            Padding(
              padding: const EdgeInsets.fromLTRB(4, 4, 16, 0),
              child: Row(
                children: [
                  Checkbox(
                    key: const Key('sl-select-all'),
                    value: _selected.isEmpty
                        ? false
                        : (shown.isNotEmpty && shown.every((c) => _selected.contains(c.id)) ? true : null),
                    tristate: true,
                    onChanged: (_) => setState(() {
                      final all = shown.isNotEmpty && shown.every((c) => _selected.contains(c.id));
                      _selected.clear();
                      if (!all) _selected.addAll(shown.map((c) => c.id));
                    }),
                  ),
                  Expanded(
                    child: Text(
                      _selected.isEmpty
                          ? L.t('Select all', 'Chọn tất cả')
                          : L.t('${_selected.length} selected', 'Đã chọn ${_selected.length} xe'),
                    ),
                  ),
                  FilledButton.tonalIcon(
                    key: const Key('sl-delete'),
                    onPressed: _selected.isEmpty || _deleting ? null : _deleteSelected,
                    icon: const Icon(Icons.delete_outline),
                    label: Text(L.t('Delete', 'Xoá')),
                  ),
                ],
              ),
            ),
          if (_error != null)
            Padding(
              padding: const EdgeInsets.all(16),
              child: Text(_error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
            ),
          if (info.items.isEmpty)
            Padding(
              padding: const EdgeInsets.all(16),
              child: Text(
                L.t(
                  'No cars saved yet. Tick the box on a car in the Cars or My Search tab.',
                  'Chưa có xe nào. Tích vào ô trên thẻ xe ở tab Xe hoặc Tìm riêng.',
                ),
                key: const Key('sl-empty'),
              ),
            ),
          if (info.items.isNotEmpty && shown.isEmpty && _query.trim().isNotEmpty)
            Padding(
              padding: const EdgeInsets.all(16),
              child: Text(
                L.t('No car in the list matches "${_query.trim()}".', 'Không có xe nào khớp "${_query.trim()}".'),
                key: const Key('sl-no-match'),
              ),
            ),
          for (final c in shown) ...[
            CarCard(
              key: Key('sl-${c.id}'),
              car: c,
              onOpen: _open,
              viewKey: 'sl-view-${c.id}',
              trailing: Tooltip(
                message: L.t('Select for Delete', 'Chọn để xoá'),
                child: Checkbox(
                  key: Key('sl-pick-${c.id}'),
                  value: _selected.contains(c.id),
                  onChanged: (v) => setState(() => (v ?? false) ? _selected.add(c.id) : _selected.remove(c.id)),
                ),
              ),
            ),
          ],
          // owner 2026-12-10 "Thêm xe": cars found elsewhere, typed in by the owner (enrolled phone only)
          if (!webMode) AddedCarsSection(api: widget.api, launcher: widget.launcher),
        ],
      ),
    );
  }
}
