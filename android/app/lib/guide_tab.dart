import 'package:flutter/material.dart';

import 'api.dart';
import 'cars_tab.dart';
import 'l10n.dart';

/// Guide tab (English or Vietnamese, following the app language). Every number, limit, filter and source status
/// below comes from the server (/about and /filters), so the text follows the running configuration.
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

  static String _availability(String a) => switch (a) {
    'working' => L.t('in use', 'đang dùng'),
    'requires_authorization' => L.t('needs permission', 'cần được phép'),
    'requires_payment' => L.t('paid only', 'phải trả phí'),
    _ => L.t('not usable', 'không dùng được'),
  };

  static String _duration(num? s) {
    if (s == null) return L.t('no data yet', 'chưa có số liệu');
    final v = s.round();
    return v < 60 ? L.t('$v s', '$v giây') : L.t('${v ~/ 60} min ${v % 60} s', '${v ~/ 60} phút ${v % 60} giây');
  }

  static String _weight(String k) =>
      {
        'reliability': L.t('Reliability', 'Độ tin cậy'),
        'running_cost': L.t('Maintenance / repair cost', 'Chi phí vận hành'),
        'stability': L.t('Driving stability', 'Độ ổn định khi chạy'),
        'nvh': L.t('Quietness and ride (NVH)', 'Độ êm, cách âm'),
        'interior': L.t('Interior', 'Nội thất'),
        'space': L.t('Space', 'Không gian'),
        'technology': L.t(
          'Technology (LKA/LDW, 360 camera, HUD, audio)',
          'Công nghệ (LKA/LDW, camera 360, HUD, âm thanh)',
        ),
        'km_value': L.t('Kilometres and value', 'Số km và giá trị'),
      }[k] ??
      k;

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

    final f = i.filters;
    final price = formatNzd(f?.priceTo ?? i.maxPriceNzd ?? 35000);
    final fi = _fi;
    final any = L.t('any', 'bất kỳ');
    String labels(List<String> ids, List<Choice>? choices) {
      final m = {for (final c in choices ?? const <Choice>[]) c.id: L.choice(c.id, c.label)};
      return ids.isEmpty
          ? L.t('none required', 'không bắt buộc mục nào')
          : ids.map((x) => m[x] ?? L.choice(x, x)).join(', ');
    }

    final working = i.sources.where((s) => s.working).toList();
    final others = i.sources.where((s) => !s.working).toList();
    final w = i.weights;
    final lr = i.lastRefresh, ls = i.lastSearch;

    return RefreshIndicator(
      onRefresh: _load,
      child: ListView(
        padding: const EdgeInsets.fromLTRB(16, 8, 16, 24),
        children: [
          h(L.t('What does this app do?', 'Ứng dụng này làm gì?')),
          p(
            L.t(
              'Auckland Smart Car Finder automatically finds used cars that are really for sale in Auckland, picks the ones '
                  'that match your requirements, ranks them by score and emails the list every morning. It only reads data '
                  'from permitted sources and never makes up cars or specifications.',
              'Auckland Smart Car Finder tự động tìm xe đã qua sử dụng đang được rao bán thật ở Auckland, chọn ra những xe '
                  'hợp với yêu cầu của bạn, xếp hạng theo điểm và gửi email danh sách xe mỗi sáng. Ứng dụng chỉ đọc dữ liệu '
                  'từ những nguồn được phép; không tự tạo xe hay thông số giả.',
            ),
          ),

          h(L.t('Where does the data come from?', 'Lấy dữ liệu từ đâu?')),
          for (final s in working)
            b(
              '${s.name} — ${Uri.tryParse(s.baseUrl)?.host ?? s.baseUrl}: ${_availability(s.availability)}'
              '${s.lastListingCount != null ? L.t(', last read found ${s.lastListingCount} listings', ', lần đọc gần nhất có ${s.lastListingCount} tin rao') : ''}.',
              key: Key('src-${s.id}'),
            ),
          p(
            i.trademeStatus == 'active'
                ? L.t(
                    'Trade Me: reading the Trade Me saved-search alert e-mails sent to a dedicated Gmail inbox. The app does '
                        'NOT open Trade Me pages (its terms forbid robots), so Trade Me cars are only "Potential" and you need '
                        'to open the listing to check it.',
                    'Trade Me: đang đọc email thông báo (saved search) của Trade Me gửi về hộp thư Gmail riêng. Ứng dụng '
                        'KHÔNG truy cập trang Trade Me (điều khoản của Trade Me cấm robot), nên xe từ Trade Me chỉ được '
                        'xếp vào "Gần đạt" và bạn cần mở tin để kiểm tra.',
                  )
                : L.t(
                    'Trade Me: NOT connected yet. The only permitted way is to read the Trade Me saved-search alert e-mails '
                        'sent to a dedicated Gmail; this needs you to create the Gmail and the saved searches. So the lists do '
                        'NOT cover the whole market yet.',
                    'Trade Me: CHƯA kết nối. Cách hợp lệ duy nhất là đọc email thông báo saved search của Trade Me gửi về '
                        'một Gmail riêng; việc này cần bạn tạo Gmail và saved search. Vì vậy danh sách hiện tại CHƯA bao phủ '
                        'toàn bộ thị trường.',
                  ),
            key: const Key('guide-trademe'),
          ),
          if (i.trademeStatus == 'active')
            b(
              L.t(
                'Trade Me alert e-mails are accepted only from Trade Me\'s own sender, with a Trade Me alert subject and a '
                    'passed Gmail authentication check (DKIM/DMARC); other mail is never read or touched. Cars without a price '
                    'in the e-mail are never given a guessed price and are not shown. The tracking links in the e-mail are '
                    'never opened by the server; only you open them by tapping. The inbox is also checked every '
                    '${i.trademe['poll_minutes'] ?? 20} minutes, so an alert that arrives after the daily search is still '
                    'picked up (this never sends an extra report).',
                'Email cảnh báo Trade Me chỉ được nhận khi đúng người gửi của Trade Me, đúng tiêu đề cảnh báo và đã qua kiểm tra '
                    'xác thực của Gmail (DKIM/DMARC); thư khác không bao giờ bị đọc hay thay đổi. Xe không có giá trong email sẽ '
                    'không bị đoán giá và không được hiển thị. Máy chủ không bao giờ mở các đường link theo dõi trong email; chỉ '
                    'bạn mở khi bấm vào. Hộp thư còn được kiểm tra mỗi ${i.trademe['poll_minutes'] ?? 20} phút, nên email đến sau '
                    'lần tìm hằng ngày vẫn được xử lý (không gửi thêm báo cáo). Nút Làm mới cũng đọc email cảnh báo mới.',
              ),
              key: const Key('guide-trademe-rules'),
            ),
          if (i.trademeStatus == 'active')
            b(
              L.t(
                'Trade Me coverage is PARTIAL: Trade Me puts at most ${i.trademe['max_listings_per_email'] ?? 10} cars in '
                    'each saved-search alert e-mail, while the same search can have thousands of cars on the website. Every '
                    'alert e-mail in the mailbox is read (there is no daily limit) and a car that appears in several '
                    'searches is shown once. For more Trade Me cars, create more saved searches on Trade Me, split by make, '
                    'model or price range, all sending their alerts to the same Gmail. Saved searches seen so far: '
                    '${i.trademe['saved_searches_seen'] ?? 0}.',
                'Trade Me chỉ được bao phủ MỘT PHẦN: mỗi email cảnh báo saved search có tối đa '
                    '${i.trademe['max_listings_per_email'] ?? 10} xe, trong khi cùng một tìm kiếm trên website có thể có hàng '
                    'nghìn xe. Mọi email cảnh báo trong hộp thư đều được đọc (không giới hạn mỗi ngày) và xe xuất hiện ở nhiều '
                    'tìm kiếm chỉ hiện một lần. Muốn có thêm xe Trade Me, hãy tạo thêm saved search trên Trade Me, chia theo '
                    'hãng, dòng xe hoặc khoảng giá, tất cả gửi về cùng Gmail. Số saved search đã nhận: '
                    '${i.trademe['saved_searches_seen'] ?? 0}.',
              ),
              key: const Key('guide-trademe-coverage'),
            ),
          if (i.trademeStatus == 'active')
            b(
              L.t(
                'Some alert e-mails show a car without a price. The server never opens Trade Me, so the price stays unknown '
                    'and the car is not listed. On the Cars tab, "Trade Me cars without a price" lets you open each car '
                    'yourself and type the price shown on Trade Me; the car is then evaluated with your price (marked '
                    '"entered by you"). A price in a later alert replaces yours.',
                'Một số email cảnh báo có xe không ghi giá. Máy chủ không bao giờ mở Trade Me nên giá để trống và xe không '
                    'được liệt kê. Ở tab Xe, mục "Xe Trade Me thiếu giá" cho bạn tự mở từng xe và nhập giá hiển thị trên '
                    'Trade Me; sau đó xe được đánh giá với giá bạn nhập (ghi là "do bạn nhập"). Giá trong email cảnh báo '
                    'sau sẽ thay thế giá của bạn.',
              ),
              key: const Key('guide-trademe-owner-price'),
            ),
          if (i.trademeStatus == 'active')
            b(
              L.t(
                'Mailbox clean-up: after the cars from an alert e-mail are safely saved, the e-mail gets the label '
                    '"${i.trademe['processed_label'] ?? 'CarFinder/Processed'}" and is archived (it leaves the Inbox, nothing is '
                    'deleted). E-mails that failed stay in the Inbox. Processed e-mails older than '
                    '${i.trademe['trash_after_days'] ?? 30} days may be moved to Gmail Trash (never deleted permanently); this '
                    'step is currently ${i.trademe['trash_mode'] == 'on' ? 'ON' : 'in test mode only (counts, moves nothing)'}.',
                'Dọn hộp thư: sau khi xe trong một email cảnh báo đã được lưu an toàn, email được gắn nhãn '
                    '"${i.trademe['processed_label'] ?? 'CarFinder/Processed'}" và lưu trữ (rời khỏi Hộp thư đến, không xoá gì). '
                    'Email xử lý lỗi vẫn ở Hộp thư đến. Email đã xử lý quá ${i.trademe['trash_after_days'] ?? 30} ngày có thể được '
                    'chuyển vào Thùng rác của Gmail (không bao giờ xoá vĩnh viễn); bước này hiện '
                    '${i.trademe['trash_mode'] == 'on' ? 'ĐANG BẬT' : 'chỉ chạy thử (chỉ đếm, không chuyển thư nào)'}.',
              ),
              key: const Key('guide-trademe-cleanup'),
            ),
          if (others.isNotEmpty)
            p(
              L.t(
                'Sources checked but not usable (actual reason, as recorded on the server):',
                'Các nguồn đã kiểm tra nhưng không dùng được (lý do thực tế, ghi bằng tiếng Anh từ máy chủ):',
              ),
            ),
          for (final s in others)
            b(
              '${s.name}: ${_availability(s.availability)} — ${s.reason ?? s.coverageNote ?? L.t('no public used-car listing', 'không có danh sách xe cũ công khai')}',
              key: Key('src-${s.id}'),
            ),

          h(L.t('Current filter (change it in Cars → Filters)', 'Bộ lọc hiện tại (chỉnh ở tab Xe → Bộ lọc)')),
          if (f != null) ...[
            b('${L.t('Body style: ', 'Kiểu thân xe: ')}${labels(f.bodies, fi?.bodies)}.'),
            b(
              L.t(
                'Seats: ${f.seats.join(', ')}. A listing that does not state the seats is at most "Potential".',
                'Số chỗ: ${f.seats.join(', ')} chỗ. Tin không ghi số chỗ thì xe chỉ ở mức "Gần đạt".',
              ),
            ),
            b(
              '${L.t('Year: from ', 'Năm sản xuất: từ ')}${f.yearFrom ?? any}${L.t(' to ', ' đến ')}${f.yearTo ?? any}.',
            ),
            b('${L.t('Fuel: ', 'Nhiên liệu: ')}${labels(f.fuels, fi?.fuels)}.'),
            b('${L.t('Required equipment: ', 'Trang bị bắt buộc: ')}${labels(f.options, fi?.options)}.'),
            b(
              L.t(
                'Country of origin (home country of the brand): ${labels(f.origins, fi?.origins)}. Europe includes the UK. '
                    'A brand that is not in the table is at most "Potential".',
                'Nước sản xuất (theo quê hương của hãng xe): ${labels(f.origins, fi?.origins)}. Châu Âu gồm cả Anh. '
                    'Hãng không có trong bảng thì xe chỉ ở mức "Gần đạt".',
              ),
              key: const Key('guide-origin'),
            ),
            b(
              f.engineMinL == null
                  ? L.t('Engine size: any.', 'Dung tích động cơ: bất kỳ.')
                  : L.t(
                      'Engine size: ${f.engineMinL} L or larger (nominal size, e.g. 1998 cc = 2.0 L). Read only from the '
                          'listing itself; a listing that does not state it is at most "Potential". Not applied to electric cars.',
                      'Dung tích động cơ: từ ${f.engineMinL} L trở lên (theo dung tích danh nghĩa, ví dụ 1998 cc = 2.0 L). '
                          'Chỉ lấy từ chính tin rao; tin không ghi thì xe chỉ ở mức "Gần đạt". Xe điện không có động cơ nên '
                          'không áp dụng.',
                    ),
              key: const Key('guide-engine'),
            ),
            b(
              '${L.t('Kilometres: from ', 'Số km: từ ')}${(f.kmFrom ?? 0) == 0 ? '0' : '${f.kmFrom! ~/ 1000} 000'}${L.t(' to ', ' đến ')}${f.kmTo == null ? any : '${f.kmTo! ~/ 1000} 000'}${L.t(' km (required).', ' km (bắt buộc).')}',
            ),
          ],
          p(
            L.t(
              'Tap Update to save the filter on the server: every stored listing is re-filtered at once (a few seconds). '
                  'Update does NOT search for new cars; new cars are found by the automatic daily search.',
              'Nhấn Cập nhật để lưu bộ lọc lên máy chủ: toàn bộ xe đã lưu được lọc lại ngay (vài giây). Cập nhật KHÔNG tìm '
                  'xe mới; xe mới do lần tìm kiếm tự động hằng ngày tìm ra.',
            ),
          ),
          h(L.t('Fixed rules (always applied)', 'Quy tắc cố định (luôn áp dụng)')),
          b(L.t('Auckland only.', 'Chỉ xe ở Auckland.')),
          b(
            L.t(
              'Exterior colour (in the filter, also used by My Car Search): Include = only cars of the ticked colours '
                  '(Any = every colour), Exclude = no cars of the ticked colours (default: Exclude black and blue). A colour '
                  'covers every shade that names it (Light Blue, Black Blue and Navy are blue). The colour is taken only '
                  'from the listing itself, never guessed from the trim name. With Include, a car whose colour is not '
                  'stated is not shown.',
              'Màu ngoại thất (trong Bộ lọc, áp dụng cả cho Tìm riêng): Chọn = chỉ hiện xe có màu được tích (Any = mọi '
                  'màu), Loại = không hiện xe có màu được tích (mặc định: Loại đen và xanh dương). Mỗi màu gồm mọi sắc '
                  'thái có tên màu đó (Light Blue, Black Blue, Navy đều là xanh dương). Màu chỉ lấy từ chính tin rao, '
                  'không đoán theo tên phiên bản. Khi dùng Chọn, xe không ghi màu sẽ không hiện.',
            ),
          ),
          b(
            L.t(
              'Price: the advertised price from ${formatNzd(f?.priceFrom ?? 0)} to $price (Cars filter), whether or not it '
                  'includes on-road costs.',
              'Giá: giá rao từ ${formatNzd(f?.priceFrom ?? 0)} đến $price (bộ lọc ở tab Xe), không phân biệt đã gồm phí lăn '
                  'bánh hay chưa.',
            ),
            key: const Key('guide-price'),
          ),
          b(
            L.t(
              'A listing must be verified as still advertised within ${i.verifiedWithinHours.round()} hours. "HTTP 200" '
                  'alone is not proof; a temporary error does not mean the car is sold.',
              'Tin phải được xác minh còn đang rao trong vòng ${i.verifiedWithinHours.round()} giờ. Trả về "HTTP 200" chưa '
                  'đủ làm bằng chứng; tạm thời không truy cập được cũng không có nghĩa là xe đã bán.',
            ),
          ),
          b(
            L.t(
              'Size is not a condition: a car is not compared with the Range Rover Evoque any more (owner decision '
                  '2026-12-07). On-road costs are not a condition either.',
              'Kích thước không còn là điều kiện: xe không còn bị so với Range Rover Evoque (quyết định của chủ sở hữu '
                  '2026-12-07). Chi phí lăn bánh cũng không phải là điều kiện.',
            ),
          ),
          b(
            L.t(
              'Kept apart: CarPlay/navigation ≠ touchscreen; ordinary cruise control ≠ ACC; parking sensors ≠ blind spot '
                  'monitoring (BSM); collision warning ≠ autonomous emergency braking (AEB). "Unknown" is not "absent".',
              'Phân biệt rõ: CarPlay/định vị ≠ màn hình cảm ứng; cruise control thường ≠ ACC; cảm biến đỗ xe ≠ cảnh báo điểm '
                  'mù (BSM); cảnh báo va chạm ≠ phanh khẩn cấp tự động (AEB). "Không biết" khác với "không có".',
            ),
          ),

          h(L.t('Three result lists', 'Ba danh sách kết quả')),
          b(
            L.t(
              'Confirmed: every requirement is evidenced. All currently verified qualifying cars remain in the list; new matches are added and still-active cars are kept.',
              'Xe đạt (Confirmed): mọi điều kiện đều có bằng chứng. Giữ tất cả xe còn được xác minh đang rao; xe mới phù hợp sẽ được bổ sung.',
            ),
            key: const Key('guide-lists'),
          ),
          b(
            L.t(
              'My Car Search Matches: cars matching the searches you saved in the My Search tab. A separate list, no limit.',
              'My Car Search Matches: xe khớp các tìm kiếm riêng bạn tự lưu ở tab Tìm riêng. Danh sách riêng, không giới '
                  'hạn số xe.',
            ),
          ),
          b(
            L.t(
              'Potential: the basic criteria match but some items are not verified yet (listed under each car so you can '
                  'ask the seller). All currently verified potential matches are shown.',
              'Xe gần đạt (Potential): đạt điều kiện cơ bản nhưng còn mục chưa xác minh (ghi dưới mỗi xe để bạn hỏi '
                  'người bán). Hiện tất cả xe Potential đã được xác minh còn rao.',
            ),
          ),
          b(
            L.t(
              'Rejected cars (evidence that a requirement fails) are not shown.',
              'Xe bị loại (có bằng chứng không đạt) không hiện trong ứng dụng.',
            ),
          ),
          if (w.isNotEmpty) ...[
            p(
              L.t(
                'How the score works (total 100), separate from the pass/fail rules:',
                'Cách tính điểm (tổng 100), tách riêng khỏi điều kiện đạt/không đạt:',
              ),
            ),
            for (final e in w.entries) b('${_weight(e.key)}: ${e.value} ${L.t('points', 'điểm')}'),
            p(
              L.t(
                'An item without evidence counts as average; "evidence complete" (%) is shown under each car. Qualifying cars '
                    'are ordered by advertised price, lowest first.',
                'Mục chưa có bằng chứng được tính ở mức trung bình; "độ đầy đủ bằng chứng" (%) ghi riêng dưới mỗi xe. Xe bằng '
                    'điểm được xếp theo độ đầy đủ, rồi giá thấp hơn.',
              ),
            ),
          ],

          h(L.t('Refresh Now and the automatic search', 'Refresh Now và tìm kiếm tự động')),
          p(
            L.t(
              'Refresh Now re-applies your filter to the data already on the server (from the latest daily search) and '
                  'shows the result within seconds. It opens no website, does NOT search for new cars and does NOT send '
                  'email.',
              'Nút Refresh Now lọc lại dữ liệu đã có sẵn trên máy chủ (từ lần tìm kiếm hằng ngày gần nhất) theo Bộ lọc của '
                  'bạn và hiện kết quả trong vài giây. Nó không mở trang web nào, KHÔNG tìm xe mới và KHÔNG gửi email.',
            ),
            key: const Key('guide-refresh'),
          ),
          p(
            L.t(
              'The automatic daily search finds new cars and re-checks every tracked listing (still advertised? price or '
                  'kilometres changed?). Every car in the email is checked again shortly before sending.',
              'Lần tìm kiếm tự động hằng ngày tìm xe mới và kiểm tra lại mọi tin đang theo dõi (còn rao không, giá, số km có '
                  'đổi không). Mỗi xe trong email còn được kiểm tra lại ngay trước khi gửi.',
            ),
          ),
          p(
            L.t(
              'New cars are found by the automatic daily search on every source (only new or changed listings are read).',
              'Lần tìm kiếm tự động hằng ngày mới là lúc tìm xe mới trên tất cả các nguồn (chỉ đọc các tin mới hoặc có '
                  'thay đổi).',
            ),
          ),
          b(
            '${L.t('Last Refresh Now: ', 'Refresh Now gần nhất: ')}${lr == null ? L.t('not run yet', 'chưa chạy') : _duration(lr['duration_s'] as num?)}.',
            key: const Key('guide-last-refresh'),
          ),
          b(
            '${L.t('Last full search: ', 'Tìm kiếm đầy đủ gần nhất: ')}${ls == null ? L.t('not run yet', 'chưa chạy') : _duration(ls['duration_s'] as num?)}.',
          ),

          h(L.t('My Car Search', 'Tìm kiếm riêng (My Car Search)')),
          p(
            L.t(
              'In the My Search tab you can create up to 20 searches like Trade Me filters: New & Used, Make, Model (by '
                  'make), Year, Price, Kilometres, Body style, Fuel. Each one can be edited, deleted, switched on or off. '
                  'Searches are stored on the server and run every day. You have ${i.mySearchCount} search(es).',
              'Ở tab Tìm riêng, bạn tạo tối đa 20 tìm kiếm riêng giống bộ lọc của Trade Me: Mới & cũ, Hãng, Dòng xe '
                  '(theo hãng), Năm, Giá, Số km, Kiểu thân xe, Nhiên liệu. Có thể sửa, xoá, bật/tắt từng tìm kiếm. Tìm kiếm '
                  'được lưu trên máy chủ và chạy mỗi ngày. Hiện có ${i.mySearchCount} tìm kiếm.',
            ),
          ),
          p(
            L.t(
              'Exclude (My Search tab): type a car name (e.g. Toyota C-HR) and press Add; every car whose name contains '
                  'it is hidden from all lists and the e-mail (case, spaces and hyphens ignored). Tick names and press '
                  'Remove to show those cars again. Nothing is deleted.',
              'Loại trừ (tab Tìm riêng): nhập tên xe (vd. Toyota C-HR) rồi nhấn Add; mọi xe có tên chứa chuỗi đó bị ẩn '
                  'khỏi tất cả danh sách và email (không phân biệt hoa/thường, dấu cách, gạch nối). Tích tên rồi nhấn '
                  'Remove để hiện lại. Không xe nào bị xoá.',
            ),
          ),
          p(
            L.t(
              'Listing limit (Cars tab, below the filter): cars first found more than that many days ago (default 30) '
                  'are hidden from the lists and the e-mail even if still advertised; Shortlisted cars stay. Each car '
                  'card shows name, year, km, fuel, price and source; press + for the rest; tap the name to open the listing.',
              'Thời hạn tin (tab Cars, dưới Bộ lọc): xe được tìm thấy lần đầu quá số ngày này (mặc định 30) bị ẩn khỏi '
                  'danh sách và email dù tin còn rao; xe đã chọn vẫn giữ. Mỗi thẻ xe chỉ hiện tên, năm, km, nhiên '
                  'liệu, giá và nguồn; nhấn + để xem phần còn lại; nhấn vào tên xe để mở tin rao.',
            ),
          ),
          p(
            L.t(
              'Add car (Shortlist tab, Android app only): for a car seen elsewhere, e.g. Facebook Marketplace, paste '
                  'the link and the details you saw. The app never opens Facebook or Trade Me itself; a link to a '
                  'dealer website the app already searches is checked there. Added cars stay in "Added by you" only, '
                  'not in the other lists or the e-mail.',
              'Thêm xe (tab Xe đã chọn, chỉ trên app Android): với xe bạn thấy ở nơi khác, ví dụ Facebook Marketplace, '
                  'dán link và thông tin bạn thấy. App không bao giờ tự mở Facebook hay Trade Me; link của đại lý mà '
                  'app đã tìm thì được kiểm tra trên website đó. Xe tự thêm chỉ nằm ở mục "Xe tự thêm", không vào các '
                  'danh sách khác hay email.',
            ),
          ),

          h(L.t('Daily email', 'Email hằng ngày')),
          p(
            L.t(
              'The email is sent at ${i.deliveryTime} (Auckland time, daylight saving handled), at most once a day per '
                  'recipient, ONLY when at least one verified Confirmed or My Car Search match exists. Within '
                  '${i.presendMinutes} minutes before sending, every listing to be emailed is re-checked. The email has up to '
                  '${i.confirmedShown} Confirmed cars, the My Car Search matches and up to ${i.potentialShown} Potential '
                  'cars; each car shows name, kilometres, fuel, year, price and link. Recipients and time are set in Settings.',
              'Email được gửi lúc ${i.deliveryTime} (giờ Auckland, tự điều chỉnh giờ mùa hè) tối đa một lần mỗi ngày cho mỗi '
                  'người nhận, CHỈ KHI có ít nhất một xe đạt hoặc một xe khớp My Car Search đã được xác minh. Trong vòng '
                  '${i.presendMinutes} phút trước khi gửi, ứng dụng kiểm tra lại từng tin sẽ gửi. Email gồm: tối đa '
                  '${i.confirmedShown} xe đạt, các xe My Car Search, và tối đa ${i.potentialShown} xe gần đạt; mỗi xe ghi tên, '
                  'số km, nhiên liệu, năm, giá và đường link. Người nhận và giờ gửi chỉnh ở tab Cài đặt.',
            ),
            key: const Key('guide-email'),
          ),

          h(L.t('Language', 'Ngôn ngữ')),
          p(
            L.t(
              'Choose English or Vietnamese in Settings → Language. Texts that come from the dealers or sources (car '
                  'names, colours, source reasons) are shown as published.',
              'Chọn tiếng Anh hoặc tiếng Việt ở Cài đặt → Ngôn ngữ. Nội dung lấy từ đại lý hoặc nguồn dữ liệu (tên xe, '
                  'màu, lý do của nguồn) được giữ nguyên như bản gốc.',
            ),
          ),

          h(L.t('Please note', 'Lưu ý')),
          p(
            L.t(
              'The app does not cover the whole market yet (see the data sources). Information can change at any time; '
                  'always confirm the car, its equipment and the price with the seller before deciding.',
              'Ứng dụng chưa bao phủ toàn bộ thị trường (xem phần nguồn dữ liệu). Thông tin có thể thay đổi bất cứ lúc nào; '
                  'hãy luôn kiểm tra lại tình trạng xe, trang bị và giá với người bán trước khi quyết định.',
            ),
          ),
        ],
      ),
    );
  }
}
