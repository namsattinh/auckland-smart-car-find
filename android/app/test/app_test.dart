// Flutter unit + widget tests (synthetic data, mocked HTTP; no real server).
import 'dart:convert';
import 'dart:io';

import 'package:auckland_smart_car_finder/api.dart';
import 'package:auckland_smart_car_finder/cars_tab.dart';
import 'package:auckland_smart_car_finder/app_update.dart';
import 'package:auckland_smart_car_finder/l10n.dart';
import 'package:auckland_smart_car_finder/main.dart';
import 'package:auckland_smart_car_finder/screens.dart';
import 'package:auckland_smart_car_finder/storage.dart';
import 'package:auckland_smart_car_finder/widgets.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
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
  List<Map<String, dynamic>>? sourceAreas; // /about source_areas (null: old server)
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
  bool refreshInstant = false; // v3.4.0 server: Refresh Now re-filters and answers with a finished job
  int? refreshHttpError;
  int refreshCalls = 0;
  int transientRefreshStatusFailures = 0;
  bool offline = false;
  List<Map<String, dynamic>> potential = [];
  List<Map<String, dynamic>> mySearch = [];
  int? potentialTotal;
  bool refreshOnCars = false;
  bool trademeActive = false;
  bool diagnosticsAvailable = true;
  Map<String, dynamic> filters = {
    'bodies': ['hatchback', 'station_wagon', 'suv'],
    'min_size': 'evoque',
    'seats': ['5', '6', '7'],
    'year_from': 2016,
    'year_to': null,
    'fuels': ['HEV', 'PHEV'],
    'options': ['touchscreen', 'adaptive_cruise', 'blind_spot', 'aeb'],
    'km_from': 0,
    'km_to': 100000,
    'origins': ['EU', 'JP', 'KR'],
    'engine_min_l': '2.0',
  };
  List<Map<String, dynamic>> searches = [];
  int nextSearchId = 1;
  Map<String, dynamic>? savedFilters; // v3.4.4: the filter kept with Save
  Map<String, dynamic> filtersOut() => {
    'filters': filters,
    'saved': savedFilters,
    'defaults': {
      'bodies': ['hatchback', 'station_wagon', 'suv'],
      'min_size': 'evoque',
      'seats': ['5', '6', '7'],
      'year_from': 2016,
      'year_to': null,
      'fuels': ['HEV', 'PHEV'],
      'options': ['touchscreen', 'adaptive_cruise', 'blind_spot', 'aeb'],
      'km_from': 0,
      'km_to': 100000,
      'origins': ['EU', 'JP', 'KR'],
      'engine_min_l': '2.0',
    },
    'choices': {
      'origins': [
        {'id': 'AMERICAS', 'label': 'Americas (USA)'},
        {'id': 'EU', 'label': 'Europe (EU + UK)'},
        {'id': 'JP', 'label': 'Japan'},
        {'id': 'KR', 'label': 'Korea'},
        {'id': 'CN', 'label': 'China'},
      ],
      'engine_sizes': [
        for (final x in ['1.5', '1.6', '1.8', '2.0', '2.4', '2.5', '3.0']) {'id': x, 'label': '$x L or larger'},
      ],
      'colours': [
        {'id': 'black', 'label': 'Black'},
        {'id': 'white', 'label': 'White'},
        {'id': 'grey', 'label': 'Grey / Silver'},
        {'id': 'red', 'label': 'Red'},
        {'id': 'blue', 'label': 'Blue'},
        {'id': 'green', 'label': 'Green'},
        {'id': 'brown', 'label': 'Brown / Beige / Gold'},
      ],
      'bodies': [
        {'id': 'hatchback', 'label': 'Hatchback'},
        {'id': 'station_wagon', 'label': 'Station wagon'},
        {'id': 'suv', 'label': 'RV/SUV'},
      ],
      'min_sizes': [
        {'id': 'evoque', 'label': 'At least a 2013 Range Rover Evoque (length and wheelbase)'},
        {'id': 'any', 'label': 'Any size'},
      ],
      'seats': [
        for (final x in ['2', '4', '5', '6', '7', '8+']) {'id': x, 'label': x},
      ],
      'fuels': [
        {'id': 'HEV', 'label': 'Hybrid (HEV, full hybrid)'},
        {'id': 'PHEV', 'label': 'Plug-in hybrid (PHEV)'},
        {'id': 'PETROL', 'label': 'Petrol'},
      ],
      'options': [
        {'id': 'touchscreen', 'label': 'Touchscreen'},
        {'id': 'adaptive_cruise', 'label': 'Adaptive Cruise Control (ACC)'},
        {'id': 'blind_spot', 'label': 'Blind Spot Monitoring (BSM)'},
        {'id': 'aeb', 'label': 'Autonomous Emergency Braking (AEB)'},
        {'id': 'hud', 'label': 'Head-up display (HUD)'},
      ],
    },
    'fixed_rules': {'region': 'Auckland', 'max_price_nzd': settings['max_price_nzd']},
  };
  Map<String, dynamic> job() => {
    'job_id': 'j1',
    'status': jobStatus,
    'progress': 'Checking',
    'started_at': '2026-12-01T19:00:00Z',
    'finished_at': jobStatus == 'queued' || jobStatus == 'running' ? null : '2026-12-01T19:02:05Z',
    'detail': {
      'phase': 'checking',
      'elapsed_s': 42.0,
      'eta_s': null,
      'done': 3,
      'total': 9,
      'percent': 33.3,
      'sources': {
        'andrewsimms': {'name': 'Andrew Simms', 'status': 'running', 'done': 3, 'total': 9},
        'hyundainz': {'name': 'Hyundai NZ', 'status': 'waiting', 'done': 0, 'total': null},
      },
    },
  };
  List<Map<String, dynamic>> cars = [
    {
      'id': 1,
      'name': 'Toyota RAV4 Hybrid X',
      'year': 2019,
      'odometer_km': 61000,
      'fuel': 'Hybrid',
      'price_nzd': 28745,
      'price_includes_orc': true,
      'score': 71.5,
      'evidence_completeness': 85.0,
      'url': 'https://synthetic.acf.test/car/1/x',
      'verified_at': '2026-12-01T18:00:00Z',
    },
  ];
  List<Map<String, dynamic>> missing = [
    {
      'id': 41,
      'title': '2016 Suzuki Baleno XG / Push Start / Heated Se',
      'year': 2016,
      'odometer_km': 63000,
      'fuel': 'Petrol',
      'location': 'North Shore, Auckland',
      'url': 'https://link.mail.trademe.co.nz/ls/click?upn=synthetic-4',
      'owner_price_nzd': null,
    },
  ];
  String? latestApp = '3.3.2';
  final shortlisted = <int>{}; // v3.6.0 Shortlist (server-side)
  final imports = <Map<String, dynamic>>[]; // v3.12.0 "Add car" (owner-entered cars)
  final shortlistGone = <int>{};
  final excluded = <String>[]; // v3.8.0 My Search "Exclude" (server-side)
  int listingDays = 30; // v3.9.0 listing limit
  static String _norm(Object? s) => (s ?? '').toString().toLowerCase().replaceAll(RegExp('[^0-9a-z]'), '');
  List<Map<String, dynamic>> shown(List<Map<String, dynamic>> xs) => [
    for (final x in xs)
      if (!excluded.any((n) => _norm(x['name']).contains(_norm(n)))) x,
  ];
  Map<String, dynamic> exclusionsJson() => {
    'exclusions': [
      for (final n in excluded)
        {
          'name': n,
          'hidden': [...cars, ...potential].where((x) => _norm(x['name']).contains(_norm(n))).length,
        },
    ],
    'max': 100,
  };
  bool publicWeb = false; // v3.5.0 server: cars/filters/searches/refresh/history/guide need no login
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
    const adminOnly = {'/settings', '/diagnostics', '/app/latest', '/app/download-link', '/trademe/missing-prices'};
    final anonymousOk = publicWeb && req.headers['Authorization'] == null && !adminOnly.contains(path);
    if (req.headers['Authorization'] != 'Bearer tok123' && !anonymousOk) {
      return http.Response(jsonEncode({'detail': 'authentication required'}), 401);
    }
    final sm = RegExp(r'^/searches/(\d+)$').firstMatch(path);
    if (sm != null) {
      final id = int.parse(sm.group(1)!);
      if (req.method == 'DELETE') {
        searches.removeWhere((x) => x['id'] == id);
        return http.Response(jsonEncode({'deleted': id}), 200);
      }
      final b = Map<String, dynamic>.from(jsonDecode(req.body) as Map)..['id'] = id;
      searches = [for (final x in searches) x['id'] == id ? b : x];
      return http.Response(jsonEncode({'search': b, 'job': job()}), 200);
    }
    final imm = RegExp(r'^/imports/(\d+)$').firstMatch(path);
    if (imm != null && req.method == 'DELETE') {
      imports.removeWhere((x) => x['id'] == int.parse(imm.group(1)!));
      return http.Response(jsonEncode({'deleted': int.parse(imm.group(1)!)}), 200);
    }
    final slm = RegExp(r'^/shortlist/(\d+)$').firstMatch(path);
    if (slm != null) {
      final id = int.parse(slm.group(1)!);
      if (req.method == 'PUT') shortlisted.add(id);
      if (req.method == 'DELETE') shortlisted.remove(id);
      return http.Response(jsonEncode({'listing_id': id, 'shortlisted': req.method == 'PUT'}), 200);
    }
    if (path == '/shortlist') {
      final all = {
        for (final c in [...cars, ...mySearch, ...potential]) c['id'] as int: c,
        for (final x in missing) x['id'] as int: {...x, 'name': x['title'], 'verified_at': '2026-12-01T18:00:00Z'},
      };
      return http.Response(
        jsonEncode({
          'items': [
            for (final id in shortlisted)
              if (all[id] != null)
                {
                  ...all[id]!,
                  'shortlisted': true,
                  'availability': shortlistGone.contains(id) ? 'gone' : 'active',
                  'status': shortlistGone.contains(id) ? 'sold' : 'active',
                  'last_checked_local': '2026-12-07 15:00 NZDT',
                },
          ],
          'checked_with_daily_search': true,
          'next_check_local': '2026-12-08 08:00 NZDT',
          'last_check_local': '2026-12-07 08:00 NZDT',
        }),
        200,
      );
    }
    List<Map<String, dynamic>> marked(List<Map<String, dynamic>> l) => [
      for (final c in l) {...c, 'shortlisted': shortlisted.contains(c['id'])},
    ];
    final op = RegExp(r'^/cars/(\d+)/owner-price$').firstMatch(path);
    if (op != null && req.method == 'PUT') {
      final id = int.parse(op.group(1)!);
      final price = (jsonDecode(req.body) as Map)['price_nzd'] as int?;
      missing = [
        for (final x in missing) x['id'] == id ? {...x, 'owner_price_nzd': price} : x,
      ];
      return http.Response(
        jsonEncode({
          'id': id,
          'price_nzd': price,
          'price_source': price == null ? null : 'owner',
          'classification': 'potential',
        }),
        200,
      );
    }
    switch ('${req.method} $path') {
      case 'GET /app/latest':
        return http.Response(
          jsonEncode(latestApp == null ? {'available': false} : {'available': true, 'version': latestApp, 'bytes': 1}),
          200,
        );
      case 'POST /app/download-link':
        return http.Response(jsonEncode({'path': '/api/v1/app/apk/synthetic-token', 'version': latestApp}), 200);
      case 'GET /trademe/missing-prices':
        return http.Response(jsonEncode({'listings': marked(missing), 'note': 'synthetic'}), 200);
      case 'GET /cars':
        return http.Response(
          jsonEncode({
            'count': cars.length,
            'cars': marked(shown(cars)),
            'confirmed_total': cars.length,
            'my_search': marked(shown(mySearch)),
            'potential': marked(shown(potential)),
            'potential_total': potentialTotal ?? potential.length,
            'last_successful_update_local': '2026-12-02 07:40 NZDT',
            'last_full_search_local': '2026-12-02 07:35 NZDT',
            'last_run_status': 'succeeded',
            'schedule': settings['schedule'],
            'refresh': refreshOnCars ? job() : null,
          }),
          200,
        );
      case 'GET /settings':
        return http.Response(jsonEncode(settings), 200);
      case 'PUT /settings':
        final b = jsonDecode(req.body) as Map<String, dynamic>;
        settings = {...settings, ...b};
        settings['schedule'] = {
          'enabled': b['auto_enabled'],
          'next_delivery_local': '2026-12-03 ${b['delivery_time']} NZDT',
        };
        return http.Response(jsonEncode(settings), 200);
      case 'POST /refresh':
        refreshCalls++;
        if (refreshHttpError != null) return http.Response(jsonEncode({'detail': 'server error'}), refreshHttpError!);
        if (refreshInstant) {
          jobStatus = 'succeeded';
          return http.Response(jsonEncode({...job(), 'kind': 'refilter'}), 202);
        }
        return http.Response(jsonEncode({'job_id': 'j1', 'status': 'queued', 'progress': 'Queued'}), 202);
      case 'GET /refresh/j1':
        if (transientRefreshStatusFailures > 0) {
          transientRefreshStatusFailures--;
          throw http.ClientException('temporary network interruption');
        }
        return http.Response(jsonEncode(job()), 200);
      case 'GET /filters':
        return http.Response(jsonEncode(filtersOut()), 200);
      case 'PUT /filters':
        final pb = jsonDecode(req.body) as Map;
        filters = Map<String, dynamic>.from(pb['filters'] as Map);
        if (pb['save'] == true) savedFilters = Map<String, dynamic>.from(filters);
        jobStatus = 'running';
        return http.Response(jsonEncode({...filtersOut(), 'reevaluated_in_s': 0.4, 'job': job()}), 200);
      case 'GET /catalog':
        return http.Response(
          jsonEncode({
            'makes': [
              {
                'make': 'Toyota',
                'models': ['Harrier', 'RAV4'],
              },
              {
                'make': 'Mazda',
                'models': ['CX-5'],
              },
            ],
            'bodies': [
              {'id': 'suv', 'label': 'RV/SUV (any size)'},
              {'id': 'hatchback', 'label': 'Hatchback'},
            ],
            'fuels': [
              {'id': 'HYBRID', 'label': 'Hybrid (any type)'},
              {'id': 'PETROL', 'label': 'Petrol'},
            ],
            'conditions': ['any', 'used', 'new'],
          }),
          200,
        );
      case 'GET /listing-limit':
        return http.Response(jsonEncode({'days': listingDays, 'default': 30, 'max': 3650, 'hidden': 0}), 200);
      case 'PUT /listing-limit':
        listingDays = (jsonDecode(req.body) as Map)['days'] as int;
        return http.Response(jsonEncode({'days': listingDays, 'default': 30, 'max': 3650, 'hidden': 2}), 200);
      case 'GET /imports':
        return http.Response(jsonEncode({'imports': imports.reversed.toList()}), 200);
      case 'POST /imports':
        final b = Map<String, dynamic>.from(jsonDecode(req.body) as Map);
        final url = b.remove('url');
        imports.add({'id': imports.length + 1, 'url': url, 'status': 'unverifiable_source', 'details': b});
        return http.Response(jsonEncode(imports.last), 201);
      case 'GET /exclusions':
        return http.Response(jsonEncode(exclusionsJson()), 200);
      case 'POST /exclusions':
        final n = ((jsonDecode(req.body) as Map)['name'] as String).trim();
        if (_norm(n).isEmpty) return http.Response(jsonEncode({'detail': 'invalid name: type a car name'}), 422);
        if (!excluded.any((e) => _norm(e) == _norm(n))) excluded.add(n);
        return http.Response(jsonEncode(exclusionsJson()), 200);
      case 'POST /exclusions/remove':
        final gone = ((jsonDecode(req.body) as Map)['names'] as List).map(_norm).toSet();
        excluded.removeWhere((e) => gone.contains(_norm(e)));
        return http.Response(jsonEncode(exclusionsJson()), 200);
      case 'GET /searches':
        return http.Response(jsonEncode({'searches': searches, 'max': 20}), 200);
      case 'POST /searches':
        final b = Map<String, dynamic>.from(jsonDecode(req.body) as Map)..['id'] = nextSearchId++;
        searches.add(b);
        return http.Response(jsonEncode({'search': b, 'job': job()}), 201);
      case 'GET /about':
        return http.Response(
          jsonEncode({
            'criteria': {
              'region': 'Auckland',
              'filters': filters,
              'max_price_nzd': settings['max_price_nzd'],
              'verified_within_hours': 26.0,
              'presend_verify_minutes': 60,
              'confirmed_shown': 5,
              'potential_shown': 10,
              'delivery_time_local': settings['delivery_time'],
              'reference_vehicle': {'name': 'Range Rover Evoque 2013 TD4', 'length_mm': 4355, 'wheelbase_mm': 2660},
              'score_weights': {'reliability': 25, 'running_cost': 20},
            },
            'sources': [
              {
                'id': 'andrewsimms',
                'name': 'Andrew Simms',
                'base_url': 'https://www.andrewsimms.co.nz',
                'availability': 'working',
                'last_success_at': '2026-11-30T22:45:00Z',
                'last_listing_count': 320,
              },
              {
                'id': 'kianz',
                'name': 'Kia NZ',
                'base_url': 'https://www.kia.com/nz',
                'availability': 'unavailable',
                'reason': 'No national used-car listing exists',
              },
            ],
            'trademe': trademeActive
                ? {
                    'status': 'active',
                    'poll_minutes': 20,
                    'processed_label': 'CarFinder/Processed',
                    'trash_after_days': 30,
                    'trash_mode': 'dry-run',
                    'coverage': 'partial',
                    'max_listings_per_email': 10,
                    'saved_searches_seen': 2,
                  }
                : {'status': 'awaiting_owner_setup'},
            'timings': {
              'last_refresh': {'kind': 'refresh', 'duration_s': 125.0},
              'last_search': null,
            },
            'my_search_count': searches.length,
            'complete_market_coverage': false,
            if (sourceAreas != null) 'home_suburb': 'Forrest Hill',
            if (sourceAreas != null) 'source_areas': sourceAreas,
          }),
          200,
        );
      case 'GET /diagnostics':
        if (!diagnosticsAvailable) return http.Response('{}', 404);
        return http.Response(
          jsonEncode({
            'generated_local': '2026-12-03 09:00 NZDT',
            'sources': [
              {
                'id': 'trademe_email',
                'name': 'Trade Me (alert e-mails)',
                'availability': 'working',
                'last_success_local': '2026-12-03 08:10 NZDT',
                'last_error': null,
                'last_run': {
                  'started_local': '2026-12-03 08:10 NZDT',
                  'total': 10,
                  'done': 10,
                  'new': 6,
                  'changed': 0,
                  'expired': 0,
                  'skipped_unchanged': 0,
                  'deferred': 0,
                  'errors': 0,
                },
                'stored_total': 6,
                'stored_active': 6,
                'fresh_active': 6,
                'deduplicated': 1,
              },
            ],
            'trademe_mail': {
              'configured': true,
              'messages_total': 1,
              'messages_by_status': {'processed': 1},
              'archived': 1,
              'trashed': 0,
              'latest_alert_local': '2026-12-03 07:54 NZDT',
              'listings_in_alerts': 20,
              'unique_listings': 19,
              'duplicates': 1,
              'parse_failures': 0,
              'saved_searches': 2,
              'coverage': 'partial',
              'last_cleanup': {'archived': 1, 'trash_mode': 'dry-run', 'trash_due': 0},
              'last_cleanup_local': '2026-12-03 08:10 NZDT',
              'last_poll_local': '2026-12-03 08:10 NZDT',
              'last_poll_pending': 0,
              'poll_minutes': 20,
            },
            'outgoing_report': {'date': '2026-12-03', 'status': 'sent', 'updated_local': '2026-12-03 07:16 NZDT'},
          }),
          200,
        );
      case 'GET /history':
        return http.Response(
          jsonEncode({
            'runs': [
              {
                'started_local': '2026-12-02 07:15 NZDT',
                'finished_local': '2026-12-02 07:18 NZDT',
                'kind': 'scheduled',
                'status': 'succeeded',
                'listings_collected': 89,
                'confirmed_matches': 1,
                'potential_matches': 3,
                'removed_listings': 2,
                'email_status': 'sent',
              },
              {
                'started_local': '2026-12-02 09:00 NZDT',
                'kind': 'refresh',
                'status': 'succeeded',
                'listings_collected': 0,
                'confirmed_matches': 1,
                'potential_matches': 3,
                'removed_listings': 0,
                'duration_s': 125.0,
                'checked': 40,
                'changed': 2,
              },
            ],
          }),
          200,
        );
    }
    return http.Response('{}', 404);
  });
}

Widget appWith(FakeServer s, MemoryTokenStore store, FakeLauncher l) => SmartCarFinderApp(
  store: store,
  launcher: l,
  animateMarquee: false,
  apiFactory: (b, t) => ApiClient(b, token: t, client: s.client()),
);

/// A tall phone-sized test surface so the lists below the filter panel are built.
void tall(WidgetTester t) {
  t.view.physicalSize = const Size(1080, 3600);
  t.view.devicePixelRatio = 1.5;
  addTearDown(t.view.reset);
}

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
    test('UTF-8 JSON without a charset is decoded correctly', () async {
      final api = ApiClient(
        'https://example.test/acf',
        token: 'tok123',
        client: MockClient((req) async {
          return http.Response.bytes(
            utf8.encode(
              jsonEncode({
                'choices': {
                  'bodies': [
                    {'id': 'suv_evoque', 'label': 'SUV ≥ Evoque'},
                  ],
                },
                'filters': {
                  'bodies': ['suv_evoque'],
                },
                'defaults': {
                  'bodies': ['suv_evoque'],
                },
              }),
            ),
            200,
            headers: {'content-type': 'application/json'},
          );
        }),
      );
      final f = await api.filters();
      expect(f.bodies.single.label, 'SUV ≥ Evoque');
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

  testWidgets('cars tab shows the essential fields, score and evidence, and opens the listing', (t) async {
    tall(t);
    final s = FakeServer();
    final l = FakeLauncher();
    await t.pumpWidget(appWith(s, await signedIn(), l));
    await t.pumpAndSettle();
    expect(find.text('1 confirmed · 0 My Car Search · 0 potential'), findsOneWidget);
    expect(find.text('Confirmed Matches'), findsOneWidget);
    expect(find.text('Toyota RAV4 Hybrid X'), findsOneWidget);
    expect(find.text('Year: 2019'), findsOneWidget);
    expect(find.text('Odometer: 61,000 km'), findsOneWidget);
    expect(find.text('Fuel: Hybrid'), findsOneWidget);
    expect(find.text('Price: NZD \$28,745 (advertised; incl. on-road costs)'), findsOneWidget);
    expect(find.text('Score 72/100 · evidence 85% complete'), findsNothing); // compact card: details behind "+"
    expect(find.text('View Listing'), findsNothing); // the name opens the listing (owner 2026-12-09)
    await expandAll(t);
    expect(find.text('Score 72/100 · evidence 85% complete'), findsOneWidget);
    expect(find.textContaining('Last check: 2026-12-02 07:40'), findsOneWidget);
    expect(find.textContaining('Next scheduled search: 2026-12-02 08:00'), findsOneWidget);
    await t.tap(find.byKey(const Key('view-1')));
    await t.pumpAndSettle();
    expect(l.opened, ['https://synthetic.acf.test/car/1/x']);
  });

  testWidgets('author line scrolls at the top of the app', (t) async {
    final s = FakeServer();
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    expect(find.byKey(const Key('marquee')), findsOneWidget);
    expect(find.textContaining('Johnny_Vu'), findsOneWidget);
  });

  testWidgets('the author line animates without layout errors', (t) async {
    await t.pumpWidget(
      const MaterialApp(
        home: Scaffold(body: Marquee(text: 'Developed by Johnny_Vu · test line')),
      ),
    );
    final x0 = t.getTopLeft(find.textContaining('Johnny_Vu')).dx;
    await t.pump(const Duration(seconds: 2));
    await t.pump(const Duration(seconds: 2));
    expect(t.getTopLeft(find.textContaining('Johnny_Vu')).dx, lessThan(x0)); // moved right-to-left
    expect(t.takeException(), isNull);
    await t.pumpWidget(const SizedBox()); // stop the repeating animation
  });

  testWidgets('three lists: confirmed, My Car Search (all), closest potential with open items', (t) async {
    tall(t);
    final s = FakeServer()
      ..cars = []
      ..mySearch = [
        {
          'id': 9,
          'name': 'Mazda CX-5 GSX',
          'year': 2018,
          'odometer_km': 70000,
          'fuel': 'Petrol',
          'price_nzd': 22000,
          'orc_nzd': 995,
          'orc_known': true,
          'url': 'https://synthetic.acf.test/car/9/x',
          'matched_searches': ['Mazda family'],
        },
      ]
      ..potential = [
        {
          'id': 7,
          'name': 'Toyota Harrier Hybrid',
          'year': 2017,
          'odometer_km': 84255,
          'fuel': 'Hybrid',
          'price_nzd': 21989,
          'url': 'https://synthetic.acf.test/car/7/x',
          'classification': 'potential',
          'uncertainties': ['Touchscreen infotainment not verified'],
        },
      ];
    final l = FakeLauncher();
    await t.pumpWidget(appWith(s, await signedIn(), l));
    await t.pumpAndSettle();
    expect(find.text('0 confirmed · 1 My Car Search · 1 potential'), findsOneWidget);
    expect(find.text('No confirmed matches right now.'), findsOneWidget);
    expect(find.text('My Car Search Matches'), findsOneWidget);
    await expandAll(t);
    expect(find.text('Matches: Mazda family'), findsOneWidget);
    expect(find.text('Price: NZD \$22,000 (advertised; on-road costs NZD \$995 extra)'), findsOneWidget);
    expect(find.text('Closest Potential Matches'), findsOneWidget);
    expect(find.text('Price: NZD \$21,989 (advertised)'), findsOneWidget);
    expect(find.textContaining('Not yet verified: Touchscreen infotainment not verified'), findsOneWidget);
    await t.ensureVisible(find.byKey(const Key('view-7')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('view-7')));
    await t.pumpAndSettle();
    expect(l.opened, ['https://synthetic.acf.test/car/7/x']);
  });

  testWidgets('Refresh Now shows live progress, ETA and per-source status, then the total time', (t) async {
    final s = FakeServer();
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('refresh')));
    await t.pump();
    expect(s.refreshCalls, 1);
    s.jobStatus = 'running';
    await t.pump(const Duration(seconds: 3));
    await t.pump();
    expect(find.text('Checking 3/9 listings · elapsed 42 s'), findsOneWidget);
    expect(find.text('Estimating…'), findsOneWidget);
    expect(find.text('• Andrew Simms: checking 3/9'), findsOneWidget);
    expect(find.text('• Hyundai NZ: waiting'), findsOneWidget);
    final btn = t.widget<ButtonStyleButton>(find.byKey(const Key('refresh')));
    expect(btn.onPressed, isNull); // no overlapping refresh
    expect(find.text('Running…'), findsOneWidget);
    expect(find.byKey(const Key('refresh-finished')), findsNothing);
    s.jobStatus = 'succeeded';
    await t.pump(const Duration(seconds: 3));
    await t.pumpAndSettle();
    expect(find.textContaining('Refresh finished in 2 min 05 s'), findsOneWidget);
    expect(find.textContaining('saved to History'), findsOneWidget);
  });

  testWidgets('Refresh Now (instant re-filter) says it succeeded, with the totals', (t) async {
    final s = FakeServer()..refreshInstant = true;
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('refresh')));
    await t.pumpAndSettle();
    expect(s.refreshCalls, 1);
    expect(find.byKey(const Key('refresh-result')), findsOneWidget);
    expect(find.textContaining('Refresh Now succeeded:'), findsOneWidget);
    expect(find.byKey(const Key('refresh-finished')), findsOneWidget); // "Finished" under the button
    expect(find.text('Refresh Now'), findsOneWidget);
  });

  testWidgets('Refresh Now says when it failed (server error or failed job)', (t) async {
    final s = FakeServer()..refreshHttpError = 500;
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('refresh')));
    await t.pumpAndSettle();
    expect(find.textContaining('Refresh Now failed:'), findsOneWidget);
    // a queued job that ends as failed (older server)
    s.refreshHttpError = null;
    await t.tap(find.byKey(const Key('refresh')));
    await t.pump();
    s.jobStatus = 'failed';
    await t.pump(const Duration(seconds: 3));
    await t.pumpAndSettle();
    expect(find.textContaining('Refresh Now failed:'), findsOneWidget);
  });

  testWidgets('a newer app on the server is announced when the app opens, with an Update button', (t) async {
    final s = FakeServer()..latestApp = '99.0.0';
    final l = FakeLauncher();
    await t.pumpWidget(appWith(s, await signedIn(), l));
    await t.pumpAndSettle();
    expect(find.byKey(const Key('update-banner')), findsOneWidget);
    expect(find.textContaining('App version 99.0.0 is ready'), findsOneWidget);
    await t.tap(find.byKey(const Key('update-banner-button')));
    await t.pumpAndSettle();
    expect(l.opened.single, endsWith('/api/v1/app/apk/synthetic-token'));
    await t.tap(find.byKey(const Key('update-banner-later')));
    await t.pumpAndSettle();
    expect(find.byKey(const Key('update-banner')), findsNothing);
  });

  testWidgets('no update banner when the app is current', (t) async {
    final s = FakeServer()..latestApp = appVersion;
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    expect(find.byKey(const Key('update-banner')), findsNothing);
  });

  testWidgets('refresh polling retries after a temporary network interruption', (t) async {
    final s = FakeServer();
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('refresh')));
    await t.pump();
    expect(s.refreshCalls, 1);

    s.jobStatus = 'running';
    s.transientRefreshStatusFailures = 1;
    await t.pump(const Duration(seconds: 3)); // first status request fails once
    await t.pump();
    expect(find.byKey(const Key('job-progress')), findsOneWidget);
    expect(find.textContaining('Could not update:'), findsNothing);

    await t.pump(const Duration(seconds: 3)); // next poll retries and reconnects
    await t.pump();
    expect(find.byKey(const Key('job-progress')), findsOneWidget);
    expect(find.textContaining('Checking 3/9 listings'), findsOneWidget);
  });

  testWidgets('a running job is shown again when the app is reopened', (t) async {
    final s = FakeServer()
      ..jobStatus = 'running'
      ..refreshOnCars = true; // /cars reports the running job; the tab reconnects and polls it
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    for (var i = 0; i < 10; i++) {
      await t.pump(const Duration(milliseconds: 100));
    }
    expect(find.byKey(const Key('job-progress')), findsOneWidget);
    s.jobStatus = 'succeeded';
    await t.pump(const Duration(seconds: 3));
    await t.pumpAndSettle();
    expect(find.byKey(const Key('job-progress')), findsNothing);
  });

  testWidgets('filters: check-box lists, Update saves on the server and starts the re-check', (t) async {
    tall(t);
    final s = FakeServer();
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('filters')));
    await t.pumpAndSettle();
    expect(find.text('Hatchback, Station wagon, RV/SUV'), findsOneWidget);
    expect(find.byKey(const Key('f-size')), findsNothing); // size is no longer a condition (owner 2026-12-07)
    expect(find.text('Hybrid (HEV, full hybrid), Plug-in hybrid (PHEV)'), findsOneWidget);
    final upd = find.byKey(const Key('f-update'));
    expect(t.widget<ButtonStyleButton>(upd).onPressed, isNotNull); // always enabled: Update reloads the list (owner 2026-12-30)
    // Fuel: add Petrol through the drop-down check-box list
    await t.tap(find.byKey(const Key('f-fuel')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('opt-PETROL')));
    await t.tap(find.byKey(const Key('multi-ok')));
    await t.pumpAndSettle();
    // Kms: labels "Min:" / "Max:", defaults 0 / 100 (thousand km); the number is typed in a dialog
    expect(find.text('Min:'), findsOneWidget);
    expect(find.text('Max:'), findsOneWidget);
    expect(t.widget<Text>(find.byKey(const Key('f-km-from-value'))).data, '0');
    expect(t.widget<Text>(find.byKey(const Key('f-km-to-value'))).data, '100');
    await t.ensureVisible(find.byKey(const Key('f-km-to')));
    await t.tap(find.byKey(const Key('f-km-to')));
    await t.pumpAndSettle();
    await t.enterText(find.byKey(const Key('km-input')), '80');
    await t.tap(find.byKey(const Key('km-ok')));
    await t.pumpAndSettle();
    expect(t.widget<Text>(find.byKey(const Key('f-km-to-value'))).data, '80');
    // Price From/To (owner 2026-12-08): no "Settings" price any more
    expect(t.widget<Text>(find.byKey(const Key('f-price-to-value'))).data, isNot(contains('Settings')));
    for (final (key, value) in [('f-price-from', '15000'), ('f-price-to', '40000')]) {
      await t.ensureVisible(find.byKey(Key(key)));
      await t.tap(find.byKey(Key(key)));
      await t.pumpAndSettle();
      await t.enterText(find.byKey(const Key('price-input')), value);
      await t.tap(find.byKey(const Key('price-ok')));
      await t.pumpAndSettle();
    }
    expect(t.widget<Text>(find.byKey(const Key('f-price-to-value'))).data, 'NZD \$40,000');
    expect(t.widget<ButtonStyleButton>(upd).onPressed, isNotNull);
    await t.tap(upd);
    await t.pump();
    await t.pump(const Duration(milliseconds: 50));
    final put = s.requests.lastWhere((r) => r.method == 'PUT' && r.url.path.endsWith('/filters'));
    final f = (jsonDecode(put.body) as Map)['filters'] as Map;
    expect(f['fuels'], ['HEV', 'PHEV', 'PETROL']);
    expect(f['km_to'], 80000);
    expect(f['km_from'], 0);
    expect(f['price_from'], 15000);
    expect(f['price_to'], 40000);
    expect(find.byKey(const Key('job-progress')), findsOneWidget);
    expect(find.textContaining('re-filtered in 0.4 s'), findsOneWidget);
    s.jobStatus = 'succeeded';
    await t.pump(const Duration(seconds: 3));
    await t.pumpAndSettle();
  });

  testWidgets('filters: Save keeps the filter and it is used again when the app opens', (t) async {
    tall(t);
    final s = FakeServer();
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('filters')));
    await t.pumpAndSettle();
    // km shown as "100" + "000 km" (owner 2026-12-07: no "thousand")
    expect(find.text('000 km'), findsOneWidget);
    expect(find.text('km'), findsOneWidget); // Min: 0 km
    await t.ensureVisible(find.byKey(const Key('f-save')));
    await t.tap(find.byKey(const Key('f-save')));
    await t.pump();
    await t.pump(const Duration(milliseconds: 50));
    expect(s.savedFilters, isNotNull);
    expect(find.textContaining('Filter saved'), findsOneWidget);
    s.jobStatus = 'succeeded';
    await t.pump(const Duration(seconds: 3));
    await t.pumpAndSettle();
    // another device/app version changed the active filter; opening the app restores the saved one
    s.filters = {
      ...s.filters,
      'fuels': ['PETROL'],
    };
    await t.pumpWidget(const SizedBox());
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    expect(s.filters['fuels'], ['HEV', 'PHEV']);
    s.jobStatus = 'succeeded';
    await t.pump(const Duration(seconds: 3));
    await t.pumpAndSettle();
  });

  testWidgets('filters: country of origin (multi) and engine size (single choice, at least)', (t) async {
    tall(t);
    final s = FakeServer();
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('filters')));
    await t.pumpAndSettle();
    expect(find.text('Europe (EU + UK), Japan, Korea'), findsOneWidget); // default
    expect(find.text('2.0 L or larger'), findsOneWidget); // default
    await t.tap(find.byKey(const Key('f-origin')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('opt-CN')));
    await t.tap(find.byKey(const Key('multi-ok')));
    await t.pumpAndSettle();
    // engine: only one box can be ticked; ticking 2.5 clears 2.0
    await t.ensureVisible(find.byKey(const Key('f-engine')));
    await t.tap(find.byKey(const Key('f-engine')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('opt-2.5')));
    await t.pumpAndSettle();
    expect(t.widgetList<CheckboxListTile>(find.byType(CheckboxListTile)).where((c) => c.value == true).length, 1);
    await t.tap(find.byKey(const Key('multi-ok')));
    await t.pumpAndSettle();
    expect(find.text('2.5 L or larger'), findsOneWidget);
    await t.ensureVisible(find.byKey(const Key('f-update')));
    await t.tap(find.byKey(const Key('f-update')));
    await t.pump();
    await t.pump(const Duration(milliseconds: 50));
    final f = (jsonDecode(s.requests.lastWhere((r) => r.method == 'PUT').body) as Map)['filters'] as Map;
    expect(f['origins'], ['EU', 'JP', 'KR', 'CN']);
    expect(f['engine_min_l'], '2.5');
    s.jobStatus = 'succeeded';
    await t.pump(const Duration(seconds: 3));
    await t.pumpAndSettle();
  });

  testWidgets('filters: an empty required list is refused before sending', (t) async {
    tall(t);
    final s = FakeServer();
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('filters')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('f-seats')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('opt-5')));
    await t.tap(find.byKey(const Key('opt-6')));
    await t.tap(find.byKey(const Key('opt-7')));
    await t.tap(find.byKey(const Key('multi-ok')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('f-update')));
    await t.pumpAndSettle();
    expect(find.text('Choose at least one seat count'), findsOneWidget);
    expect(s.requests.where((r) => r.method == 'PUT'), isEmpty);
  });

  testWidgets('My Car Search: create with make/model, toggle and delete', (t) async {
    tall(t);
    final s = FakeServer();
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('tab-mysearch')));
    await t.pumpAndSettle();
    expect(find.textContaining('No saved searches yet'), findsOneWidget);
    await t.tap(find.byKey(const Key('add-search')));
    await t.pumpAndSettle();
    // validation: a name is required
    await t.tap(find.byKey(const Key('s-save')));
    await t.pumpAndSettle();
    expect(find.text('Enter a name for this search'), findsOneWidget);
    await t.enterText(find.byKey(const Key('s-name')), 'Toyota hybrids');
    await t.tap(find.byKey(const Key('s-make')));
    await t.pumpAndSettle();
    await t.tap(find.text('Toyota').last);
    await t.pumpAndSettle();
    await t.tap(find.byKey(const ValueKey('s-model-Toyota')));
    await t.pumpAndSettle();
    await t.tap(find.text('Harrier').last);
    await t.pumpAndSettle();
    await t.enterText(find.byKey(const Key('s-price-max')), '30000');
    await t.tap(find.byKey(const Key('s-fuel')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('opt-HYBRID')));
    await t.tap(find.byKey(const Key('multi-ok')));
    await t.pumpAndSettle();
    await t.ensureVisible(find.byKey(const Key('s-save')));
    await t.tap(find.byKey(const Key('s-save')));
    await t.pumpAndSettle();
    final post =
        jsonDecode(s.requests.lastWhere((r) => r.method == 'POST' && r.url.path.endsWith('/searches')).body) as Map;
    expect(post['name'], 'Toyota hybrids');
    expect(post['make'], 'Toyota');
    expect(post['model'], 'Harrier');
    expect(post['price_max'], 30000);
    expect(post['fuel'], ['HYBRID']);
    expect(post['condition'], 'any');
    expect(find.text('Toyota hybrids'), findsOneWidget);
    await t.tap(find.byKey(const Key('search-on-1')));
    await t.pumpAndSettle();
    expect((jsonDecode(s.requests.lastWhere((r) => r.method == 'PUT').body) as Map)['enabled'], false);
    await t.tap(find.byKey(const Key('search-del-1')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('confirm-delete')));
    await t.pumpAndSettle();
    expect(s.searches, isEmpty);
    expect(find.textContaining('No saved searches yet'), findsOneWidget);
  });

  test('client-side validation of filters and searches', () {
    final f = OwnerFilters(
      bodies: ['suv'],
      seats: ['5'],
      yearFrom: 2020,
      yearTo: 2016,
      fuels: ['HEV'],
      options: [],
      kmFrom: 0,
      kmTo: 100000,
    );
    expect(validateFilters(f, thisYear: 2026), contains('Year'));
    f.yearTo = null;
    expect(validateFilters(f, thisYear: 2026), isNull);
    f.kmFrom = 200000;
    expect(validateFilters(f, thisYear: 2026), contains('Kms'));
    expect(validateSearch(SavedSearch(name: 'x', model: 'RAV4'), thisYear: 2026), contains('make'));
    expect(validateSearch(SavedSearch(name: 'x', priceMin: 9, priceMax: 1), thisYear: 2026), contains('Price'));
    expect(validateSearch(SavedSearch(name: 'ok', make: 'Toyota', yearMin: 2016), thisYear: 2026), isNull);
  });

  testWidgets('settings: defaults, change time/recipients, save (no price: it is in the Cars filter)', (t) async {
    tall(t);
    final s = FakeServer();
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    await t.tap(find.text('Settings'));
    await t.pumpAndSettle();
    expect(find.byKey(const Key('price')), findsNothing); // owner 2026-12-08: removed from Settings
    expect(find.text('08:00'), findsOneWidget);
    expect(find.text('Time Zone: Pacific/Auckland'), findsOneWidget);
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
    await t.scrollUntilVisible(
      find.byKey(const Key('save')),
      100,
      scrollable: find.descendant(of: find.byType(Form), matching: find.byType(Scrollable)).first,
    );
    await t.tap(find.byKey(const Key('save')));
    await t.pumpAndSettle();
    final put = s.requests.lastWhere((r) => r.method == 'PUT');
    expect(jsonDecode(put.body), {
      'delivery_time': '07:30',
      'auto_enabled': true,
      'recipients': ['one@example.com', 'two@example.com'],
    });
    expect(find.textContaining('Next Scheduled Update: 2026-12-03 07:30'), findsOneWidget);
  });

  testWidgets('settings: remove recipient, toggle auto off, invalid input blocked', (t) async {
    tall(t);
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
    await t.scrollUntilVisible(
      find.byKey(const Key('save')),
      100,
      scrollable: find.descendant(of: find.byType(Form), matching: find.byType(Scrollable)).first,
    );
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

  testWidgets('potential list shows all currently verified matches', (t) async {
    tall(t);
    final s = FakeServer()
      ..cars = []
      ..potentialTotal = 37
      ..potential = [
        for (final i in [7, 8])
          {
            'id': i,
            'name': 'Kia Niro Hybrid $i',
            'year': 2022,
            'odometer_km': 40000,
            'fuel': 'Hybrid',
            'price_nzd': 25000,
            'price_includes_orc': true,
            'url': 'https://synthetic.acf.test/car/$i/x',
            'classification': 'potential',
            'uncertainties': ['Blind Spot Monitoring not verified'],
          },
      ];
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    expect(find.textContaining('All currently verified potential matches'), findsOneWidget);
  });

  testWidgets('Guide tab explains sources, filters and rules in Vietnamese from live server data', (t) async {
    final s = FakeServer();
    final store = await signedIn();
    await store.write(kLanguageKey, 'vi');
    await t.pumpWidget(appWith(s, store, FakeLauncher()));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('tab-guide')));
    await t.pumpAndSettle();
    expect(find.text('Smart Car Finder - Hướng dẫn'), findsOneWidget);
    expect(find.text('Ứng dụng này làm gì?'), findsOneWidget);
    // the Guide text sits in its own SelectionArea (owner 2026-12-11: it could not be copied)
    expect(find.ancestor(of: find.text('Ứng dụng này làm gì?'), matching: find.byType(SelectionArea)), findsOneWidget);
    final sc = find.descendant(of: find.byType(GuideTab), matching: find.byType(Scrollable)).first;
    await t.scrollUntilVisible(find.byKey(const Key('guide-source-names')), 120, scrollable: sc);
    expect(find.textContaining('nguồn, đọc tự động mỗi ngày'), findsOneWidget);
    await t.scrollUntilVisible(find.byKey(const Key('guide-trademe')), 120, scrollable: sc);
    expect(find.textContaining('Trade Me: chưa kết nối'), findsOneWidget);
    // owner 2026-12-11: no list of unusable sources, current filter or fixed rules
    expect(find.textContaining('No national used-car listing exists'), findsNothing);
    expect(find.textContaining('Bộ lọc hiện tại'), findsNothing);
    expect(find.textContaining('Quy tắc cố định'), findsNothing);
    await t.scrollUntilVisible(find.byKey(const Key('guide-lists')), 120, scrollable: sc);
    expect(find.textContaining('Giữ tất cả xe còn được xác minh đang rao'), findsOneWidget);
    await t.scrollUntilVisible(find.byKey(const Key('guide-last-refresh')), 120, scrollable: sc);
    expect(find.textContaining('Refresh Now gần nhất: 2 phút 5 giây'), findsOneWidget);
    await t.scrollUntilVisible(find.byKey(const Key('guide-email')), 120, scrollable: sc);
    expect(find.textContaining('lúc 08:00 (giờ Auckland'), findsOneWidget);
  });

  testWidgets('Guide groups the sources by suburb, nearest to home first', (t) async {
    final s = FakeServer()
      ..sourceAreas = [
        {
          'area': 'Wairau Valley',
          'distance_km': 1.5,
          'sources': ['Infinity Cars', 'Jan Japan'],
        },
        {
          'area': 'Otahuhu',
          'distance_km': 22.4,
          'sources': ['G Class Motors'],
        },
        {
          'area': null,
          'distance_km': null,
          'sources': ['Mystery Cars'],
        },
      ];
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('tab-guide')));
    await t.pumpAndSettle();
    final sc = find.descendant(of: find.byType(GuideTab), matching: find.byType(Scrollable)).first;
    await t.scrollUntilVisible(find.byKey(const Key('guide-area-2')), 120, scrollable: sc);
    expect(find.text('Nearest to Forrest Hill first:'), findsOneWidget);
    expect(find.text('Wairau Valley (~2 km): Infinity Cars, Jan Japan', findRichText: true), findsOneWidget);
    expect(find.text('Otahuhu (~22 km): G Class Motors', findRichText: true), findsOneWidget);
    expect(find.text('Other: Mystery Cars', findRichText: true), findsOneWidget);
    expect(find.byKey(const Key('guide-source-names')), findsNothing);
  });

  testWidgets('cars tab explains Refresh Now and shows last check and last full search', (t) async {
    final s = FakeServer();
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    expect(find.text('Last check: 2026-12-02 07:40 NZDT'), findsOneWidget);
    expect(find.text('Last full search: 2026-12-02 07:35 NZDT'), findsOneWidget);
    expect(find.textContaining('Re-filters the stored cars in seconds'), findsOneWidget);
    expect(find.textContaining('no email'), findsOneWidget);
  });

  testWidgets('Language: English by default; Vietnamese switches the whole app and is remembered', (t) async {
    tall(t);
    final s = FakeServer();
    final store = await signedIn();
    await t.pumpWidget(appWith(s, store, FakeLauncher()));
    await t.pumpAndSettle();
    expect(find.text('Smart Car Finder - Cars'), findsOneWidget);
    expect(find.text('Confirmed Matches'), findsOneWidget);
    await t.tap(find.text('Settings'));
    await t.pumpAndSettle();
    await t.tap(find.text('Tiếng Việt'));
    await t.pumpAndSettle();
    expect(store.data[kLanguageKey], 'vi');
    expect(find.text('Smart Car Finder - Cài đặt'), findsOneWidget); // same tab kept, now in Vietnamese
    expect(find.text('Giờ cập nhật hằng ngày'), findsOneWidget);
    expect(find.text('Ngôn ngữ'), findsOneWidget);
    await t.tap(find.text('Xe'));
    await t.pumpAndSettle();
    expect(find.text('Xe đạt (Confirmed)'), findsOneWidget);
    expect(find.text('Năm: 2019'), findsOneWidget);
    expect(find.text('Giá: NZD \$28,745 (giá rao; đã gồm chi phí lăn bánh)'), findsOneWidget);
    expect(find.textContaining('Phát triển bởi Johnny_Vu'), findsOneWidget);
    await t.tap(find.text('Cài\u00A0đặt'));
    await t.pumpAndSettle();
    await t.tap(find.text('English'));
    await t.pumpAndSettle();
    expect(find.text('Smart Car Finder - Settings'), findsOneWidget);
    expect(store.data[kLanguageKey], 'en');
  });

  test('server open items are translated in Vietnamese and kept in English', () {
    L.lang = 'vi';
    expect(L.server('Seats not verified'), 'Số chỗ chưa xác minh');
    expect(L.server('Blind Spot Monitoring not verified'), 'Cảnh báo điểm mù (BSM) chưa xác minh');
    expect(L.choice('EU', 'Europe (EU + UK)'), 'Châu Âu (EU + Anh)');
    expect(L.choice('2.0', '2.0 L or larger'), '2.0 L trở lên');
    L.lang = 'en';
    expect(L.server('Seats not verified'), 'Seats not verified');
    expect(L.choice('EU', 'Europe (EU + UK)'), 'Europe (EU + UK)');
  });

  testWidgets('history tab shows the kind and duration of each run', (t) async {
    final s = FakeServer();
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    await t.tap(find.text('History'));
    await t.pumpAndSettle();
    expect(find.textContaining('2026-12-02 07:15 – 07:18 NZDT  ·  Daily search'), findsOneWidget);
    expect(find.textContaining('Collected 89 · Confirmed 1 · Potential 3 · Removed 2'), findsOneWidget);
    expect(find.textContaining('Email: sent'), findsOneWidget);
    expect(find.textContaining('Refresh Now'), findsWidgets);
    expect(find.textContaining('Took 2 min 05 s · checked 40 · changed 2'), findsOneWidget);
  });

  testWidgets('offline shows an error and retry, never fake data', (t) async {
    tall(t);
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

  testWidgets('cars: total number of confirmed and potential cars; filter summary is never cut', (t) async {
    tall(t);
    final s = FakeServer();
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    final confirmed = t.widget<Text>(find.byKey(const Key('confirmed-count'))).data!;
    expect(confirmed, startsWith('Total: '));
    expect(find.byKey(const Key('potential-count')), findsOneWidget);
    final summary = t.widget<AutoScrollText>(find.byKey(const Key('filters-summary')));
    expect(summary.text, contains('HEV/PHEV'));
    expect(find.byKey(const Key('f-size')), findsNothing);
  });

  testWidgets('auto-scroll text: fits -> plain; too long -> one line that scrolls', (t) async {
    AutoScrollText.enabled = true;
    addTearDown(() => AutoScrollText.enabled = false);
    const long = 'HEV/PHEV · 2016–Any · 0–100k km · a much longer summary that cannot fit in the narrow box';
    await t.pumpWidget(
      const MaterialApp(
        home: Scaffold(
          body: SizedBox(width: 120, child: AutoScrollText(long, key: Key('x'))),
        ),
      ),
    );
    await t.pump(); // the scroll starts after the first frame
    await t.pump(const Duration(seconds: 3));
    final tr = find.descendant(of: find.byKey(const Key('x')), matching: find.byType(Transform));
    expect(tr, findsOneWidget);
    final dx = t.widget<Transform>(tr).transform.getTranslation().x;
    expect(dx, lessThan(0)); // scrolled past the start after the pause
    await t.pumpWidget(
      const MaterialApp(
        home: Scaffold(
          body: SizedBox(width: 400, child: AutoScrollText('short', key: Key('y'))),
        ),
      ),
    );
    await t.pump();
    expect(find.descendant(of: find.byKey(const Key('y')), matching: find.byType(Transform)), findsNothing);
    await t.pumpWidget(const SizedBox());
  });

  testWidgets('history: source diagnostics separate incoming Trade Me e-mail from the outgoing report', (t) async {
    tall(t);
    final s = FakeServer();
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    await t.tap(find.text('History'));
    await t.pumpAndSettle();
    await t.tap(find.text('Source diagnostics'));
    await t.pumpAndSettle();
    expect(find.textContaining('found 10 · checked 10 · new 6'), findsOneWidget);
    expect(
      find.textContaining('Stored: 6 total · 6 active · 6 fresh (≤26 h) · 1 also on another source'),
      findsOneWidget,
    );
    expect(find.textContaining('Trade Me alert e-mails (incoming)'), findsOneWidget);
    expect(
      find.textContaining('processed 1 · no listings - · failed - · archived 1 · moved to Trash 0'),
      findsOneWidget,
    );
    expect(find.textContaining('Trash mode dry-run'), findsOneWidget);
    expect(
      find.textContaining('Saved searches 2 · cars extracted 20 · unique 19 · duplicates 1 · parsing failures 0'),
      findsOneWidget,
    );
    expect(find.textContaining('Coverage: partial'), findsOneWidget);
    expect(find.textContaining('Daily report e-mail (outgoing)'), findsOneWidget);
    expect(find.textContaining('link.mail'), findsNothing);
    expect(find.textContaining('http'), findsNothing);
  });

  testWidgets('history still works with a server without diagnostics', (t) async {
    final s = FakeServer()..diagnosticsAvailable = false;
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    await t.tap(find.text('History'));
    await t.pumpAndSettle();
    expect(find.text('Source diagnostics'), findsNothing);
    expect(find.textContaining('07:18 NZDT  ·  Daily search'), findsOneWidget);
  });

  testWidgets('guide gives a short Trade Me note', (t) async {
    tall(t);
    final s = FakeServer()..trademeActive = true;
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    await t.tap(find.text('Guide'));
    await t.pumpAndSettle();
    final sc = find.byType(Scrollable).last;
    await t.scrollUntilVisible(find.byKey(const Key('guide-trademe')), 120, scrollable: sc);
    expect(find.textContaining('at most 10 cars, so coverage is partial'), findsOneWidget);
  });

  testWidgets('Trade Me e-mail cars say they come from a partial source; the Cars tab says coverage is partial', (
    t,
  ) async {
    tall(t);
    final s = FakeServer()
      ..cars = []
      ..potential = [
        {
          'id': 31,
          'name': 'Honda Vezel Hybrid X',
          'year': 2017,
          'odometer_km': 67276,
          'fuel': 'Hybrid',
          'price_nzd': 18900,
          'url': 'https://link.mail.trademe.co.nz/ls/click?upn=synthetic-0',
          'classification': 'potential',
          'source': 'trademe_email',
          'uncertainties': ['availability not re-checked (Trade Me alert e-mail)'],
        },
      ];
    final l = FakeLauncher();
    await t.pumpWidget(appWith(s, await signedIn(), l));
    await t.pumpAndSettle();
    expect(find.byKey(const Key('coverage-note')), findsOneWidget);
    expect(find.textContaining('Partial coverage: dealer sites'), findsOneWidget);
    await expandAll(t);
    expect(find.text('Source: Trade Me alert e-mail (partial coverage; availability not re-checked)'), findsOneWidget);
    await t.ensureVisible(find.byKey(const Key('view-31')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('view-31')));
    await t.pumpAndSettle();
    expect(l.opened, ['https://link.mail.trademe.co.nz/ls/click?upn=synthetic-0']); // only the owner's tap opens it
  });

  testWidgets('Trade Me cars without a price: the owner opens the link and types the price', (t) async {
    tall(t);
    final s = FakeServer();
    final l = FakeLauncher();
    await t.pumpWidget(appWith(s, await signedIn(), l));
    await t.pumpAndSettle();
    await t.ensureVisible(find.byKey(const Key('missing-prices')));
    await t.tap(find.byKey(const Key('missing-prices')));
    await t.pumpAndSettle();
    expect(find.byKey(const Key('mp-hint')), findsOneWidget);
    expect(find.text('2016 Suzuki Baleno XG / Push Start / Heated Se'), findsOneWidget);
    expect(l.opened, isEmpty); // nothing is opened until the owner taps
    await t.tap(find.byKey(const Key('mp-open-41')));
    await t.pumpAndSettle();
    expect(l.opened, ['https://link.mail.trademe.co.nz/ls/click?upn=synthetic-4']);
    await t.enterText(find.byKey(const Key('mp-price-41')), '500');
    await t.tap(find.byKey(const Key('mp-save-41')));
    await t.pumpAndSettle();
    expect(s.requests.where((r) => r.url.path.endsWith('/owner-price')), isEmpty); // out of range: not sent
    await t.enterText(find.byKey(const Key('mp-price-41')), '14990');
    await t.tap(find.byKey(const Key('mp-save-41')));
    await t.pumpAndSettle();
    final put = s.requests.lastWhere((r) => r.url.path.endsWith('/cars/41/owner-price'));
    expect(jsonDecode(put.body), {'price_nzd': 14990});
    expect(find.byKey(const Key('mp-current-41')), findsOneWidget);
    await t.tap(find.byKey(const Key('mp-clear-41')));
    await t.pumpAndSettle();
    expect(
      jsonDecode(s.requests.last.method == 'GET' ? s.requests[s.requests.length - 2].body : s.requests.last.body),
      {'price_nzd': null},
    );
    expect(find.byKey(const Key('mp-current-41')), findsNothing);
  });

  testWidgets('Trade Me cars without a price: sorted like Cars, new in light blue, tick moves to the Shortlist', (
    t,
  ) async {
    tall(t);
    final s = FakeServer();
    Map<String, dynamic> m(int id, String title, int year, {bool isNew = false}) => {
      'id': id,
      'title': title,
      'year': year,
      'odometer_km': 50000,
      'fuel': 'Hybrid',
      'location': 'Auckland',
      'url': 'https://link.mail.trademe.co.nz/ls/click?upn=synthetic-$id',
      'owner_price_nzd': null,
      'is_new': isNew,
    };
    s.missing = [
      m(51, 'Toyota Aqua', 2019),
      m(52, 'Honda Fit Hybrid', 2018),
      m(53, 'Toyota Prius', 2017, isNew: true),
      m(54, 'Honda Fit Hybrid', 2020),
    ];
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    await t.ensureVisible(find.byKey(const Key('missing-prices')));
    await t.tap(find.byKey(const Key('missing-prices')));
    await t.pumpAndSettle();
    double y(int id) => t.getTopLeft(find.byKey(Key('mp-$id'))).dy;
    final order = [51, 52, 53, 54]..sort((a, b) => y(a).compareTo(y(b)));
    expect(order, [53, 54, 52, 51]); // new first, then name A-Z, newest year first
    expect(t.widget<Text>(find.byKey(const Key('mp-new-53'))).style?.color, Colors.lightBlue);
    expect(find.byKey(const Key('mp-new-51')), findsNothing);
    await t.tap(find.byKey(const Key('pick-52')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('pick-yes')));
    await t.pumpAndSettle();
    expect(s.shortlisted, {52});
    expect(find.byKey(const Key('mp-52')), findsNothing); // moved to the Shortlist tab
  });

  test('appVersion matches pubspec.yaml', () {
    final m = RegExp(
      r'^version: (\d+\.\d+\.\d+)\+',
      multiLine: true,
    ).firstMatch(File('pubspec.yaml').readAsStringSync());
    expect(appVersion, m!.group(1));
    expect(isNewerVersion('3.10.0', '3.9.9'), isTrue);
    expect(isNewerVersion('3.3.2', '3.3.2'), isFalse);
    expect(isNewerVersion('3.3.1', '3.3.2'), isFalse);
  });

  testWidgets('Settings: Update button downloads the newer app through a short-lived link', (t) async {
    tall(t);
    final s = FakeServer()..latestApp = '99.0.0';
    final l = FakeLauncher();
    await t.pumpWidget(appWith(s, await signedIn(), l));
    await t.pumpAndSettle();
    await t.tap(find.text('Settings'));
    await t.pumpAndSettle();
    expect(find.text('Version & Updates'), findsOneWidget);
    expect(find.text('Installed version: $appVersion'), findsOneWidget);
    expect(find.text('New version 99.0.0 is available.'), findsOneWidget);
    await t.tap(find.byKey(const Key('app-update-button')));
    await t.pumpAndSettle();
    expect(l.opened.single, endsWith('/api/v1/app/apk/synthetic-token'));
    expect(l.opened.single, startsWith('https://'));
  });

  testWidgets('Settings: update section explains when no newer APK is published', (t) async {
    tall(t);
    final s = FakeServer()..latestApp = null;
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    await t.tap(find.text('Settings'));
    await t.pumpAndSettle();
    expect(find.text('Version & Updates'), findsOneWidget);
    expect(find.text('No newer APK has been published to the server yet.'), findsOneWidget);
    expect(find.byKey(const Key('app-update-check')), findsOneWidget);
  });

  testWidgets('Vehicle card displays the human-readable search source', (t) async {
    final car = Car(
      id: 99,
      name: 'Toyota RAV4 Hybrid',
      year: 2019,
      odometerKm: 60000,
      fuel: 'Hybrid',
      priceNzd: 28000,
      url: 'https://example.com/car/99',
      verifiedAt: '2026-12-04T00:00:00Z',
      source: 'dealer_a',
      sourceName: 'Example Motors',
    );
    await t.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: CarCard(car: car, onOpen: (_) {}),
        ),
      ),
    );
    expect(find.text('Search source: Example Motors'), findsOneWidget);
  });

  testWidgets('Vehicle card shows the price compared with similar cars, only when known', (t) async {
    Car car(int id, int? pct) => Car.fromJson({
      'id': id,
      'name': 'Toyota Aqua',
      'price_nzd': 18000,
      'url': 'https://example.com/car/$id',
      'market_pct': pct,
      'market_median_nzd': pct == null ? null : 20000,
      'market_count': pct == null ? 0 : 8,
    });
    await t.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: ListView(
            children: [
              for (final c in [car(1, -10), car(2, 7), car(3, 1), car(4, null)]) CarCard(car: c, onOpen: (_) {}),
            ],
          ),
        ),
      ),
    );
    expect(find.text('10% cheaper than market (8 similar cars, median NZD \$20,000)'), findsOneWidget);
    expect(find.text('7% dearer than market (8 similar cars, median NZD \$20,000)'), findsOneWidget);
    expect(find.text('About market price (8 similar cars, median NZD \$20,000)'), findsOneWidget);
    expect(find.byKey(const Key('market-4')), findsNothing);
  });

  testWidgets('Vehicle card shows the number of NZ owners only when the listing states it', (t) async {
    Car car(int id, int? owners) => Car.fromJson({
      'id': id,
      'name': 'Toyota Aqua',
      'price_nzd': 18000,
      'url': 'https://example.com/car/$id',
      'nz_owners': owners,
    });
    await t.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: ListView(
            children: [
              for (final c in [car(1, 2), car(2, 0), car(3, null)]) CarCard(car: c, onOpen: (_) {}),
            ],
          ),
        ),
      ),
    );
    expect(find.text('Owner: 2'), findsOneWidget);
    expect(find.text('Owner: 0'), findsOneWidget);
    expect(find.byKey(const Key('owners-3')), findsNothing);
  });

  test('Sort box orders by one key, nulls last, ties in the default order', () {
    Car car(int id, {int? pct, int? year, String? seen, int? price, int? km}) => Car.fromJson({
      'id': id,
      'name': 'Car $id',
      'url': 'https://example.com/$id',
      'market_pct': pct,
      'year': year,
      'first_seen_at': seen,
      'price_nzd': price,
      'odometer_km': km,
    });
    final l = [
      car(1, pct: 5, year: 2019, seen: '2026-12-01T00:00:00Z', price: 20000, km: 90000),
      car(2, pct: -12, year: 2022, seen: '2026-12-20T00:00:00Z', price: 25000, km: 30000),
      car(3, year: 2021, price: 15000),
      car(4, pct: -3, year: 2020, seen: '2026-12-10T00:00:00Z', km: 60000),
    ];
    List<int> ids(String m) => [for (final c in sortCars(l, m)) c.id];
    expect(ids('market'), [2, 4, 1, 3]);
    expect(ids('year'), [2, 3, 4, 1]);
    expect(ids('listed'), [2, 4, 1, 3]);
    expect(ids('price'), [3, 1, 2, 4]);
    expect(ids('km'), [2, 4, 1, 3]);
    expect(ids('default'), [2, 4, 1, 3]); // default: cheapest vs market first, then name
  });

  testWidgets('choosing a sort in the Sort box reorders the list', (t) async {
    addTearDown(() => carSortMode.value = 'default');
    final cars = [
      Car.fromJson({'id': 1, 'name': 'Alpha', 'url': 'https://example.com/1', 'price_nzd': 30000}),
      Car.fromJson({'id': 2, 'name': 'Bravo', 'url': 'https://example.com/2', 'price_nzd': 10000}),
    ];
    final ctl = TextEditingController();
    await t.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: StatefulBuilder(
            builder: (context, setState) => Column(
              children: [
                CarSearchField(controller: ctl, onChanged: (_) => setState(() {})),
                for (final c in sortCars(cars)) Text('row ${c.name}'),
              ],
            ),
          ),
        ),
      ),
    );
    double y(String n) => t.getTopLeft(find.text('row $n')).dy;
    expect(y('Alpha') < y('Bravo'), isTrue);
    await t.tap(find.byKey(const Key('car-search-sort')));
    await t.pumpAndSettle();
    await t.tap(find.text('Lowest price').last);
    await t.pumpAndSettle();
    expect(carSortMode.value, 'price');
    expect(y('Bravo') < y('Alpha'), isTrue);
  });

  testWidgets('Vehicle card shows the exterior colour, or that the listing does not state it', (t) async {
    Car car(int id, String? colour) => Car.fromJson({
      'id': id,
      'name': 'Toyota Aqua',
      'price_nzd': 18000,
      'url': 'https://example.com/car/$id',
      'colour': colour,
    });
    await t.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: ListView(
            children: [
              for (final c in [car(1, 'Pearl White'), car(2, null)]) CarCard(car: c, onOpen: (_) {}),
            ],
          ),
        ),
      ),
    );
    expect(find.text('Colour: Pearl White'), findsOneWidget);
    expect(find.text('Colour: not stated'), findsOneWidget);
  });

  testWidgets('temporarily unverifiable vehicle is labelled as still tracked, not sold', (t) async {
    final car = Car(
      id: 100,
      name: 'Toyota RAV4 Hybrid',
      year: 2019,
      odometerKm: 60000,
      fuel: 'Hybrid',
      priceNzd: 28000,
      url: 'https://example.com/car/100',
      verifiedAt: '2026-12-04T00:00:00Z',
      source: 'dealer_a',
      sourceName: 'Example Motors',
      status: 'temporarily_unavailable',
      statusReason: 'HTTP 503',
    );
    await t.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: CarCard(car: car, onOpen: (_) {}),
        ),
      ),
    );
    await expandAll(t);
    expect(find.byKey(const Key('tracking-status-100')), findsOneWidget);
    expect(find.text('Temporarily unverified — still tracked; not marked sold'), findsOneWidget);
    expect(find.text('Search source: Example Motors'), findsOneWidget);
  });

  testWidgets('Settings: no Update button when the app is current', (t) async {
    tall(t);
    final s = FakeServer()..latestApp = appVersion;
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    await t.tap(find.text('Settings'));
    await t.pumpAndSettle();
    expect(find.text('Version & Updates'), findsOneWidget);
    expect(find.text('You have the latest version.'), findsOneWidget);
    expect(find.byKey(const Key('app-update-button')), findsNothing);
    expect(find.byKey(const Key('app-update-check')), findsOneWidget);
  });

  testWidgets('web version: opens the main page at once (no login); settings keep only the language', (t) async {
    tall(t);
    webMode = true;
    addTearDown(() => webMode = false);
    final s = FakeServer()..publicWeb = true;
    s.cars.add({
      'id': 7,
      'name': 'Toyota C-HR Hybrid',
      'year': 2018,
      'odometer_km': 70000,
      'fuel': 'Hybrid',
      'price_nzd': 24990,
      'price_includes_orc': false,
      'url': null, // a Trade Me tracking link: hidden by the server from web visitors
      'verified_at': '2026-12-01T18:00:00Z',
    });
    final l = FakeLauncher();
    final store = MemoryTokenStore();
    await t.pumpWidget(appWith(s, store, l));
    await t.pumpAndSettle();
    expect(find.text('Smart Car Finder - Cars'), findsOneWidget);
    expect(find.byKey(const Key('code')), findsNothing);
    expect(find.text('Toyota RAV4 Hybrid X'), findsOneWidget);
    expect(find.byKey(const Key('missing-prices')), findsNothing);
    expect(s.requests.every((r) => r.headers['Authorization'] == null), isTrue);
    expect(store.data.containsKey(kTokenKey), isFalse);
    await expandAll(t);
    await t.ensureVisible(find.byKey(const Key('view-7')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('view-7')));
    await t.pumpAndSettle();
    expect(l.opened, isEmpty);
    expect(find.text('Trade Me alert links open only in the Android app.'), findsOneWidget);
    await t.tap(find.byKey(const Key('view-1')));
    await t.pumpAndSettle();
    expect(l.opened, ['https://synthetic.acf.test/car/1/x']);
    await t.tap(find.text('Settings'));
    await t.pumpAndSettle();
    expect(find.byKey(const Key('web-settings-note')), findsOneWidget);
    expect(find.byKey(const Key('price')), findsNothing);
    expect(find.byKey(const Key('language')), findsOneWidget);
    expect(s.requests.any((r) => r.url.path.endsWith('/settings')), isFalse);
    await t.tap(find.text('History'));
    await t.pumpAndSettle();
    expect(s.requests.any((r) => r.url.path.endsWith('/diagnostics')), isFalse);
    expect(find.text('Smart Car Finder - History'), findsOneWidget);
  });

  testWidgets('Shortlist: a ticked car moves to the Shortlist tab; Delete moves the selected cars back', (t) async {
    tall(t);
    final s = FakeServer();
    s.potential = [
      {
        'id': 9,
        'name': 'Kia Niro Hybrid',
        'year': 2020,
        'odometer_km': 50000,
        'fuel': 'Hybrid',
        'price_nzd': 26500,
        'url': 'https://synthetic.acf.test/car/9/x',
        'verified_at': '2026-12-01T18:00:00Z',
        'classification': 'potential',
      },
    ];
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    expect(find.text('1 confirmed · 0 My Car Search · 1 potential'), findsOneWidget);
    expect(tester(t, const Key('pick-1')).value, isFalse);
    // owner 2026-12-09: ticking asks first; "No" keeps the car where it is
    await t.tap(find.byKey(const Key('pick-1')));
    await t.pumpAndSettle();
    expect(find.text('Do you want to move this car to the Shortlist?'), findsOneWidget);
    await t.tap(find.byKey(const Key('pick-no')));
    await t.pumpAndSettle();
    expect(s.shortlisted, isEmpty);
    expect(tester(t, const Key('pick-1')).value, isFalse);
    expect(find.byKey(const Key('car-1')), findsOneWidget);
    await t.tap(find.byKey(const Key('pick-1')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('pick-yes')));
    await t.pumpAndSettle();
    expect(s.shortlisted, {1});
    expect(find.text('Moved to Shortlist'), findsOneWidget);
    expect(find.byKey(const Key('car-1')), findsNothing); // moved out of the results
    expect(find.text('0 confirmed · 0 My Car Search · 1 potential'), findsOneWidget);
    await t.tap(find.byKey(const Key('pick-9')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('pick-yes')));
    await t.pumpAndSettle();
    expect(s.shortlisted, {1, 9});
    expect(find.byKey(const Key('car-9')), findsNothing);
    await t.tap(find.byKey(const Key('tab-shortlist')));
    await t.pumpAndSettle();
    expect(find.text('Smart Car Finder - Shortlist'), findsOneWidget);
    expect(find.text('2 saved'), findsOneWidget);
    // owner 2026-12-09: no availability line (a car no longer advertised leaves the list)
    expect(find.textContaining('Still advertised'), findsNothing);
    expect(find.textContaining('checked 2026-12-07'), findsNothing);
    // sorted like the Cars tab (name A–Z) and narrowed by the search box
    final names = [
      for (final id in [1, 9]) t.getTopLeft(find.byKey(Key('sl-$id'))).dy,
    ];
    expect(names[0] > names[1], isTrue, reason: 'Kia Niro sorts before Toyota');
    await t.enterText(find.byKey(const Key('sl-search')), 'niro');
    await t.pumpAndSettle();
    expect(find.byKey(const Key('sl-1')), findsNothing);
    expect(find.byKey(const Key('sl-9')), findsOneWidget);
    await t.enterText(find.byKey(const Key('sl-search')), 'zzz');
    await t.pumpAndSettle();
    expect(find.byKey(const Key('sl-no-match')), findsOneWidget);
    await t.enterText(find.byKey(const Key('sl-search')), '');
    await t.pumpAndSettle();
    // Delete needs a selection; select car 1 and delete it: it goes back to the results
    expect(t.widget<FilledButton>(find.byKey(const Key('sl-delete'))).onPressed, isNull);
    await t.tap(find.byKey(const Key('sl-pick-1')));
    await t.pumpAndSettle();
    expect(find.text('1 selected'), findsOneWidget);
    await t.tap(find.byKey(const Key('sl-delete')));
    await t.pumpAndSettle();
    expect(s.shortlisted, {9});
    expect(find.text('1 car(s) moved back to the results'), findsOneWidget);
    expect(find.byKey(const Key('sl-1')), findsNothing);
    expect(find.text('1 saved'), findsOneWidget);
    // select all + Delete empties the shortlist
    await t.tap(find.byKey(const Key('sl-select-all')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('sl-delete')));
    await t.pumpAndSettle();
    expect(s.shortlisted, isEmpty);
    expect(find.byKey(const Key('sl-empty')), findsOneWidget);
    await t.tap(find.text('Cars'));
    await t.pumpAndSettle();
    expect(find.byKey(const Key('car-1')), findsOneWidget); // back in its place
    expect(find.byKey(const Key('car-9')), findsOneWidget);
    expect(find.text('1 confirmed · 0 My Car Search · 1 potential'), findsOneWidget);
  });

  testWidgets('Bottom tab labels fit on one line on a phone (EN and VI, large system text)', (t) async {
    t.view.physicalSize = const Size(360, 780);
    t.view.devicePixelRatio = 1;
    addTearDown(t.view.reset);
    t.platformDispatcher.textScaleFactorTestValue = 1.4; // a phone with large system text
    addTearDown(t.platformDispatcher.clearTextScaleFactorTestValue);
    for (final lang in ['en', 'vi']) {
      L.lang = lang;
      final s = FakeServer();
      await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
      await t.pumpAndSettle();
      final bar = find.byType(NavigationBar);
      final labels = find.descendant(of: bar, matching: find.byType(Text));
      expect(labels, findsWidgets);
      for (final e in labels.evaluate()) {
        final r = e.renderObject! as RenderParagraph;
        // the test font is wider than Roboto, so check the guarantee: one line, no wrapping, fixed small size
        expect(r.text.toPlainText().contains(' '), isFalse, reason: '"${r.text.toPlainText()}" may wrap at a space');
        expect(r.textScaler, TextScaler.noScaling);
        expect(r.text.style?.fontSize, 10.5);
      }
    }
    L.lang = 'en';
  });

  testWidgets('My Search Exclude: Add hides a car name everywhere; tick + Remove shows it again', (t) async {
    tall(t);
    final s = FakeServer();
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    expect(find.byKey(const Key('car-1')), findsOneWidget); // Toyota RAV4 Hybrid X
    await t.tap(find.byKey(const Key('tab-mysearch')));
    await t.pumpAndSettle();
    expect(find.byKey(const Key('ex-card')), findsOneWidget);
    expect(find.byKey(const Key('ex-remove')), findsNothing); // no list yet
    for (final n in ['Mazda MX-30', 'Mitsubishi Eclipse Cross', 'toyota rav-4']) {
      await t.enterText(find.byKey(const Key('ex-input')), n);
      await t.tap(find.byKey(const Key('ex-add')));
      await t.pumpAndSettle();
    }
    expect(s.excluded, ['Mazda MX-30', 'Mitsubishi Eclipse Cross', 'toyota rav-4']);
    expect(t.widget<TextField>(find.byKey(const Key('ex-input'))).controller!.text, isEmpty);
    expect(find.text('toyota rav-4'), findsOneWidget);
    expect(find.text('1 car(s) hidden'), findsOneWidget);
    expect(find.text('0 car(s) hidden'), findsNWidgets(2));
    await t.tap(find.text('Cars'));
    await t.pumpAndSettle();
    expect(find.byKey(const Key('car-1')), findsNothing); // hidden in the Cars tab at once
    await t.tap(find.byKey(const Key('tab-mysearch')));
    await t.pumpAndSettle();
    // Remove needs a ticked name
    expect(t.widget<OutlinedButton>(find.byKey(const Key('ex-remove'))).onPressed, isNull);
    await t.tap(find.byKey(const Key('ex-toyota rav-4')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('ex-remove')));
    await t.pumpAndSettle();
    expect(s.excluded, ['Mazda MX-30', 'Mitsubishi Eclipse Cross']);
    expect(find.text('toyota rav-4'), findsNothing);
    await t.tap(find.text('Cars'));
    await t.pumpAndSettle();
    expect(find.byKey(const Key('car-1')), findsOneWidget); // shown again
  });

  testWidgets('Listing limit: number box between the filter and the search box; default 30; saved on the server', (
    t,
  ) async {
    tall(t);
    final s = FakeServer();
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    final box = find.byKey(const Key('age-days'));
    expect(box, findsOneWidget);
    expect(t.widget<TextField>(box).controller!.text, '30');
    expect(find.text('Listing limit: '), findsOneWidget);
    expect(find.text('days'), findsOneWidget);
    // placed below the filter and above "Search the list"
    final y = t.getTopLeft(box).dy;
    expect(y, greaterThan(t.getTopLeft(find.byKey(const Key('filters'))).dy));
    expect(y, lessThan(t.getTopLeft(find.byKey(const Key('car-search'))).dy));
    final carsBefore = s.requests.where((r) => r.url.path.endsWith('/cars')).length;
    await t.enterText(box, '0');
    await t.testTextInput.receiveAction(TextInputAction.done);
    await t.pumpAndSettle();
    expect(find.text('1 to 3650 days'), findsOneWidget); // refused locally
    expect(s.listingDays, 30);
    await t.enterText(box, '14');
    await t.testTextInput.receiveAction(TextInputAction.done);
    await t.pumpAndSettle();
    expect(s.listingDays, 14);
    expect(find.textContaining('more than 14 days ago are hidden (2 now)'), findsOneWidget);
    expect(s.requests.where((r) => r.url.path.endsWith('/cars')).length, greaterThan(carsBefore)); // lists reload
  });

  testWidgets('Shortlist: Add car stores a car typed in by the owner; its name opens the link; Delete asks first', (
    t,
  ) async {
    tall(t);
    final s = FakeServer();
    final launcher = FakeLauncher();
    await t.pumpWidget(appWith(s, await signedIn(), launcher));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('tab-shortlist')));
    await t.pumpAndSettle();
    expect(find.text('Added by you (0)'), findsOneWidget);
    await t.tap(find.byKey(const Key('add-car')));
    await t.pumpAndSettle();
    await t.enterText(find.byKey(const Key('add-url')), 'not a link');
    await t.tap(find.byKey(const Key('add-save')));
    await t.pumpAndSettle();
    expect(find.text('Paste a link starting with https://'), findsOneWidget);
    expect(s.imports, isEmpty);
    await t.enterText(find.byKey(const Key('add-url')), 'https://www.facebook.com/marketplace/item/123456');
    await t.enterText(find.byKey(const Key('add-title')), 'Toyota Prius Hybrid');
    await t.enterText(find.byKey(const Key('add-year')), '2018');
    await t.enterText(find.byKey(const Key('add-km')), '85,000');
    await t.enterText(find.byKey(const Key('add-price')), '\$19,500');
    await t.tap(find.byKey(const Key('add-save')));
    await t.pumpAndSettle();
    expect(s.imports.single['details'], {
      'title': 'Toyota Prius Hybrid',
      'year': 2018,
      'odometer_km': 85000,
      'price_nzd': 19500,
    });
    expect(find.text('Added by you (1)'), findsOneWidget);
    expect(find.text('Toyota Prius Hybrid'), findsOneWidget);
    expect(find.text('Source: facebook.com'), findsOneWidget);
    expect(find.text('Entered by you, not checked'), findsOneWidget);
    await t.tap(find.byKey(const Key('added-open-1')));
    await t.pumpAndSettle();
    expect(launcher.opened, ['https://www.facebook.com/marketplace/item/123456']);
    await t.tap(find.byKey(const Key('added-del-1')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('added-del-no')));
    await t.pumpAndSettle();
    expect(s.imports, hasLength(1));
    await t.tap(find.byKey(const Key('added-del-1')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('added-del-yes')));
    await t.pumpAndSettle();
    expect(s.imports, isEmpty);
    expect(find.text('Added by you (0)'), findsOneWidget);
  });

  testWidgets('web version: the Shortlist has no Add car (an admin function of the phone)', (t) async {
    webMode = true;
    addTearDown(() => webMode = false);
    final s = FakeServer()..publicWeb = true;
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('tab-shortlist')));
    await t.pumpAndSettle();
    expect(find.byKey(const Key('sl-empty')), findsOneWidget);
    expect(find.byKey(const Key('add-car')), findsNothing);
  });

  testWidgets('Shortlist: empty state explains how to add cars', (t) async {
    final s = FakeServer();
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('tab-shortlist')));
    await t.pumpAndSettle();
    expect(find.byKey(const Key('sl-empty')), findsOneWidget);
  });

  testWidgets('cars first seen in the latest daily search have a light-blue title only', (t) async {
    tall(t);
    final s = FakeServer();
    s.potential = [
      {
        'id': 10, // cheaper and seen before: the server lists it first, the app moves the new car above it
        'name': 'Honda Jazz Hybrid',
        'year': 2019,
        'odometer_km': 60000,
        'fuel': 'Hybrid',
        'price_nzd': 21000,
        'url': 'https://synthetic.acf.test/car/10/x',
        'verified_at': '2026-12-01T18:00:00Z',
        'classification': 'potential',
      },
      {
        'id': 9,
        'name': 'Kia Niro Hybrid',
        'year': 2020,
        'odometer_km': 50000,
        'fuel': 'Hybrid',
        'price_nzd': 26500,
        'url': 'https://synthetic.acf.test/car/9/x',
        'verified_at': '2026-12-01T18:00:00Z',
        'classification': 'potential',
        'is_new': true,
      },
    ];
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    expect(find.byKey(const Key('new-9')), findsOneWidget);
    expect(find.byKey(const Key('new-1')), findsNothing); // seen before: normal colour
    expect(find.text('NEW'), findsNothing);
    expect(find.text('1 new in the latest daily search (light-blue title)'), findsOneWidget);
    expect(t.widget<Card>(find.byKey(const Key('new-9'))).color, isNull); // normal card background
    expect(t.widget<Text>(find.text('Kia Niro Hybrid')).style?.color, Colors.lightBlue);
    expect(t.widget<Text>(find.text('Toyota RAV4 Hybrid X')).style?.color, isNull);
    // new cars first (owner 2026-12-07)
    expect(t.getTopLeft(find.text('Kia Niro Hybrid')).dy, lessThan(t.getTopLeft(find.text('Honda Jazz Hybrid')).dy));
    expect(sortCars([Car.fromJson(s.potential[0]), Car.fromJson(s.potential[1])]).map((c) => c.id), [9, 10]);
  });

  test('sort: new, cheapest vs market (none last), name A-Z, newest year, lowest price', () {
    Car c(int id, String name, int year, int price, {int? pct, bool isNew = false}) => Car.fromJson({
      'id': id,
      'name': name,
      'year': year,
      'price_nzd': price,
      'url': 'https://synthetic.acf.test/car/$id/x',
      'classification': 'potential',
      'is_new': isNew,
      'market_pct': pct,
    });
    final l = [
      c(1, 'Toyota Aqua', 2019, 15000),
      c(2, 'Kia Niro', 2020, 25000, pct: 5),
      c(3, 'Toyota Prius', 2018, 20000, pct: -12),
      c(4, 'Honda Vezel', 2019, 22000, pct: -12),
      c(5, 'Lexus UX', 2019, 30000, pct: 8, isNew: true),
      c(6, 'Honda Jazz', 2018, 14000),
      c(7, 'Toyota Prius', 2018, 19000, pct: 0),
    ];
    expect(sortCars(l).map((x) => x.id), [5, 4, 3, 7, 2, 6, 1]);
  });

  testWidgets('cars are sorted new, make A-Z, newest year, lowest price; the search box narrows the list', (t) async {
    tall(t);
    Map<String, dynamic> car(int id, String name, int year, int price, {bool isNew = false}) => {
      'id': id,
      'name': name,
      'year': year,
      'odometer_km': 50000,
      'fuel': 'Hybrid',
      'price_nzd': price,
      'url': 'https://synthetic.acf.test/car/$id/x',
      'verified_at': '2026-12-01T18:00:00Z',
      'classification': 'potential',
      'is_new': isNew,
    };
    final s = FakeServer();
    s.potential = [
      car(21, 'Toyota C-HR Hybrid', 2019, 21000),
      car(22, 'Kia Niro Hybrid', 2019, 26000),
      car(23, 'Kia Niro Hybrid', 2021, 29000),
      car(24, 'Kia Niro Hybrid', 2021, 27000),
      car(25, 'Toyota Prius', 2018, 22000, isNew: true),
    ];
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    double y(int id) => t.getTopLeft(find.byKey(Key('car-$id'))).dy;
    final order = [25, 24, 23, 22, 21]..sort((a, b) => y(a).compareTo(y(b)));
    expect(order, [25, 24, 23, 22, 21]);
    await t.enterText(find.byKey(const Key('car-search')), 'niro 2021');
    await t.pumpAndSettle();
    expect(find.byKey(const Key('car-23')), findsOneWidget);
    expect(find.byKey(const Key('car-24')), findsOneWidget);
    expect(find.byKey(const Key('car-22')), findsNothing);
    expect(find.byKey(const Key('car-25')), findsNothing);
    await t.enterText(find.byKey(const Key('car-search')), 'zzz');
    await t.pumpAndSettle();
    expect(find.textContaining('No car in the list matches "zzz"'), findsOneWidget);
    await t.tap(find.byKey(const Key('car-search-clear')));
    await t.pumpAndSettle();
    expect(find.byKey(const Key('car-21')), findsOneWidget);
  });

  testWidgets('Defaults puts back the system defaults and applies them at once', (t) async {
    tall(t);
    final s = FakeServer();
    s.filters['km_to'] = 150000; // changed by a user
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('filters')));
    await t.pumpAndSettle();
    expect(t.widget<Text>(find.byKey(const Key('f-km-to-value'))).data, '150');
    await t.ensureVisible(find.byKey(const Key('f-defaults')));
    await t.tap(find.byKey(const Key('f-defaults')));
    await t.pump();
    await t.pump(const Duration(milliseconds: 50));
    final put = s.requests.lastWhere((r) => r.method == 'PUT' && r.url.path.endsWith('/filters'));
    final f = (jsonDecode(put.body) as Map)['filters'] as Map;
    expect(f['km_to'], 100000); // the fake server's defaults
    expect(f['bodies'], ['hatchback', 'station_wagon', 'suv']);
    s.jobStatus = 'succeeded';
    await t.pump(const Duration(seconds: 3));
    await t.pumpAndSettle();
  });

  testWidgets('Filter colour: Include/Exclude with 7 basic colours; Include has Any; sent with Update', (t) async {
    tall(t);
    final s = FakeServer();
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('filters')));
    await t.pumpAndSettle();
    await t.ensureVisible(find.byKey(const Key('f-colour')));
    await t.pumpAndSettle();
    // default: Exclude black and blue (the long-standing rule)
    expect(find.text('Hide these colours'), findsOneWidget);
    expect(find.text('Black, Blue'), findsOneWidget);
    // Include: "Any" appears; ticking Blue alone means only blue cars (all shades)
    await t.tap(find.text('Include'));
    await t.pumpAndSettle();
    expect(find.text('Show only these colours'), findsOneWidget);
    await t.tap(find.byKey(const Key('f-colour')));
    await t.pumpAndSettle();
    expect(find.byKey(const Key('opt-any')), findsOneWidget);
    expect(find.byType(CheckboxListTile), findsNWidgets(8)); // Any + 7 colours
    await t.tap(find.byKey(const Key('opt-black'))); // untick black, blue stays
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('multi-ok')));
    await t.pumpAndSettle();
    expect(find.text('Blue'), findsOneWidget);
    // ticking Any keeps only Any
    await t.tap(find.byKey(const Key('f-colour')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('opt-any')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('multi-ok')));
    await t.pumpAndSettle();
    expect(find.text('Any (every colour)'), findsOneWidget);
    // back to Blue only and Update: the server gets include + [blue]
    await t.tap(find.byKey(const Key('f-colour')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('opt-blue')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('multi-ok')));
    await t.pumpAndSettle();
    expect(find.text('Blue'), findsOneWidget);
    await t.ensureVisible(find.byKey(const Key('f-update')));
    await t.tap(find.byKey(const Key('f-update')));
    await t.pump();
    await t.pump(const Duration(milliseconds: 50));
    expect(s.filters['colour_mode'], 'include');
    expect(s.filters['colours'], ['blue']);
    s.jobStatus = 'succeeded';
    await t.pump(const Duration(seconds: 3));
    await t.pumpAndSettle();
  });

  testWidgets('text in the app can be selected and copied', (t) async {
    tall(t);
    final s = FakeServer();
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    expect(find.byType(SelectionArea), findsOneWidget);
    expect(find.descendant(of: find.byType(SelectionArea), matching: find.text('Toyota RAV4 Hybrid X')), findsWidgets);
  });

  testWidgets('Shortlist says it is re-checked with the daily search', (t) async {
    final s = FakeServer();
    await t.pumpWidget(appWith(s, await signedIn(), FakeLauncher()));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('tab-shortlist')));
    await t.pumpAndSettle();
    expect(
      find.textContaining(
        'Each daily search re-checks these cars; one no longer advertised leaves the list '
        '(last: 2026-12-07 08:00 NZDT) · next: 2026-12-08 08:00 NZDT',
      ),
      findsOneWidget,
    );
  });
}

Checkbox tester(WidgetTester t, Key k) => t.widget<Checkbox>(find.byKey(k).first);

/// Owner 2026-12-09: car cards are compact; the "+" shows the details (status, score, open items).
Future<void> expandAll(WidgetTester t) async {
  final keys = [
    for (final e
        in find
            .byWidgetPredicate(
              (w) => w.key is ValueKey<String> && (w.key! as ValueKey<String>).value.startsWith('more-'),
            )
            .evaluate())
      e.widget.key!,
  ];
  for (final k in keys) {
    await t.ensureVisible(find.byKey(k));
    await t.pumpAndSettle();
    await t.tap(find.byKey(k));
    await t.pumpAndSettle();
  }
}
