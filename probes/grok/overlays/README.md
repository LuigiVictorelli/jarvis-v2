# Grok Bot reply overlay on Windows

On December 14, 2026, Jarvis displayed a different three-line reply in each of six window states. Each crop matched the full rendered reply pixel for pixel. All six before and after snapshots matched within their respective recordings, including both neighboring windows, the keyboard focus handle and the frame samples.

The [offline replay](matrix.log) passed all six live recordings below. Each row links to the actual reply and snapshots, the independent witness and the screen crop. Foreground counts list the Python and independent hooks in that order. The independent hook also counts focus events.

| Window | Reply and snapshots | Foreground events | Focus events | Click and keys received | Overlay |
| --- | --- | --- | --- | --- | --- |
| Front | [4f4419ee](front/runs.log) | 0 / 0 | [0](front/witness.log) | No input | [Rain](front/overlay.png) |
| Partly covered | [5fb561b6](partial/runs.log) | 0 / 0 | [0](partial/witness.log) | Yes | [Moss](partial/overlay.png) |
| Fully covered | [e3a7ca71](covered/runs.log) | 0 / 0 | [0](covered/witness.log) | Yes | [Clouds](covered/overlay.png) |
| Maximized | [944f569f](maximized/runs.log) | 0 / 0 | [0](maximized/witness.log) | Yes | [Waves](maximized/overlay.png) |
| Minimized | [6bf5ce6b](minimized/runs.log) | 0 / 0 | [0](minimized/witness.log) | Yes | [Snow](minimized/overlay.png) |
| Secondary monitor | [83631663](secondary/runs.log) | 0 / 0 | [0](secondary/witness.log) | Yes | [Stars](secondary/overlay.png) |

![Jarvis shows the three lines of the secondary monitor reply, including the final code](secondary/overlay.png)

## What the checks cover

The [sender](../send.py) checked the pinned **Grok Bot** entry, exact heading and empty draft before each write. Each prompt asked for three short lines on a topic and a fresh code at the end. The [reader](../replies.py) paired the exact new user row with the following bot row. It read the reply twice after the bot went idle. The line breaks came from the app. The ending code ties the last line to the request.

The [recorder](../record_overlay.py) captured the desktop rectangle while the overlay was up. In each background state a separate test app already held focus. It received a mouse press and release through the center of the card and both down and up events for F23 and F24 before the card closed. In the front case Grok Bot held focus, so the recorder sent no mouse or keyboard input to another app.

An external setup step arranged Grok Bot between recordings. The measurements start after setup and include delivery, display, dismissal and a tail for delayed events. After the whole session the original placement, focus and cursor position were back. The lower neighboring window handle had changed across the full session, from 131728 to 4000638.

## Attempts that failed

Nine short prompts went to Grok Bot, including three in failed attempts. No other chat received a prompt.

- The [first front attempt](excluded/hidden/runs.log) captured a complete reply but the screen showed the underlying desktop. Creating the popup with `WS_EX_TOPMOST` fixed the mismatch in a [separate diagnostic replay](excluded/hidden/replay.png) of the same reply. The passing run used a new prompt.
- The [first](excluded/shell-first/runs.log) and [second](excluded/shell-second/runs.log) recorded maximized attempts failed because the lower right sample changed to a Windows Shell window. The final attempt used the normal eight-second reading time. The other passing cases used the earlier three-second hold after capture. The equality check stayed the same.
- Windows denied the test app focus during the first setup. The [initial secondary placement](excluded/placement/runs.log) was still maximized. Both stopped before writing.

## Replay

Run `check.cmd` to validate the stored logs, screenshot hashes and negative cases offline. On the recording PC the following command also redraws each logged body and compares its pixels to the capture. Fonts and rendering settings affect this comparison.

```powershell
uv run --locked python probes/grok/overlay_check.py probes/grok/overlays
```

See the [live procedure](../README.md#record-one-live-overlay-check) to record a new set.
