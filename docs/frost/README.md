# Frost on Windows 11

## Check the edges

These are live screen captures at 125% scaling. A separate window drew a checkerboard behind the same Frost DLL the tray uses. Each corner shows 95 × 95 physical pixels. The wave and its blue glow sit at the lower left.

| Top left | Top right | Bottom left | Bottom right |
| --- | --- | --- | --- |
| ![Top left](top-left.png) | ![Top right](top-right.png) | ![Bottom left](bottom-left.png) | ![Bottom right](bottom-right.png) |

Each square is 12 pixels wide. A sharp checker boundary has a brightness jump of 92.7 on a 0–255 scale. Smaller jumps mean less background detail shows through. The following measurements use distance from the rounded outline. TL, TR, BL and BR are the corners.

| Depth (px) | Left | Right | Top | Bottom | TL | TR | BL | BR |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 11.5 | 82.2 | 82.2 | 82.1 | 82.1 | 83.1 | 83.1 | 83.1 | 83.2 |
| 23.5 | 56.3 | 56.3 | 56.5 | 56.4 | 55.9 | 55.8 | 56.0 | 55.7 |
| 35.5 | 26.7 | 26.9 | 26.3 | 26.6 | 27.3 | 27.4 | 27.6 | 27.5 |
| 47.5 | 5.5 | 5.0 | 5.2 | 5.0 | 5.0 | 4.8 | 5.1 | 4.3 |

Run `uv run --locked python docs/frost/contrast.py` to reproduce the table from the PNGs. The [script](contrast.py) averages the absolute change in mean RGB across checker boundaries. It samples the middle 100 pixels of each straight side and boundaries within one pixel of the same depth along each 80-pixel corner arc. This measures the visible result of blur, tint and feather together.

## Check input

| Before scrolling | After two wheel ticks down |
| --- | --- |
| ![Top of the test reply](full.png) | ![End of the test reply](scrolled.png) |

With the pointer over this sample reply, the test sent two wheel ticks down, one left click and two ticks up. The window underneath received both button messages and no wheel messages. The original text pixels returned. Windows reported zero foreground and focus events.

## Check voice and focus

1. Start [the restricted shortcut](../../README.md#start-and-quit) with Grok Bot behind another app and the draft empty. For the measured run an independent process started [both global WinEvent hooks](../../probes/grok/Foreground.cs) before launching Jarvis.
2. Keep hands off the mouse and keyboard. At **Listening**, say “Grok Bot, reply in text with blue sky.” Leave three seconds of silence.
3. Wait for the text and **Listening again**. Say “Grok Bot, reply with a voice memo saying good morning.” Leave three seconds of silence.
4. Check for the text during playback and **Listening again** after the memo. End the measurement before opening the tray menu. The measured run closed the tray with `WM_CLOSE` so both hooks could keep recording through shutdown.

On December 14, 2026 the background run logged two completed turns, one Play action, one return to idle and one memo completion. The last observed slider position was 926 of 1,008 ms. The [audio meter](../../probes/grok/audio_meter.py) detected Grok output. Both Jarvis and the independent hooks counted zero foreground changes and zero raw focus changes.

With Grok Bot already in front, the second run reversed the requests. Both recorders saw three focus events on the same Grok renderer and zero foreground changes. Two events occurred during the memo request and one during the text request. The memo played once and completed.

The tray logged these session summaries, background first.

```text
overlay closed foreground=0 focus=0 grok_focus=0 raw_focus=0
overlay closed foreground=0 focus=0 grok_focus=3 raw_focus=3
```

The original PR #10 log lacked slider values. Regression tests cover a duration correction at zero and on the first advance. Once playback advances, duration changes and backward jumps still fail.
