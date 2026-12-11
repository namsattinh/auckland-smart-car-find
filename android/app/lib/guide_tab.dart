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
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final i = await widget.api.about();
      if (!mounted) return;
      setState(() {
        _info = i;
        _error = null;
      });
    } on ApiException catch (e) {
      if (e.unauthorized) return widget.onUnauthorized();
      if (mounted) setState(() => _error = e.message);
    }
  }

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

    final working = i.sources.where((s) => s.working).toList();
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
          p(
            L.t(
              '${working.length} sources, read automatically every day (only websites that allow it): ',
              '${working.length} nguồn, đọc tự động mỗi ngày (chỉ các trang cho phép): ',
            ),
            key: const Key('guide-sources'),
          ),
          if (i.sourceAreas.isEmpty)
            p(working.map((s) => s.name).join(', '), key: const Key('guide-source-names'))
          else ...[
            // owner 2026-12-11: grouped by yard suburb, nearest to home (Forrest Hill) first
            if (i.homeSuburb != null)
              Padding(
                padding: const EdgeInsets.only(bottom: 4),
                child: Text(
                  L.t('Nearest to ${i.homeSuburb} first:', 'Khu gần ${i.homeSuburb} nhất trước:'),
                  style: t.bodySmall,
                ),
              ),
            for (final (n, a) in i.sourceAreas.indexed)
              Padding(
                key: Key('guide-area-$n'),
                padding: const EdgeInsets.only(bottom: 6),
                child: Text.rich(
                  TextSpan(
                    children: [
                      TextSpan(
                        text: a.area == null ? L.t('Other: ', 'Khác: ') : '${a.area} (~${a.distanceKm!.round()} km): ',
                        style: const TextStyle(fontWeight: FontWeight.w600),
                      ),
                      TextSpan(text: a.sources.join(', ')),
                    ],
                  ),
                  style: t.bodyMedium,
                ),
              ),
          ],
          b(
            i.trademeStatus == 'active'
                ? L.t(
                    'Trade Me: only from the Trade Me saved-search alert e-mails (the app never opens Trade Me). Each e-mail '
                        'holds at most ${i.trademe['max_listings_per_email'] ?? 10} cars, so coverage is partial; Trade Me '
                        'cars are at most "Potential" — open the listing to check it.',
                    'Trade Me: chỉ lấy từ email thông báo saved search của Trade Me (ứng dụng không mở trang Trade Me). Mỗi '
                        'email có tối đa ${i.trademe['max_listings_per_email'] ?? 10} xe nên chỉ bao phủ một phần; xe Trade '
                        'Me tối đa là "Gần đạt" — hãy mở tin để kiểm tra.',
                  )
                : L.t(
                    'Trade Me: not connected (only possible through Trade Me saved-search alert e-mails).',
                    'Trade Me: chưa kết nối (chỉ có thể qua email thông báo saved search của Trade Me).',
                  ),
            key: const Key('guide-trademe'),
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
                  'are hidden and then deleted from the server (they do not come back); Shortlisted cars stay. Each car '
                  'card shows name, year, km, fuel, price and source; press + for the rest; tap the name to open the listing.',
              'Thời hạn tin (tab Xe, dưới Bộ lọc): xe được tìm thấy lần đầu quá số ngày này (mặc định 30) bị ẩn khỏi '
                  'danh sách rồi bị xoá khỏi máy chủ (không hiện lại); xe đã chọn vẫn giữ. Mỗi thẻ xe chỉ hiện tên, năm, km, nhiên '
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
