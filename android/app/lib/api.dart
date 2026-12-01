import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;

/// Thrown for any API problem; [message] is safe to show to the user.
class ApiException implements Exception {
  ApiException(this.message, {this.status});
  final String message;
  final int? status;
  bool get unauthorized => status == 401;
  @override
  String toString() => message;
}

class Car {
  Car({
    required this.id,
    required this.name,
    required this.year,
    required this.odometerKm,
    required this.fuel,
    required this.priceNzd,
    required this.url,
    required this.verifiedAt,
    this.priceIncludesOrc = true,
    this.classification = 'confirmed',
    this.uncertainties = const [],
  });
  final int id;
  final String name;
  final int? year;
  final int? odometerKm;
  final String? fuel;
  final int? priceNzd;
  final String url;
  final String? verifiedAt;
  final bool priceIncludesOrc;
  final String classification;
  final List<String> uncertainties;

  factory Car.fromJson(Map<String, dynamic> j) => Car(
    id: j['id'] as int,
    name: (j['name'] ?? '') as String,
    year: j['year'] as int?,
    odometerKm: j['odometer_km'] as int?,
    fuel: j['fuel'] as String?,
    priceNzd: j['price_nzd'] as int?,
    url: j['url'] as String,
    verifiedAt: j['verified_at'] as String?,
    priceIncludesOrc: (j['price_includes_orc'] ?? true) as bool,
    classification: (j['classification'] ?? 'confirmed') as String,
    uncertainties: ((j['uncertainties'] ?? []) as List).cast<String>(),
  );
}

class RefreshJob {
  RefreshJob(this.jobId, this.status, this.progress, this.error);
  final String jobId;
  final String status;
  final String? progress;
  final String? error;
  bool get finished => status != 'queued' && status != 'running';
  factory RefreshJob.fromJson(Map<String, dynamic> j) =>
      RefreshJob(j['job_id'] as String, j['status'] as String, j['progress'] as String?, j['error'] as String?);
}

class CarsResponse {
  CarsResponse(
    this.cars,
    this.lastSuccessLocal,
    this.nextUpdateLocal,
    this.lastRunStatus,
    this.lastRunError,
    this.refresh,
    this.autoEnabled, [
    this.potential = const [],
    this.potentialTotal = 0,
    this.lastFullSearchLocal,
  ]);
  final List<Car> cars; // confirmed matches
  final List<Car> potential; // the closest potential matches (not fully verified)
  final int potentialTotal; // all potential matches on the server (only the closest are sent)
  final String? lastFullSearchLocal; // last full search of every listing (daily); quick checks don't change it
  final String? lastSuccessLocal;
  final String? nextUpdateLocal;
  final String? lastRunStatus;
  final String? lastRunError;
  final RefreshJob? refresh;
  final bool autoEnabled;

  factory CarsResponse.fromJson(Map<String, dynamic> j) {
    final sched = (j['schedule'] ?? {}) as Map<String, dynamic>;
    return CarsResponse(
      ((j['cars'] ?? []) as List).map((e) => Car.fromJson(e as Map<String, dynamic>)).toList(),
      j['last_successful_update_local'] as String?,
      sched['next_delivery_local'] as String?,
      j['last_run_status'] as String?,
      j['last_run_error'] as String?,
      j['refresh'] == null ? null : RefreshJob.fromJson(j['refresh'] as Map<String, dynamic>),
      (sched['enabled'] ?? false) as bool,
      ((j['potential'] ?? []) as List).map((e) => Car.fromJson(e as Map<String, dynamic>)).toList(),
      (j['potential_total'] ?? (j['potential'] ?? []).length) as int,
      j['last_full_search_local'] as String?,
    );
  }
}

class AppSettings {
  AppSettings({
    required this.maxPriceNzd,
    required this.deliveryTime,
    required this.autoEnabled,
    required this.recipients,
    this.nextUpdateLocal,
    this.emailSenderConfigured = true,
  });
  int maxPriceNzd;
  String deliveryTime; // HH:MM, Pacific/Auckland
  bool autoEnabled;
  List<String> recipients;
  String? nextUpdateLocal;
  bool emailSenderConfigured;

  factory AppSettings.fromJson(Map<String, dynamic> j) => AppSettings(
    maxPriceNzd: j['max_price_nzd'] as int,
    deliveryTime: j['delivery_time'] as String,
    autoEnabled: j['auto_enabled'] as bool,
    recipients: ((j['recipients'] ?? []) as List).cast<String>(),
    nextUpdateLocal: ((j['schedule'] ?? {}) as Map)['next_delivery_local'] as String?,
    emailSenderConfigured: (j['email_sender_configured'] ?? true) as bool,
  );

  Map<String, dynamic> toJson() => {
    'max_price_nzd': maxPriceNzd,
    'delivery_time': deliveryTime,
    'auto_enabled': autoEnabled,
    'recipients': recipients,
  };
}

/// Facts for the About tab (/about): current criteria and data sources with live status.
class AboutSource {
  AboutSource(this.id, this.name, this.baseUrl, this.availability, this.lastSuccessAt, this.lastListingCount);
  final String id;
  final String name;
  final String baseUrl;
  final String availability; // working | unavailable | requires_authorization | requires_payment
  final String? lastSuccessAt;
  final int? lastListingCount;
  bool get working => availability == 'working';
  factory AboutSource.fromJson(Map<String, dynamic> j) => AboutSource(
    (j['id'] ?? '') as String,
    (j['name'] ?? '') as String,
    (j['base_url'] ?? '') as String,
    (j['availability'] ?? '') as String,
    j['last_success_at'] as String?,
    j['last_listing_count'] as int?,
  );
}

class AboutInfo {
  AboutInfo(
    this.minYear,
    this.maxPriceNzd,
    this.verifiedWithinHours,
    this.potentialShown,
    this.emailOnlyWhenConfirmed,
    this.deliveryTime,
    this.sources,
  );
  final int minYear;
  final int? maxPriceNzd;
  final double verifiedWithinHours;
  final int potentialShown;
  final bool emailOnlyWhenConfirmed;
  final String? deliveryTime;
  final List<AboutSource> sources;
  factory AboutInfo.fromJson(Map<String, dynamic> j) {
    final c = (j['criteria'] ?? {}) as Map<String, dynamic>;
    return AboutInfo(
      (c['min_year'] ?? 2016) as int,
      c['max_drive_away_price_nzd'] as int?,
      ((c['verified_within_hours'] ?? 26) as num).toDouble(),
      (c['potential_shown'] ?? 2) as int,
      (c['email_only_when_confirmed'] ?? true) as bool,
      c['delivery_time_local'] as String?,
      ((j['sources'] ?? []) as List).map((e) => AboutSource.fromJson(e as Map<String, dynamic>)).toList(),
    );
  }
}

class HistoryRun {
  HistoryRun(this.json);
  final Map<String, dynamic> json;
  String get startedLocal => (json['started_local'] ?? '') as String;
  String get kind => (json['kind'] ?? '') as String;
  String get status => (json['status'] ?? '') as String;
  int get collected => (json['listings_collected'] ?? 0) as int;
  int get matches => (json['confirmed_matches'] ?? 0) as int;
  int get potential => (json['potential_matches'] ?? 0) as int;
  int get removed => (json['removed_listings'] ?? 0) as int;
  String? get emailStatus => json['email_status'] as String?;
  String? get error => json['error'] as String?;
}

/// Thin REST client for the backend's /api/v1. HTTPS only.
class ApiClient {
  ApiClient(String baseUrl, {this.token, http.Client? client, this.timeout = const Duration(seconds: 20)})
    : baseUrl = normaliseBaseUrl(baseUrl),
      _http = client ?? http.Client();

  final String baseUrl;
  String? token;
  final http.Client _http;
  final Duration timeout;

  static String normaliseBaseUrl(String raw) {
    var u = raw.trim();
    while (u.endsWith('/')) {
      u = u.substring(0, u.length - 1);
    }
    final parsed = Uri.tryParse(u);
    if (parsed == null || parsed.scheme != 'https' || parsed.host.isEmpty || parsed.userInfo.isNotEmpty) {
      throw ApiException('Server address must start with https://');
    }
    return u;
  }

  Map<String, String> get _headers => {
    'Accept': 'application/json',
    'Content-Type': 'application/json',
    if (token != null) 'Authorization': 'Bearer $token',
  };

  Future<dynamic> _send(String method, String path, [Object? body]) async {
    final uri = Uri.parse('$baseUrl/api/v1$path');
    http.Response r;
    try {
      final req = http.Request(method, uri)..headers.addAll(_headers);
      if (body != null) req.body = jsonEncode(body);
      r = await http.Response.fromStream(await _http.send(req).timeout(timeout));
    } on TimeoutException {
      throw ApiException('The server did not respond. Check your connection and try again.');
    } catch (_) {
      throw ApiException('Cannot reach the server. You may be offline.');
    }
    dynamic data;
    try {
      data = r.body.isEmpty ? null : jsonDecode(r.body);
    } catch (_) {
      data = null;
    }
    if (r.statusCode >= 200 && r.statusCode < 300) return data;
    final detail = data is Map && data['detail'] != null ? _detail(data['detail']) : 'HTTP ${r.statusCode}';
    if (r.statusCode == 401) throw ApiException('Your device is not signed in.', status: 401);
    if (r.statusCode == 429) throw ApiException('Too many requests. Please try again later.', status: 429);
    throw ApiException(detail, status: r.statusCode);
  }

  static String _detail(dynamic d) {
    if (d is String) return d;
    if (d is List && d.isNotEmpty && d.first is Map) {
      final m = d.first as Map;
      final msg = (m['msg'] ?? 'Invalid input').toString();
      return msg.replaceFirst('Value error, ', '');
    }
    return 'Request failed';
  }

  Future<String> enroll(String code, String deviceName) async {
    final d = await _send('POST', '/auth/enroll', {'code': code, 'device_name': deviceName});
    return (d as Map)['token'] as String;
  }

  Future<CarsResponse> cars() async => CarsResponse.fromJson((await _send('GET', '/cars')) as Map<String, dynamic>);
  Future<AppSettings> settings() async =>
      AppSettings.fromJson((await _send('GET', '/settings')) as Map<String, dynamic>);
  Future<AppSettings> saveSettings(AppSettings s) async =>
      AppSettings.fromJson((await _send('PUT', '/settings', s.toJson())) as Map<String, dynamic>);
  Future<RefreshJob> refresh() async => RefreshJob.fromJson((await _send('POST', '/refresh')) as Map<String, dynamic>);
  Future<RefreshJob> refreshStatus(String id) async =>
      RefreshJob.fromJson((await _send('GET', '/refresh/$id')) as Map<String, dynamic>);
  Future<AboutInfo> about() async => AboutInfo.fromJson((await _send('GET', '/about')) as Map<String, dynamic>);
  Future<List<HistoryRun>> history() async {
    final d = (await _send('GET', '/history?limit=30')) as Map<String, dynamic>;
    return ((d['runs'] ?? []) as List).map((e) => HistoryRun(e as Map<String, dynamic>)).toList();
  }
}

// ---- validation & formatting shared by UI and tests ------------------------------------------
final _emailRx = RegExp(
  r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$",
);

String? validateEmail(String v) {
  final s = v.trim();
  if (s.isEmpty) return 'Enter an email address';
  if (s.length > 254 || !_emailRx.hasMatch(s) || s.contains('..')) return 'Invalid email address';
  return null;
}

String? validatePrice(String v) {
  final s = v.trim();
  if (s.isEmpty) return 'Enter a maximum price';
  if (!RegExp(r'^\d+$').hasMatch(s)) return 'Positive whole numbers only';
  final n = int.parse(s);
  if (n < 1000) return 'Minimum is 1000';
  if (n > 1000000) return 'Maximum is 1000000';
  return null;
}

/// Returns an error for duplicate emails (case-insensitive), else null.
String? duplicateEmail(List<String> emails) {
  final seen = <String>{};
  for (final e in emails) {
    final k = e.trim().toLowerCase();
    if (!seen.add(k)) return 'Duplicate email address: ${e.trim()}';
  }
  return null;
}

String formatThousands(int v) {
  final s = v.toString();
  final b = StringBuffer();
  for (var i = 0; i < s.length; i++) {
    if (i > 0 && (s.length - i) % 3 == 0) b.write(',');
    b.write(s[i]);
  }
  return b.toString();
}

String formatNzd(int? v) => v == null ? 'Price unknown' : 'NZD \$${formatThousands(v)}';
String formatCarPrice(Car c) => c.priceIncludesOrc
    ? '${formatNzd(c.priceNzd)} (incl. on-road costs)'
    : '${formatNzd(c.priceNzd)} + on-road costs (unknown)';

String formatKm(int? v) => v == null ? 'Odometer unknown' : '${formatThousands(v)} km';

bool isSafeListingUrl(String url) {
  final u = Uri.tryParse(url);
  return u != null && u.scheme == 'https' && u.host.isNotEmpty;
}
