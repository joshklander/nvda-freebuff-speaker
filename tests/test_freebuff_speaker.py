#!/usr/bin/env python3
"""Stub tests for the Freebuff Speaker NVDA add-on.

NVDA is not available here, so NVDA's modules are stubbed out and the
add-on code is checked directly: it must compile, its manifest must
be right, its gestures must not clash, it must never open a dialog,
its speech must go through NVDA's main thread, and the reply
watcher's logic must behave (arm on Enter, speak only the new text
once it settles, strip your own message, stop after its time window).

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
ADDON_FILE = os.path.join(REPO, "appModules", "freebuff.py")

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


def _make_module(name):
    module = types.ModuleType(name)
    sys.modules[name] = module
    return module


# addonHandler: initTranslation installs _() as a builtin, like
# NVDA does (with no translation available it returns the string).
import builtins

addonHandler = _make_module("addonHandler")
addonHandler.initTranslation = lambda: setattr(builtins, "_", lambda s: s)

# appModuleHandler
appModuleHandler = _make_module("appModuleHandler")


class _StubAppModuleBase:
    def __init__(self, *args, **kwargs):
        self.processID = 1234
        self.appName = "freebuff"

    def terminate(self):
        pass


appModuleHandler.AppModule = _StubAppModuleBase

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

# logHandler
logHandler = _make_module("logHandler")


class _Logger:
    def exception(self, *args, **kwargs):
        pass

    def info(self, *args, **kwargs):
        pass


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
check("manifest version is 1.0.0", manifest.get("version") == "1.0.0")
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
# 4. Structure: app module, not a global plugin.
# ---------------------------------------------------------------------------
check(
    "app module file is appModules/freebuff.py",
    os.path.isfile(ADDON_FILE),
)
check(
    "AppModule class exists and subclasses appModuleHandler.AppModule",
    issubclass(freebuff.AppModule, appModuleHandler.AppModule),
)
check(
    "event_typedCharacter is defined on the app module",
    hasattr(freebuff.AppModule, "event_typedCharacter"),
)
check(
    "ReplyWatcher has arm, disarm and _pollOnce",
    all(
        hasattr(freebuff.ReplyWatcher, name)
        for name in ("arm", "disarm", "_pollOnce")
    ),
)
check(
    "no globalPlugins folder in the repo",
    not os.path.isdir(os.path.join(REPO, "globalPlugins")),
)
check(
    "source does not import globalPluginHandler",
    "globalPluginHandler" not in source,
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
watcher_source = source[source.index("class ReplyWatcher") : source.index("class AppModule")]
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
            "appModules/freebuff.py",
            "doc/en/readme.md",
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
freebuff._isFreebuffForeground = lambda: True


def _new_app_module():
    return freebuff.AppModule()


def _settle(watcher):
    # Pretend the text has been unchanged for 10 seconds.
    watcher.lastChangeTime = time.monotonic() - 10


# 9a. Enter in the chat input arms the watcher.
spoken.clear()
doc_text["text"] = "You: hello\n"
module = _new_app_module()
module.event_typedCharacter(_StubObject(_Role.EDITABLETEXT, "hello"), "\r")
check("Enter in an edit field arms the watcher", module._watcher.armed)
check(
    "arming captures the document text as the baseline",
    module._watcher.baselineText == "You: hello\n",
)
module._watcher.disarm()

# 9b. Enter in a non-edit field, or another character, does not arm.
module = _new_app_module()
module.event_typedCharacter(_StubObject(_Role.BUTTON), "\r")
check("Enter outside an edit field does not arm", not module._watcher.armed)
module.event_typedCharacter(_StubObject(_Role.EDITABLETEXT, "hello"), "a")
check("typing a letter does not arm", not module._watcher.armed)
module._watcher.disarm()

# 9c. A new reply, once settled, is spoken — only the new part.
spoken.clear()
module = _new_app_module()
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
module = _new_app_module()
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
module = _new_app_module()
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
module = _new_app_module()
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
freebuff._isFreebuffForeground = lambda: False
module = _new_app_module()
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
freebuff._isFreebuffForeground = lambda: True

# 9h. The toggle flips the saved setting and announces it.
spoken.clear()
module = _new_app_module()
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
module = _new_app_module()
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
module = _new_app_module()
doc_text["text"] = "Old conversation line.\n"
module.script_readLastReply(None)
check(
    "read-last-reply without a baseline reads the end of the chat",
    spoken == ["Old conversation line."],
    str(spoken),
)
module._watcher.disarm()

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------
print()
print("%d passed, %d failed" % (PASSED, FAILED))
if FAILURES:
    print("Failures: %s" % ", ".join(FAILURES))
    sys.exit(1)
print("All Freebuff Speaker stub tests passed.")
