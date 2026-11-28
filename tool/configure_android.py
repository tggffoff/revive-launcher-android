"""Configure the generated Android host for OAuth and APK launching."""

from pathlib import Path
import shutil
import xml.etree.ElementTree as ET

MANIFEST = Path("android/app/src/main/AndroidManifest.xml")
RESOURCES = Path("android/app/src/main/res")
ICONS = Path(__file__).resolve().parent / "android_res"
ANDROID_NS = "http://schemas.android.com/apk/res/android"
ANDROID = "{%s}" % ANDROID_NS

if not MANIFEST.exists():
    raise SystemExit("AndroidManifest.xml missing; run flutter create first")

ET.register_namespace("android", ANDROID_NS)
tree = ET.parse(MANIFEST)
root = tree.getroot()

def ensure_permission(name):
    if not any(n.get(ANDROID + "name") == name for n in root.findall("uses-permission")):
        root.insert(0, ET.Element("uses-permission", {ANDROID + "name": name}))

ensure_permission("android.permission.INTERNET")
ensure_permission("android.permission.REQUEST_INSTALL_PACKAGES")
# Revive launches only the package identified by the APK the user imported.
# Package visibility is required for PackageManager to resolve its launch intent.
# Fortnite's package is declared explicitly rather than requesting visibility
# into every installed application.
queries = root.find("queries")
if queries is None:
    queries = ET.Element("queries")
    root.insert(0, queries)
if not any(n.get(ANDROID + "name") == "com.epicgames.fortnite"
           for n in queries.findall("package")):
    ET.SubElement(queries, "package", {ANDROID + "name": "com.epicgames.fortnite"})

application = root.find("application")
if application is None:
    raise SystemExit("Android application node missing")
application.set(ANDROID + "label", "Revive Launcher")
application.set(ANDROID + "allowBackup", "false")

activity = next(
    (n for n in application.findall("activity")
     if n.get(ANDROID + "name", "").endswith("MainActivity")),
    None,
)
if activity is None:
    raise SystemExit("MainActivity not found in AndroidManifest.xml")
activity.set(ANDROID + "exported", "true")
activity.set(ANDROID + "launchMode", "singleTop")

flag = "flutter_deeplinking_enabled"
meta = next(
    (n for n in activity.findall("meta-data") if n.get(ANDROID + "name") == flag),
    None,
)
if meta is None:
    meta = ET.SubElement(activity, "meta-data", {ANDROID + "name": flag})
meta.set(ANDROID + "value", "false")

if not any(
    data.get(ANDROID + "scheme") == "revive" and data.get(ANDROID + "host") == "auth"
    for data in activity.findall("intent-filter/data")
):
    intent = ET.SubElement(activity, "intent-filter")
    ET.SubElement(intent, "action", {ANDROID + "name": "android.intent.action.VIEW"})
    for category in ("DEFAULT", "BROWSABLE"):
        ET.SubElement(intent, "category",
                      {ANDROID + "name": "android.intent.category." + category})
    ET.SubElement(intent, "data", {
        ANDROID + "scheme": "revive",
        ANDROID + "host": "auth",
        ANDROID + "path": "/callback",
    })

# APK installer needs a content:// URI, never a raw file:// URI.
provider = next(
    (n for n in application.findall("provider")
     if n.get(ANDROID + "name") == "androidx.core.content.FileProvider"),
    None,
)
if provider is None:
    provider = ET.SubElement(application, "provider")
provider.set(ANDROID + "name", "androidx.core.content.FileProvider")
provider.set(ANDROID + "authorities", "${applicationId}.fileprovider")
provider.set(ANDROID + "exported", "false")
provider.set(ANDROID + "grantUriPermissions", "true")
provider_meta = next(
    (n for n in provider.findall("meta-data")
     if n.get(ANDROID + "name") == "android.support.FILE_PROVIDER_PATHS"),
    None,
)
if provider_meta is None:
    provider_meta = ET.SubElement(provider, "meta-data")
provider_meta.set(ANDROID + "name", "android.support.FILE_PROVIDER_PATHS")
provider_meta.set(ANDROID + "resource", "@xml/revive_file_paths")

tree.write(MANIFEST, encoding="utf-8", xml_declaration=True)

paths = RESOURCES / "xml"
paths.mkdir(parents=True, exist_ok=True)
(paths / "revive_file_paths.xml").write_text(
    '<?xml version="1.0" encoding="utf-8"?>\\n'
    '<paths xmlns:android="http://schemas.android.com/apk/res/android">\\n'
    '    <files-path name="revive_files" path="." />\\n'
    '</paths>\\n',
    encoding="utf-8",
)

# Flutter's generated MainActivity is the native bridge for the APK installer.
main_activity = next(Path("android/app/src/main/kotlin").rglob("MainActivity.kt"), None)
if main_activity is None:
    raise SystemExit("MainActivity.kt not found after flutter create")
source = main_activity.read_text(encoding="utf-8")
package_line = next(
    (line for line in source.splitlines() if line.startswith("package ")),
    None,
)
if package_line is None:
    raise SystemExit("MainActivity.kt has no package declaration")
package_name = package_line.removeprefix("package ").strip()
main_activity.write_text(
    f"""package {package_name}

import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.core.content.FileProvider
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel
import java.io.File

class MainActivity : FlutterActivity() {{
    private val channelName = "com.revive/game_launcher"

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {{
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, channelName)
            .setMethodCallHandler {{ call, result ->
                try {{
                    when (call.method) {{
                        "inspectApk" -> {{
                            val file = File(call.argument<String>("path") ?: "")
                            if (!file.isFile) throw IllegalArgumentException("APK file not found")
                            val info = if (Build.VERSION.SDK_INT >= 33) {{
                                packageManager.getPackageArchiveInfo(
                                    file.absolutePath,
                                    android.content.pm.PackageManager.PackageInfoFlags.of(0)
                                )
                            }} else {{
                                @Suppress("DEPRECATION")
                                packageManager.getPackageArchiveInfo(file.absolutePath, 0)
                            }} ?: throw IllegalArgumentException("Invalid APK")
                            if (info.packageName != "com.epicgames.fortnite") {{
                                throw IllegalArgumentException("This APK is not Fortnite for Android")
                            }}
                            result.success(mapOf(
                                "packageName" to info.packageName,
                                "versionName" to (info.versionName ?: ""),
                                "versionCode" to (if (Build.VERSION.SDK_INT >= 28) info.longVersionCode else info.versionCode.toLong())
                            ))
                        }}
                        "installApk" -> {{
                            val file = File(call.argument<String>("path") ?: "")
                            if (!file.isFile) throw IllegalArgumentException("APK file not found")
                            if (Build.VERSION.SDK_INT >= 26 && !packageManager.canRequestPackageInstalls()) {{
                                startActivity(Intent(
                                    Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                                    Uri.parse("package:$packageName")
                                ))
                                result.error("INSTALL_PERMISSION_REQUIRED", "Allow Revive to install APKs, then retry.", null)
                                return@setMethodCallHandler
                            }}
                            val uri = FileProvider.getUriForFile(
                                this,
                                "$packageName.fileprovider",
                                file
                            )
                            val intent = Intent(Intent.ACTION_VIEW).apply {{
                                setDataAndType(uri, "application/vnd.android.package-archive")
                                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                            }}
                            startActivity(intent)
                            result.success(null)
                        }}
                        "launchPackage" -> {{
                            val target = call.argument<String>("packageName")
                                ?: throw IllegalArgumentException("Package name missing")
                            if (target != "com.epicgames.fortnite") {{
                                throw IllegalArgumentException("Unsupported game package")
                            }}
                            val intent = packageManager.getLaunchIntentForPackage(target)
                                ?: throw IllegalStateException("APP_NOT_INSTALLED")
                            intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                            startActivity(intent)
                            result.success(null)
                        }}
                        else -> result.notImplemented()
                    }}
                }} catch (error: Exception) {{
                    val code = if (error.message == "APP_NOT_INSTALLED") "APP_NOT_INSTALLED" else "ANDROID_LAUNCH_ERROR"
                    result.error(code, error.message ?: "Android operation failed", null)
                }}
            }}
    }}
}}
""",
    encoding="utf-8",
)

for folder in sorted(ICONS.glob("mipmap-*")):
    target = RESOURCES / folder.name
    target.mkdir(parents=True, exist_ok=True)
    shutil.copy2(folder / "ic_launcher.png", target / "ic_launcher.png")

print("Android project configured.")
