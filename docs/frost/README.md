# Frost on Windows 11

## Check the edges

These are live screen captures at 125% scaling. A separate window drew a checkerboard behind the same Frost DLL the tray uses. Each corner shows 95 × 95 physical pixels. The wave and its blue glow sit at the lower left.

| Top left | Top right | Bottom left | Bottom right |
| --- | --- | --- | --- |
| ![Top left](top-left.png) | ![Top right](top-right.png) | ![Bottom left](bottom-left.png) | ![Bottom right](bottom-right.png) |

Each square is 12 pixels wide. Mirror each crop so its outer corner is at the top left. Give each pixel the mean of its red, green and blue values. For each inset `x`, compare columns `x-1` and `x` over the 12 rows starting at `x` and average the absolute differences. The falling contrast on this 0–255 scale shows how the checkerboard fades into the glass.

| Inset in pixels | Top left | Top right | Bottom left | Bottom right |
| ---: | ---: | ---: | ---: | ---: |
| 12 | 92.7 | 92.7 | 92.7 | 92.7 |
| 24 | 90.3 | 90.3 | 90.4 | 90.2 |
| 36 | 60.6 | 60.7 | 61.1 | 61.0 |
| 48 | 20.1 | 20.3 | 19.5 | 20.4 |

At 48 pixels in from the straight edges the equivalent jump ranged from 5.0 to 5.5 over the middle 100 pixels of each side.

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

The original PR #10 log lacked slider values. Regression tests cover a duration correction at zero and on the first advance. Once playback advances, duration changes and backward jumps still fail.
