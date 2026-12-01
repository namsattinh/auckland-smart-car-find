import 'package:flutter/material.dart';

import 'api.dart';
import 'cars_tab.dart';

/// Guide tab (owner request: Vietnamese, plain language, always current). Every number, limit, filter and source
/// status below comes from the server (/about and /filters), so the text follows the running configuration.
class GuideTab extends StatefulWidget {
  const GuideTab({super.key, required this.api, required this.onUnauthorized});
  final ApiClient api;
  final Future<void> Function() onUnauthorized;

  @override
  State<GuideTab> createState() => _GuideTabState();
}

class _GuideTabState extends State<GuideTab> {
  AboutInfo? _info;
  FilterInfo? _fi;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final i = await widget.api.about();
      FilterInfo? fi;
      try {
        fi = await widget.api.filters();
      } on ApiException catch (e) {
        if (e.unauthorized) rethrow;
      }
      if (!mounted) return;
      setState(() {
        _info = i;
        _fi = fi;
        _error = null;
      });
    } on ApiException catch (e) {
      if (e.unauthorized) return widget.onUnauthorized();
      if (mounted) setState(() => _error = e.message);
    }
  }

  static String _vnAvailability(String a) => switch (a) {
    'working' => 'đang dùng',
    'requires_authorization' => 'cần được phép',
    'requires_payment' => 'phải trả phí',
    _ => 'không dùng được',
  };

  static String _vnDuration(num? s) {
    if (s == null) return 'chưa có số liệu';
    final v = s.round();
    return v < 60 ? '$v giây' : '${v ~/ 60} phút ${v % 60} giây';
  }

  static const _weightVn = {
    'reliability': 'Độ tin cậy',
    'running_cost': 'Chi phí vận hành',
    'stability': 'Độ ổn định khi chạy',
    'nvh': 'Độ êm, cách âm',
    'interior': 'Nội thất',
    'space': 'Không gian',
    'technology': 'Công nghệ (LKA/LDW, camera 360, HUD, âm thanh)',
    'km_value': 'Số km và giá trị',
  };

  @override
  Widget build(BuildContext context) {
    final i = _info;
    if (i == null) {
      return _error == null
          ? const Center(child: CircularProgressIndicator())
          : Center(child: errorBox(context, _error!, _load));
    }
    final t = Theme.of(context).textTheme;
    Widget h(String s) => Padding(
      padding: const EdgeInsets.only(top: 18, bottom: 6),
      child: Text(s, style: t.titleMedium?.copyWith(fontWeight: FontWeight.w700)),
    );
    Widget p(String s, {Key? key}) => Padding(
      key: key,
      padding: const EdgeInsets.only(bottom: 6),
      child: Text(s, style: t.bodyMedium),
    );
    Widget b(String s, {Key? key}) => Padding(
      key: key,
      padding: const EdgeInsets.only(left: 8, bottom: 4),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Text('•  '),
          Expanded(child: Text(s, style: t.bodyMedium)),
        ],
      ),
    );

    final price = i.maxPriceNzd == null ? 'mức trong Settings' : formatNzd(i.maxPriceNzd);
    final f = i.filters;
    final fi = _fi;
    String labels(List<String> ids, List<Choice>? choices) {
      final m = {for (final c in choices ?? const <Choice>[]) c.id: c.label};
      return ids.isEmpty ? 'không bắt buộc mục nào' : ids.map((x) => m[x] ?? x).join(', ');
    }

    final ref = i.reference;
    final working = i.sources.where((s) => s.working).toList();
    final others = i.sources.where((s) => !s.working).toList();
    final w = i.weights;
    final lr = i.lastRefresh, ls = i.lastSearch;

    return RefreshIndicator(
      onRefresh: _load,
      child: ListView(
        padding: const EdgeInsets.fromLTRB(16, 8, 16, 24),
        children: [
          h('Ứng dụng này làm gì?'),
          p(
            'Auckland Smart Car Finder tự động tìm xe đã qua sử dụng đang được rao bán thật ở Auckland, chọn ra những xe '
            'hợp với yêu cầu của bạn, xếp hạng theo điểm và gửi email danh sách xe mỗi sáng. Ứng dụng chỉ đọc dữ liệu '
            'từ những nguồn được phép; không tự tạo xe hay thông số giả.',
          ),

          h('Lấy dữ liệu từ đâu?'),
          for (final s in working)
            b(
              '${s.name} — ${Uri.tryParse(s.baseUrl)?.host ?? s.baseUrl}: ${_vnAvailability(s.availability)}'
              '${s.lastListingCount != null ? ', lần đọc gần nhất có ${s.lastListingCount} tin rao' : ''}.',
              key: Key('src-${s.id}'),
            ),
          p(
            i.trademeStatus == 'active'
                ? 'Trade Me: đang đọc email thông báo (saved search) của Trade Me gửi về hộp thư Gmail riêng. Ứng dụng '
                      'KHÔNG truy cập trang Trade Me (điều khoản của Trade Me cấm robot), nên xe từ Trade Me chỉ được '
                      'xếp vào "Gần đạt" và bạn cần mở tin để kiểm tra.'
                : 'Trade Me: CHƯA kết nối. Cách hợp lệ duy nhất là đọc email thông báo saved search của Trade Me gửi về '
                      'một Gmail riêng; việc này cần bạn tạo Gmail và saved search (xem báo cáo gửi bạn). Vì vậy danh '
                      'sách hiện tại CHƯA bao phủ toàn bộ thị trường.',
            key: const Key('guide-trademe'),
          ),
          if (others.isNotEmpty)
            p('Các nguồn đã kiểm tra nhưng không dùng được (lý do thực tế, ghi bằng tiếng Anh từ máy chủ):'),
          for (final s in others)
            b(
              '${s.name}: ${_vnAvailability(s.availability)} — ${s.reason ?? s.coverageNote ?? 'không có danh sách xe cũ công khai'}',
              key: Key('src-${s.id}'),
            ),

          h('Bộ lọc hiện tại (chỉnh ở tab Cars → Filters)'),
          if (f != null) ...[
            b('Kiểu thân xe: ${labels(f.bodies, fi?.bodies)}.'),
            b('Số chỗ: ${f.seats.join(', ')} chỗ. Tin không ghi số chỗ thì xe chỉ ở mức "Gần đạt".'),
            b('Năm sản xuất: từ ${f.yearFrom ?? 'bất kỳ'} đến ${f.yearTo ?? 'bất kỳ'}.'),
            b('Nhiên liệu: ${labels(f.fuels, fi?.fuels)}.'),
            b('Trang bị bắt buộc: ${labels(f.options, fi?.options)}.'),
            b(
              'Nước sản xuất (theo quê hương của hãng xe): ${labels(f.origins, fi?.origins)}. Châu Âu gồm cả Anh. '
              'Hãng không có trong bảng thì xe chỉ ở mức "Gần đạt".',
              key: const Key('guide-origin'),
            ),
            b(
              f.engineMinL == null
                  ? 'Dung tích động cơ: bất kỳ.'
                  : 'Dung tích động cơ: từ ${f.engineMinL} L trở lên (theo dung tích danh nghĩa, ví dụ 1998 cc = 2.0 L). '
                        'Chỉ lấy từ chính tin rao; tin không ghi thì xe chỉ ở mức "Gần đạt". Xe điện không có động cơ nên '
                        'không áp dụng.',
              key: const Key('guide-engine'),
            ),
            b(
              'Số km: từ ${(f.kmFrom ?? 0) ~/ 1000} đến ${f.kmTo == null ? 'bất kỳ' : '${f.kmTo! ~/ 1000}'} nghìn km (bắt buộc).',
            ),
          ],
          p(
            'Nhấn Update để lưu bộ lọc lên máy chủ: toàn bộ xe đã lưu được lọc lại ngay (vài giây), rồi ứng dụng kiểm '
            'tra lại các tin vừa trở nên phù hợp và hiện thời gian còn lại. Update KHÔNG tìm xe mới; xe mới do lần tìm '
            'kiếm tự động hằng ngày tìm ra.',
          ),
          h('Quy tắc cố định (luôn áp dụng)'),
          b('Chỉ xe ở Auckland.'),
          b(
            'Không lấy xe màu đen hoặc xanh dương (mọi sắc thái: Jet Black, Navy, Midnight Blue…), kể cả trong My Car '
            'Search. Màu chỉ lấy từ chính tin rao, không đoán theo tên phiên bản. Tin không ghi màu thì xe chỉ ở mức "Gần đạt".',
          ),
          b(
            'Giá: dùng giá rao bán, tối đa $price (chỉnh trong Settings). Chi phí lăn bánh (ORC) không được cộng hay '
            'trừ vào giá; nếu người bán ghi ORC thì ứng dụng hiện riêng.',
            key: const Key('guide-price'),
          ),
          b(
            'Tin phải được xác minh còn đang rao trong vòng ${i.verifiedWithinHours.round()} giờ. Trả về "HTTP 200" chưa đủ '
            'làm bằng chứng; tạm thời không truy cập được cũng không có nghĩa là xe đã bán.',
          ),
          if (ref['name'] != null)
            b(
              '"SUV ≥ Evoque" nghĩa là SUV (hoặc xe tương đương) có chiều dài ≥ ${ref['length_mm']} mm VÀ chiều dài cơ sở '
              '≥ ${ref['wheelbase_mm']} mm, bằng hoặc lớn hơn ${ref['name']} (số liệu từ tài liệu chính thức).',
            ),
          b(
            'Phân biệt rõ: CarPlay/định vị ≠ màn hình cảm ứng; cruise control thường ≠ ACC; cảm biến đỗ xe ≠ cảnh báo điểm '
            'mù (BSM); cảnh báo va chạm ≠ phanh khẩn cấp tự động (AEB). "Không biết" khác với "không có".',
          ),

          h('Ba danh sách kết quả'),
          b(
            'Xe đạt (Confirmed): mọi điều kiện đều có bằng chứng. Hiện tối đa ${i.confirmedShown} xe điểm cao nhất.',
            key: const Key('guide-lists'),
          ),
          b(
            'My Car Search Matches: xe khớp các tìm kiếm riêng bạn tự lưu ở tab My Car Search. Danh sách riêng, không giới '
            'hạn số xe.',
          ),
          b(
            'Gần đạt (Closest Potential): điều kiện cơ bản đạt nhưng còn mục chưa xác minh được (ghi dưới mỗi xe để bạn hỏi '
            'người bán). Hiện tối đa ${i.potentialShown} xe gần đạt nhất.',
          ),
          b('Xe bị loại (có bằng chứng không đạt) không hiện trong ứng dụng.'),
          if (w.isNotEmpty) ...[
            p('Cách tính điểm (tổng 100), tách riêng khỏi điều kiện đạt/không đạt:'),
            for (final e in w.entries) b('${_weightVn[e.key] ?? e.key}: ${e.value} điểm'),
            p(
              'Mục chưa có bằng chứng được tính ở mức trung bình; "độ đầy đủ bằng chứng" (%) ghi riêng dưới mỗi xe. Xe bằng '
              'điểm được xếp theo độ đầy đủ, rồi giá thấp hơn.',
            ),
          ],

          h('Refresh Now và tìm kiếm tự động'),
          p(
            'Nút Refresh Now kiểm tra lại tất cả các tin đang được theo dõi trong cơ sở dữ liệu (còn đang rao không, giá, '
            'số km có đổi không). Nó KHÔNG tìm xe mới và KHÔNG gửi email. Thường mất khoảng 1–5 phút.',
            key: const Key('guide-refresh'),
          ),
          p(
            'Khi đang chạy, ứng dụng hiện thời gian đã chạy, tiến độ từng nguồn và ETA (thời gian ước tính còn lại). ETA '
            'được tính từ tốc độ đo thực tế; khi chưa đủ số liệu sẽ hiện "Estimating…". Nếu bạn đóng ứng dụng rồi mở lại, '
            'tiến độ vẫn tiếp tục hiện. Thời gian chạy được lưu vào tab History.',
          ),
          p(
            'Lần tìm kiếm tự động hằng ngày mới là lúc tìm xe mới trên tất cả các nguồn (chỉ đọc các tin mới hoặc có thay đổi).',
          ),
          b(
            'Refresh Now gần nhất: ${lr == null ? 'chưa chạy' : _vnDuration(lr['duration_s'] as num?)}.',
            key: const Key('guide-last-refresh'),
          ),
          b('Tìm kiếm đầy đủ gần nhất: ${ls == null ? 'chưa chạy' : _vnDuration(ls['duration_s'] as num?)}.'),

          h('My Car Search'),
          p(
            'Ở tab My Car Search, bạn tạo tối đa 20 tìm kiếm riêng giống bộ lọc của Trade Me: Mới & Cũ, Hãng, Dòng xe '
            '(theo hãng), Năm, Giá, Số km, Kiểu thân xe, Nhiên liệu. Có thể sửa, xoá, bật/tắt từng tìm kiếm. Tìm kiếm được '
            'lưu trên máy chủ và chạy mỗi ngày. Hiện có ${i.mySearchCount} tìm kiếm.',
          ),

          h('Email hằng ngày'),
          p(
            'Email được gửi lúc ${i.deliveryTime} (giờ Auckland, tự điều chỉnh giờ mùa hè) tối đa một lần mỗi ngày cho mỗi '
            'người nhận, CHỈ KHI có ít nhất một xe đạt hoặc một xe khớp My Car Search đã được xác minh. Trong vòng '
            '${i.presendMinutes} phút trước khi gửi, ứng dụng kiểm tra lại từng tin sẽ gửi. Email gồm: tối đa '
            '${i.confirmedShown} xe đạt, các xe My Car Search, và tối đa ${i.potentialShown} xe gần đạt; mỗi xe ghi tên, '
            'số km, nhiên liệu, năm, giá và đường link. Người nhận và giờ gửi chỉnh ở tab Settings.',
            key: const Key('guide-email'),
          ),

          h('Lưu ý'),
          p(
            'Ứng dụng chưa bao phủ toàn bộ thị trường (xem phần nguồn dữ liệu). Thông tin có thể thay đổi bất cứ lúc nào; '
            'hãy luôn kiểm tra lại tình trạng xe, trang bị và giá với người bán trước khi quyết định.',
          ),
        ],
      ),
    );
  }
}
