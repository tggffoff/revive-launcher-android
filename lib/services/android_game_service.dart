import 'package:flutter/services.dart';

/// Android-only bridge for inspecting an imported APK, invoking Android's
/// user-confirmed package installer, and opening the installed game.
class AndroidGameService {
  static const _channel = MethodChannel('com.revive/game_launcher');

  Future<ApkInfo> inspectApk(String path) async {
    final result = await _channel.invokeMapMethod<String, Object?>(
      'inspectApk',
      <String, Object?>{'path': path},
    );
    if (result == null) {
      throw const PlatformException(
        code: 'APK_METADATA',
        message: 'Android returned no APK metadata.',
      );
    }
    return ApkInfo(
      packageName: result['packageName'] as String,
      versionName: result['versionName'] as String? ?? '',
      versionCode: (result['versionCode'] as num?)?.toInt() ?? 0,
    );
  }

  /// Opens Android's package installer. The user must confirm installation.
  Future<void> installApk(String path) =>
      _channel.invokeMethod<void>('installApk', <String, Object?>{'path': path});

  /// Opens the launch activity of an already-installed package.
  Future<void> launchPackage(String packageName) => _channel.invokeMethod<void>(
        'launchPackage',
        <String, Object?>{'packageName': packageName},
      );
}

class ApkInfo {
  const ApkInfo({
    required this.packageName,
    required this.versionName,
    required this.versionCode,
  });

  final String packageName;
  final String versionName;
  final int versionCode;
}
