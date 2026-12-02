#!/usr/bin/env python3
"""Stub tests for the Freebuff Speaker NVDA add-on.

NVDA is not available here, so NVDA's modules are stubbed out and the
add-on code is checked directly: it must compile, its manifest must
be right, its gestures must not clash, it must never open a dialog,
its speech must go through NVDA's main thread, and the reply
watcher's logic must behave (arm on Enter, speak only the new text
once it settles, strip your own message, stop after its time window).

Version 1.0.1 rebuilt the add-on as a global plugin (the 1.0.0 app
module never loaded in the live test), so these tests also check
that: the gestures and the Enter handler do nothing when Freebuff
is not the foreground app, and that Freebuff is recognised by the
window title as a fallback when the app name does not match.

Version 1.0.2: the 1.0.1 keys were still silent in the live test.
The foreground match is now a substring match that also accepts
"codebuff", and the two manual keys no longer stay silent outside
Freebuff — they say so, naming the app and window NVDA sees.
These tests check the new match and the spoken answer; the
Enter handler and the reply watcher still stay quiet outside
Freebuff, as before.

Run from anywhere with Python 3:

    python tests/test_freebuff_speaker.py
"""

import importlib.util
import os
import py_compile
import sys
import time
import types
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
ADDON_FILE = os.path.join(REPO, "globalPlugins", "freebuffSpeaker", "__init__.py")

PASSED = 0
FAILED = 0
FAILURES = []


def check(name, condition, detail=""):
    global PASSED, FAILED
    if condition:
        PASSED += 1
        print("PASS: %s" % name)
    else:
        FAILED += 1
        FAILURES.append(name)
        print("FAIL: %s %s" % (name, detail))


# ---------------------------------------------------------------------------
# Stub NVDA modules, then import the add-on file as a normal module.
# ---------------------------------------------------------------------------

spoken = []  # texts passed to ui.message
queued = []  # (function, args) passed to queueHandler.queueFunction
registered_gestures = []  # (function name, gesture) from @script
log_lines = []  # ("info"/"exception", args) passed to the logger


def _make_module(name):
    module = types.ModuleType(name)
    sys.modules[name] = module
    return module


# addonHandler: initTranslation installs _() as a builtin, like
# NVDA does (with no translation available it returns the string).
import builtins

addonHandler = _make_module("addonHandler")
addonHandler.initTranslation = lambda: setattr(builtins, "_", lambda s: s)

# globalPluginHandler
globalPluginHandler = _make_module("globalPluginHandler")


class _StubGlobalPluginBase:
    def __init__(self, *args, **kwargs):
        pass

    def terminate(self):
        pass


globalPluginHandler.GlobalPlugin = _StubGlobalPluginBase

# config: a dict with a .spec attribute, like NVDA's config.conf.
config = _make_module("config")


class _Conf(dict):
    def __init__(self):
        super().__init__()
        self.spec = {}
        self["FreebuffSpeaker"] = {"autoReadReplies": True}


config.conf = _Conf()

# controlTypes
controlTypes = _make_module("controlTypes")


class _Role:
    DOCUMENT = "document"
    EDITABLETEXT = "editableText"
    BUTTON = "button"


controlTypes.Role = _Role

# api
api = _make_module("api")
api.getFocusObject = lambda: None
api.getForegroundObject = lambda: None

# textInfos
textInfos = _make_module("textInfos")
textInfos.POSITION_ALL = "all"

# ui
ui = _make_module("ui")


def _ui_message(text):
    spoken.append(text)


ui.message = _ui_message

# queueHandler: run the queued call straight away, like NVDA's main
# thread would, and record it.
queueHandler = _make_module("queueHandler")
queueHandler.eventQueue = object()


def _queue_function(queue, func, *args):
    queued.append((func, args))
    func(*args)


queueHandler.queueFunction = _queue_function

# scriptHandler: record the gesture, leave the function alone.
scriptHandler = _make_module("scriptHandler")


def _script(description=None, category=None, gesture=None, gestures=None, **kwargs):
    def decorator(func):
        registered_gestures.append((func.__name__, gesture))
        return func

    return decorator


scriptHandler.script = _script

# logHandler: record the log lines so the tests can check logging.
logHandler = _make_module("logHandler")


class _Logger:
    def exception(self, *args, **kwargs):
        log_lines.append(("exception", args))

    def info(self, *args, **kwargs):
        log_lines.append(("info", args))


logHandler.getLogger = lambda name: _Logger()

# Import the add-on file.
spec = importlib.util.spec_from_file_location("freebuff_under_test", ADDON_FILE)
freebuff = importlib.util.module_from_spec(spec)
spec.loader.exec_module(freebuff)

# The watcher starts real threading.Timers; replace them with fakes
# so no background thread can fire during the tests.
_real_timer = freebuff.threading.Timer


class _FakeTimer:
    def __init__(self, interval, function, *args, **kwargs):
        self.interval = interval
        self.function = function

    def start(self):
        pass

    def cancel(self):
        pass

    @property
    def daemon(self):
        return True

    @daemon.setter
    def daemon(self, value):
        pass


freebuff.threading.Timer = _FakeTimer

# The real foreground detection, saved before the tests below
# replace it with fakes.
_real_foreground_detection = freebuff._foregroundDetection


def _set_foreground(matched, app="freebuff", title="Freebuff"):
    """Pretend Freebuff is (or is not) the foreground app."""
    if matched:
        freebuff._foregroundDetection = lambda: (
            True,
            "app name contains freebuff",
            app,
            title,
        )
    else:
        freebuff._foregroundDetection = lambda: (False, "no match", app, title)


# ---------------------------------------------------------------------------
# 1. It compiles.
# ---------------------------------------------------------------------------
try:
    py_compile.compile(ADDON_FILE, doraise=True)
    check("add-on file compiles", True)
except Exception as exc:  # noqa: BLE001
    check("add-on file compiles", False, str(exc))

with open(ADDON_FILE, encoding="utf-8") as handle:
    source = handle.read()

# ---------------------------------------------------------------------------
# 2. Manifest fields.
# ---------------------------------------------------------------------------
manifest = {}
with open(os.path.join(REPO, "manifest.ini"), encoding="utf-8") as handle:
    for line in handle:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        manifest[key.strip()] = value.strip().strip('"')

check("manifest name is freebuffSpeaker", manifest.get("name") == "freebuffSpeaker")
check("manifest version is 1.0.2", manifest.get("version") == "1.0.2")
check("manifest author is Joshua Klander", manifest.get("author") == "Joshua Klander")
check(
    "manifest minimumNVDAVersion is 2023.1",
    manifest.get("minimumNVDAVersion") == "2023.1",
)
check(
    "manifest lastTestedNVDAVersion is 2026.3",
    manifest.get("lastTestedNVDAVersion") == "2026.3",
)
check(
    "manifest url starts with https",
    (manifest.get("url") or "").startswith("https://"),
    manifest.get("url", ""),
)
check("manifest has a description", bool(manifest.get("description")))
check("manifest has a license key", bool(manifest.get("license")))

# ---------------------------------------------------------------------------
# 3. Gestures: the right ones, and not the Quick Notes ones.
# ---------------------------------------------------------------------------
gestures = dict(registered_gestures)
check(
    "toggle gesture is NVDA+alt+f",
    gestures.get("script_toggleAutoRead") == "kb:NVDA+alt+f",
    str(registered_gestures),
)
check(
    "read-last-reply gesture is NVDA+alt+p",
    gestures.get("script_readLastReply") == "kb:NVDA+alt+p",
    str(registered_gestures),
)
check(
    "no gesture reuses Quick Notes NVDA+alt+n",
    "kb:NVDA+alt+n" not in gestures.values(),
)
check(
    "no gesture reuses Quick Notes NVDA+alt+shift+n",
    "kb:NVDA+alt+shift+n" not in gestures.values(),
)
# Both gestures were verified against the NVDA 2026.3.1 Commands
# Quick Reference: neither appears there. (NVDA+alt+r and
# NVDA+alt+l were rejected for exactly that reason.)
check(
    "gestures are not the rejected NVDA+alt+r / NVDA+alt+l",
    "kb:NVDA+alt+r" not in gestures.values()
    and "kb:NVDA+alt+l" not in gestures.values(),
)

# ---------------------------------------------------------------------------
# 4. Structure: global plugin, not an app module.
# ---------------------------------------------------------------------------
check(
    "global plugin file is globalPlugins/freebuffSpeaker/__init__.py",
    os.path.isfile(ADDON_FILE),
)
check(
    "GlobalPlugin class exists and subclasses globalPluginHandler.GlobalPlugin",
    issubclass(freebuff.GlobalPlugin, globalPluginHandler.GlobalPlugin),
)
check(
    "event_typedCharacter is defined on the global plugin",
    hasattr(freebuff.GlobalPlugin, "event_typedCharacter"),
)
check(
    "ReplyWatcher has arm, disarm and _pollOnce",
    all(
        hasattr(freebuff.ReplyWatcher, name)
        for name in ("arm", "disarm", "_pollOnce")
    ),
)
check(
    "no appModules folder in the repo",
    not os.path.isdir(os.path.join(REPO, "appModules")),
)
check(
    "source imports globalPluginHandler",
    "import globalPluginHandler" in source,
)
check(
    "source does not import appModuleHandler",
    "appModuleHandler" not in source,
)

# ---------------------------------------------------------------------------
# 5. No synchronous dialogs (the Quick Notes v1.1.0 crash class).
# ---------------------------------------------------------------------------
check("no wx import", "import wx" not in source)
check("no ShowModal call", "ShowModal" not in source)
check("no MessageBox call", "MessageBox" not in source)
check("no gui.messageBox call", "gui.messageBox" not in source)

# ---------------------------------------------------------------------------
# 6. Speech goes through NVDA's main thread.
# ---------------------------------------------------------------------------
check(
    "speech is queued with queueHandler.queueFunction",
    "queueHandler.queueFunction(queueHandler.eventQueue, ui.message" in source,
)
watcher_source = source[source.index("class ReplyWatcher") : source.index("class GlobalPlugin")]
check(
    "the watcher never calls ui.message directly",
    "ui.message(" not in watcher_source,
)

# ---------------------------------------------------------------------------
# 7. LICENSE file.
# ---------------------------------------------------------------------------
license_path = os.path.join(REPO, "LICENSE")
with open(license_path, encoding="utf-8") as handle:
    license_text = handle.read()
check(
    "LICENSE is GPL version 2",
    license_text.strip().startswith("GNU GENERAL PUBLIC LICENSE")
    and "Version 2, June 1991" in license_text,
)

# ---------------------------------------------------------------------------
# 8. The package builds and contains exactly the right files.
# ---------------------------------------------------------------------------
os.chdir(REPO)
build_result = os.system("%s build.py > /dev/null 2>&1" % sys.executable)
package_path = os.path.join(REPO, "freebuffSpeaker.nvda-addon")
check("build.py runs", build_result == 0 and os.path.isfile(package_path))
if os.path.isfile(package_path):
    with zipfile.ZipFile(package_path) as package:
        names = sorted(package.namelist())
    check(
        "package contains exactly the expected files",
        names
        == [
            "LICENSE",
            "README.md",
            "doc/en/readme.md",
            "globalPlugins/freebuffSpeaker/__init__.py",
            "manifest.ini",
        ],
        str(names),
    )
    with zipfile.ZipFile(package_path) as package:
        packaged_manifest = package.read("manifest.ini").decode("utf-8")
    check("manifest.ini is at the package root", "name = freebuffSpeaker" in packaged_manifest)

# ---------------------------------------------------------------------------
# 9. Watcher logic, with the document text faked.
# ---------------------------------------------------------------------------


class _StubObject:
    def __init__(self, role, value=""):
        self.role = role
        self.value = value
        self.parent = None
        self.children = []


doc_text = {"text": ""}


def _fake_document_text():
    return doc_text["text"] or None


freebuff._getDocumentText = _fake_document_text

# Freebuff is the foreground app unless a test below says otherwise.
_set_foreground(True)


def _new_plugin():
    return freebuff.GlobalPlugin()


def _settle(watcher):
    # Pretend the text has been unchanged for 10 seconds.
    watcher.lastChangeTime = time.monotonic() - 10


def _log_contains(word):
    return any(word in str(a) for _, args in log_lines for a in args)


# The plugin logs when it loads.
log_lines.clear()
module = _new_plugin()
check("the plugin logs when it loads", _log_contains("loaded"), str(log_lines))
module._watcher.disarm()

# 9a. Enter in the chat input arms the watcher.
spoken.clear()
log_lines.clear()
doc_text["text"] = "You: hello\n"
module = _new_plugin()
module.event_typedCharacter(_StubObject(_Role.EDITABLETEXT, "hello"), "\r")
check("Enter in an edit field arms the watcher", module._watcher.armed)
check(
    "arming captures the document text as the baseline",
    module._watcher.baselineText == "You: hello\n",
)
check("arming is logged", _log_contains("armed"), str(log_lines))
module._watcher.disarm()

# 9b. Enter in a non-edit field, or another character, does not arm.
module = _new_plugin()
module.event_typedCharacter(_StubObject(_Role.BUTTON), "\r")
check("Enter outside an edit field does not arm", not module._watcher.armed)
module.event_typedCharacter(_StubObject(_Role.EDITABLETEXT, "hello"), "a")
check("typing a letter does not arm", not module._watcher.armed)
module._watcher.disarm()

# 9c. A new reply, once settled, is spoken — only the new part.
spoken.clear()
module = _new_plugin()
doc_text["text"] = "You: hello\n"
module._watcher.arm("hello")
doc_text["text"] = "You: hello\nSure, here is the fix.\n"
module._watcher._pollOnce()  # text changed: note it, say nothing
check("a growing reply is not spoken yet", spoken == [])
_settle(module._watcher)
module._watcher._pollOnce()  # settled: speak the new part
check(
    "a settled reply is spoken",
    spoken == ["Sure, here is the fix."],
    str(spoken),
)
module._watcher.disarm()

# 9d. Your own message is stripped, not read back to you.
spoken.clear()
module = _new_plugin()
doc_text["text"] = "Chat\n"
module._watcher.arm("hello there")
doc_text["text"] = "Chat\nhello there\nOf course.\n"
module._watcher._pollOnce()
_settle(module._watcher)
module._watcher._pollOnce()
check(
    "your own sent message is stripped from the reply",
    spoken == ["Of course."],
    str(spoken),
)
module._watcher.disarm()

# 9e. A second chunk of the same reply is spoken too.
spoken.clear()
module = _new_plugin()
doc_text["text"] = "You: hello\n"
module._watcher.arm("hello")
doc_text["text"] = "You: hello\nFirst part.\n"
module._watcher._pollOnce()
_settle(module._watcher)
module._watcher._pollOnce()
doc_text["text"] = "You: hello\nFirst part.\nSecond part.\n"
module._watcher._pollOnce()
_settle(module._watcher)
module._watcher._pollOnce()
check(
    "a second chunk of the same reply is spoken too",
    spoken == ["First part.", "Second part."],
    str(spoken),
)
module._watcher.disarm()

# 9f. After the 60-second window the watcher stops on its own.
spoken.clear()
module = _new_plugin()
doc_text["text"] = "You: hello\n"
module._watcher.arm("hello")
module._watcher.armedAt = time.monotonic() - 61
doc_text["text"] = "You: hello\nA late reply.\n"
module._watcher._pollOnce()
check(
    "the watcher disarms after its 60-second window",
    not module._watcher.armed and spoken == [],
    str(spoken),
)
module._watcher.disarm()

# 9g. Nothing is spoken when Freebuff is not the foreground app.
spoken.clear()
_set_foreground(False)
module = _new_plugin()
doc_text["text"] = "You: hello\n"
module._watcher.arm("hello")
doc_text["text"] = "You: hello\nA reply while you are elsewhere.\n"
module._watcher._pollOnce()
_settle(module._watcher)
module._watcher._pollOnce()
check(
    "nothing is spoken when Freebuff is not in the foreground",
    spoken == [],
    str(spoken),
)
module._watcher.disarm()
_set_foreground(True)

# 9h. The toggle flips the saved setting and announces it.
spoken.clear()
module = _new_plugin()
module.script_toggleAutoRead(None)
check(
    "toggle turns auto-read off and says so",
    module._autoReadOn is False
    and config.conf["FreebuffSpeaker"]["autoReadReplies"] is False
    and spoken == ["Freebuff reply reading off."],
    str(spoken),
)
module.script_toggleAutoRead(None)
check(
    "toggle turns auto-read back on and says so",
    module._autoReadOn is True and spoken[-1] == "Freebuff reply reading on.",
    str(spoken),
)
module._watcher.disarm()

# 9i. Read-last-reply reads the new text since the baseline.
spoken.clear()
module = _new_plugin()
doc_text["text"] = "You: hello\nHere is the answer.\n"
module._watcher.baselineText = "You: hello\n"
module.script_readLastReply(None)
check(
    "read-last-reply speaks the new text",
    spoken == ["Here is the answer."],
    str(spoken),
)
module._watcher.disarm()

# 9j. Read-last-reply with no baseline reads the end of the chat.
spoken.clear()
module = _new_plugin()
doc_text["text"] = "Old conversation line.\n"
module.script_readLastReply(None)
check(
    "read-last-reply without a baseline reads the end of the chat",
    spoken == ["Old conversation line."],
    str(spoken),
)
module._watcher.disarm()

# 9k. Enter does not arm when Freebuff is not the foreground app.
# (A global plugin sees typing in every app, so this guard is what
# keeps it from arming on Enter presses elsewhere.)
spoken.clear()
_set_foreground(False, app="notepad", title="Untitled - Notepad")
module = _new_plugin()
doc_text["text"] = "You: hello\n"
module.event_typedCharacter(_StubObject(_Role.EDITABLETEXT, "hello"), "\r")
check(
    "Enter does not arm when Freebuff is not foreground",
    not module._watcher.armed,
)
module._watcher.disarm()
_set_foreground(True)

# 9l. The toggle answers when Freebuff is not foreground: it says
# so, naming the app and window NVDA sees, and does not flip the
# setting. (1.0.2: a manual key must never stay silent — silence
# looks exactly like a dead key.)
spoken.clear()
log_lines.clear()
_set_foreground(False, app="notepad", title="Untitled - Notepad")
module = _new_plugin()
module.script_toggleAutoRead(None)
check(
    "toggle outside Freebuff speaks and does not flip the setting",
    module._autoReadOn is True
    and config.conf["FreebuffSpeaker"]["autoReadReplies"] is True
    and spoken
    == [
        "Freebuff Speaker: Freebuff is not the foreground app. "
        "App: notepad. Window: Untitled - Notepad."
    ]
    and _log_contains("not foreground"),
    str(spoken),
)
module._watcher.disarm()
_set_foreground(True)

# 9m. Read-last-reply answers when Freebuff is not foreground,
# instead of staying silent, and reads nothing.
spoken.clear()
_set_foreground(False, app="notepad", title="Untitled - Notepad")
module = _new_plugin()
doc_text["text"] = "You: hello\nHere is the answer.\n"
module.script_readLastReply(None)
check(
    "read-last-reply outside Freebuff speaks and reads nothing",
    spoken
    == [
        "Freebuff Speaker: Freebuff is not the foreground app. "
        "App: notepad. Window: Untitled - Notepad."
    ],
    str(spoken),
)
module._watcher.disarm()
_set_foreground(True)

# 9n. The foreground match is a substring match on the app name or
# the window title, and also accepts "codebuff" (Freebuff is
# Codebuff's free tier, so the window can be branded either way).
# An unrelated app and title do not match.
class _StubFg:
    def __init__(self, appName, name):
        self.appModule = types.SimpleNamespace(appName=appName)
        self.name = name


freebuff._foregroundDetection = _real_foreground_detection
api.getForegroundObject = lambda: _StubFg("electron", "Freebuff - Chat")
matched, reason, appName, title = freebuff._foregroundDetection()
check(
    "window title containing Freebuff matches",
    matched and reason == "window title contains freebuff",
    str((matched, reason, appName, title)),
)
api.getForegroundObject = lambda: _StubFg("Freebuff Desktop", "Chat")
matched, reason, appName, title = freebuff._foregroundDetection()
check(
    "app name containing freebuff matches (substring, not exact)",
    matched and reason == "app name contains freebuff",
    str((matched, reason, appName, title)),
)
api.getForegroundObject = lambda: _StubFg("Freebuff", "Chat")
matched, reason, appName, title = freebuff._foregroundDetection()
check(
    "exact app name freebuff still matches",
    matched and reason == "app name contains freebuff",
    str((matched, reason, appName, title)),
)
api.getForegroundObject = lambda: _StubFg("electron", "Codebuff")
matched, reason, appName, title = freebuff._foregroundDetection()
check(
    "window title containing Codebuff matches",
    matched and reason == "window title contains codebuff",
    str((matched, reason, appName, title)),
)
api.getForegroundObject = lambda: _StubFg("codebuff", "Chat")
matched, reason, appName, title = freebuff._foregroundDetection()
check(
    "app name codebuff matches",
    matched and reason == "app name contains codebuff",
    str((matched, reason, appName, title)),
)
api.getForegroundObject = lambda: _StubFg("notepad", "Untitled - Notepad")
matched, reason, appName, title = freebuff._foregroundDetection()
check(
    "an unrelated app and title do not match",
    not matched,
    str((matched, reason, appName, title)),
)
api.getForegroundObject = lambda: None
_set_foreground(True)

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------
print()
print("%d passed, %d failed" % (PASSED, FAILED))
if FAILURES:
    print("Failures: %s" % ", ".join(FAILURES))
    sys.exit(1)
print("All Freebuff Speaker stub tests passed.")
