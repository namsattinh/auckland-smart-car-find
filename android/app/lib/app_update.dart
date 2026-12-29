import 'package:flutter/material.dart';

import 'api.dart';
import 'cars_tab.dart' show LinkLauncher;
import 'l10n.dart';

/// The version of this app build. Must equal `version:` in pubspec.yaml (checked by a test).
const appVersion = '3.18.14';

/// True when [latest] is a higher x.y.z version than [current].
bool isNewerVersion(String latest, String current) {
  List<int> p(String v) => v.split('.').map((x) => int.tryParse(x) ?? 0).toList();
  final a = p(latest), b = p(current);
  for (var i = 0; i < 3; i++) {
    final x = i < a.length ? a[i] : 0, y = i < b.length ? b[i] : 0;
    if (x != y) return x > y;
  }
  return false;
}

/// Downloads the newest APK through a short-lived link (opened in the phone's browser); Android then asks the owner
/// to install it (an app outside Google Play can never install itself silently).
Future<void> startAppUpdate(BuildContext context, ApiClient api, LinkLauncher launcher) async {
  final messenger = ScaffoldMessenger.of(context);
  try {
    final url = await api.appDownloadUrl();
    final ok = await launcher.open(url);
    messenger.showSnackBar(
      SnackBar(
        duration: const Duration(seconds: 8),
        content: Text(
          ok
              ? L.t(
                  'Downloading the new version. When it finishes, open the file and tap Update '
                      '(allow installs from your browser if Android asks).',
                  'Đang tải bản mới. Tải xong, mở file và bấm Cập nhật '
                      '(nếu Android hỏi, cho phép trình duyệt cài ứng dụng).',
                )
              : L.t('Could not open the download link.', 'Không mở được đường link tải.'),
        ),
      ),
    );
  } catch (e) {
    messenger.showSnackBar(SnackBar(content: Text(L.t('Update failed: $e', 'Cập nhật lỗi: $e'))));
  }
}

/// Owner request 2026-12-07: when the app opens and the server has a newer APK, say so at the top of every tab with
/// an Update button (no need to look in Settings). "Later" hides it until the app is opened again.
class UpdateBanner extends StatefulWidget {
  const UpdateBanner({super.key, required this.api, required this.launcher});
  final ApiClient api;
  final LinkLauncher launcher;

  @override
  State<UpdateBanner> createState() => _UpdateBannerState();
}

class _UpdateBannerState extends State<UpdateBanner> {
  String? _newer;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    widget.api
        .latestAppVersion()
        .then((v) {
          if (mounted && v != null && isNewerVersion(v, appVersion)) setState(() => _newer = v);
        })
        .catchError((Object _) {}); // offline: no banner; Settings still offers the check
  }

  @override
  Widget build(BuildContext context) {
    final v = _newer;
    if (v == null) return const SizedBox.shrink();
    final cs = Theme.of(context).colorScheme;
    return Material(
      key: const Key('update-banner'),
      color: cs.tertiaryContainer,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(12, 6, 4, 6),
        child: Row(
          children: [
            Icon(Icons.system_update, color: cs.onTertiaryContainer),
            const SizedBox(width: 8),
            Expanded(
              child: Text(
                L.t('App version $v is ready (you have $appVersion).', 'Đã có app bản $v (bạn đang dùng $appVersion).'),
                style: TextStyle(color: cs.onTertiaryContainer, fontWeight: FontWeight.w600),
              ),
            ),
            TextButton(
              key: const Key('update-banner-later'),
              onPressed: () => setState(() => _newer = null),
              child: Text(L.t('Later', 'Để sau')),
            ),
            FilledButton(
              key: const Key('update-banner-button'),
              onPressed: _busy
                  ? null
                  : () async {
                      setState(() => _busy = true);
                      await startAppUpdate(context, widget.api, widget.launcher);
                      if (mounted) setState(() => _busy = false);
                    },
              child: Text(L.t('Update', 'Cập nhật')),
            ),
          ],
        ),
      ),
    );
  }
}

/// Settings: the installed app version and, when the server has a newer APK, an Update button. The APK comes from
/// our own server through a 10-minute link (the GitHub repository is private); Android installs it as an update.
class AppUpdateCard extends StatefulWidget {
  const AppUpdateCard({super.key, required this.api, required this.launcher});
  final ApiClient api;
  final LinkLauncher launcher;

  @override
  State<AppUpdateCard> createState() => _AppUpdateCardState();
}

class _AppUpdateCardState extends State<AppUpdateCard> {
  String? _latest;
  bool _checking = true;
  bool _busy = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _check();
  }

  Future<void> _check() async {
    setState(() {
      _checking = true;
      _error = null;
    });
    try {
      final v = await widget.api.latestAppVersion();
      if (mounted) setState(() => _latest = v);
    } catch (e) {
      if (mounted) setState(() => _error = '$e');
    } finally {
      if (mounted) setState(() => _checking = false);
    }
  }

  Future<void> _update() async {
    setState(() => _busy = true);
    await startAppUpdate(context, widget.api, widget.launcher);
    if (mounted) setState(() => _busy = false);
  }

  @override
  Widget build(BuildContext context) {
    final latest = _latest;
    final newer = latest != null && isNewerVersion(latest, appVersion);
    final String status;
    if (_checking) {
      status = L.t('Checking for updates…', 'Đang kiểm tra bản mới…');
    } else if (_error != null) {
      status = L.t('Could not check for updates.', 'Không kiểm tra được bản mới.');
    } else if (newer) {
      status = L.t('New version $latest is available.', 'Đã có bản mới $latest.');
    } else if (latest == null) {
      status = L.t(
        'No newer APK has been published to the server yet.',
        'Máy chủ hiện chưa có gói APK phiên bản mới hơn để tải.',
      );
    } else {
      status = L.t('You have the latest version.', 'Bạn đang dùng bản mới nhất.');
    }
    return Card(
      key: const Key('app-update'),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              L.t('Version & Updates', 'Phiên bản & Cập nhật'),
              key: const Key('app-update-heading'),
              style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700),
            ),
            const SizedBox(height: 8),
            Text(
              L.t('Installed version: $appVersion', 'Phiên bản đang cài: $appVersion'),
              key: const Key('app-version'),
              style: const TextStyle(fontWeight: FontWeight.w600),
            ),
            const SizedBox(height: 4),
            Text(status, key: const Key('app-update-status')),
            const SizedBox(height: 8),
            Row(
              children: [
                if (newer)
                  FilledButton.icon(
                    key: const Key('app-update-button'),
                    onPressed: _busy ? null : _update,
                    icon: const Icon(Icons.system_update),
                    label: Text(L.t('Update to $latest', 'Cập nhật lên $latest')),
                  )
                else
                  OutlinedButton.icon(
                    key: const Key('app-update-check'),
                    onPressed: _checking ? null : _check,
                    icon: const Icon(Icons.refresh),
                    label: Text(L.t('Check for updates', 'Kiểm tra bản mới')),
                  ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}
