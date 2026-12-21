#!/usr/bin/env python3
"""Turn the nanoMuse tree in android/ into Wanees (ونيس). Idempotent.

Wanees stage: the tree arrives already rebranded from OpenMinis to nanoMuse.
This script moves the product identity one step further, and only this:

- Gradle: applicationId io.github.wanees.app, versionCode 1, versionName 0.1.0
  (the Kotlin package and namespace stay, per house rules).
- The places that hard-code the package id (shortcuts).
- The product name: "nanoMuse" and any leftover "Minis" -> "Wanees" in string
  resources and Kotlin string literals (never in identifiers, package names,
  paths such as /var/minis, or MinisSkills). values-ar app_name is ونيس.
- The Soul default name: ونيس.
- Links: help, about, privacy, issues and releases point at the Wanees relay
  pointer. The cloud default is that pointer too: the app discovers our
  relay's current address from it (WaneesRelayDiscovery), so no relay address
  is baked in and no nanoMuse cloud address remains.
- Colours: the nanoMuse blues -> FYG gold on dark (#D4AF37 on #0B0B0F).
- System scheme: wanees (in-app minis:// vocabulary stays).
- Device permissions: the full Google-allowed set for a sideloaded app,
  declared in the manifest with // Wanees: markers (XML comments).
- Arabic first: first launch defaults the app language to Arabic; English
  stays available in Settings, Appearance, Language.
- A handful of first-run strings reworded in Wanees voice (COPY below).

iOS (android/src/ios) is out of scope for this Android slice and is left
untouched; it still carries nanoMuse identity until a later slice.

    python scripts/rebrand.py            # apply, then report leftovers
    python scripts/rebrand.py --check    # report only, write nothing
"""

from __future__ import annotations

import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ANDROID = ROOT / "android" / "src" / "android"
APP = ANDROID / "app"
MAIN = APP / "src" / "main"
JAVA = MAIN / "java" / "com" / "openminis" / "app"
NM_JAVA = MAIN / "java" / "io" / "github" / "nanomuse"
RES = MAIN / "res"

APP_ID = "io.github.wanees.app"
NAME = "Wanees"
NAME_AR = "ونيس"
VERSION_NAME = "0.1.0"
VERSION_CODE = 1
SYSTEM_SCHEME = "wanees"
# Wanees: the relay pointer file on the gym case names our relay's current
# address (the tunnel rotates). Help and about links land here, and the
# cloud default is the pointer itself: WaneesRelayDiscovery reads it,
# health-checks the address, and stores it before any call.
POINTER = "https://barnda.onegym.dpdns.org/wanees-relay.txt"
POINTER_HOST = "https://barnda.onegym.dpdns.org"
PRIVACY_URL = "https://barnda.onegym.dpdns.org/wanees-privacy.html"

# Product words in user-visible text. The tail is an ASCII lookahead rather
# than \b so suffixed forms in other scripts are still caught.
WORD_NM = re.compile(r"\bnanoMuse(?![A-Za-z0-9_])(?!/avatar)")  # Wanees: nanoMuse/avatar is an on-device path, never renamed
WORD_MINIS = re.compile(r"(?<!X-)\bMinis(?!Skills)(?![A-Za-z0-9_])")
changed: list[str] = []


def edit(path: Path, subs: list[tuple[str, str]], count: int = 0) -> None:
    if not path.is_file():
        return
    text = path.read_text(encoding="utf-8")
    new = text
    for pattern, repl in subs:
        new = re.sub(pattern, repl, new, count=count, flags=re.M)
    if new != text:
        path.write_text(new, encoding="utf-8")
        changed.append(str(path.relative_to(ROOT)))


def gradle() -> None:
    edit(
        APP / "build.gradle.kts",
        [
            (r'applicationId = "[^"]+"', f'applicationId = "{APP_ID}"'),
            (r"versionCode = \d+", f"versionCode = {VERSION_CODE}"),
            (r'versionName = "[^"]+"', f'versionName = "{VERSION_NAME}"'),
        ],
    )


def package_ids() -> None:
    edit(
        RES / "xml" / "shortcuts.xml",
        [(r'android:targetPackage="[^"]+"', f'android:targetPackage="{APP_ID}"')],
    )


def product_name() -> None:
    for pattern in ("values*/strings.xml", "values*/nm_strings.xml"):
        for path in sorted(RES.glob(pattern)):
            text = path.read_text(encoding="utf-8")
            new = re.sub(r"\bnanoMuses\b", "Wanees", text)  # Wanees: German genitive form
            new = WORD_NM.sub(NAME, new)
            new = WORD_MINIS.sub(NAME, new)
            if path.parent.name == "values-ar":
                # The Arabic app name is ونيس, never the Latin spelling.
                new = re.sub(
                    r'(<string name="app_name">)[^<]*(</string>)',
                    rf"\g<1>{NAME_AR}\g<2>",
                    new,
                )
                new = new.replace("Wanees Cloud", "سحابة ونيس")
            if new != text:
                ET.fromstring(new.encode("utf-8"))
                path.write_text(new, encoding="utf-8")
                changed.append(str(path.relative_to(ROOT)))
    literal = re.compile(r'"""[\s\S]*?"""|"(?:[^"\\\n]|\\.)*"')
    for base in (JAVA, NM_JAVA):
        for path in sorted(base.rglob("*.kt")):
            text = path.read_text(encoding="utf-8")

            def fix(m: re.Match[str]) -> str:
                s = m.group(0)
                if "://" in s or s.startswith('"io.github') or "github.com" in s:
                    return s  # links() owns URLs; package ids are not copy
                return WORD_MINIS.sub(NAME, WORD_NM.sub(NAME, s))

            new = literal.sub(fix, text)
            if new != text:
                path.write_text(new, encoding="utf-8")
                changed.append(str(path.relative_to(ROOT)))


def soul_defaults() -> None:
    edit(
        JAVA / "agent" / "SoulStore.kt",
        [
            (r'name = "Wanees",', f'name = "{NAME_AR}", // Wanees: the Soul default name'),
            (r'^name: "Wanees"$', f'name: "{NAME_AR}"'),
        ],
    )
    # Display fallbacks for the agent name follow the Soul default.
    for rel in (
        "agent/SoulStore.kt",
        "ui/browser/BrowserSheet.kt",
        "ui/chat/ChatIndicators.kt",
        "ui/settings/SoulSettingsScreen.kt",
    ):
        edit(JAVA / rel, [(r'\{ "Wanees" \}([,)])', rf'{{ "{NAME_AR}" }}\g<1> // Wanees: Soul default name')])
    edit(
        NM_JAVA / "cloud" / "ProfileSync.kt",
        [
            (r'name != "Wanees"', f'name != "{NAME_AR}"'),
            (r'\?: "Wanees"', f'?: "{NAME_AR}"'),
        ],
    )
    edit(
        JAVA / "config" / "ConfigBuiltins.kt",
        [(r'falls back to \\"Wanees\\"', f'falls back to \\"{NAME_AR}\\"')],
    )


def links() -> None:
    edit(
        JAVA / "data" / "UpdateChecker.kt",
        [
            (r'private const val OWNER = "[^"]+"', 'private const val OWNER = "wanees"'),
            (r'private const val REPO = "[^"]+"', 'private const val REPO = "wanees"'),
            (
                r'const val RELEASES_URL: String = "[^"]+".*',
                'const val RELEASES_URL: String = "https://github.com/wanees/wanees/releases"',
            ),
            (
                r'const val INDEX_URL = "[^"]+"',
                f'const val INDEX_URL = "{POINTER_HOST}/wanees-update-index.json"',
            ),
        ],
    )
    # About links open real pages: the base app source, the GPL text, the upstream project.
    edit(
        JAVA / "ui" / "settings" / "AboutScreen.kt",
        [
            (r'openExternalUrl\(context, "[^"]+"\) \},\n                trailing = \{ ExternalLinkIcon\(\) \},\n                showDivider = false,', 'openExternalUrl(context, "https://github.com/nano-muse/nanoMuse") },\n                trailing = { ExternalLinkIcon() },\n                showDivider = false,'),
            (r'(title = stringResource\(R\.string\.nm_about_license\),\n                subtitle = "GPL-3\.0-or-later",\n                onClick = \{ openExternalUrl\(context, )"[^"]+"', r'\g<1>"https://www.gnu.org/licenses/gpl-3.0.html"'),
            (r'(title = stringResource\(R\.string\.nm_about_upstream\),\n                subtitle = stringResource\(R\.string\.nm_about_upstream_detail\),\n                onClick = \{ openExternalUrl\(context, )"[^"]+"', r'\g<1>"https://github.com/OpenMinis/OpenMinis"'),
        ],
    )
    edit(
        JAVA / "ui" / "settings" / "SettingsScreen.kt",
        [
            (r'"https://github\.com/nano-muse/nanoMuse/issues/new"', '"https://github.com/wanees/wanees/issues/new"'),
            (r'return "https://[^"]+" \+\n        "\?template=app_bug_report\.yml"', 'return "https://github.com/wanees/wanees/issues/new" +\n        "?template=app_bug_report.yml"'),
            (r'mailto:dev@openminis\.app', 'mailto:owner@example.com'),
        ],
    )
    edit(
        NM_JAVA / "cloud" / "NanoMuseCloud.kt",
        [
            (
                r'const val DEFAULT_BASE = "[^"]+".*',
                f'const val DEFAULT_BASE = "{POINTER}" // Wanees: relay pointer; discovery stores the relay address before any call',
            ),
            (
                r'const val PRIVACY_URL = "[^"]+".*',
                f'const val PRIVACY_URL = "{PRIVACY_URL}" // Wanees: privacy page on our relay',
            ),
        ],
    )
    edit(
        NM_JAVA / "avatar" / "AvatarShare.kt",
        [(r"https://github\.com/nano-muse/nanoMuse", POINTER)],
    )
    for rel in (
        "auth/OpenRouterOAuthManager.kt",
        "provider/ProviderFactory.kt",
        "provider/openrouter/OpenRouterModelsApi.kt",
    ):
        edit(JAVA / rel, [(r'"https://github\.com/OpenMinis/OpenMinis"', f'"{POINTER}"')])
    # Update checks read our index and repo, never the upstream ones.
    edit(
        NM_JAVA / "community" / "UpdateCheck.kt",
        [
            (r'const val DOWNLOAD_URL = "[^"]+"', f'const val DOWNLOAD_URL = "{POINTER_HOST}/wanees-download.html"'),
            (r'const val INDEX_URL = "[^"]+"', f'const val INDEX_URL = "{POINTER_HOST}/wanees-update-index.json"'),
            (r'const val GITHUB_LATEST_URL = "[^"]+"', 'const val GITHUB_LATEST_URL = "https://api.github.com/repos/wanees/wanees/releases/latest"'),
        ],
    )
    # No Wanees desktop download exists yet; the button hides on a blank URL.
    edit(
        NM_JAVA / "ui" / "reach" / "ComputersScreen.kt",
        [(r'const val DESKTOP_DOWNLOAD_URL = "[^"]*"', 'const val DESKTOP_DOWNLOAD_URL = ""')],
    )
    # Invite, notice, own-key and OAuth-client links land on our pages.
    edit(
        NM_JAVA / "ui" / "cloud" / "AllowanceWaysCard.kt",
        [
            (r'const val OWN_KEY_DOCS = "[^"]+"', f'const val OWN_KEY_DOCS = "{POINTER_HOST}/wanees-download.html"'),
            (r'"https://nanomuse\.cn/web/\?invite="', f'"{POINTER_HOST}/wanees-download.html?invite="'),
        ],
    )
    edit(
        NM_JAVA / "ui" / "cloud" / "CloudAccountScreen.kt",
        [
            (r'const val NOTICE_URL = "[^"]+"', 'const val NOTICE_URL = "https://github.com/nano-muse/nanoMuse"'),
            (r'"https://nanomuse\.cn/web/\?invite="', f'"{POINTER_HOST}/wanees-download.html?invite="'),
        ],
    )
    edit(
        NM_JAVA / "connectors" / "McpAuthDiscovery.kt",
        [(r'const val CLIENT_URI = "[^"]+"', f'const val CLIENT_URI = "{POINTER_HOST}/wanees-download.html"')],
    )


def schemes() -> None:
    edit(
        MAIN / "AndroidManifest.xml",
        [
            (r'<data android:scheme="nanomuse" />', f'<data android:scheme="{SYSTEM_SCHEME}" />'),
            (r'<data android:scheme="minis" />', f'<data android:scheme="{SYSTEM_SCHEME}" />'),
        ],
    )
    # The manifest alone is not the scheme: OwnScheme.SYSTEM is what the app
    # checks incoming links against, so it moves with the manifest.
    edit(
        NM_JAVA / "deeplink" / "OwnScheme.kt",
        [
            (r'const val SYSTEM = "[^"]+"', f'const val SYSTEM = "{SYSTEM_SCHEME}"'),
            (r"`nanomuse://…`", f"`{SYSTEM_SCHEME}://…`"),
            (r"is `nanomuse`", f"is `{SYSTEM_SCHEME}`"),
        ],
    )
    edit(
        JAVA / "deeplink" / "DeepLinkHandler.kt",
        [(r"the system knows the app as `nanomuse://`", f"the system knows the app as `{SYSTEM_SCHEME}://`")],
    )


# FYG: gold #D4AF37 on dark #0B0B0F. (pattern, replacement); Theme.kt only.
THEME_MAP = [
    ("0xFF015CFB", "0xFFD4AF37"),  # primary (gold)
    ("0xFFFFFFFF)\nprivate val TealPrimaryContainer", "0xFF0B0B0F)\nprivate val TealPrimaryContainer"),  # onPrimary
    ("0xFFE5F0FF", "0xFFF5E6B8"),  # primaryContainer / dark onPrimaryContainer
    ("0xFF012F80", "0xFF0B0B0F"),  # onPrimaryContainer
    ("0xFF4F5B6E", "0xFF6B5E2E"),  # secondary
    ("0xFFDCE6F5", "0xFFF0E3BC"),  # secondaryContainer / dark onSecondaryContainer
    ("0xFF101C2E", "0xFF14141A"),  # onSecondaryContainer
    ("0xFF46617A", "0xFF8A7A3A"),  # tertiary
    ("0xFFCDE5FF", "0xFFF0E3BC"),  # tertiaryContainer
    ("0xFF001D32", "0xFF0B0B0F"),  # onTertiaryContainer
    ("0xFFF2F2F7", "0xFFF7F3E8"),  # light background / surface
    ("0xFF1C1C1E", "0xFF14141A"),  # light onBackground / dark card
    ("0xFFE5E5EA", "0xFFEDE4CC"),  # surfaceVariant / dark onBackground
    ("0xFF3C3C43", "0xFF3A3524"),  # onSurfaceVariant
    ("0xFF6E6E73", "0xFF7A7260"),  # outline
    ("0xFF58A6FF", "0xFFE8C766"),  # dark primary (light gold)
    ("0xFF00224D", "0xFF0B0B0F"),  # dark onPrimary
    ("0xFF1A2B4A", "0xFF2A2410"),  # dark primaryContainer
    ("0xFFB8C6DA", "0xFFD8C98F"),  # dark secondary
    ("0xFF22304A", "0xFF14141A"),  # dark onSecondary
    ("0xFF334159", "0xFF2A2410"),  # dark secondaryContainer
    ("0xFF000000", "0xFF0B0B0F"),  # dark background / surface
    ("0xFFC7C7CC", "0xFFD8C98F"),  # dark onSurfaceVariant
    ("0xFF8E8E93", "0xFF9A8F6E"),  # dark outline
    ("0xFFF7F7FA", "0xFFFFFBF0"),  # elevated card
    ("0xFFD1D1D6", "0xFFDDD2AE"),  # light outline soft
    ("0xFF2C2C2E", "0xFF1E1E26"),  # dark elevated card
    ("0xFF38383A", "0xFF33301F"),  # dark outline soft
]

# ChatColors.kt only; light palette first, then dark.
CHAT_MAP = [
    ("userBubble = Color(0xFF000000)", "userBubble = Color(0xFF0B0B0F)"),
    ("inlineCodeText = Color(0xFF015CFB)", "inlineCodeText = Color(0xFF8A6D1F)"),
    ("link = Color(0xFF015CFB)", "link = Color(0xFF8A6D1F)"),
    ("blockquoteBar = Color(0x80015CFB)", "blockquoteBar = Color(0x80D4AF37)"),
    ("thinking = Color(0xFF015CFB)", "thinking = Color(0xFFB8912A)"),
    ("toastBg = Color(0x2E015CFB)", "toastBg = Color(0x2ED4AF37)"),
    ("fabAccent = Color(0xFF015CFB)", "fabAccent = Color(0xFFD4AF37)"),
    ("userBubble = Color(0xFFFFFFFF)", "userBubble = Color(0xFFD4AF37)"),
    ("onUserBubble = Color(0xFF000000)", "onUserBubble = Color(0xFF0B0B0F)"),
    ("inlineCodeText = Color(0xFF58A6FF)", "inlineCodeText = Color(0xFFE8C766)"),
    ("link = Color(0xFF58A6FF)", "link = Color(0xFFE8C766)"),
    ("blockquoteBar = Color(0x8058A6FF)", "blockquoteBar = Color(0x80E8C766)"),
    ("thinking = Color(0xFF58A6FF)", "thinking = Color(0xFFE8C766)"),
    ("toastBg = Color(0x2E58A6FF)", "toastBg = Color(0x2EE8C766)"),
    ("fabAccent = Color(0xFF58A6FF)", "fabAccent = Color(0xFFE8C766)"),
    ("background = Color(0xFF000000)", "background = Color(0xFF0B0B0F)"),
]

# The brand blues, wherever they are hard-coded (any alpha).
GLOBAL_MAP = [
    (r"0x([0-9A-Fa-f]{2})015CFB", r"0x\g<1>D4AF37"),
    (r"0x([0-9A-Fa-f]{2})58A6FF", r"0x\g<1>E8C766"),
    (r"0x([0-9A-Fa-f]{2})0186FB", r"0x\g<1>F0D98C"),
    (r"#015CFB\b", "#D4AF37"),
    (r"#58A6FF\b", "#E8C766"),
    (r"#0186FB\b", "#F0D98C"),
]


def colours() -> None:
    edit(JAVA / "ui" / "theme" / "Theme.kt", [(re.escape(a), b) for a, b in THEME_MAP])
    edit(JAVA / "ui" / "theme" / "ChatColors.kt", [(re.escape(a), b) for a, b in CHAT_MAP], count=1)
    for base in (JAVA, NM_JAVA):
        for path in sorted(base.rglob("*.kt")):
            edit(path, GLOBAL_MAP)
    for path in sorted(RES.rglob("*.xml")):
        if "ic_launcher_foreground_nm" in path.name:
            continue  # gen-android-icons.py owns the launcher vectors
        edit(path, GLOBAL_MAP)
    edit(RES / "values" / "colors.xml", [(r'(<color name="seed">)#[0-9A-Fa-f]+', r"\g<1>#D4AF37")])


PERMISSIONS_BLOCK = """
    <!-- Wanees: full device permissions for a sideloaded personal agent.
         The user grants each one on the phone; nothing is granted silently.
         Declared here so the device tools can ask when they first need it. -->
    <uses-permission android:name="android.permission.READ_SMS" />
    <uses-permission android:name="android.permission.SEND_SMS" />
    <uses-permission android:name="android.permission.RECEIVE_SMS" />
    <uses-permission android:name="android.permission.RECEIVE_MMS" />
    <uses-permission android:name="android.permission.RECEIVE_WAP_PUSH" />
    <uses-permission android:name="android.permission.READ_CELL_BROADCASTS" />
    <uses-permission android:name="android.permission.CALL_PHONE" />
    <uses-permission android:name="android.permission.READ_CALL_LOG" />
    <uses-permission android:name="android.permission.WRITE_CALL_LOG" />
    <uses-permission android:name="android.permission.READ_PHONE_STATE" />
    <uses-permission android:name="android.permission.READ_PHONE_NUMBERS" />
    <uses-permission android:name="android.permission.ANSWER_PHONE_CALLS" />
    <uses-permission android:name="android.permission.MANAGE_OWN_CALLS" />
    <uses-permission android:name="android.permission.PROCESS_OUTGOING_CALLS" android:maxSdkVersion="28" />
    <uses-permission android:name="android.permission.GET_ACCOUNTS" />
    <uses-permission android:name="android.permission.READ_MEDIA_VIDEO" />
    <uses-permission android:name="android.permission.READ_MEDIA_AUDIO" />
    <uses-permission android:name="android.permission.BODY_SENSORS" />
    <uses-permission android:name="android.permission.ACTIVITY_RECOGNITION" />
    <uses-permission android:name="android.permission.HIGH_SAMPLING_RATE_SENSORS" />
    <uses-permission android:name="android.permission.BLUETOOTH_CONNECT" />
    <uses-permission android:name="android.permission.BLUETOOTH_SCAN" />
    <uses-permission android:name="android.permission.BLUETOOTH_ADVERTISE" />
    <uses-permission android:name="android.permission.BLUETOOTH" android:maxSdkVersion="30" />
    <uses-permission android:name="android.permission.BLUETOOTH_ADMIN" android:maxSdkVersion="30" />
    <uses-permission android:name="android.permission.NFC" />
    <uses-permission android:name="android.permission.ACCESS_BACKGROUND_LOCATION" />
    <uses-permission android:name="android.permission.VIBRATE" />
    <uses-permission android:name="android.permission.FLASHLIGHT" />
    <uses-permission android:name="android.permission.SET_WALLPAPER" />
    <uses-permission android:name="android.permission.EXPAND_STATUS_BAR" />
    <uses-permission android:name="android.permission.KILL_BACKGROUND_PROCESSES" />
    <uses-permission android:name="android.permission.REORDER_TASKS" />
    <uses-permission android:name="android.permission.GET_TASKS" />
    <uses-permission android:name="android.permission.DISABLE_KEYGUARD" />
    <uses-permission android:name="android.permission.TURN_SCREEN_ON" />
    <uses-permission android:name="android.permission.QUERY_ALL_PACKAGES" tools:ignore="QueryAllPackagesPermission" />
    <uses-permission android:name="android.permission.PACKAGE_USAGE_STATS" tools:ignore="ProtectedPermissions" />
    <uses-feature android:name="android.hardware.telephony" android:required="false" />
    <uses-feature android:name="android.hardware.bluetooth" android:required="false" />
    <uses-feature android:name="android.hardware.nfc" android:required="false" />
    <uses-feature android:name="android.hardware.sensor.accelerometer" android:required="false" />
"""


def permissions() -> None:
    path = MAIN / "AndroidManifest.xml"
    text = path.read_text(encoding="utf-8")
    if "android.permission.READ_SMS" in text:
        return
    anchor = '<uses-permission android:name="android.permission.CAMERA" />'
    if anchor not in text:
        raise SystemExit("manifest CAMERA anchor not found")
    path.write_text(text.replace(anchor, anchor + PERMISSIONS_BLOCK, 1), encoding="utf-8")
    changed.append(str(path.relative_to(ROOT)))


def arabic_first() -> None:
    """First launch speaks Arabic; the picker keeps every language."""
    edit(
        JAVA / "i18n" / "LocaleWrap.kt",
        [
            (
                r"\.getString\(KEY_LANGUAGE, \"\"\)",
                '.getString(KEY_LANGUAGE, "ar") // Wanees: Arabic first on first launch',
            ),
        ],
    )
    edit(
        JAVA / "MainActivity.kt",
        [
            (
                r'getString\(KEY_LANGUAGE, ""\) \?: ""',
                'getString(KEY_LANGUAGE, "ar") ?: "ar" // Wanees: Arabic first on first launch',
            ),
        ],
    )
    locales = RES / "xml" / "locales_config.xml"
    if 'android:name="ar"' not in locales.read_text(encoding="utf-8"):
        edit(
            locales,
            [
                (
                    r'(<locale android:name="en"/>)',
                    r'<locale android:name="ar"/><!-- Wanees: Arabic first -->\n    \g<1>',
                ),
            ],
        )
    appearance = JAVA / "ui" / "settings" / "AppearanceScreen.kt"
    atext = appearance.read_text(encoding="utf-8")
    if 'LanguageOption("ar"' not in atext:
        atext = atext.replace(
            'LanguageOption("", "\\uD83C\\uDF10", ""),',
            'LanguageOption("", "\\uD83C\\uDF10", ""),\n'
            '    LanguageOption("ar", "\\uD83C\\uDDEA\\uD83C\\uDDEC", "العربية"), // Wanees: Arabic first',
            1,
        )
    atext = atext.replace(
        'prefs.getString(KEY_LANGUAGE, "") ?: "") }',
        'prefs.getString(KEY_LANGUAGE, "ar") ?: "ar") } // Wanees: Arabic first',
    )
    if atext != appearance.read_text(encoding="utf-8"):
        appearance.write_text(atext, encoding="utf-8")
        changed.append(str(appearance.relative_to(ROOT)))


COPY: dict[str, dict[str, str]] = {
    "values": {
        "sessionlist_welcome_subtitle": "Three steps, and Wanees is ready on this phone. The brain runs on our server, this phone is the hands.",
        "about_minis_tagline": "Your personal agent. The brain runs on our server, this phone carries out the work with your permission.",
        "onboarding_welcome_subtitle": "An AI assistant that thinks on our server and works on this phone, only with your permission.",
        "bg_service_notification_title": "Wanees is working",
    },
    "values-ar": {
        "app_name": NAME_AR,
        "sessionlist_welcome_subtitle": "ثلاث خطوات وونيس يبقى جاهز على موبايلك. العقل شغال على سيرفرنا، والموبايل هو الإيد اللي بتنفذ.",
        "about_minis_tagline": "مساعدك الشخصي. العقل شغال على سيرفرنا، والموبايل بينفذ الشغل بإذنك.",
        "onboarding_welcome_subtitle": "مساعد ذكاء اصطناعي بيفكر على سيرفرنا وبيشتغل على موبايلك، وبإذنك بس.",
        "bg_service_notification_title": "ونيس شغال",
    },
}


def reword() -> None:
    for folder, strings in COPY.items():
        target = RES / folder / "strings.xml"
        if not target.is_file():
            continue  # values-ar is assembled with the full translation
        subs = [
            (rf'(<string name="{name}">)[^<]*(</string>)', rf"\g<1>{text}\g<2>")
            for name, text in strings.items()
        ]
        edit(target, subs)
    for path in sorted(RES.glob("values*/strings.xml")):
        edit(
            path,
            [
                (
                    rf'(<string name="browser_minis_browsing">[^<]*?){NAME}([^<]*</string>)',
                    r"\g<1>%1$s\g<2>",
                ),
                (
                    rf'(<string name="browser_minis_browsing">[^<]*?){NAME_AR}([^<]*</string>)',
                    r"\g<1>%1$s\g<2>",
                ),
            ],
        )


def check() -> int:
    problems = 0
    gradle_text = (APP / "build.gradle.kts").read_text(encoding="utf-8")
    for want in (
        f'applicationId = "{APP_ID}"',
        f"versionCode = {VERSION_CODE}",
        f'versionName = "{VERSION_NAME}"',
    ):
        if want not in gradle_text:
            print(f"  ! app/build.gradle.kts lacks {want}")
            problems += 1
    for pattern in ("values*/strings.xml", "values*/nm_strings.xml"):
        for path in sorted(RES.glob(pattern)):
            if WORD_NM.search(path.read_text(encoding="utf-8")):
                print(f"  ! nanoMuse left in {path.relative_to(ROOT)}")
                problems += 1
    leftovers = re.compile(r"0x[0-9A-Fa-f]{2}(015CFB|58A6FF|0186FB)|#015CFB|#58A6FF|#0186FB")
    for base in (JAVA, NM_JAVA):
        for path in sorted(base.rglob("*.kt")):
            for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if leftovers.search(line):
                    print(f"  ! {path.relative_to(ROOT)}:{i}: {line.strip()[:80]}")
                    problems += 1
    manifest = (MAIN / "AndroidManifest.xml").read_text(encoding="utf-8")
    if f'android:scheme="{SYSTEM_SCHEME}"' not in manifest:
        print("  ! AndroidManifest.xml does not register the wanees scheme")
        problems += 1
    if "android.permission.READ_SMS" not in manifest:
        print("  ! AndroidManifest.xml lacks the Wanees permission set")
        problems += 1
    soul = (JAVA / "agent" / "SoulStore.kt").read_text(encoding="utf-8")
    if f'name = "{NAME_AR}"' not in soul:
        print("  ! Soul default name is not ونيس")
        problems += 1
    cloud = (NM_JAVA / "cloud" / "NanoMuseCloud.kt").read_text(encoding="utf-8")
    if "cloud.nanomuse.cn" in cloud or "nanomuse.cn/privacy" in cloud:
        print("  ! cloud default still points at nanoMuse")
        problems += 1
    return problems


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args in (["-h"], ["--help"]):
        print(__doc__.strip())
        return 0
    if args not in ([], ["--check"]):
        print(f"usage: {sys.argv[0]} [--check]  (unknown: {' '.join(args)})", file=sys.stderr)
        return 2
    if not APP.is_dir():
        sys.exit(f"{APP} not found")
    if args == ["--check"]:
        problems = check()
        print("clean" if problems == 0 else f"{problems} leftovers")
        return 1 if problems else 0
    gradle()
    package_ids()
    product_name()
    soul_defaults()
    links()
    schemes()
    colours()
    permissions()
    arabic_first()
    reword()
    for path in sorted(set(changed)):
        print(f"  edited {path}")
    print(f"{len(set(changed))} files changed")
    problems = check()
    print("clean" if problems == 0 else f"{problems} leftovers")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
