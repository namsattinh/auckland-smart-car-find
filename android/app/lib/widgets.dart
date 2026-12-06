import 'package:flutter/material.dart';

import 'api.dart';
import 'l10n.dart';

/// One line of text scrolling right-to-left across the top of the app (author line, owner request 2026-12-01).
/// [animate] is false in widget tests (a repeating animation never settles).
class Marquee extends StatefulWidget {
  const Marquee({super.key, required this.text, this.animate = true, this.pixelsPerSecond = 40});
  final String text;
  final bool animate;
  final double pixelsPerSecond;

  @override
  State<Marquee> createState() => _MarqueeState();
}

class _MarqueeState extends State<Marquee> with SingleTickerProviderStateMixin {
  late final AnimationController _c = AnimationController(vsync: this);
  double _span = 0;

  @override
  void dispose() {
    _c.dispose();
    super.dispose();
  }

  void _ensureRunning(double span) {
    if (!widget.animate || span <= 0) return;
    if (span != _span || !_c.isAnimating) {
      _span = span;
      _c.duration = Duration(milliseconds: (span / widget.pixelsPerSecond * 1000).round());
      _c.repeat();
    }
  }

  @override
  Widget build(BuildContext context) {
    final style = Theme.of(context).textTheme.bodySmall
        ?.copyWith(color: Theme.of(context).colorScheme.onSecondaryContainer);
    return Container(
      key: const Key('marquee'),
      height: 24,
      color: Theme.of(context).colorScheme.secondaryContainer,
      child: LayoutBuilder(
        builder: (context, box) {
          if (!widget.animate) {
            return Padding(
              padding: const EdgeInsets.symmetric(horizontal: 8),
              child: Align(
                alignment: Alignment.centerLeft,
                child: Text(widget.text, style: style, maxLines: 1, overflow: TextOverflow.ellipsis),
              ),
            );
          }
          final tp = TextPainter(
            text: TextSpan(text: widget.text, style: style),
            textDirection: TextDirection.ltr,
            maxLines: 1,
          )..layout();
          final span = box.maxWidth + tp.width;
          WidgetsBinding.instance.addPostFrameCallback((_) {
            if (mounted) _ensureRunning(span);
          });
          return ClipRect(
            child: AnimatedBuilder(
              animation: _c,
              builder: (_, child) =>
                  Transform.translate(offset: Offset(box.maxWidth - _c.value * span, 0), child: child),
              child: Align(
                alignment: Alignment.centerLeft,
                child: OverflowBox(
                  alignment: Alignment.centerLeft,
                  maxWidth: double.infinity,
                  child: Text(widget.text, style: style, maxLines: 1, softWrap: false),
                ),
              ),
            ),
          );
        },
      ),
    );
  }
}

/// One line of text that is never cut: shown as is when it fits, otherwise it scrolls sideways at a readable speed
/// (pause, scroll to the end, pause, back to the start). Owner request 2026-12-07 for the filter summary.
/// [enabled] is switched off in widget tests (a repeating animation never settles).
class AutoScrollText extends StatefulWidget {
  const AutoScrollText(this.text, {super.key, this.style, this.pixelsPerSecond = 30});
  final String text;
  final TextStyle? style;
  final double pixelsPerSecond;
  static bool enabled = true;

  @override
  State<AutoScrollText> createState() => _AutoScrollTextState();
}

class _AutoScrollTextState extends State<AutoScrollText> with SingleTickerProviderStateMixin {
  static const _pause = Duration(milliseconds: 1500);
  late final AnimationController _c = AnimationController(vsync: this);
  double _overflow = 0;

  @override
  void dispose() {
    _c.dispose();
    super.dispose();
  }

  void _ensure(double overflow) {
    if (!AutoScrollText.enabled) return;
    if (overflow <= 0) {
      if (_c.isAnimating) _c.stop();
      _overflow = 0;
      _c.value = 0;
      return;
    }
    if (overflow != _overflow || !_c.isAnimating) {
      _overflow = overflow;
      final scroll = Duration(milliseconds: (overflow / widget.pixelsPerSecond * 1000).round());
      _c.duration = _pause + scroll + _pause;
      _c.repeat();
    }
  }

  /// 0..1 position of the scroll for an animation value (pauses at both ends).
  double _position(double t) {
    final total = _c.duration?.inMilliseconds ?? 1;
    final p = _pause.inMilliseconds / total;
    if (t <= p) return 0;
    if (t >= 1 - p) return 1;
    return (t - p) / (1 - 2 * p);
  }

  @override
  Widget build(BuildContext context) {
    final style = widget.style ?? DefaultTextStyle.of(context).style;
    return LayoutBuilder(
      builder: (context, box) {
        final tp = TextPainter(
          text: TextSpan(text: widget.text, style: style),
          textDirection: TextDirection.ltr,
          textScaler: MediaQuery.textScalerOf(context),
          maxLines: 1,
        )..layout();
        final overflow = tp.width - box.maxWidth;
        WidgetsBinding.instance.addPostFrameCallback((_) {
          if (mounted) _ensure(overflow);
        });
        if (overflow <= 0 || !AutoScrollText.enabled) {
          // fits, or tests: plain text (wraps instead of being cut when animation is off)
          return Text(widget.text, style: style);
        }
        return ClipRect(
          child: SizedBox(
            height: tp.height,
            child: AnimatedBuilder(
              animation: _c,
              builder: (_, child) =>
                  Transform.translate(offset: Offset(-_position(_c.value) * overflow, 0), child: child),
              child: OverflowBox(
                alignment: Alignment.centerLeft,
                maxWidth: double.infinity,
                child: Text(widget.text, style: style, maxLines: 1, softWrap: false),
              ),
            ),
          ),
        );
      },
    );
  }
}

/// A drop-down style field that opens a check-box list (the owner's "drop-down checkbox lists").
class MultiSelectField extends StatelessWidget {
  const MultiSelectField({
    super.key,
    required this.label,
    required this.choices,
    required this.selected,
    required this.onChanged,
    this.anyWhenEmpty = false,
    this.single = false,
  });
  final String label;
  final List<Choice> choices;
  final List<String> selected;
  final ValueChanged<List<String>> onChanged;
  final bool anyWhenEmpty; // empty selection means "Any" (My Car Search); otherwise at least one is required
  final bool single; // only one box can be ticked (ticking another one clears the previous)

  String get summary {
    if (selected.isEmpty) return anyWhenEmpty ? L.t('Any', 'Bất kỳ') : L.t('None selected', 'Chưa chọn');
    final labels = [
      for (final c in choices)
        if (selected.contains(c.id)) c.label,
    ];
    return labels.join(', ');
  }

  Future<void> _open(BuildContext context) async {
    final work = [...selected];
    final out = await showDialog<List<String>>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, set) => AlertDialog(
          title: Text(label),
          contentPadding: const EdgeInsets.only(top: 8),
          content: SizedBox(
            width: double.maxFinite,
            child: ListView(
              shrinkWrap: true,
              children: [
                for (final c in choices)
                  CheckboxListTile(
                    key: Key('opt-${c.id}'),
                    dense: true,
                    value: work.contains(c.id),
                    title: Text(c.label),
                    onChanged: (v) => set(() {
                      if (v == true) {
                        if (single) work.clear();
                        work.add(c.id);
                      } else {
                        work.remove(c.id);
                      }
                    }),
                  ),
              ],
            ),
          ),
          actions: [
            TextButton(
              onPressed: () => set(work.clear),
              child: Text(anyWhenEmpty ? L.t('Any', 'Bất kỳ') : L.t('Clear', 'Bỏ chọn')),
            ),
            TextButton(onPressed: () => Navigator.pop(ctx), child: Text(L.t('Cancel', 'Huỷ'))),
            FilledButton(
              key: const Key('multi-ok'),
              onPressed: () => Navigator.pop(ctx, [
                for (final c in choices)
                  if (work.contains(c.id)) c.id,
              ]),
              child: const Text('OK'),
            ),
          ],
        ),
      ),
    );
    if (out != null) onChanged(out);
  }

  @override
  Widget build(BuildContext context) => InkWell(
    onTap: () => _open(context),
    child: InputDecorator(
      decoration: InputDecoration(
        labelText: label,
        border: const OutlineInputBorder(),
        isDense: true,
        suffixIcon: const Icon(Icons.arrow_drop_down),
      ),
      child: Text(summary, maxLines: 2, overflow: TextOverflow.ellipsis),
    ),
  );
}

/// Live progress of a Refresh Now / Update job: status, elapsed, ETA ("estimating" until measured), per source.
class JobProgressPanel extends StatelessWidget {
  const JobProgressPanel({super.key, required this.job});
  final RefreshJob job;

  static String etaText(JobDetail? d) {
    if (d == null || d.etaS == null) return L.t('Estimating…', 'Đang ước tính…');
    final s = d.etaS!.round();
    final left = formatDuration(Duration(seconds: s));
    return s <= 0 ? L.t('Almost done', 'Sắp xong') : L.t('About $left left', 'Còn khoảng $left');
  }

  static String _srcStatus(SourceProgress p) => switch (p.status) {
    'waiting' => L.t('waiting', 'đang chờ'),
    'running' => '${L.t('checking', 'đang kiểm tra')} ${p.done}/${p.total ?? '?'}',
    'done' => '${L.t('done', 'xong')} (${p.done})',
    'failed' => L.t('failed', 'lỗi') + (p.error != null ? ': ${p.error}' : ''),
    'skipped' => L.t('nothing to check', 'không có gì để kiểm tra'),
    _ => p.status,
  };

  @override
  Widget build(BuildContext context) {
    final d = job.detail;
    final small = Theme.of(context).textTheme.bodySmall;
    final elapsed = job.duration;
    return Column(
      key: const Key('job-progress'),
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        LinearProgressIndicator(value: d?.percent == null ? null : (d!.percent! / 100).clamp(0.0, 1.0)),
        const SizedBox(height: 4),
        Text(
          job.status == 'queued'
              ? L.t('Waiting to start…', 'Đang chờ bắt đầu…')
              : L.t(
                  'Checking ${d?.done ?? 0}/${d?.total ?? '?'} listings · elapsed ${elapsed == null ? '-' : formatDuration(elapsed)}',
                  'Đang kiểm tra ${d?.done ?? 0}/${d?.total ?? '?'} tin · đã chạy ${elapsed == null ? '-' : formatDuration(elapsed)}',
                ),
          key: const Key('job-line'),
        ),
        Text(etaText(d), key: const Key('job-eta'), style: small),
        if (d != null)
          for (final p in d.sources) Text('• ${p.name}: ${_srcStatus(p)}', key: Key('job-src-${p.id}'), style: small),
      ],
    );
  }
}
