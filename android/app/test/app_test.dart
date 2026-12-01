// Flutter unit + widget tests (synthetic data, mocked HTTP; no real server).
import 'dart:convert';

import 'package:auckland_smart_car_finder/api.dart';
import 'package:auckland_smart_car_finder/main.dart';
import 'package:auckland_smart_car_finder/screens.dart';
import 'package:auckland_smart_car_finder/storage.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class FakeLauncher implements LinkLauncher {
  final opened = <String>[];
  @override
  Future<bool> open(String url) async {
    if (!isSafeListingUrl(url)) return false;
    opened.add(url);
    return true;
  }
}

/// In-memory fake backend.
class FakeServer {
  Map<String, dynamic> settings = {
    'max_price_nzd': 30000,
    'delivery_time': '08:00',
    'timezone': 'Pacific/Auckland',
    'auto_enabled': true,
    'recipients': <String>[],
    'schedule': {'enabled': true, 'next_delivery_local': '2026-12-02 08:00 NZDT'},
    'email_sender_configured': true,
  };
  String jobStatus = 'queued';
  int refreshCalls = 0;
  bool offline = false;
  List<Map<String, dynamic>> potential = [];
  int? potentialTotal;
  List<Map<String, dynamic>> cars = [
    {
      'id': 1,
      'name': 'Toyota RAV4 Hybrid X',
      'year': 2019,
      'odometer_km': 61000,
      'fuel': 'Hybrid',
      'price_nzd': 28745,
      'url': 'https://synthetic.acf.test/car/1/x',
      'verified_at': '2026-12-01T18:00:00Z'
    }
  ];
  final requests = <http.Request>[];

  MockClient client() => MockClient((req) async {
        requests.add(req);
        if (offline) throw http.ClientException('offline');
        final path = req.url.path.replaceFirst('/acf/api/v1', '');
        if (path == '/auth/enroll') {
          final b = jsonDecode(req.body) as Map;
          return b['code'] == 'ABCDE-FGHJK'
              ? http.Response(jsonEncode({'token': 'tok123'}), 200)
              : http.Response(jsonEncode({'detail': 'invalid or expired enrollment code'}), 400);
        }
        if (req.headers['Authorization'] != 'Bearer tok123') {
          return http.Response(jsonEncode({'detail': 'authentication required'}), 401);
        }
        switch ('${req.method} $path') {
          case 'GET /cars':
            return http.Response(
                jsonEncode({
                  'count': cars.length,
                  'cars': cars,
                  'potential': potential,
                  'potential_total': potentialTotal ?? potential.length,
                  'last_successful_update_local': '2026-12-02 07:40 NZDT',
                  'last_full_search_local': '2026-12-02 07:35 NZDT',
                  'last_run_status': 'succeeded',
                  'schedule': settings['schedule'],
                  'refresh': null
                }),
                200);
          case 'GET /settings':
            return http.Response(jsonEncode(settings), 200);
          case 'PUT /settings':
            final b = jsonDecode(req.body) as Map<String, dynamic>;
            settings = {...settings, ...b};
            settings['schedule'] = {'enabled': b['auto_enabled'], 'next_delivery_local': '2026-12-03 ${b['delivery_time']} NZDT'};
            return http.Response(jsonEncode(settings), 200);
          case 'POST /refresh':
            refreshCalls++;
            return http.Response(jsonEncode({'job_id': 'j1', 'status': 'queued', 'progress': 'Queued'}), 202);
          case 'GET /refresh/j1':
            return http.Response(jsonEncode({'job_id': 'j1', 'status': jobStatus, 'progress': 'Checking listing 3/9'}), 200);
          case 'GET /about':
            return http.Response(
                jsonEncode({
                  'criteria': {
                    'region': 'Auckland',
                    'min_year': 2016,
                    'max_drive_away_price_nzd': settings['max_price_nzd'],
                    'verified_within_hours': 26.0,
                    'potential_shown': 2,
                    'email_only_when_confirmed': true,
                    'delivery_time_local': settings['delivery_time'],
                  },
                  'sources': [
                    {'id': 'andrewsimms', 'name': 'Andrew Simms', 'base_url': 'https://www.andrewsimms.co.nz',
                      'availability': 'working', 'last_success_at': '2026-11-30T22:45:00Z', 'last_listing_count': 320},
                    {'id': 'trademe', 'name': 'Trade Me Motors', 'base_url': 'https://www.trademe.co.nz',
                      'availability': 'requires_authorization', 'last_success_at': null, 'last_listing_count': null},
                  ],
                  'complete_market_coverage': false,
                }),
                200);
          case 'GET /history':
            return http.Response(
                jsonEncode({
                  'runs': [
                    {
                      'started_local': '2026-12-02 07:15 NZDT',
                      'kind': 'scheduled',
                      'status': 'succeeded',
                      'listings_collected': 89,
                      'confirmed_matches': 1,
                      'potential_matches': 3,
                      'removed_listings': 2,
                      'email_status': 'sent'
                    }
                  ]
                }),
                200);
        }
        return http.Response('{}', 404);
      });
}

Widget appWith(FakeServer s, MemoryTokenStore store, FakeLauncher l) => SmartCarFinderApp(
      store: store,
      launcher: l,
      apiFactory: (b, t) => ApiClient(b, token: t, client: s.client()),
    );

Future<MemoryTokenStore> signedIn() async {
  final st = MemoryTokenStore();
  await st.write(kTokenKey, 'tok123');
  await st.write(kServerKey, 'https://example.test/acf');
  return st;
}

void main() {
  group('validation helpers', () {
    test('price', () {
      expect(validatePrice('30000'), isNull);
      expect(validatePrice('35000'), isNull);
      expect(validatePrice(''), isNotNull);
      expect(validatePrice('-5'), isNotNull);
      expect(validatePrice('12.5'), isNotNull);
      expect(validatePrice('abc'), isNotNull);
      expect(validatePrice('999'), isNotNull);
    });
    test('email', () {
      expect(validateEmail('a@example.com'), isNull);
      expect(validateEmail('bad'), isNotNull);
      expect(validateEmail('x@y'), isNotNull);
      expect(validateEmail('a..b@example.com'), isNotNull);
      expect(duplicateEmail(['a@example.com', 'A@Example.com']), isNotNull);
      expect(duplicateEmail(['a@example.com', 'b@example.com']), isNull);
    });
    test('formatting and url safety', () {
      expect(formatNzd(26990), 'NZD \$26,990');
      expect(formatKm(1234567), '1,234,567 km');
      expect(isSafeListingUrl('https://x.nz/car/1'), isTrue);
      expect(isSafeListingUrl('http://x.nz/car/1'), isFalse);
      expect(isSafeListingUrl('javascript:alert(1)'), isFalse);
      expect(() => ApiClient('http://insecure.example'), throwsA(isA<ApiException>()));
    });
  });

  testWidgets('enrollment stores token securely and opens the app', (t) async {
    final s = FakeServer();
    final store = MemoryTokenStore();
    await t.pumpWidget(appWith(s, store, FakeLauncher()));
    await t.pumpAndSettle();
    await t.enterText(find.byKey(const Key('server')), 'https://example.test/acf');
    await t.enterText(find.byKey(const Key('code')), 'WRONG-CODE1');
    await t.tap(find.byKey(const Key('connect')));
    await t.pumpAndSettle();
    expect(find.text('Invalid or expired code.'), findsOneWidget);
    await t.enterText(find.byKey(const Key('code')), 'ABCDE-FGHJK');
    await t.tap(find.byKey(const Key('connect')));
    await t.pumpAndSettle();
    expect(store.data[kTokenKey], 'tok123');
    expect(find.text('Smart Car Finder - Cars'), findsOneWidget);
  });

  testWidgets('cars tab shows the essential fields and opens the listing', (t) async {
    final s = FakeServer();
    final l = FakeLauncher();
    await t.pumpWidget(appWith(s, await signedIn(), l));
    await t.pumpAndSettle();
    expect(find.text('1 confirmed · 0 potential'), findsOneWidget);
    expect(find.text('Confirmed Matches'), findsOneWidget);
    expect(find.text('Toyota RAV4 Hybrid X'), findsOneWidget);
    expect(find.text('Year: 2019'), findsOneWidget);
    expect(find.text('Odometer: 61,000 km'), findsOneWidget);
    expect(find.text('Fuel: Hybrid'), findsOneWidget);
    expect(find.text('Price: NZD \$28,745 (incl. on-road costs)'), findsOneWidget);
    expect(find.textContaining('Last check: 2026-12-02 07:40'), findsOneWidget);
    expect(find.textContaining('Next scheduled update: 2026-12-02 08:00'), findsOneWidget);
    await t.tap(find.byKey(const Key('view-1')));
    await t.pumpAndSettle();
    expect(l.opened, ['https://synthetic.acf.test/car/1/x']);
  });

  testWidgets('potential matches shown separately with uncertainty and unknown on-road costs', (t) async {
    final s = FakeServer()
      ..cars = []
      ..potential = [
        {
          'id': 7,
          'name': 'Toyota C-HR Hybrid G',
          'year': 2017,
          'odometer_km': 84255,
          'fuel': 'Hybrid',
          'price_nzd': 21989,
          'price_includes_orc': false,
          'url': 'https://synthetic.acf.test/car/7/x',
          'classification': 'potential',
          'uncertainties': ['Touchscreen infotainment not verified'],
        }
      ];
    final l = FakeLauncher();
    await t.pumpWidget(appWith(s, await signedIn(), l));
    await t.pumpAndSettle();
    expect(find.text('0 confirmed · 1 potential'), findsOneWidget);
    expect(find.text('No confirmed matches right now.'), findsOneWidget);
    expect(find.text('Closest Potential Matches'), findsOneWidget);
    expect(find.text('Price: NZD \$21,989 + on-road costs (unknown)'), findsOneWidget);
    expect(find.textContaining('Not yet verified: Touchscreen infotainment not verified'), findsOneWidget);
    await t.ensureVisible(find.byKey(const Key('view-7')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('view-7')));
    await t.pumpAndSettle();
    expect(l.opened, ['https://synthetic.acf.test/car/7/x']);
  });

  testWidgets('Refresh Now polls job status and disables overlapping refresh', (t) async {
    final s = FakeServer();
    await t.pumpWidget(SmartCarFinderApp(
      store: await signedIn(),
      launcher: FakeLauncher(),
      apiFactory: (b, tk) => ApiClient(b, token: tk, client: s.client()),
    ));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('refresh')));
    await t.pump();
    expect(s.refreshCalls, 1);
    await t.pump(const Duration(seconds: 3));
    await t.pump();
    expect(find.textContaining('Refreshing: Checking listing 3/9'), findsOneWidget);
    final btn = t.widget<ButtonStyleButton>(find.byKey(const Key('refresh')));
    expect(btn.onPressed, isNull); // no overlapping refresh
    s.jobStatus = 'succeeded';
    await t.pump(const Duration(seconds: 3));
    await t.pumpAndSettle();
    expect(find.textContaining('Status: Up to date'), findsOneWidget);
  });

  testWidgets('settings: defaults, change price/time/recipients, save', (t) async {
    final s = FakeServer();
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    await t.tap(find.text('Settings'));
    await t.pumpAndSettle();
    expect(find.text('30000'), findsOneWidget);
    expect(find.text('08:00'), findsOneWidget);
    expect(find.text('Time Zone: Pacific/Auckland'), findsOneWidget);
    await t.enterText(find.byKey(const Key('price')), '35000');
    await t.tap(find.byKey(const Key('add-email')));
    await t.pumpAndSettle();
    await t.enterText(find.byKey(const Key('email-0')), 'one@example.com');
    await t.tap(find.byKey(const Key('add-email')));
    await t.pumpAndSettle();
    await t.enterText(find.byKey(const Key('email-1')), 'two@example.com');
    // time picker: open and pick 07:30 via the input mode
    await t.tap(find.byKey(const Key('time')));
    await t.pumpAndSettle();
    await t.tap(find.byIcon(Icons.keyboard_outlined));
    await t.pumpAndSettle();
    final fields = find.descendant(of: find.byType(Dialog), matching: find.byType(TextField));
    await t.enterText(fields.at(0), '07');
    await t.enterText(fields.at(1), '30');
    await t.tap(find.text('OK'));
    await t.pumpAndSettle();
    expect(find.text('07:30'), findsOneWidget);
    await t.scrollUntilVisible(find.byKey(const Key('save')), 100, scrollable: find.descendant(of: find.byType(Form), matching: find.byType(Scrollable)).first);
    await t.tap(find.byKey(const Key('save')));
    await t.pumpAndSettle();
    final put = s.requests.lastWhere((r) => r.method == 'PUT');
    expect(jsonDecode(put.body), {
      'max_price_nzd': 35000,
      'delivery_time': '07:30',
      'auto_enabled': true,
      'recipients': ['one@example.com', 'two@example.com']
    });
    expect(find.textContaining('Next Scheduled Update: 2026-12-03 07:30'), findsOneWidget);
  });

  testWidgets('settings: remove recipient, toggle auto off, invalid input blocked', (t) async {
    final s = FakeServer()..settings['recipients'] = ['one@example.com', 'two@example.com'];
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    await t.tap(find.text('Settings'));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('remove-0')));
    await t.pumpAndSettle();
    expect(find.text('one@example.com'), findsNothing);
    await t.tap(find.byKey(const Key('add-email')));
    await t.pumpAndSettle();
    await t.enterText(find.byKey(const Key('email-1')), 'TWO@example.com');
    await t.scrollUntilVisible(find.byKey(const Key('save')), 100, scrollable: find.descendant(of: find.byType(Form), matching: find.byType(Scrollable)).first);
    await t.tap(find.byKey(const Key('save')));
    await t.pumpAndSettle();
    expect(find.textContaining('Duplicate email address'), findsOneWidget);
    expect(s.requests.where((r) => r.method == 'PUT'), isEmpty);
    await t.enterText(find.byKey(const Key('email-1')), 'not-an-email');
    await t.tap(find.byKey(const Key('save')));
    await t.pumpAndSettle();
    expect(find.text('Invalid email address'), findsOneWidget);
    await t.enterText(find.byKey(const Key('email-1')), 'three@example.com');
    await t.tap(find.byKey(const Key('auto')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('save')));
    await t.pumpAndSettle();
    final body = jsonDecode(s.requests.lastWhere((r) => r.method == 'PUT').body) as Map;
    expect(body['auto_enabled'], false);
    expect(body['recipients'], ['two@example.com', 'three@example.com']);
    expect(find.textContaining('automatic updates off'), findsOneWidget);
  });

  testWidgets('potential list says it shows only the closest matches', (t) async {
    final s = FakeServer()
      ..cars = []
      ..potentialTotal = 37
      ..potential = [
        for (final i in [7, 8])
          {
            'id': i,
            'name': 'Kia Seltos LX $i',
            'year': 2022,
            'odometer_km': 40000,
            'fuel': 'Petrol',
            'price_nzd': 25000,
            'price_includes_orc': true,
            'url': 'https://synthetic.acf.test/car/$i/x',
            'classification': 'potential',
            'uncertainties': ['Blind Spot Monitoring not verified'],
          }
      ];
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    expect(find.textContaining('The 2 closest of 37'), findsOneWidget);
  });

  testWidgets('about tab explains sources and criteria in Vietnamese', (t) async {
    final s = FakeServer();
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('tab-about')));
    await t.pumpAndSettle();
    expect(find.text('Ứng dụng này làm gì?'), findsOneWidget);
    await t.scrollUntilVisible(find.textContaining('320 xe được kiểm tra'), 300, scrollable: find.byType(Scrollable).last);
    expect(find.text('Andrew Simms — www.andrewsimms.co.nz'), findsOneWidget);
    expect(find.textContaining('320 xe được kiểm tra'), findsOneWidget);
    await t.scrollUntilVisible(find.textContaining('Trade Me Motors: không có cách lấy dữ liệu hợp lệ'), 300,
        scrollable: find.byType(Scrollable).last);
    expect(find.textContaining('Trade Me Motors: không có cách lấy dữ liệu hợp lệ'), findsOneWidget);
    await t.scrollUntilVisible(find.textContaining('Giá lăn bánh'), 300, scrollable: find.byType(Scrollable).last);
    expect(find.textContaining('không quá NZD \$30,000'), findsOneWidget);
    await t.scrollUntilVisible(find.textContaining('CHỈ KHI có ít nhất một xe'), 300, scrollable: find.byType(Scrollable).last);
    expect(find.textContaining('lúc 08:00 (giờ Auckland)'), findsOneWidget);
  });

  testWidgets('cars tab explains Refresh Now and shows last check and last full search', (t) async {
    final s = FakeServer();
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    expect(find.text('Last check: 2026-12-02 07:40 NZDT'), findsOneWidget);
    expect(find.text('Last full search: 2026-12-02 07:35 NZDT'), findsOneWidget);
    expect(find.textContaining('re-checks the cars shown here (about a minute)'), findsOneWidget);
    await t.tap(find.byKey(const Key('tab-about')));
    await t.pumpAndSettle();
    expect(find.textContaining('Nút Refresh Now chỉ kiểm tra lại các xe đang hiện'), findsOneWidget);
  });

  testWidgets('history tab shows daily operation', (t) async {
    final s = FakeServer();
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    await t.tap(find.text('History'));
    await t.pumpAndSettle();
    expect(find.textContaining('2026-12-02 07:15 NZDT'), findsOneWidget);
    expect(find.textContaining('Collected 89 · Confirmed 1 · Potential 3 · Removed 2'), findsOneWidget);
    expect(find.textContaining('Email: sent'), findsOneWidget);
  });

  testWidgets('offline shows an error and retry, never fake data', (t) async {
    final s = FakeServer()..offline = true;
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    expect(find.textContaining('Cannot reach the server'), findsOneWidget);
    expect(find.text('Try again'), findsOneWidget);
    s.offline = false;
    await t.tap(find.text('Try again'));
    await t.pumpAndSettle();
    expect(find.text('Toyota RAV4 Hybrid X'), findsOneWidget);
  });

  testWidgets('revoked token returns to enrollment', (t) async {
    final s = FakeServer();
    final store = await signedIn();
    await store.write(kTokenKey, 'revoked');
    await t.pumpWidget(appWith(s, store, FakeLauncher()));
    await t.pumpAndSettle();
    expect(find.text('Connect this phone'), findsOneWidget);
    expect(store.data[kTokenKey], isNull);
  });
}
