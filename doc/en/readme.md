# Freebuff Speaker

Speaks Freebuff Desktop's chat replies automatically after you send a
message, so you do not have to read them yourself.

Freebuff does not mark its chat replies as live regions, so NVDA's
built-in "Report dynamic content changes" never announces them. This
add-on watches the chat document itself: when you press Enter in the
chat input, it waits until the reply has stopped changing, then
speaks only the new part.

## Gestures

- Turn automatic reading on or off: NVDA+Alt+F
- Read the last reply again: NVDA+Alt+P

The NVDA key is Insert on a desktop keyboard layout, or Caps Lock on a
laptop keyboard layout.

Automatic reading is on by default. If a reply is not spoken, press
NVDA+Alt+P to hear it. If you send a message by clicking the send
button instead of pressing Enter, the add-on will not start listening,
so use NVDA+Alt+P for that reply.

This is a global plugin, like Quick Notes: it loads with NVDA. Its
gestures only work while Freebuff is the foreground app, and it stays
silent in every other app.

If the keys are silent, check the NVDA log (NVDA menu, Tools, View
log) and search for "Freebuff Speaker": the add-on logs when it
loads, when it starts watching, and what app is in front when a
gesture is pressed.
