# Freebuff Speaker — NVDA add-on

Speaks Freebuff Desktop's chat replies automatically after you send a
message, so you do not have to read them yourself.

Freebuff is an Electron app: its chat screen is a Chromium web page
served by a local Bun server, so NVDA reads it like a web page. The
problem is that Freebuff does not mark its chat replies as ARIA live
regions, so NVDA's built-in "Report dynamic content changes" (which
Joshua already has turned on) never announces them. This add-on does
the speaking itself.

## How it works

1. You type a message in the Freebuff chat input and press Enter.
2. The add-on starts watching the chat document.
3. Freebuff streams its reply token by token, so the add-on waits
   until the reply text has stopped changing for 3 seconds, then
   speaks only the new part of the reply — not the whole
   conversation.
4. If the agent pauses to run a command and then writes more, each
   new settled chunk is spoken too, for up to 60 seconds after you
   sent your message. After that the add-on stops listening until
   your next message.

Your own just-sent message is stripped out, so you should not hear
it read back to you. Very long replies are cut off at 3,000
characters when read automatically; press Control to stop speech,
or NVDA+Alt+P to hear the reply again.

## Gestures

| What | Keys |
| --- | --- |
| Turn automatic reading on or off | NVDA+Alt+F |
| Read the last reply again | NVDA+Alt+P |

The NVDA key is Insert on a desktop keyboard layout, or Caps Lock on a
laptop keyboard layout.

Automatic reading is on by default, so it works right after you
install the add-on. The setting is saved, so it stays how you left
it when NVDA restarts.

These gestures were checked against the NVDA 2026.3.1 Commands Quick
Reference (the current official list at
download.nvaccess.org/documentation/en/keyCommands.html). Neither one
is used by any built-in NVDA command:

- NVDA+Alt+F does not appear anywhere in the reference. The only
  similar command is NVDA+F, which reports text formatting, and
  that has no Alt key in it.
- NVDA+Alt+P does not appear anywhere in the reference. NVDA+P is
  not a built-in command at all.
- Neither one clashes with Quick Notes (NVDA+Alt+N and
  NVDA+Alt+Shift+N) or with the WhatsAppPlus add-on (NVDA+Alt+Y
  and NVDA+Alt+N, which only work inside WhatsApp).
- Alt+F and Alt+P are not Windows shortcuts either. Alt+F4 closes
  a window, but that is the F4 key, not F.

Two gestures that were tried first turned out to be taken, which is
why they were not used: NVDA+Alt+R is "Toggle Remote connection"
(Remote Access, added to NVDA core after 2023), and NVDA+Alt+L is
"Increase automatic scroll rate" in the Braille section. Both were
found in the 2026.3.1 reference even though the older 2023.3.3
reference did not list them.

If a gesture ever clashes with another add-on, change it in NVDA under
NVDA menu, Preferences, Input Gestures, in the "Freebuff Speaker"
category.

## Why an app module, not a global plugin

This add-on is an app module for Freebuff.exe. NVDA only loads it
while Freebuff is running, and its gestures only work while Freebuff
is the foreground app. A global plugin would have to watch every web
page in every program, and could end up speaking chat text from
other apps. The app module keeps the add-on silent everywhere else,
and it stays silent when Freebuff is not running.

## Safety

- The add-on never opens a dialog. There is no settings screen at
  all. The Quick Notes add-on crashed NVDA in version 1.1.0 because
  it opened a dialog in the middle of a keypress; this add-on has
  nothing that can do that.
- The add-on never changes a keypress. Enter still sends your
  message and still works on links and buttons. The add-on only
  notices that Enter was pressed in the chat input.
- Speech is handed to NVDA's main thread, following the same
  pattern the WhatsAppPlus add-on uses for its auto-read feature.
  A failed check can never crash NVDA; it is logged and the
  add-on carries on.
- Nothing is changed outside Freebuff.

## Installing

1. Download `freebuffSpeaker.nvda-addon`.
2. Double-click it. NVDA asks you to confirm the install, then restarts.
3. Open Freebuff, send a message, and the reply should be spoken.

Other ways to install: in NVDA, open Tools, Add-on Store, then Install,
and pick the `.nvda-addon` file. Or copy the add-on folder into
`%APPDATA%\nvda\addons` and restart NVDA.

To remove it later: NVDA menu, Tools, Add-on Store, find Freebuff
Speaker, and choose Uninstall.

## Building the package

The add-on package is a standard zip file with the extension
`.nvda-addon` and `manifest.ini` at the root. To rebuild it:

```
python build.py
```

That makes `freebuffSpeaker.nvda-addon` in this folder.

## Files in this repo

```
manifest.ini                  Add-on name, version, author, NVDA versions
README.md                     This file
LICENSE                       GPL version 2
build.py                      Builds freebuffSpeaker.nvda-addon
appModules/freebuff.py        The whole add-on: reply watcher, gestures
doc/en/readme.md              Short help shown in NVDA's Add-on Store
tests/test_freebuff_speaker.py  Stub tests (run without NVDA)
freebuffSpeaker.nvda-addon    The installable package
```

## Known limits (version 1.0.0)

- The add-on reads the whole chat document and works out what is
  new by comparing it with what was there when you sent your
  message. It has not been tested against Freebuff's real chat
  screen yet, so the exact way replies appear in the document is
  still a guess. If a reply is not spoken, press NVDA+Alt+P to
  read the last reply by hand — that tells us whether the problem
  is spotting the reply or noticing that you pressed Enter.
- If you send a message by clicking the send button instead of
  pressing Enter, the add-on will not start listening. Press
  NVDA+Alt+P to hear the reply.
- If the agent takes longer than 60 seconds to finish a reply,
  the add-on stops listening part-way through. Press NVDA+Alt+P
  to hear the rest.
- Freebuff shows text ads in sessions. An ad that appears while a
  reply is being watched could be read out as part of the reply.
- The add-on is loaded once per Freebuff process. Freebuff normally
  runs as one window, so this does not matter in practice, but if
  you have two Freebuff windows open, automatic reading follows
  the window you sent the message from.
- A very long session makes the document text long, and the add-on
  reads all of it on every check while a reply is expected. Checks
  run about once every 0.75 seconds and only for up to 60 seconds
  after you send a message.

## Changes in 1.0.0

- First release.

## Notes

- Needs NVDA 2023.1 or newer. It uses only NVDA's built-in
  features, so there is nothing else to install.
- Not yet live-tested inside NVDA. The code was verified with stub
  tests only (see `tests/test_freebuff_speaker.py`). Please try it
  in Freebuff and report back if a reply is not spoken, is spoken
  twice, or includes your own message.
