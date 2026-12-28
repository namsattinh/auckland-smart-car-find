import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;

import 'added_cars.dart';
import 'l10n.dart';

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
    this.priceIncludesOrc = false,
    this.orcNzd,
    this.orcKnown = false,
    this.classification = 'confirmed',
    this.uncertainties = const [],
    this.score,
    this.completeness,
    this.powertrain,
    this.source,
    this.sourceName,
    this.matchedSearches = const [],
    this.status,
    this.statusReason,
    this.shortlisted = false,
    this.availability,
    this.lastCheckedLocal,
    this.isNew = false,
    this.marketPct,
    this.marketMedianNzd,
    this.marketCount = 0,
    this.nzOwners,
    this.colour,
    this.firstSeenAt,
  });
  final int id;
  final String name;
  final int? year;
  final int? odometerKm;
  final String? fuel;
  final int? priceNzd; // advertised price (on-road costs never added or subtracted)
  final String url;
  final String? verifiedAt;
  final bool priceIncludesOrc;
  final int? orcNzd;
  final bool orcKnown;
  final String classification;
  final List<String> uncertainties;
  final double? score; // 0..100 fit score (rubric); null when not scored
  final double? completeness; // 0..100: share of the score rubric backed by evidence
  final String? powertrain;
  final String? source;
  final String? sourceName;
  final List<String> matchedSearches;
  final String? status;
  final String? statusReason;
  final bool shortlisted; // ticked into the Shortlist tab (server-side, shared by web and app)
  final String? availability; // Shortlist only: active | gone | unverified
  final String? lastCheckedLocal;
  final bool isNew; // first seen in the latest daily search: shown in blue
  // owner 2026-12-11: % above (+) or below (-) the median advertised price of similar cars held on the server;
  // null when fewer than 3 similar cars (never guessed)
  final int? marketPct;
  final int? marketMedianNzd;
  final int marketCount;
  // number of NZ owners when the listing states it (owner 2026-12-12); null = not stated
  final int? nzOwners;
  final String? colour;
  final String? firstSeenAt; // when the server first found the car (UTC ISO), the "date listed" sort

  factory Car.fromJson(Map<String, dynamic> j) => Car(
    id: j['id'] as int,
    name: (j['name'] ?? '') as String,
    year: j['year'] as int?,
    odometerKm: j['odometer_km'] as int?,
    fuel: j['fuel'] as String?,
    priceNzd: j['price_nzd'] as int?,
    url: (j['url'] ?? '') as String, // empty: a Trade Me tracking link, kept private from the web version
    verifiedAt: j['verified_at'] as String?,
    priceIncludesOrc: (j['price_includes_orc'] ?? false) as bool,
    orcNzd: j['orc_nzd'] as int?,
    orcKnown: (j['orc_known'] ?? j['price_includes_orc'] ?? false) as bool,
    classification: (j['classification'] ?? 'confirmed') as String,
    uncertainties: ((j['uncertainties'] ?? []) as List).cast<String>(),
    score: (j['score'] as num?)?.toDouble(),
    completeness: (j['evidence_completeness'] as num?)?.toDouble(),
    powertrain: j['powertrain'] as String?,
    source: j['source'] as String?,
    sourceName: j['source_name'] as String?,
    matchedSearches: ((j['matched_searches'] ?? []) as List).cast<String>(),
    status: j['status'] as String?,
    statusReason: j['status_reason'] as String?,
    shortlisted: (j['shortlisted'] ?? false) as bool,
    availability: j['availability'] as String?,
    lastCheckedLocal: j['last_checked_local'] as String?,
    isNew: (j['is_new'] ?? false) as bool,
    marketPct: j['market_pct'] as int?,
    marketMedianNzd: j['market_median_nzd'] as int?,
    marketCount: (j['market_count'] ?? 0) as int,
    nzOwners: j['nz_owners'] as int?,
    colour: j['colour'] as String?,
    firstSeenAt: j['first_seen_at'] as String?,
  );

  /// Everything the card shows; used to skip rebuilding cards that did not change.
  String get signature =>
      '$id|$name|$year|$odometerKm|$fuel|$priceNzd|$priceIncludesOrc|$orcNzd|$classification|'
      '${uncertainties.join(',')}|$score|$completeness|${sourceName ?? source}|${matchedSearches.join(',')}|$status|$statusReason|$isNew|$marketPct|$marketCount|$nzOwners|$colour|$firstSeenAt';
}

/// Owner 2026-12-09: a car name on the My Search "Exclude" list; every car with that name is hidden everywhere.
class Exclusion {
  Exclusion(this.name, this.hidden);
  final String name;
  final int hidden; // currently advertised listings it hides

  static List<Exclusion> listFrom(Map<String, dynamic> j) => [
    for (final e in (j['exclusions'] ?? []) as List)
      Exclusion((e as Map)['name'] as String, (e['hidden'] as num?)?.toInt() ?? 0),
  ];
}

/// Owner 2026-12-09: "Listing limit: [30] days" — cars first seen longer ago are hidden from the lists and the e-mail.
class ListingLimit {
  ListingLimit(this.days, this.hidden, this.max);
  final int days;
  final int hidden; // currently advertised listings it hides
  final int max;
  factory ListingLimit.fromJson(Map<String, dynamic> j) => ListingLimit(
    (j['days'] as num?)?.toInt() ?? 30,
    (j['hidden'] as num?)?.toInt() ?? 0,
    (j['max'] as num?)?.toInt() ?? 3650,
  );
}

class ShortlistInfo {
  ShortlistInfo(this.items, this.nextCheckLocal, this.lastCheckLocal);
  final List<Car> items;
  final String? nextCheckLocal; // re-checked with the daily search only
  final String? lastCheckLocal;
  factory ShortlistInfo.fromJson(Map<String, dynamic> j) => ShortlistInfo(
    [for (final c in (j['items'] as List? ?? const [])) Car.fromJson(c as Map<String, dynamic>)],
    j['next_check_local'] as String?,
    j['last_check_local'] as String?,
  );
}

class SourceProgress {
  SourceProgress(this.id, this.name, this.status, this.done, this.total, this.error);
  final String id;
  final String name;
  final String status; // waiting | running | done | failed | skipped
  final int done;
  final int? total;
  final String? error;
}

/// Live detail of a running job (acf/jobs.py): elapsed, ETA (null while estimating), per-source progress.
class JobDetail {
  JobDetail(this.phase, this.elapsedS, this.etaS, this.done, this.total, this.percent, this.sources);
  final String phase;
  final double elapsedS;
  final double? etaS;
  final int done;
  final int? total;
  final double? percent;
  final List<SourceProgress> sources;
  static JobDetail? fromJson(Map<String, dynamic>? j) {
    if (j == null) return null;
    final src = (j['sources'] ?? <String, dynamic>{}) as Map<String, dynamic>;
    return JobDetail(
      (j['phase'] ?? '') as String,
      ((j['elapsed_s'] ?? 0) as num).toDouble(),
      (j['eta_s'] as num?)?.toDouble(),
      (j['done'] ?? 0) as int,
      j['total'] as int?,
      (j['percent'] as num?)?.toDouble(),
      [
        for (final e in src.entries)
          SourceProgress(
            e.key,
            ((e.value as Map)['name'] ?? e.key) as String,
            ((e.value as Map)['status'] ?? '') as String,
            ((e.value as Map)['done'] ?? 0) as int,
            (e.value as Map)['total'] as int?,
            (e.value as Map)['error'] as String?,
          ),
      ],
    );
  }
}

class RefreshJob {
  RefreshJob(this.jobId, this.status, this.progress, this.error, [this.detail, this.startedAt, this.finishedAt]);
  final String jobId;
  final String status;
  final String? progress;
  final String? error;
  final JobDetail? detail;
  final String? startedAt;
  final String? finishedAt;
  bool get finished => status != 'queued' && status != 'running';

  /// Total run time of a finished job (from the server's timestamps), else the live elapsed time.
  Duration? get duration {
    final a = startedAt == null ? null : DateTime.tryParse(startedAt!);
    final b = finishedAt == null ? null : DateTime.tryParse(finishedAt!);
    if (a != null && b != null) return b.difference(a);
    final d = detail;
    return d == null ? null : Duration(milliseconds: (d.elapsedS * 1000).round());
  }

  factory RefreshJob.fromJson(Map<String, dynamic> j) => RefreshJob(
    j['job_id'] as String,
    j['status'] as String,
    j['progress'] as String?,
    j['error'] as String?,
    JobDetail.fromJson(j['detail'] as Map<String, dynamic>?),
    j['started_at'] as String?,
    j['finished_at'] as String?,
  );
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
    this.mySearch = const [],
    int? confirmedTotal,
    this.unverified = const [],
    this.availabilityUnknown = const [],
  ]) : confirmedTotal = confirmedTotal ?? cars.length;
  final List<Car> cars; // every currently verified confirmed match; the list is not capped per day
  final int confirmedTotal;
  final List<Car> potential; // every currently verified potential match (not fully verified)
  final int potentialTotal;
  final List<Car> mySearch; // My Car Search Matches (separate list, no limit)
  final List<Car> unverified; // tracked listings awaiting a successful source check
  final List<Car> availabilityUnknown; // match every rule, availability not yet confirmed: labelled, never confirmed/potential
  final String? lastFullSearchLocal;
  final String? lastSuccessLocal;
  final String? nextUpdateLocal;
  final String? lastRunStatus;
  final String? lastRunError;
  final RefreshJob? refresh;
  final bool autoEnabled;

  static List<Car> _cars(dynamic l) => ((l ?? []) as List).map((e) => Car.fromJson(e as Map<String, dynamic>)).toList();

  factory CarsResponse.fromJson(Map<String, dynamic> j) {
    final sched = (j['schedule'] ?? <String, dynamic>{}) as Map<String, dynamic>;
    final cars = _cars(j['cars']);
    return CarsResponse(
      cars,
      j['last_successful_update_local'] as String?,
      sched['next_delivery_local'] as String?,
      j['last_run_status'] as String?,
      j['last_run_error'] as String?,
      j['refresh'] == null ? null : RefreshJob.fromJson(j['refresh'] as Map<String, dynamic>),
      (sched['enabled'] ?? false) as bool,
      _cars(j['potential']),
      (j['potential_total'] ?? (j['potential'] ?? []).length) as int,
      j['last_full_search_local'] as String?,
      _cars(j['my_search']),
      (j['confirmed_total'] ?? cars.length) as int,
      _cars(j['unverified']),
      _cars(j['availability_unknown']),
    );
  }
}

class AppSettings {
  AppSettings({
    this.maxPriceNzd,
    required this.deliveryTime,
    required this.autoEnabled,
    required this.recipients,
    this.nextUpdateLocal,
    this.emailSenderConfigured = true,
  });
  int? maxPriceNzd; // legacy: no longer shown (owner 2026-12-08, price range is in the Cars filter)
  String deliveryTime; // HH:MM, Pacific/Auckland
  bool autoEnabled;
  List<String> recipients;
  String? nextUpdateLocal;
  bool emailSenderConfigured;

  factory AppSettings.fromJson(Map<String, dynamic> j) => AppSettings(
    maxPriceNzd: j['max_price_nzd'] as int?,
    deliveryTime: j['delivery_time'] as String,
    autoEnabled: j['auto_enabled'] as bool,
    recipients: ((j['recipients'] ?? []) as List).cast<String>(),
    nextUpdateLocal: ((j['schedule'] ?? {}) as Map)['next_delivery_local'] as String?,
    emailSenderConfigured: (j['email_sender_configured'] ?? true) as bool,
  );

  Map<String, dynamic> toJson() => {
    if (maxPriceNzd != null) 'max_price_nzd': maxPriceNzd,
    'delivery_time': deliveryTime,
    'auto_enabled': autoEnabled,
    'recipients': recipients,
  };
}

// ---- owner filter (Cars tab) ----------------------------------------------------------------------
class Choice {
  const Choice(this.id, this.label);
  final String id;
  final String label;
  static List<Choice> list(dynamic l) =>
      ((l ?? []) as List).map((e) => Choice((e as Map)['id'].toString(), (e['label'] ?? e['id']).toString())).toList();
}

class OwnerFilters {
  OwnerFilters({
    required this.bodies,
    required this.seats,
    required this.yearFrom,
    required this.yearTo,
    required this.fuels,
    required this.options,
    required this.kmFrom,
    required this.kmTo,
    this.origins = const ['EU', 'JP', 'KR'],
    this.regions = const ['auckland'],
    this.engineMinL = '1.5',
    this.minSize = 'any',
    this.priceFrom = 0,
    this.priceTo,
    this.colourMode = 'exclude',
    List<String>? colours,
  }) : colours = colours ?? ['black', 'blue'];
  List<String> bodies;
  List<String> seats;
  int? yearFrom;
  int? yearTo;
  List<String> fuels;
  List<String> options;
  int? kmFrom; // km (the app shows thousands)
  int? kmTo;
  List<String> origins; // brand home region: AMERICAS | EU | JP | KR | CN
  List<String> regions; // owner 2026-12-28: auckland (default) | hamilton | waikato
  String? engineMinL; // single choice, e.g. "2.0" = 2.0 L or larger; null = Any
  int? priceFrom; // NZD advertised price (owner 2026-12-08)
  int? priceTo; // null = the maximum price in Settings
  String minSize; // no longer used by the server (size rule dropped 2026-12-07); kept for compatibility
  // exterior colour (owner 2026-12-09): 'include' = only these colours ('any' = all), 'exclude' = not these
  String colourMode;
  List<String> colours;

  factory OwnerFilters.fromJson(Map<String, dynamic> j) => OwnerFilters(
    bodies: ((j['bodies'] ?? []) as List).cast<String>().toList(),
    seats: ((j['seats'] ?? []) as List).cast<String>().toList(),
    yearFrom: j['year_from'] as int?,
    yearTo: j['year_to'] as int?,
    fuels: ((j['fuels'] ?? []) as List).cast<String>().toList(),
    options: ((j['options'] ?? []) as List).cast<String>().toList(),
    kmFrom: j['km_from'] as int?,
    kmTo: j['km_to'] as int?,
    origins: j.containsKey('origins') ? ((j['origins'] ?? []) as List).cast<String>().toList() : ['EU', 'JP', 'KR'],
    regions: j.containsKey('regions') ? ((j['regions'] ?? []) as List).cast<String>().toList() : ['auckland'],
    engineMinL: j.containsKey('engine_min_l') ? j['engine_min_l']?.toString() : '1.5',
    minSize: (j['min_size'] ?? 'any') as String,
    priceFrom: (j['price_from'] ?? 0) as int?,
    priceTo: j['price_to'] as int?,
    colourMode: (j['colour_mode'] ?? 'exclude') as String,
    colours: j.containsKey('colours') ? ((j['colours'] ?? []) as List).cast<String>().toList() : null,
  );
  Map<String, dynamic> toJson() => {
    'bodies': bodies,
    'seats': seats,
    'year_from': yearFrom,
    'year_to': yearTo,
    'fuels': fuels,
    'options': options,
    'km_from': kmFrom,
    'km_to': kmTo,
    'origins': origins,
    'regions': regions,
    'engine_min_l': engineMinL,
    'min_size': minSize,
    'price_from': priceFrom,
    'price_to': priceTo,
    'colour_mode': colourMode,
    'colours': colours,
  };
  OwnerFilters copy() => OwnerFilters.fromJson(jsonDecode(jsonEncode(toJson())) as Map<String, dynamic>);
  bool sameAs(OwnerFilters o) => jsonEncode(toJson()) == jsonEncode(o.toJson());
}

class FilterInfo {
  FilterInfo(
    this.filters,
    this.defaults,
    this.bodies,
    this.seats,
    this.fuels,
    this.options,
    this.fixedRules, [
    this.job,
    this.reevaluatedInS,
  ]);
  final OwnerFilters filters;
  final OwnerFilters defaults;
  final List<Choice> bodies, seats, fuels, options;
  List<Choice> origins = const [];
  List<Choice> regions = const [];
  List<Choice> minSizes = const [];
  List<Choice> engineSizes = const [];
  List<Choice> colours = const [];
  final Map<String, dynamic> fixedRules;
  OwnerFilters? saved; // owner 2026-12-07: the filter kept with Save (re-applied when the app opens)
  final RefreshJob? job; // the re-check queued by Update
  final double? reevaluatedInS;
  factory FilterInfo.fromJson(Map<String, dynamic> j) {
    final c = (j['choices'] ?? <String, dynamic>{}) as Map<String, dynamic>;
    return FilterInfo(
        OwnerFilters.fromJson(j['filters'] as Map<String, dynamic>),
        OwnerFilters.fromJson(j['defaults'] as Map<String, dynamic>),
        Choice.list(c['bodies']),
        Choice.list(c['seats']),
        Choice.list(c['fuels']),
        Choice.list(c['options']),
        (j['fixed_rules'] ?? <String, dynamic>{}) as Map<String, dynamic>,
        j['job'] == null ? null : RefreshJob.fromJson(j['job'] as Map<String, dynamic>),
        (j['reevaluated_in_s'] as num?)?.toDouble(),
      )
      ..origins = Choice.list(c['origins'])
      ..regions = Choice.list(c['regions'])
      ..minSizes = Choice.list(c['min_sizes'])
      ..engineSizes = Choice.list(c['engine_sizes'])
      ..colours = Choice.list(c['colours'])
      ..saved = j['saved'] == null ? null : OwnerFilters.fromJson(j['saved'] as Map<String, dynamic>);
  }
}

/// Client-side check of the filter (the server validates again).
String? validateFilters(OwnerFilters f, {required int thisYear}) {
  if (f.bodies.isEmpty) return L.t('Choose at least one body style', 'Chọn ít nhất một kiểu thân xe');
  if (f.seats.isEmpty) return L.t('Choose at least one seat count', 'Chọn ít nhất một số chỗ');
  if (f.fuels.isEmpty) return L.t('Choose at least one fuel type', 'Chọn ít nhất một loại nhiên liệu');
  if (f.origins.isEmpty) return L.t('Choose at least one country of origin', 'Chọn ít nhất một nước sản xuất');
  if (f.regions.isEmpty) return L.t('Choose at least one region', 'Chọn ít nhất một vùng');
  if (f.yearFrom != null && f.yearTo != null && f.yearFrom! > f.yearTo!) {
    return L.t('Year: "From" is after "To"', 'Năm: "Từ" lớn hơn "Đến"');
  }
  if (f.yearTo != null && f.yearTo! > thisYear + 1) return L.t('Year: "To" is in the future', 'Năm: "Đến" ở tương lai');
  if (f.kmFrom != null && f.kmFrom! < 0) return L.t('Kms: must not be negative', 'Km: không được âm');
  if (f.kmFrom != null && f.kmTo != null && f.kmFrom! > f.kmTo!) {
    return L.t('Kms: "From" is above "To"', 'Km: Min lớn hơn Max');
  }
  if (f.kmTo != null && f.kmTo! > 1000000) return L.t('Kms: at most 1000 000 km', 'Km: tối đa 1000 000 km');
  if (f.priceFrom != null && f.priceTo != null && f.priceFrom! > f.priceTo!) {
    return L.t('Price: "From" is above "To"', 'Giá: "Từ" lớn hơn "Đến"');
  }
  if ((f.priceFrom ?? 0) > 1000000 || (f.priceTo ?? 0) > 1000000) {
    return L.t('Price: at most NZD 1,000,000', 'Giá: tối đa 1.000.000 NZD');
  }
  return null;
}

// ---- My Car Search --------------------------------------------------------------------------------
class SavedSearch {
  SavedSearch({
    this.id,
    required this.name,
    this.enabled = true,
    this.condition = 'any',
    this.make,
    this.model,
    this.yearMin,
    this.yearMax,
    this.priceMin,
    this.priceMax,
    this.kmMin,
    this.kmMax,
    this.body = const [],
    this.fuel = const [],
  });
  int? id;
  String name;
  bool enabled;
  String condition; // any | used | new
  String? make;
  String? model;
  int? yearMin, yearMax, priceMin, priceMax, kmMin, kmMax;
  List<String> body;
  List<String> fuel;

  factory SavedSearch.fromJson(Map<String, dynamic> j) => SavedSearch(
    id: j['id'] as int?,
    name: (j['name'] ?? '') as String,
    enabled: (j['enabled'] ?? true) as bool,
    condition: (j['condition'] ?? 'any') as String,
    make: j['make'] as String?,
    model: j['model'] as String?,
    yearMin: j['year_min'] as int?,
    yearMax: j['year_max'] as int?,
    priceMin: j['price_min'] as int?,
    priceMax: j['price_max'] as int?,
    kmMin: j['km_min'] as int?,
    kmMax: j['km_max'] as int?,
    body: ((j['body'] ?? []) as List).cast<String>().toList(),
    fuel: ((j['fuel'] ?? []) as List).cast<String>().toList(),
  );
  Map<String, dynamic> toJson() => {
    'name': name,
    'enabled': enabled,
    'condition': condition,
    'make': make,
    'model': model,
    'year_min': yearMin,
    'year_max': yearMax,
    'price_min': priceMin,
    'price_max': priceMax,
    'km_min': kmMin,
    'km_max': kmMax,
    'body': body,
    'fuel': fuel,
  };
  SavedSearch copy() => SavedSearch.fromJson({...toJson(), 'id': id});
}

class Catalog {
  Catalog(this.makes, this.bodies, this.fuels);
  final Map<String, List<String>> makes; // make -> models
  final List<Choice> bodies;
  final List<Choice> fuels;
  factory Catalog.fromJson(Map<String, dynamic> j) => Catalog(
    {
      for (final m in (j['makes'] ?? []) as List)
        ((m as Map)['make'] as String): ((m['models'] ?? []) as List).cast<String>().toList(),
    },
    Choice.list(j['bodies']),
    Choice.list(j['fuels']),
  );
}

String? validateSearch(SavedSearch s, {required int thisYear}) {
  final n = s.name.trim();
  if (n.isEmpty) return L.t('Enter a name for this search', 'Nhập tên cho tìm kiếm này');
  if (n.length > 60) return L.t('Name: at most 60 characters', 'Tên: tối đa 60 ký tự');
  if (s.model != null && s.make == null) return L.t('Choose a make before a model', 'Chọn hãng trước khi chọn dòng xe');
  for (final (lo, hi, label, min, max) in [
    (s.yearMin, s.yearMax, L.t('Year', 'Năm'), 1980, thisYear + 1),
    (s.priceMin, s.priceMax, L.t('Price', 'Giá'), 0, 2000000),
    (s.kmMin, s.kmMax, L.t('Odometer', 'Số km'), 0, 2000000),
  ]) {
    for (final v in [lo, hi]) {
      if (v != null && (v < min || v > max)) {
        return L.t('$label: must be between $min and $max', '$label: phải từ $min đến $max');
      }
    }
    if (lo != null && hi != null && lo > hi) {
      return L.t('$label: minimum is above maximum', '$label: giá trị nhỏ nhất lớn hơn lớn nhất');
    }
  }
  return null;
}

// ---- Guide tab (/about) ---------------------------------------------------------------------------
class AboutSource {
  AboutSource(
    this.id,
    this.name,
    this.baseUrl,
    this.availability,
    this.lastSuccessAt,
    this.lastListingCount, [
    this.reason,
    this.coverageNote,
    this.lastError,
  ]);
  final String id;
  final String name;
  final String baseUrl;
  final String availability; // working | unavailable | requires_authorization | requires_payment
  final String? lastSuccessAt;
  final int? lastListingCount;
  final String? reason; // the real reason a source is not used (server registry)
  final String? coverageNote;
  final String? lastError;
  bool get working => availability == 'working';
  factory AboutSource.fromJson(Map<String, dynamic> j) => AboutSource(
    (j['id'] ?? '') as String,
    (j['name'] ?? '') as String,
    (j['base_url'] ?? '') as String,
    (j['availability'] ?? '') as String,
    j['last_success_at'] as String?,
    j['last_listing_count'] as int?,
    j['reason'] as String?,
    j['coverage_note'] as String?,
    j['last_error'] as String?,
  );
}

class SourceArea {
  const SourceArea(this.area, this.distanceKm, this.sources);
  final String? area;
  final double? distanceKm;
  final List<String> sources;
  factory SourceArea.fromJson(Map<String, dynamic> j) => SourceArea(
    j['area'] as String?,
    (j['distance_km'] as num?)?.toDouble(),
    ((j['sources'] ?? []) as List).cast<String>(),
  );
}

class AboutInfo {
  AboutInfo(
    this.criteria,
    this.sources,
    this.trademeStatus,
    this.lastRefresh,
    this.lastSearch,
    this.mySearchCount, {
    this.trademe = const {},
    this.sourceAreas = const [],
    this.homeSuburb,
  });
  // owner 2026-12-11: sources grouped by yard suburb, nearest to home first (area null = yard not known)
  final List<SourceArea> sourceAreas;
  final String? homeSuburb;
  final Map<String, dynamic> trademe; // server /about "trademe" block (policy numbers; never addresses or links)
  final Map<String, dynamic> criteria;
  final List<AboutSource> sources;
  final String trademeStatus; // active | awaiting_owner_setup
  final Map<String, dynamic>? lastRefresh;
  final Map<String, dynamic>? lastSearch;
  final int mySearchCount;

  OwnerFilters? get filters =>
      criteria['filters'] == null ? null : OwnerFilters.fromJson(criteria['filters'] as Map<String, dynamic>);
  int? get maxPriceNzd => criteria['max_price_nzd'] as int?;
  double get verifiedWithinHours => ((criteria['verified_within_hours'] ?? 26) as num).toDouble();
  int get presendMinutes => (criteria['presend_verify_minutes'] ?? 60) as int;
  // Daily email limits remain configured separately; the app's Cars lists are uncapped.
  int get confirmedShown => (criteria['confirmed_shown'] ?? 5) as int;
  int get potentialShown => (criteria['potential_shown'] ?? 10) as int;
  String get resultListPolicy =>
      (criteria['result_list_policy'] ?? 'All currently verified qualifying vehicles are shown.') as String;
  String get deliveryTime => (criteria['delivery_time_local'] ?? '05:00') as String;
  Map<String, dynamic> get reference => (criteria['reference_vehicle'] ?? <String, dynamic>{}) as Map<String, dynamic>;
  Map<String, dynamic> get weights => (criteria['score_weights'] ?? <String, dynamic>{}) as Map<String, dynamic>;

  factory AboutInfo.fromJson(Map<String, dynamic> j) {
    final tm = (j['trademe'] ?? <String, dynamic>{}) as Map<String, dynamic>;
    final tim = (j['timings'] ?? <String, dynamic>{}) as Map<String, dynamic>;
    return AboutInfo(
      (j['criteria'] ?? <String, dynamic>{}) as Map<String, dynamic>,
      ((j['sources'] ?? []) as List).map((e) => AboutSource.fromJson(e as Map<String, dynamic>)).toList(),
      (tm['status'] ?? 'awaiting_owner_setup') as String,
      tim['last_refresh'] as Map<String, dynamic>?,
      tim['last_search'] as Map<String, dynamic>?,
      (j['my_search_count'] ?? 0) as int,
      trademe: tm,
      sourceAreas: ((j['source_areas'] ?? []) as List)
          .map((e) => SourceArea.fromJson(e as Map<String, dynamic>))
          .toList(),
      homeSuburb: j['home_suburb'] as String?,
    );
  }
}

class HistoryRun {
  HistoryRun(this.json);
  final Map<String, dynamic> json;
  String get startedLocal => (json['started_local'] ?? '') as String;
  String? get finishedLocal => json['finished_local'] as String?;

  /// "2026-12-03 07:13 – 07:16 NZDT": both ends in Pacific/Auckland as formatted by the server (DST-aware);
  /// the phone's own time zone is never used.
  String get timeRange {
    final f = finishedLocal;
    if (f == null || f.length < 16 || startedLocal.length < 16) return startedLocal;
    final sameDay = f.substring(0, 10) == startedLocal.substring(0, 10);
    final startNoZone = startedLocal.substring(0, 16);
    return '$startNoZone – ${sameDay ? f.substring(11) : f}';
  }

  String get kind => (json['kind'] ?? '') as String;
  String get status => (json['status'] ?? '') as String;
  int get collected => (json['listings_collected'] ?? 0) as int;
  int get matches => (json['confirmed_matches'] ?? 0) as int;
  int get potential => (json['potential_matches'] ?? 0) as int;
  int get removed => (json['removed_listings'] ?? 0) as int;
  int? get checked => json['checked'] as int?;
  int? get changed => json['changed'] as int?;
  double? get durationS => (json['duration_s'] as num?)?.toDouble();
  String? get emailStatus => json['email_status'] as String?;
  String? get error => json['error'] as String?;
  String get kindLabel => switch (kind) {
    'refresh' => 'Refresh Now',
    'quick' => L.t('Quick check', 'Kiểm tra nhanh'),
    'manual' => L.t('Manual full search', 'Tìm kiếm đầy đủ thủ công'),
    'scheduled' => L.t('Daily search', 'Tìm kiếm hằng ngày'),
    'mail' => L.t('Trade Me e-mail', 'Email Trade Me'),
    _ => kind,
  };
}

/// Source diagnostics (/diagnostics): server data shown as is; never contains links or credentials.
class Diagnostics {
  Diagnostics(this.json);
  final Map<String, dynamic> json;
  List<Map<String, dynamic>> get sources => ((json['sources'] ?? []) as List).cast<Map<String, dynamic>>();
  Map<String, dynamic>? get tradeMe => json['trademe_mail'] as Map<String, dynamic>?;
  Map<String, dynamic>? get report => json['outgoing_report'] as Map<String, dynamic>?;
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
    // https only; plain http is accepted for this computer alone (local testing of the web version)
    final local =
        parsed != null && parsed.scheme == 'http' && (parsed.host == '127.0.0.1' || parsed.host == 'localhost');
    if (parsed == null || (parsed.scheme != 'https' && !local) || parsed.host.isEmpty || parsed.userInfo.isNotEmpty) {
      throw ApiException(L.t('Server address must start with https://', 'Địa chỉ máy chủ phải bắt đầu bằng https://'));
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
      throw ApiException(
        L.t(
          'The server did not respond. Check your connection and try again.',
          'Máy chủ không phản hồi. Kiểm tra kết nối rồi thử lại.',
        ),
      );
    } catch (_) {
      throw ApiException(
        L.t('Cannot reach the server. You may be offline.', 'Không kết nối được máy chủ. Có thể bạn đang mất mạng.'),
      );
    }
    dynamic data;
    try {
      final text = utf8.decode(r.bodyBytes, allowMalformed: true); // the server sends UTF-8 JSON without a charset
      data = text.isEmpty ? null : jsonDecode(text);
    } catch (_) {
      data = null;
    }
    if (r.statusCode >= 200 && r.statusCode < 300) return data;
    final detail = data is Map && data['detail'] != null ? _detail(data['detail']) : 'HTTP ${r.statusCode}';
    if (r.statusCode == 401) {
      throw ApiException(L.t('Your device is not signed in.', 'Thiết bị chưa đăng nhập.'), status: 401);
    }
    if (r.statusCode == 429) {
      throw ApiException(
        L.t('Too many requests. Please try again later.', 'Quá nhiều yêu cầu. Vui lòng thử lại sau.'),
        status: 429,
      );
    }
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

  Future<ShortlistInfo> shortlist() async =>
      ShortlistInfo.fromJson((await _send('GET', '/shortlist')) as Map<String, dynamic>);
  Future<void> addToShortlist(int id) async => _send('PUT', '/shortlist/$id');
  Future<void> removeFromShortlist(int id) async => _send('DELETE', '/shortlist/$id');
  Future<List<AddedCar>> addedCars() async {
    final d = (await _send('GET', '/imports')) as Map<String, dynamic>;
    return ((d['imports'] ?? []) as List).map((e) => AddedCar.fromJson(e as Map<String, dynamic>)).toList();
  }

  Future<void> addCar(Map<String, dynamic> body) async => _send('POST', '/imports', body);
  Future<void> deleteAddedCar(int id) async => _send('DELETE', '/imports/$id');
  Future<CarsResponse> cars() async => CarsResponse.fromJson((await _send('GET', '/cars')) as Map<String, dynamic>);
  Future<AppSettings> settings() async =>
      AppSettings.fromJson((await _send('GET', '/settings')) as Map<String, dynamic>);
  Future<AppSettings> saveSettings(AppSettings s) async =>
      AppSettings.fromJson((await _send('PUT', '/settings', s.toJson())) as Map<String, dynamic>);
  Future<RefreshJob> refresh() async => RefreshJob.fromJson((await _send('POST', '/refresh')) as Map<String, dynamic>);
  Future<RefreshJob> refreshStatus(String id) async =>
      RefreshJob.fromJson((await _send('GET', '/refresh/$id')) as Map<String, dynamic>);
  Future<AboutInfo> about() async => AboutInfo.fromJson((await _send('GET', '/about')) as Map<String, dynamic>);
  Future<FilterInfo> filters() async => FilterInfo.fromJson((await _send('GET', '/filters')) as Map<String, dynamic>);
  Future<FilterInfo> saveFilters(OwnerFilters f, {bool keep = false}) async => FilterInfo.fromJson(
    (await _send('PUT', '/filters', {'filters': f.toJson(), if (keep) 'save': true})) as Map<String, dynamic>,
  );
  Future<Catalog> catalog() async => Catalog.fromJson((await _send('GET', '/catalog')) as Map<String, dynamic>);
  Future<List<SavedSearch>> searches() async {
    final d = (await _send('GET', '/searches')) as Map<String, dynamic>;
    return ((d['searches'] ?? []) as List).map((e) => SavedSearch.fromJson(e as Map<String, dynamic>)).toList();
  }

  Future<SavedSearch> saveSearch(SavedSearch s) async {
    final d = s.id == null
        ? await _send('POST', '/searches', s.toJson())
        : await _send('PUT', '/searches/${s.id}', s.toJson());
    final m = d as Map<String, dynamic>;
    return SavedSearch.fromJson((m['search'] ?? m) as Map<String, dynamic>);
  }

  Future<void> deleteSearch(int id) async => _send('DELETE', '/searches/$id');

  Future<ListingLimit> listingLimit() async =>
      ListingLimit.fromJson((await _send('GET', '/listing-limit')) as Map<String, dynamic>);
  Future<ListingLimit> setListingLimit(int days) async =>
      ListingLimit.fromJson((await _send('PUT', '/listing-limit', {'days': days})) as Map<String, dynamic>);
  Future<List<Exclusion>> exclusions() async =>
      Exclusion.listFrom((await _send('GET', '/exclusions')) as Map<String, dynamic>);
  Future<List<Exclusion>> addExclusion(String name) async =>
      Exclusion.listFrom((await _send('POST', '/exclusions', {'name': name})) as Map<String, dynamic>);
  Future<List<Exclusion>> removeExclusions(List<String> names) async =>
      Exclusion.listFrom((await _send('POST', '/exclusions/remove', {'names': names})) as Map<String, dynamic>);

  /// The newest app version the server can install, or null when it has none.
  Future<String?> latestAppVersion() async {
    final d = (await _send('GET', '/app/latest')) as Map<String, dynamic>;
    return d['available'] == true ? d['version'] as String? : null;
  }

  /// A short-lived (10 min) download link for the newest APK, to open in the phone's browser.
  Future<String> appDownloadUrl() async {
    final d = (await _send('POST', '/app/download-link')) as Map<String, dynamic>;
    return '$baseUrl${d['path']}';
  }

  Future<List<MissingPrice>> missingPrices() async {
    final d = (await _send('GET', '/trademe/missing-prices')) as Map<String, dynamic>;
    return ((d['listings'] ?? []) as List).map((e) => MissingPrice.fromJson(e as Map<String, dynamic>)).toList();
  }

  /// Stores (or, with null, removes) the owner's price; returns the car's new classification.
  Future<String> setOwnerPrice(int id, int? priceNzd) async {
    final d = (await _send('PUT', '/cars/$id/owner-price', {'price_nzd': priceNzd})) as Map<String, dynamic>;
    return (d['classification'] ?? '-') as String;
  }

  Future<Diagnostics> diagnostics() async => Diagnostics((await _send('GET', '/diagnostics')) as Map<String, dynamic>);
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
  if (s.isEmpty) return L.t('Enter an email address', 'Nhập địa chỉ email');
  if (s.length > 254 || !_emailRx.hasMatch(s) || s.contains('..')) {
    return L.t('Invalid email address', 'Email không hợp lệ');
  }
  return null;
}

String? validatePrice(String v) {
  final s = v.trim();
  if (s.isEmpty) return L.t('Enter a maximum price', 'Nhập giá tối đa');
  if (!RegExp(r'^\d+$').hasMatch(s)) return L.t('Positive whole numbers only', 'Chỉ nhập số nguyên dương');
  final n = int.parse(s);
  if (n < 1000) return L.t('Minimum is 1000', 'Tối thiểu là 1000');
  if (n > 1000000) return L.t('Maximum is 1000000', 'Tối đa là 1000000');
  return null;
}

/// Returns an error for duplicate emails (case-insensitive), else null.
String? duplicateEmail(List<String> emails) {
  final seen = <String>{};
  for (final e in emails) {
    final k = e.trim().toLowerCase();
    if (!seen.add(k)) return L.t('Duplicate email address: ', 'Email bị trùng: ') + e.trim();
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

String formatNzd(int? v) => v == null ? L.t('Price unknown', 'Chưa rõ giá') : 'NZD \$${formatThousands(v)}';

/// Advertised price; on-road costs are shown as stated by the seller, never added or subtracted.
String formatCarPrice(Car c) {
  final p = formatNzd(c.priceNzd);
  if (c.priceNzd == null) return p;
  if (c.priceIncludesOrc) return L.t('$p (advertised; incl. on-road costs)', '$p (giá rao; đã gồm chi phí lăn bánh)');
  if (c.orcNzd != null) {
    return L.t(
      '$p (advertised; on-road costs NZD \$${formatThousands(c.orcNzd!)} extra)',
      '$p (giá rao; chi phí lăn bánh NZD \$${formatThousands(c.orcNzd!)} tính thêm)',
    );
  }
  return L.t('$p (advertised)', '$p (giá rao)'); // on-road costs are not a condition (owner 2026-12-07)
}

String formatDuration(Duration d) {
  final s = d.inSeconds;
  if (s < 60) return L.t('$s s', '$s giây');
  final ss = (s % 60).toString().padLeft(2, '0');
  return L.t('${s ~/ 60} min $ss s', '${s ~/ 60} phút $ss giây');
}

String formatKm(int? v) => v == null ? L.t('Odometer unknown', 'Chưa rõ số km') : '${formatThousands(v)} km';

class MissingPrice {
  MissingPrice({
    required this.id,
    required this.title,
    required this.url,
    this.year,
    this.odometerKm,
    this.fuel,
    this.location,
    this.ownerPriceNzd,
    this.isNew = false,
    this.shortlisted = false,
  });
  final int id;
  final String title, url;
  final bool isNew; // first seen in the latest daily search: light-blue title, listed first
  final bool shortlisted;
  final int? year, odometerKm, ownerPriceNzd;
  final String? fuel, location;
  factory MissingPrice.fromJson(Map<String, dynamic> j) => MissingPrice(
    id: j['id'] as int,
    title: (j['title'] ?? '') as String,
    url: (j['url'] ?? '') as String,
    year: j['year'] as int?,
    odometerKm: j['odometer_km'] as int?,
    fuel: j['fuel'] as String?,
    location: j['location'] as String?,
    ownerPriceNzd: j['owner_price_nzd'] as int?,
    isNew: (j['is_new'] ?? false) as bool,
    shortlisted: (j['shortlisted'] ?? false) as bool,
  );
}

bool isSafeListingUrl(String url) {
  final u = Uri.tryParse(url);
  return u != null && u.scheme == 'https' && u.host.isNotEmpty;
}

/// Price vs the market (owner 2026-12-11), e.g. "12% cheaper than 8 similar cars (median $21,990)".
String? formatMarket(Car c) {
  final p = c.marketPct;
  if (p == null || c.marketMedianNzd == null) return null;
  final n = c.marketCount;
  final med = formatNzd(c.marketMedianNzd!);
  if (p.abs() <= 2) {
    return L.t(
      'About market price ($n similar cars, median $med)',
      'Ngang giá thị trường ($n xe tương tự, giá giữa $med)',
    );
  }
  if (p < 0) {
    return L.t(
      '${-p}% cheaper than market ($n similar cars, median $med)',
      'Rẻ hơn thị trường ${-p}% ($n xe tương tự, giá giữa $med)',
    );
  }
  return L.t(
    '$p% dearer than market ($n similar cars, median $med)',
    'Mắc hơn thị trường $p% ($n xe tương tự, giá giữa $med)',
  );
}
