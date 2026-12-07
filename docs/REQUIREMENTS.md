<!-- Owner's official, complete and only requirements document (received 2026-12-01, file ACF_requirements_complete.txt). Verbatim; supersedes earlier requirements where they conflict. -->

YÊU CẦU NÂNG CẤP AUCKLAND SMART CAR FINDER TỪ V2.3.0

1. Nguyên tắc triển khai
Đọc repository, tài liệu, cấu hình production và tests hiện tại trước khi sửa. Giữ các chức năng đang hoạt động, CI/CD, bảo mật, rollback, Settings, History. Tự thực hiện code, test, build, deploy và xác minh trong phạm vi quyền hiện có; không yêu cầu người dùng chỉnh environment thủ công nếu có thể tự xử lý an toàn. Không tiết lộ secrets. Chỉ yêu cầu người dùng thực hiện bước cấp quyền hoặc quyết định thực sự cần thiết. Không tuyên bố hoàn thành khi còn blocker. Các yêu cầu mới dưới đây thay thế quy tắc cũ mâu thuẫn.

2. Bộ lọc tự động
- Auckland; xe SUV hoặc xe tương đương SUV có kích thước/không gian tương đương hoặc lớn hơn Range Rover Evoque 2013 TD4 hiện tại. Loại SUV nhỏ như Seltos nếu không đạt chuẩn không gian. Không loại chỉ vì nhãn crossover; xác minh kích thước, chiều dài cơ sở, không gian ghế sau, khoang hành lý. Xây dựng chuẩn Evoque có nguồn, công bố quy tắc so sánh nhất quán; không tự suy diễn khi thiếu dữ liệu.
- Năm từ 2016. Giá mặc định tối đa NZD 30000, người dùng tự tăng/giảm trong Settings. Dùng giá bán công bố, không cộng/trừ ORC để xét điều kiện; lưu ORC riêng nếu biết. Không ghi giá giả khi thiếu giá. 30000 là mặc định mới; cập nhật giá trị mặc định cũ chưa được người dùng tùy chỉnh, bảo toàn ngân sách do người dùng chủ động đặt.
- Bắt buộc HEV hoặc PHEV; không chấp nhận xe chỉ chạy xăng/diesel, BEV hoặc mild hybrid chưa được xác nhận thuộc nhóm hybrid phù hợp. Không khẳng định đủ điều kiện vay ngân hàng nếu chưa kiểm chứng sản phẩm vay.
- Màu ngoại thất là điều kiện bắt buộc toàn hệ thống, kể cả My Car Search: loại Black và Blue (bao gồm các biến thể như Jet Black, Navy Blue, Dark Blue, Light Blue, Midnight Blue). Chấp nhận các màu khác. Chuẩn hóa tên màu theo bằng chứng của chính chiếc xe; màu chưa xác minh không được vào Confirmed hoặc My Car Search Matches, có thể vào Potential nếu các điều kiện khác phù hợp. Không suy đoán màu từ tên phiên bản.
- Bốn tính năng bắt buộc: touchscreen, ACC, BSM, AEB. Không nhầm CarPlay/navigation với touchscreen, cruise thường với ACC, cảm biến đỗ với BSM, cảnh báo va chạm với AEB.
- LDW và LKA đều không bắt buộc, cộng điểm; LKA cao hơn LDW, không cộng trùng cùng chức năng. Camera 360, HUD, premium audio cũng là điểm cộng. Ưu tiên km dưới 100000, không phải điều kiện loại tự động.
- Quảng cáo còn bán, xác minh trong 26 giờ và kiểm tra lại trước email. Không coi HTTP 200 là đủ, lỗi tạm thời không đồng nghĩa đã bán. Không thiên vị hãng/quốc gia.

3. Trade Me và nguồn dữ liệu
Trade Me Motors là yêu cầu nghiệm thu thiết yếu. Nghiên cứu và triển khai đường truy cập được phép: API được cấp quyền, Saved Search/email thông báo chính thức nếu điều khoản cho phép xử lý, nguồn được cấp phép. Kiểm tra tài liệu và điều khoản hiện hành, ghi bằng chứng, phạm vi và hạn chế. Mở rộng website đại lý hợp lệ (kể cả đại lý đăng Trade Me), nhưng không coi đó là thay thế hoàn toàn Trade Me. Không vượt CAPTCHA, đăng nhập trái phép, né chặn hoặc vi phạm điều khoản. Nếu cần quyền từ Trade Me hoặc người dùng, nêu chính xác blocker và bước tối thiểu; không tuyên bố hoàn thành Trade Me nếu chưa có dữ liệu thực tế. Giữ ba nguồn hiện có nếu còn hợp lệ, khảo sát thêm nguồn. Hiển thị lý do thực tế từng nguồn không hoạt động, không dùng lý do mặc định sai. Báo cáo lần thành công, số tin, lỗi, độ phủ thực tế nếu đo được. Dedupe theo VIN/ID/đặc điểm có độ tin cậy, giữ các link nguồn; không gộp nhầm xe.

4. Vehicle Knowledge Database
Tự động nhận diện make/model/year/trim/engine/market (NZ-new/JDM khác nhau), VIN nếu có. Khi thiếu kiến thức, nghiên cứu tài liệu chính thức và nguồn đáng tin cậy được phép truy cập, lưu/cache dữ kiện có trích nguồn, ngày, phiên bản, mức tin cậy. Tự mở rộng database, không giới hạn 40 phiên bản hoặc danh sách hãng cố định. Không bịa thông số, không suy diễn trang bị từ tên model, phân biệt trang bị tiêu chuẩn/tùy chọn/retrofit. Xử lý xung đột bằng chứng. Thiếu thông tin là unknown, không phải absent. Đánh giá độ tin cậy theo thế hệ/động cơ/hệ truyền động, lỗi thường gặp, bảo dưỡng, chi phí sửa chữa tại NZ nếu có dữ liệu, pin hybrid/PHEV, nội thất, NVH, độ ổn định, không gian và công nghệ. Phân biệt nhận xét chủ quan và số liệu; không bảo đảm xe cụ thể không hỏng hoặc không gây say xe. So sánh với Evoque có nguồn.

5. Chấm điểm
Tách eligibility bắt buộc khỏi điểm phù hợp và độ đầy đủ bằng chứng. Trọng số đề xuất: độ tin cậy 25%, chi phí bảo dưỡng/sửa chữa 20%, độ đầm chắc/ổn định 15%, NVH/độ êm 10%, nội thất 10%, không gian 10%, công nghệ bổ sung 5%, km và giá trị 5%. HEV/PHEV là điều kiện bắt buộc, không chấm thêm chỉ vì đạt điều kiện này. Xây dựng rubric có nguồn, công khai cách tính và xử lý thiếu dữ liệu; không bịa điểm, không coi unknown là kém hoặc tự động tốt. Hiển thị điểm và độ đầy đủ bằng chứng riêng. Có tie-break ổn định. Không dùng điểm cao để bỏ qua điều kiện bắt buộc.

6. Danh sách
Confirmed Matches: tối đa 5 xe tốt nhất đạt mọi điều kiện bắt buộc có bằng chứng và còn bán.
Closest Potential Matches: tối đa 10 xe, không có bằng chứng vi phạm điều kiện bắt buộc, còn điều kiện chưa xác minh; ưu tiên mức phù hợp và mức thiếu bằng chứng, giải thích cụ thể cần xác minh gì. Không đưa xe đã biết không đạt vào đây. Các tin thiếu dữ liệu cơ bản hoặc tình trạng bán chưa xác minh không được trình bày như xe đang bán đã xác nhận.
My Car Search Matches: danh sách riêng, không giới hạn 5/10, đạt bộ lọc riêng do người dùng đặt; không áp bộ lọc tự động về 4 công nghệ, kích thước hoặc nhiên liệu nếu người dùng chọn khác. Vẫn phải ở Auckland và còn bán. Hiển thị rõ đây là kết quả theo lựa chọn cá nhân, không đồng nghĩa đạt bộ tiêu chí tự động. Dedupe email, không làm mất thông tin xe khớp nhiều rule. Hiển thị tổng số và số đang hiển thị, có thể ít hơn giới hạn, không điền xe giả.

7. My Car Search
Tab riêng thiết kế tương tự bộ lọc Trade Me: New & Used, Make, Model phụ thuộc Make, Year min/max, Price min/max, Odometer km min/max, Body style, Fuel Type. Không có trường Location (Auckland cố định). Hỗ trợ Any, danh sách hãng/model đầy đủ có thể mở rộng, không hardcode vài hãng minh họa. Thêm/sửa/xóa/bật/tắt nhiều saved searches; validate khoảng giá/năm/km, lưu server, tự chạy hằng ngày kể cả điện thoại tắt. Xe đạt bộ lọc riêng được đưa vào My Car Search Matches. Áp dụng nguồn Trade Me hợp lệ và các nguồn khác.

8. Email và lịch chạy
Mặc định 08:00 Pacific/Auckland, xử lý DST, Settings cho phép đổi giờ, email nhận, bật/tắt. Gửi tối đa một email/người nhận/ngày khi có ít nhất một Confirmed hoặc My Car Search Match đã xác minh. Nếu chỉ có Potential thì không gửi. Email gồm tối đa 5 Confirmed, My Car Search Matches, tối đa 10 Potential; kiểm tra lại tất cả link gửi trong 60 phút trước gửi; loại tin không còn xác minh được. Mỗi xe giữ sáu thông tin chính: tên, km, nhiên liệu, năm, giá, link; phân nhóm rõ, không trùng. Refresh Now không gửi email. Nếu lỗi thu thập nghiêm trọng, không gửi kết quả gây hiểu nhầm; ghi History rõ lỗi/partial coverage/skipped/no recipients. Kiểm thử email thực tế khi có địa chỉ được cấu hình, không tự đặt địa chỉ người dùng.

9. Hiệu năng và Refresh Now
Tách hai quy trình độc lập:
- Thu thập tự động theo lịch hiện có trên server: tìm xe mới từ mọi nguồn hợp lệ, cập nhật xe hiện có, kiểm tra quảng cáo, chạy bộ lọc và xếp hạng. Duy trì lịch email 08:00 Auckland và cho phép đổi giờ như mục 8. Không phụ thuộc điện thoại.
- Refresh Now thủ công: chỉ kiểm tra các quảng cáo đã có trong database và còn được theo dõi tại thời điểm bắt đầu job (không chỉ các xe đang hiển thị). Truy cập link/ID đã biết bằng phương thức được phép để cập nhật giá, km, màu, thông tin và tình trạng còn bán. Không tìm xe mới, không quét trang danh sách tìm kiếm, không kích hoạt full scan. Không gửi email. Tính lại cả ba danh sách và tự cập nhật UI khi hoàn thành. Xe đã bán/hết hạn được loại khỏi kết quả; lỗi tạm thời đánh dấu chưa xác minh, không suy diễn đã bán. Giữ lịch sử theo chính sách hiện có.
- Nếu job tự động đang chạy, điều phối tránh xung đột và chạy trùng; không biến yêu cầu Refresh thủ công thành yêu cầu tìm xe mới. Giữ dữ liệu cũ có nhãn thời gian trong lúc chạy. Không hiển thị tin quá hạn như đã xác nhận còn bán.
- Hiển thị ngay trạng thái, thời gian đã chạy, ETA, tiến độ thực và trạng thái từng nguồn. Cập nhật mỗi 3–5 giây, tiếp tục theo dõi job khi mở lại app. Nếu chưa đủ dữ liệu để tính ETA, hiển thị đang ước tính; không bịa số. Hiển thị tổng thời gian thực tế, số xe kiểm tra, số thay đổi, số hết hạn, lỗi và lưu History. Tự tải kết quả, không cần nhấn lần hai.
- Mục tiêu phản hồi dưới 2 giây, Refresh thủ công thông thường 1–5 phút; đo thực tế theo số xe, tốc độ nguồn, rate limits và giới hạn RAM. Không đặt giới hạn cứng làm bỏ sót xe. Tối ưu cache kiến thức, incremental discovery cho lịch tự động, concurrency có giới hạn và xử lý theo batch. Không vượt giới hạn truy cập. Báo cáo thời gian trước/sau riêng cho hai quy trình.

10. About / Giới thiệu
Viết lại toàn bộ nội dung tiếng Việt của AboutTab và endpoint /api/v1/about để phản ánh đúng implementation mới. Giữ cấu trúc dễ đọc: mục đích, nguồn đang hoạt động (Trade Me trạng thái thực, lần đọc thành công, số xe, hạn chế và lý do từng nguồn), phương pháp thu thập, bộ lọc bắt buộc, điểm cộng LDW/LKA, quy tắc loại màu Black/Blue áp dụng cả My Car Search, cách Refresh Now chỉ kiểm tra quảng cáo hiện có, ETA và thời gian thực tế, phân biệt với lịch tự động tìm xe mới, giá 30000 mặc định không xét ORC, HEV/PHEV, kích thước so với Evoque, nghiên cứu kiến thức và nguồn bằng chứng, cách tính điểm/độ tin cậy, 3 danh sách (5/không giới hạn/10), My Car Search và cách sử dụng, lịch/email, kiểm tra link, giới hạn. Lấy thông số và trạng thái động từ backend, không hardcode giá/giờ/nguồn/giới hạn. Không mô tả tính năng chưa triển khai là đã hoạt động. Đồng bộ README, MATCHING, SCHEDULER, PROVIDER_COVERAGE, TRADEME_INTEGRATION_REPORT và tài liệu liên quan. Xuất TXT đầy đủ cách hoạt động mới để independent review.

11. Kiểm thử và nghiệm thu
Giữ regression tests cũ, cập nhật test quy tắc đã thay đổi; test màu Black/Blue và biến thể, màu khác, màu unknown, custom search không vượt bộ lọc màu; test Refresh Now end-to-end chứng minh không tìm hoặc thêm tin mới, chỉ kiểm tra tin đã có, giá thay đổi, tin hết hạn, lỗi nguồn, job trùng, tự cập nhật UI và không gửi email; test lịch tự động phát hiện tin mới độc lập, test ETA/reconnect/History, test biên 30000 và ORC, HEV/PHEV, loại xe nhỏ, 4 công nghệ, LDW/LKA optional, unknown vs absent, đúng trim/market, top 5/top 10, custom search override, dedupe, DST, email trigger, link hết hạn, lỗi nguồn, Settings và About đồng bộ, migration không mất dữ liệu. Kiểm thử nghiệp vụ bằng mục tiêu 100 quảng cáo thực tế từ nhiều nguồn được phép, đối chiếu độc lập trang bị và kết quả; báo cáo false positive/false negative, độ chính xác giá/km/nhiên liệu/link, thứ tự xếp hạng, phạm vi mẫu và thiếu sót. Không dùng dữ liệu giả để chứng minh độ phủ thực. Kiểm thử Trade Me end-to-end bằng tin thực tế được phép; nếu bị chặn quyền, ghi blocker và trạng thái chưa nghiệm thu. Chạy backend/flutter/CI, build APK, deploy an toàn nếu có quyền, kiểm tra production, rollback nếu cần. Báo cáo commit/version, tests, thay đổi, kết quả thực tế, blocker, bước người dùng tối thiểu, vị trí APK và tài liệu. Không tuyên bố đã hoàn thành nếu chưa xác minh.

12. Backup, rollback và bảo vệ NASDAQ Scanner
Theo báo cáo Claude, ACF đã có tài khoản hệ thống, thư mục, cổng, dịch vụ riêng và giới hạn RAM 220 MB. Xác minh read-only trước khi triển khai; giữ nguyên kiến trúc cô lập, không thiết kế lại nếu không cần. Không tự tăng giới hạn RAM. Đo peak RAM, CPU, disk và điều chỉnh batch/concurrency trong giới hạn hiện có. Nếu cần thay đổi tài nguyên chung, báo blocker và xin phép trước.
Backup nhất quán database ACF, Settings, saved searches, email, cấu hình deployment và phiên bản đang chạy; kiểm tra khả năng restore ở môi trường cô lập, bảo vệ secrets, không commit backup/secrets lên GitHub. Chuẩn bị rollback code, cấu hình và migration tương thích; nếu lỗi nghiêm trọng, rollback ACF an toàn, không làm mất thay đổi người dùng phát sinh. Không sửa, xóa, restart, ghi đè file, database, environment, port, service, cron, proxy, firewall hoặc tài nguyên NASDAQ Scanner. Kiểm tra read-only sức khỏe NASDAQ trước/sau, không gây tải đáng kể. Không tác động các dịch vụ khác. Nếu không thể deploy an toàn, dừng ở bước đó và báo blocker.

13. Chỉ thị thực thi và bàn giao
Đây là tài liệu độc lập, đầy đủ và có hiệu lực thay thế các yêu cầu cũ mâu thuẫn. Không cần file phiên bản trước. Đọc toàn bộ rồi lập checklist từng yêu cầu, chủ động thực hiện trong phạm vi quyền hiện có, không chỉ lập kế hoạch. Dùng Auto Mode nếu được hỗ trợ và quyền đã cấp; không vượt cơ chế phê duyệt. Tái sử dụng infrastructure và cấu hình hiện có an toàn, không yêu cầu người dùng chạy lệnh/chỉnh environment nếu tự thực hiện được. Chỉ hỏi khi cần quyền, xác thực hoặc quyết định quan trọng. Không yêu cầu secrets trong chat.
Lưu tài liệu chính thức tại docs/REQUIREMENTS.md trong repository, đồng bộ tài liệu và code. Thực hiện phân tích, thiết kế, backup, coding, migration, tests, build APK, GitHub/CI/CD, deployment, production verification theo quyền hiện có. Báo cáo PASS/FAIL/BLOCKED từng yêu cầu với bằng chứng, commit/version, kết quả backend/Android/CI, APK và cách cài, nguồn thực tế và số tin từng nguồn, Trade Me, thời gian refresh và discovery trước/sau, tài nguyên peak, backup/rollback và kiểm tra NASDAQ. Không coi mock tests là bằng chứng production. Xuất ACF_cach_hoat_dong_latest.txt mô tả đầy đủ implementation thực tế, giới hạn và blocker để ChatGPT independent technical review. Không tuyên bố hoàn thành toàn bộ nếu Trade Me chưa nghiệm thu hoặc yêu cầu bắt buộc chưa xác minh. Tiếp tục các phần không bị blocker.

---

## Bổ sung của chủ dự án — 2026-12-01 (có hiệu lực, thay thế phần mâu thuẫn ở trên)

Nguyên văn yêu cầu (tin nhắn của chủ dự án):

> trong phần điều kiện để lọc xe, tôi muốn tạo những list drop của checkbox để user chọn trực tiếp trên đó :
> Body: mặc định vẫn là SUV và những hoặc xe tương đương SUV có kích thước/không gian tương đương hoặc lớn hơn
> Seats: mặc định là 5 và 7
> Year: mặc định From 2016 To Any
> Fuel: mặc định là Hybrid, PHEV, HEV
> Options: Măc định là Bốn tính năng bắt buộc: touchscreen, ACC, BSM, AEB. (Không nhầm CarPlay/navigation với touchscreen, cruise thường với ACC, cảm biến đỗ với BSM, cảnh báo va chạm với AEB)
> Kms: mặc đinh From: 0 To: 100
> Những cái còn lại như trong file ACF tôi đã gửi, xem như mặc định nên không cần show ra app
> Phía dưới là nút Update, khi được click nó sẽ refresh toàn bộ data để tìm system tìm kiếm lại theo những chon lựa mới và app load lại data, cũng như save lại để lần mở app sau vẫn giữ nhũng lựa chọn đó.
> Tab tên "About", bạn sửa tên lại thành "Guide"
> Mỗi khi refresh, tránh bị giật toàn bộ màn hình, chỉ refresh những gì thay đổi
> Thêm 1 hàng chữ chạy phía trên top của app, về tác giả là "Johnny_Vu" và 1 vài thông tin cho chuyên nghiệp

Làm rõ (câu trả lời của chủ dự án cho các câu hỏi của Claude):
- Kms "From 0 To 100" = nghìn km (0–100.000 km) và là **điều kiện loại xe** (thay quy tắc "ưu tiên km dưới 100000, không phải điều kiện loại").
- Bộ lọc nằm **trên tab Cars**, điều khiển Confirmed (≤5) và Closest Potential (≤10); **tab My Car Search vẫn giữ riêng** như mục 6–7.
- Body: **liệt kê tất cả kiểu thân xe theo chuẩn hay sử dụng**; mặc định "SUV ≥ Evoque" (SUV/xe tương đương có kích thước ≥ Range Rover Evoque 2013 TD4).
- Nút **Update**: lưu lựa chọn (server, giữ cho lần mở app sau), lọc lại ngay toàn bộ xe đã có, rồi kiểm tra lại các tin vừa trở nên phù hợp (có ETA); **không quét tìm xe mới** — xe mới vẫn do lịch tự động hằng ngày tìm.
- Giá tối đa, giờ email, người nhận vẫn ở Settings; Auckland, quy tắc màu Black/Blue và các quy tắc khác của tài liệu là mặc định cố định, không hiển thị trong bộ lọc.

## Bổ sung của chủ dự án — 2026-12-01 (2): nước sản xuất và dung tích động cơ

> Tôi muốn tạo thêm 1 check box drop list: về nước sản xuất xe, bao gồm: châu mỹ, EU, Nhật, Hàn quốc, Trung quốc, mặc định là EU và nhật và hàn quốc, và chỉ chọn những xe đúng với những nước được chọn
> Và thêm 1 checkbox drop list về công suất xe, list được liệt kê theo chuẩn thông thường hay dùng và user chỉ được chọn 1 check box, mặc định là 2.0, hệ thống sẽ chỉ chọn những xe có công suất lớn hơn hoặc băng công suất được chọn

Cách hiểu đã triển khai (v3.1.0): nước sản xuất = quê hương của hãng xe (EU gồm cả Anh); "công suất 2.0" = dung tích
động cơ danh nghĩa (lít), chọn một mức, giữ xe ≥ mức chọn; chỉ áp dụng cho danh sách tự động, không cho My Car Search.

## Bổ sung của chủ dự án — 2026-12-01 (3): sửa giao diện và ngôn ngữ

> Chữ body không hiện rõ
> Chỗ nhập km, tôi không nhập được số, label gồm "Min:" và "Max:" , mặc định "Min: 0" và "Max: 100"
> Cho thêm 1 option "Language", gồm English và Vietnamese, default là English. Nếu english thì toàn bộ app là tiếng anh, nếu Vietnamese thì toàn bộ app là tiếng việt

## Bổ sung của chủ dự án — 2026-12-02: quy trình chuyển dự án giữa hai AI (Claude Code ⇄ ChatGPT)

> Implement a reusable Dual AI Project Transfer workflow for Claude Code and standard ChatGPT.
> 1. Do not use OpenAI Codex or OpenAI API. 2. No mandatory cross-review between AI agents. 3. Use GitHub as the
> shared source of truth. 4. Automatically maintain: PROJECT_REQUIREMENTS.md, PROJECT_STATUS.md, HANDOVER.md, TASKS.md,
> CLAUDE.md, CHATGPT.md. 5. Create Export-Project.ps1 to automatically package source code, requirements, current
> progress, unfinished tasks and test results into PROJECT_TRANSFER.zip. 6. Create Import-Project.ps1 to safely apply
> updates generated by ChatGPT, with backup, conflict detection, validation and rollback support. 7. Exclude
> credentials, API keys, SSH keys, sensitive data, caches, dependencies and unnecessary files. 8. Automatically save
> progress after each meaningful development milestone, including unfinished work. 9. Support these instructions:
> RESUME PROJECT, HANDOVER PROJECT. 10. Preserve all existing functionality, deployment configurations and project
> requirements. 11. Make this workflow reusable across: Auckland Smart Car Finder, NASDAQ Scanner, Future software
> projects. 12. Minimize my manual involvement. Do not repeatedly ask me to update environments, edit source code or
> copy individual files. 13. Implement, test and document the complete workflow. Do not merely provide
> recommendations. 14. Do not automatically deploy unfinished or untested changes to production. 15. Start with
> Auckland Smart Car Finder, then prepare a reusable installation mechanism for other projects.
> Provide a single-line PowerShell command for exporting the project and another for importing ChatGPT updates.

Triển khai: `tools/transfer/` (README.md trong thư mục đó).

## v3.3.0 requirements (owner, 2026-12-03, `ACF_v3.3.0_REQUIREMENTS.txt` + `ACF_TRADEME_PATCH.zip`)
Summary of the owner's document (where each item is implemented in brackets):
- **P0 Trade Me e-mail.**
  - Use the existing, working Gmail configuration.
  - Real sender `motors-favourites@mail.trademe.co.nz`; subject "Latest listings in …".
  - Parse the HTML cards: title, year, km, fuel, body, location, price, link. Never guess a missing price.
  - Never scrape or resolve `link.mail.trademe.co.nz` tracking links and never log tokens.
  - Identify genuine alerts by sender, subject and authentication, filtered on the IMAP server.
  - Dedupe by listing id, otherwise by a conservative identity that ignores the closing time. Repeated refreshes must be idempotent.
  - Refresh Now reads new alerts. A late-arrival poll ingests alerts after the daily run (bounded retries, no duplicate report).
  - E-mail-only cars are at most Potential, with the 26-hour freshness rule.
  - [providers/trademe_email.py, worker.poll_mail, pipeline]
- **P1 Gmail clean-up.**
  - After durable storage of a parsed alert: label `CarFinder/Processed` and archive. Failed or partial alerts stay in the Inbox.
  - Durable message tracking, so retries are safe.
  - After 30 days, move only verified processed alerts to Trash; never delete permanently; never touch other mail.
  - Audit counts; dry-run before enabling. [trademe_messages table, `ACF_TRADEME_TRASH_MODE`]
- **P1 App and matching.**
  - Default max price NZD 35,000 (preserve the user's settings).
  - Auckland, used, 2016+, HEV/PHEV, 5–7 seats.
  - Default bodies Hatchback, Station Wagon, RV/SUV, still ≥ 2013 Evoque in size.
  - Touchscreen, ACC, BSM and AEB mandatory; LDW/LKA bonuses.
  - App lists: all currently verified, active Confirmed and Potential matches; daily searches add newly found cars and keep previously found cars while still advertised and matching. No top-N cap in the app. My Car Search remains unlimited.
  - Daily refresh must re-check tracked listings; sold, withdrawn, expired or no-longer-matching cars leave the automatic lists.
  - Source diagnostics: last run vs stored totals, incoming Trade Me e-mail vs outgoing report, no tokens.
  - History timestamps in Pacific/Auckland with DST (storage UTC).
  - No report on manual refresh.
  - Updated Guide, endpoint, README and docs.
  - The stale `acf-admin` fixed and verified by CI/CD.
  - [filters.py, matching.py, api.py `/diagnostics`, app History/Guide, acf-admin `tools-version`]
- **Validation and deployment.**
  - All tests, lint, Flutter tests/build, security checks and CI.
  - Back up before migrations; do not deploy on failing checks.
  - Verify real IMAP ingestion, production health, diagnostics, APK and settings.
  - Final consolidated report.

### v3.3.0 additional requirement (owner, 2026-12-03): several Trade Me saved searches
Trade Me shows at most 10 listings per saved-search e-mail (the owner's search has 2,864 cars on the website).
The owner asked for the following; how each item is handled is in brackets:
1. Support many saved-search e-mails across makes, models and price ranges. [`trademe_email`: every genuine alert is read]
2. No global limit of 10 Trade Me listings per day. [done]
3. Process all matching alerts automatically. [done]
4. Deduplicate across overlapping searches and e-mails. [done]
5. Track e-mail counts, listings extracted, unique listings, duplicates and parsing failures. [stats + `/diagnostics` + History]
6. The app states that Trade Me coverage is partial. [Cars tab note, per-car source line, Guide]
7. Investigate official API access. [TRADEME_INTEGRATION_REPORT.md, 2026-12-03: not available without written permission]
8. No bypassing of restrictions and no scraping. [kept]
9. Keep all earlier v3.3.0 requirements. [kept]
The owner approves before any new APK build.

## Amendment 2026-12-07 (owner, in the Claude session)
- Size vs Evoque is no longer a selection condition and no longer shown as an open item ("bỏ phần nội dung Kích thước
  so với Evoque chưa xác minh, và system cũng bỏ điều kiện đó trong chọn lựa xe"). Supersedes the Evoque size rule above.
- On-road costs are not a condition: "giá rao: không ghi chi phí lăn bánh" never keeps a car out of Confirmed.
- App: show the total number of Confirmed and Potential cars; the filter summary line must be fully readable (scrolls
  horizontally at a readable speed when it does not fit).
- Refresh Now only re-filters the data already on the server (latest daily search) with the current filter and returns
  at once ("server chỉ dựa vào thông tin trong phần Bộ lọc để lọc lại, rồi gửi về app"); no long wait.
- Later the same day: default body styles "RV/SUV" and "Station wagon"; default engine size 1.5 L or larger; km shown
  as "000 km" instead of "nghìn" (Min 0); a **Save** button keeps the filter, which the app re-applies when it is
  opened again or after an update. Refresh Now button: "Running…" while running, then "Refresh Now" + "Finished".
- Potential cars: the server must look up and store vehicle information (make/model/year/fuel) instead of leaving
  items "not verified"; once complete and matching, the car moves to Confirmed (Vehicle Knowledge Database +
  automatic full re-score when the knowledge changes).
