import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';

import 'accounts.dart';
import 'api.dart';
import 'l10n.dart';
import 'screens.dart';
import 'storage.dart';
import 'widgets.dart';

void main() {
  runApp(const SmartCarFinderApp());
}

typedef ApiFactory = ApiClient Function(String baseUrl, String? token);

class SmartCarFinderApp extends StatefulWidget {
  const SmartCarFinderApp({super.key, this.store, this.apiFactory, this.launcher, this.animateMarquee = true});
  final TokenStore? store;
  final ApiFactory? apiFactory;
  final LinkLauncher? launcher;
  final bool animateMarquee;

  @override
  State<SmartCarFinderApp> createState() => _SmartCarFinderAppState();
}

class _SmartCarFinderAppState extends State<SmartCarFinderApp> {
  late final TokenStore _store = widget.store ?? const SecureTokenStore();

  @override
  void initState() {
    super.initState();
    AutoScrollText.enabled = widget.animateMarquee;
    L.lang = 'en'; // default English until the stored choice is read
    L.onChange = _setLanguage;
    _store.read(kLanguageKey).then((v) {
      if (mounted && (v == 'vi' || v == 'en') && v != L.lang) _apply(v!);
    });
  }

  void _apply(String lang) {
    setState(() => L.lang = lang);
    rebuildAll(context);
  }

  Future<void> _setLanguage(String lang) async {
    await _store.write(kLanguageKey, lang);
    if (mounted) _apply(lang);
  }

  @override
  Widget build(BuildContext context) {
    const seed = Color(0xFF1F5FA8);
    return MaterialApp(
      title: 'Auckland Smart Car Finder',
      debugShowCheckedModeBanner: false,
      locale: Locale(L.lang),
      supportedLocales: const [Locale('en'), Locale('vi')],
      localizationsDelegates: GlobalMaterialLocalizations.delegates,
      theme: ThemeData(colorScheme: ColorScheme.fromSeed(seedColor: seed), useMaterial3: true),
      darkTheme: ThemeData(
        colorScheme: ColorScheme.fromSeed(seedColor: seed, brightness: Brightness.dark),
        useMaterial3: true,
      ),
      builder: (context, child) => MediaQuery(
        // 24-hour time everywhere (time picker included)
        data: MediaQuery.of(context).copyWith(alwaysUse24HourFormat: true),
        child: child!,
      ),
      home: AuthGate(
        store: _store,
        apiFactory: widget.apiFactory ?? (b, t) => ApiClient(b, token: t),
        launcher: widget.launcher ?? const UrlLauncherLinkLauncher(),
        animateMarquee: widget.animateMarquee,
      ),
    );
  }
}

class AuthGate extends StatefulWidget {
  const AuthGate({
    super.key,
    required this.store,
    required this.apiFactory,
    required this.launcher,
    this.animateMarquee = true,
  });
  final TokenStore store;
  final ApiFactory apiFactory;
  final LinkLauncher launcher;
  final bool animateMarquee;

  @override
  State<AuthGate> createState() => _AuthGateState();
}

class _AuthGateState extends State<AuthGate> {
  bool _loading = true;
  ApiClient? _api;
  bool _useCode = false; // phone: one-time enrollment code instead of an account

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final token = await widget.store.read(kTokenKey);
    final server = webMode ? defaultServerUrl : (await widget.store.read(kServerKey) ?? kDefaultServer);
    if (!mounted) return;
    setState(() {
      _api = token == null ? null : widget.apiFactory(server, token);
      _loading = false;
    });
  }

  Future<void> _signedIn(String server, String token, [bool remember = true]) async {
    await widget.store.write(kServerKey, server);
    // "Remember me" off: the sign-in is kept for this visit only (nothing stored; the server ends it after 12 h)
    if (remember) await widget.store.write(kTokenKey, token);
    if (!mounted) return;
    setState(() => _api = widget.apiFactory(server, token));
  }

  Future<void> _signOut() async {
    await widget.store.delete(kTokenKey);
    if (!mounted) return;
    setState(() => _api = null);
  }

  @override
  Widget build(BuildContext context) {
    if (_loading) return const Scaffold(body: Center(child: CircularProgressIndicator()));
    if (_api == null) {
      if (!webMode && _useCode) {
        return EnrollScreen(
          apiFactory: widget.apiFactory,
          onEnrolled: _signedIn,
          onUseAccount: () => setState(() => _useCode = false),
        );
      }
      return LoginScreen(
        apiFactory: widget.apiFactory,
        onSignedIn: _signedIn,
        onUseCode: webMode ? null : () => setState(() => _useCode = true),
      );
    }
    return HomeShell(
      api: _api!,
      launcher: widget.launcher,
      onUnauthorized: _signOut,
      animateMarquee: widget.animateMarquee,
    );
  }
}
