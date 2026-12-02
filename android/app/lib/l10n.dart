import 'package:flutter/widgets.dart';

/// App language (owner request: English or Vietnamese, default English). The choice is stored on the phone.
/// Every visible text is written as `L.t('English', 'Tiếng Việt')`; switching rebuilds the whole widget tree in place
/// (state such as the open tab and loaded lists is kept).
class L {
  static String lang = 'en';
  static bool get vi => lang == 'vi';
  static String t(String en, String vi) => L.vi ? vi : en;

  /// Set by the app root; persists the choice and rebuilds every widget.
  static Future<void> Function(String lang)? onChange;
  static Future<void> setLanguage(String lang) async => onChange?.call(lang);

  /// Label of a server-provided choice (filter / My Car Search lists) in the current language.
  static String choice(String id, String serverLabel) {
    if (!vi) return serverLabel;
    if (RegExp(r'^\d\.\d$').hasMatch(id)) return '$id L trở lên';
    return _choiceVi[id] ?? serverLabel;
  }

  static const _choiceVi = {
    // body styles
    'suv_evoque': 'SUV ≥ Evoque (SUV hoặc xe tương đương, cỡ ít nhất bằng Range Rover Evoque 2013 TD4)',
    'suv': 'RV/SUV',
    'evoque': 'Ít nhất bằng Range Rover Evoque 2013 (chiều dài và chiều dài cơ sở)',
    'any': 'Mọi kích thước',
    'station_wagon': 'Station wagon',
    'hatchback': 'Hatchback',
    'sedan': 'Sedan',
    'coupe': 'Coupe',
    'convertible': 'Mui trần',
    'people_mover': 'Xe đa dụng (people mover)',
    'ute': 'Bán tải (ute)',
    'van': 'Xe van',
    // fuels
    'HEV': 'Hybrid (HEV, hybrid toàn phần)',
    'PHEV': 'Hybrid sạc điện (PHEV)',
    'MHEV': 'Mild hybrid',
    'PETROL': 'Xăng',
    'DIESEL': 'Dầu diesel',
    'EV': 'Điện',
    'HYBRID': 'Hybrid (mọi loại)',
    // options
    'touchscreen': 'Màn hình cảm ứng',
    'adaptive_cruise': 'Ga tự động thích ứng (ACC)',
    'blind_spot': 'Cảnh báo điểm mù (BSM)',
    'aeb': 'Phanh khẩn cấp tự động (AEB)',
    'lane_keep_assist': 'Hỗ trợ giữ làn (LKA)',
    'lane_departure_warning': 'Cảnh báo lệch làn (LDW)',
    'camera_360': 'Camera 360°',
    'hud': 'Hiển thị trên kính lái (HUD)',
    'premium_audio': 'Âm thanh cao cấp',
    'apple_carplay': 'Apple CarPlay',
    'android_auto': 'Android Auto',
    'sunroof': 'Cửa sổ trời',
    'leather': 'Ghế da',
    'electric_seats': 'Ghế chỉnh điện',
    // country of origin
    'AMERICAS': 'Châu Mỹ (Mỹ)',
    'EU': 'Châu Âu (EU + Anh)',
    'JP': 'Nhật Bản',
    'KR': 'Hàn Quốc',
    'CN': 'Trung Quốc',
  };

  /// Open items sent by the server ("Seats not verified", ...) in the current language; unknown text is kept.
  static String server(String s) {
    if (!vi) return s;
    var m = RegExp(r'^(.*?) not verified(.*)$').firstMatch(s);
    if (m != null) return '${_term(m.group(1)!)} chưa xác minh${m.group(2)}';
    m = RegExp(r'^(.*?) only indirectly evidenced$').firstMatch(s);
    if (m != null) return '${_term(m.group(1)!)}: chỉ có bằng chứng gián tiếp';
    if (s.startsWith('availability not re-checked')) return 'chưa kiểm tra lại được tình trạng còn bán';
    return s;
  }

  static String _term(String en) =>
      {
        'Touchscreen infotainment': 'Màn hình cảm ứng',
        'Touchscreen': 'Màn hình cảm ứng',
        'Adaptive Cruise Control': 'Ga tự động thích ứng (ACC)',
        'Adaptive Cruise Control (ACC)': 'Ga tự động thích ứng (ACC)',
        'Blind Spot Monitoring': 'Cảnh báo điểm mù (BSM)',
        'Blind Spot Monitoring (BSM)': 'Cảnh báo điểm mù (BSM)',
        'Autonomous Emergency Braking': 'Phanh khẩn cấp tự động (AEB)',
        'Autonomous Emergency Braking (AEB)': 'Phanh khẩn cấp tự động (AEB)',
        'Seats': 'Số chỗ',
        'Odometer': 'Số km',
        'Size vs Evoque': 'Kích thước so với Evoque',
        'Country of origin': 'Nước sản xuất',
        'Engine size': 'Dung tích động cơ',
        'Exterior colour': 'Màu ngoại thất',
        'Powertrain': 'Hệ truyền động',
        'Hybrid type': 'Loại hybrid',
      }[en] ??
      en;
}

/// Rebuilds every element below [root] (used after a language switch; widget state is kept).
void rebuildAll(BuildContext root) {
  void visit(Element e) {
    e.markNeedsBuild();
    e.visitChildren(visit);
  }

  (root as Element).visitChildren(visit);
}

const kLanguageKey = 'acf_language';
