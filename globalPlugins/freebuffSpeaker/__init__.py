# Freebuff Speaker
# Copyright (C) 2026 Joshua Klander
# This file is covered by the GNU General Public License, version 2.
# See the file LICENSE for details.
#
# An NVDA global plugin for Freebuff Desktop.
#
# Freebuff is an Electron app: its chat screen is a Chromium web page
# served by a local Bun server, so NVDA reads it like a web page.
# The problem is that Freebuff does not mark its chat replies as ARIA
# live regions, so NVDA's built-in "Report dynamic content changes"
# never announces them. This add-on does the speaking itself:
#
#   * When you press Enter in the chat input, the add-on starts
#     watching the chat document.
#   * Freebuff streams its reply token by token, so the add-on waits
#     until the text has stopped changing for a few seconds, then
#     speaks only the new part of the reply.
#   * If the reply keeps growing (the agent runs a command and then
#     writes more), each new settled chunk is spoken too, for up to
#     60 seconds after you sent your message.
#   * NVDA+Alt+F turns automatic reading on and off.
#   * NVDA+Alt+P reads the last reply again on demand.
#
# Design notes:
#   * Version 1.0.0 was an app module for Freebuff.exe. In the live
#     test it installed and showed as enabled, but the gestures were
#     completely silent even with Freebuff focused and the cursor in
#     the chat box: the app module never loaded at all, most likely
#     because the process-name match failed or because Electron's
#     multi-process behaviour defeats it. Version 1.0.1 is a global
#     plugin instead, the way Quick Notes works: it loads with NVDA
#     and its gestures always work, but it only acts when Freebuff
#     is the foreground app, and it stays silent everywhere else.
#   * Version 1.0.2: the 1.0.1 keys were still silent in the live
#     test. The gestures are registered exactly like Quick Notes',
#     so the likely cause is the foreground check in front of both
#     keys: it only matched the exact app name "freebuff", and when
#     it missed, the keys did nothing at all, silently. The manual
#     keys now always answer — outside Freebuff they say so, and
#     name the app and window NVDA sees, so the match can be fixed
#     exactly. The match itself is now a substring match, and also
#     accepts "codebuff", since Freebuff is Codebuff's free tier
#     and the window can be branded either way.
#   * It never opens a dialog. There is no settings screen at all,
#     so the Quick Notes v1.1.0 crash (a dialog opened in the middle
#     of a keypress) cannot happen here.
#   * The reply check runs on a background timer thread, following
#     the pattern of the WhatsAppPlus add-on's auto-read feature.
#     Speech is always handed to NVDA's main thread with
#     queueHandler.queueFunction, never called from the timer thread.
#   * Everything is logged (plugin load, arming, disarming, speech
#     queued, gestures ignored outside Freebuff) so the NVDA log can
#     diagnose the next test: search the log for "Freebuff Speaker".

import threading
import time

import addonHandler
import api
import config
import controlTypes
import globalPluginHandler
import logHandler
import queueHandler
import textInfos
import ui
from scriptHandler import script

addonHandler.initTranslation()
log = logHandler.getLogger(__name__)

# How often the chat document is checked while a reply is expected.
POLL_INTERVAL = 0.75
# How long the reply text must stay unchanged before it is read.
# Freebuff streams token by token, so a short pause is not the end.
SETTLE_SECONDS = 3.0
# How long after you send a message the add-on keeps listening for
# more of the reply (the agent may pause while it runs a command).
ARM_WINDOW_SECONDS = 60.0
# Long replies are cut off at this many characters when read
# automatically, so a huge code dump does not talk for minutes.
# Press Control to stop speech, or NVDA+Alt+P to hear the reply again.
MAX_AUTO_SPEAK_CHARS = 3000
# The manual "read last reply" command reads up to this many.
MAX_MANUAL_READ_CHARS = 8000


def _speak(text):
	"""Speak text through NVDA's main thread.

	Must be used from the timer thread: NVDA speech calls are only
	safe on the main thread, so the text is queued for it, exactly
	like the WhatsAppPlus add-on does for its auto-read feature.
	"""
	log.info("Freebuff Speaker: queueing speech (%d chars): %r", len(text), text[:120])
	try:
		queueHandler.queueFunction(queueHandler.eventQueue, ui.message, text)
	except Exception:
		log.exception("Freebuff Speaker: could not queue speech")


# Words that identify Freebuff, in the app name or the window title.
# Freebuff is the free tier of Codebuff, so the window can be
# branded either way; match either word.
FREEBUFF_WORDS = ("freebuff", "codebuff")


def _foregroundDetection():
	"""How the foreground app matches Freebuff, or why it does not.

	Returns (matched, reason, appName, title). The match is a
	substring one: the foreground app name or window title only
	needs to contain "freebuff" or "codebuff". The exact app name
	and window title were never verified against the real app —
	the 1.0.1 tests guessed the process might present as
	"electron" and the title as "Freebuff - Chat" — so an exact
	match is too strict to trust.
	"""
	try:
		fg = api.getForegroundObject()
		if fg is None:
			return False, "no foreground object", "", ""
		appName = ""
		try:
			appModule = fg.appModule
			if appModule is not None:
				appName = appModule.appName or ""
		except Exception:
			appName = ""
		title = ""
		try:
			title = fg.name or ""
		except Exception:
			title = ""
		appNameLower = appName.lower()
		titleLower = title.lower()
		for word in FREEBUFF_WORDS:
			if word in appNameLower:
				return True, "app name contains %s" % word, appName, title
		for word in FREEBUFF_WORDS:
			if word in titleLower:
				return True, "window title contains %s" % word, appName, title
		return False, "no match", appName, title
	except Exception:
		return False, "error checking foreground", "", ""


def _speakNotInFreebuff(appName, title):
	"""Tell the user a manual key was pressed outside Freebuff.

	A key the user pressed on purpose must always answer: silence
	looks exactly like a dead key, which is how 1.0.1 failed. The
	app and window NVDA sees are spoken too, so the user can report
	them back and the foreground match can be fixed exactly.
	"""
	parts = [_("Freebuff Speaker: Freebuff is not the foreground app.")]
	if appName:
		parts.append(_("App: %s.") % appName)
	if title:
		parts.append(_("Window: %s.") % title)
	ui.message(" ".join(parts))


def _isFreebuffForeground():
	"""True when Freebuff is the foreground app."""
	return _foregroundDetection()[0]


def _findDocument(root):
	"""Find the browse-mode document under a window object.

	Searches breadth-first with a cap on visited objects, so a big
	or unusual window tree cannot hang the add-on.
	"""
	if root is None:
		return None
	stack = [root]
	visited = 0
	while stack and visited < 200:
		obj = stack.pop()
		visited += 1
		try:
			if obj.role == controlTypes.Role.DOCUMENT:
				return obj
			children = obj.children
		except Exception:
			continue
		stack.extend(children)
	return None


def _getDocument():
	"""The Freebuff chat document, or None if it cannot be found.

	Usually the focus is already inside the document (for example
	in the chat input), so walk up from the focus first. Otherwise
	search down from the foreground window.
	"""
	obj = api.getFocusObject()
	while obj is not None:
		try:
			if obj.role == controlTypes.Role.DOCUMENT:
				return obj
			obj = obj.parent
		except Exception:
			return None
	return _findDocument(api.getForegroundObject())


def _getDocumentText():
	"""All the text of the Freebuff chat document, or None."""
	doc = _getDocument()
	if doc is None:
		return None
	try:
		return doc.makeTextInfo(textInfos.POSITION_ALL).text
	except Exception:
		return None


def _commonPrefixLength(a, b):
	length = 0
	for first, second in zip(a, b):
		if first != second:
			break
		length += 1
	return length


def _newTextSince(baseline, text):
	"""The part of text that is new compared with baseline.

	Normally the reply is simply appended, so the new text starts
	with the baseline. If the page re-rendered and the old text no
	longer lines up exactly, fall back to the longest shared prefix;
	if even that is mostly gone, return the last chunk of the text.
	"""
	if not baseline:
		return text
	if text.startswith(baseline):
		return text[len(baseline):]
	prefix = _commonPrefixLength(baseline, text)
	if prefix >= int(len(baseline) * 0.8):
		return text[prefix:]
	return text[-1500:]


def _stripSentMessage(tail, sentText):
	"""Remove your own just-sent message from the start of a reply.

	Your message appears in the chat as a bubble after you press
	Enter, usually just before the agent's reply. Hearing your own
	message read back is not useful, so strip it when it is there.
	"""
	if not sentText:
		return tail
	sent = sentText.strip()
	if not sent:
		return tail
	stripped = tail.lstrip()
	if stripped.startswith(sent):
		return stripped[len(sent):]
	return tail


class ReplyWatcher:
	"""Watches the Freebuff chat document for a new reply.

	Armed when you press Enter in the chat input. Polls the document
	text on a timer, waits until it has stopped changing, then speaks
	the new part. Keeps listening for further chunks until the arm
	window runs out, then disarms itself.
	"""

	def __init__(self, plugin):
		self.plugin = plugin
		self.armed = False
		self.baselineText = ""
		self.lastText = ""
		self.lastSentText = ""
		self.lastChangeTime = 0.0
		self.armedAt = 0.0
		self._baselinePending = False
		self._timer = None
		self._stopping = False

	def arm(self, sentText=""):
		"""Start watching for a reply after a message was sent."""
		text = _getDocumentText()
		now = time.monotonic()
		self.lastSentText = sentText or ""
		self.armedAt = now
		self.lastChangeTime = now
		self.armed = True
		self._stopping = False
		if text:
			self.baselineText = text
			self.lastText = text
			self._baselinePending = False
		else:
			# No document text right now (the chat may still be
			# updating). Capture the baseline on the first poll
			# instead of treating the whole conversation as new.
			self._baselinePending = True
		log.info(
			"Freebuff Speaker: armed, baseline %d chars (pending: %s)",
			len(self.baselineText),
			self._baselinePending,
		)
		self._startTimer()

	def disarm(self):
		"""Stop watching. Safe to call more than once."""
		wasArmed = self.armed
		self.armed = False
		self._stopping = True
		if self._timer is not None:
			try:
				self._timer.cancel()
			except Exception:
				pass
			self._timer = None
		if wasArmed:
			log.info("Freebuff Speaker: disarmed")

	def _startTimer(self):
		if self._timer is not None:
			return
		self._timer = threading.Timer(POLL_INTERVAL, self._onTimer)
		self._timer.daemon = True
		self._timer.start()

	def _onTimer(self):
		self._timer = None
		if self._stopping or not self.armed:
			return
		try:
			self._pollOnce()
		except Exception:
			log.exception("Freebuff Speaker: error while checking for a new reply")
		if self.armed and not self._stopping:
			self._startTimer()

	def _pollOnce(self):
		now = time.monotonic()
		if now - self.armedAt > ARM_WINDOW_SECONDS:
			self.disarm()
			return
		if not _isFreebuffForeground():
			# Freebuff is not the active app: wait quietly, speak nothing.
			return
		text = _getDocumentText()
		if text is None:
			return
		if self._baselinePending:
			self.baselineText = text
			self.lastText = text
			self.lastChangeTime = now
			self._baselinePending = False
			return
		if text != self.lastText:
			self.lastText = text
			self.lastChangeTime = now
			return
		if now - self.lastChangeTime < SETTLE_SECONDS:
			return
		tail = _stripSentMessage(_newTextSince(self.baselineText, text), self.lastSentText)
		tail = tail.strip()
		if tail:
			self._speakTail(tail)
		# The reply so far is now the baseline, so the next chunk
		# is only what arrives after it.
		self.baselineText = text
		self.lastText = text
		self.lastChangeTime = now

	def _speakTail(self, tail):
		if len(tail) > MAX_AUTO_SPEAK_CHARS:
			tail = (
				tail[:MAX_AUTO_SPEAK_CHARS]
				+ "\n… The reply continues. Press NVDA+Alt+P to hear the rest."
			)
		_speak(tail)


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
	"""Global plugin: watches Freebuff's chat, but only while
	Freebuff is the foreground app."""

	def __init__(self):
		super().__init__()
		config.conf.spec["FreebuffSpeaker"] = {
			"autoReadReplies": "boolean(default=True)",
		}
		self._autoReadOn = config.conf["FreebuffSpeaker"]["autoReadReplies"]
		self._watcher = ReplyWatcher(self)
		log.info(
			"Freebuff Speaker: global plugin loaded, automatic reading %s",
			"on" if self._autoReadOn else "off",
		)

	def terminate(self):
		self._watcher.disarm()
		super().terminate()

	def event_typedCharacter(self, obj, ch):
		"""Arm the reply watcher when Enter is pressed in a text field.

		This fires for typing in every app, so the Freebuff check
		comes first: nothing happens unless Freebuff is the
		foreground app. Enter is how a message is sent in Freebuff.
		This only arms the watcher; it never changes the keypress,
		so Enter still sends the message and still works on links
		and buttons.
		"""
		if not _isFreebuffForeground():
			return
		if not self._autoReadOn:
			return
		if ch not in ("\r", "\n"):
			return
		try:
			if obj.role != controlTypes.Role.EDITABLETEXT:
				return
		except Exception:
			return
		sentText = ""
		try:
			sentText = obj.value or ""
		except Exception:
			sentText = ""
		self._watcher.arm(sentText)

	@script(
		description=_("Toggle automatically reading Freebuff replies"),
		category=_("Freebuff Speaker"),
		gesture="kb:NVDA+alt+f",
	)
	def script_toggleAutoRead(self, gesture):
		matched, reason, appName, title = _foregroundDetection()
		if not matched:
			log.info(
				"Freebuff Speaker: toggle ignored, Freebuff is not foreground "
				"(app %r, window %r, %s)",
				appName,
				title,
				reason,
			)
			_speakNotInFreebuff(appName, title)
			return
		self._autoReadOn = not self._autoReadOn
		config.conf["FreebuffSpeaker"]["autoReadReplies"] = self._autoReadOn
		if self._autoReadOn:
			ui.message(_("Freebuff reply reading on."))
		else:
			self._watcher.disarm()
			ui.message(_("Freebuff reply reading off."))

	@script(
		description=_("Read the last Freebuff reply"),
		category=_("Freebuff Speaker"),
		gesture="kb:NVDA+alt+p",
	)
	def script_readLastReply(self, gesture):
		matched, reason, appName, title = _foregroundDetection()
		if not matched:
			log.info(
				"Freebuff Speaker: read-last-reply ignored, Freebuff is not "
				"foreground (app %r, window %r, %s)",
				appName,
				title,
				reason,
			)
			_speakNotInFreebuff(appName, title)
			return
		text = _getDocumentText()
		if not text:
			ui.message(_("No Freebuff conversation found."))
			return
		if self._watcher.baselineText:
			reply = _newTextSince(self._watcher.baselineText, text)
		else:
			# No message has been sent yet: read the end of the chat.
			reply = text[-1500:]
		reply = _stripSentMessage(reply, self._watcher.lastSentText).strip()
		if not reply:
			ui.message(_("No new reply yet."))
			return
		if len(reply) > MAX_MANUAL_READ_CHARS:
			reply = reply[:MAX_MANUAL_READ_CHARS] + "\n… Reply continues."
		ui.message(reply)
