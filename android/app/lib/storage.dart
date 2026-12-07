import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

/// Where the device token and server address are kept.
abstract class TokenStore {
  Future<String?> read(String key);
  Future<void> write(String key, String value);
  Future<void> delete(String key);
}

/// Android Keystore-backed encrypted storage (the token never leaves the device in clear text).
class SecureTokenStore implements TokenStore {
  const SecureTokenStore();
  static const _s = FlutterSecureStorage();
  @override
  Future<String?> read(String key) => _s.read(key: key);
  @override
  Future<void> write(String key, String value) => _s.write(key: key, value: value);
  @override
  Future<void> delete(String key) => _s.delete(key: key);
}

class MemoryTokenStore implements TokenStore {
  final Map<String, String> data = {};
  @override
  Future<String?> read(String key) async => data[key];
  @override
  Future<void> write(String key, String value) async => data[key] = value;
  @override
  Future<void> delete(String key) async => data.remove(key);
}

const kTokenKey = 'acf_device_token';
const kServerKey = 'acf_server_url';
const kDefaultServer = 'https://nst-nasdaq-scanner.duckdns.org/acf';

/// The web version (owner 2026-12-07) is served by the same server at `host/acf/`: it talks to the server it was
/// loaded from, needs no login (admin settings stay on the enrolled phone) and has no APK update. Tests can switch it on.
bool webMode = kIsWeb;
String get defaultServerUrl => kIsWeb ? '${Uri.base.origin}/acf' : kDefaultServer;
