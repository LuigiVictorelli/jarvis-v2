# Sending to Grok Bot in the background

On December 14, 2026, Grok Bot 1.11.2.0 received 40 distinct prompts on Windows. T3 Code stayed in front for both series. Each global foreground hook recorded zero transitions, including the switches into the starting chats and the two seconds after the last reply.

| Window state | Exact deliveries and replies | Sender events | Independent events | Chat after the run |
| --- | --- | --- | --- | --- |
| Fully covered | [20/20](covered/runs.log) | [0](covered/runs.log) | [0](covered/witness.log) | [Prompts 16 through 20](covered/chat.png) |
| Minimized | [20/20](minimized/runs.log) | [0](minimized/runs.log) | [0](minimized/witness.log) | [Prompts 16 through 20](minimized/chat.png) |

Each series rotated through samwise, Claudia, Renfield, Renfield (old), and Jarvis four times. The [probe](send.py) only selected those chats. It confirmed the starting heading and active sidebar entry, switched to the pinned **Grok Bot**, and checked both again before writing and submitting. Each log pairs a unique prompt with an exact new `You` row, an empty draft, and a subsequent Grok Bot reply. One covered reply read and three minimized reply reads encountered expired UI Automation elements. The probe repeated the reads. It submitted each prompt once.

## What the window checks establish

**Covered.** Before each action and while polling, the probe checked that the foreground rectangle contained Grok Bot. It checked that the four corners, four edge midpoints, and center all belonged to the foreground window or its children. The renderer stayed active behind T3 Code. An ordinary restore sometimes left it hidden. In the [selection pilot](covered/setup.log), I sent a `WM_SIZE` notification while minimized, then restored without activation before the series. The sender never moved or exposed Grok Bot.

**Minimized.** The probe checked `IsIconic` throughout the switches and sends. The renderer was hidden. In a [selection-only trial](minimized/selection.log), UI Automation's legacy action returned `-2147220992`. Microsoft Active Accessibility (MSAA) accepted the selection, but both interfaces still reported samwise two seconds later. After `accHitTest`, both reported Claudia with the window still minimized. The [independent hook](minimized/selection-witness.log) saw no events.

The minimized probe uses `AccessibleObjectFromWindow` on the renderer. It calls `accHitTest` while waiting for fresh UI Automation reads. It matches the control's role, exact name, and bounds before calling `accDoDefaultAction` or setting `accValue`. Hit tests do not click. The log's `SetValue` and `DoDefaultAction` labels describe these operations. `visible` means the transcript row reported `CurrentIsOffscreen=false` within the chat. The desktop still showed T3 Code.

Both screenshots are `PrintWindow` crops taken after recording. I restored Grok Bot after the minimized series. The first capture showed a stale frame. I refreshed it and checked all five prompt IDs against the log. The hooks and window checks establish the state during delivery.

## Repeat the two series

Run `check.cmd` to verify the saved records offline. For a live run, use a signed-in app with an empty Grok Bot draft. Leave the same unrelated window in front and do not interact with the chat during recording. Use new log paths each time.

For covered mode, fit the entire restored Grok Bot window behind the foreground app. If Chromium hides the renderer, run this setup from the repository root before recording. The pilot started minimized. The [setup replay](covered/replay.log) started restored and ran the snippet below. It sends no prompts.

```powershell
@'
import time
from probes.grok.send import BOT, DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2, bounds, process, user

user.SetThreadDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2)
h = user.FindWindowW("Chrome_WidgetWin_1", BOT)
if process(h) != "Grok Bot.exe" or h == user.GetForegroundWindow() or user.IsIconic(h) or user.IsZoomed(h):
    raise SystemExit("Start with Grok Bot restored behind the foreground app")
left, top, right, bottom = bounds(h)
user.ShowWindow(h, 7)
time.sleep(0.65)
user.SendMessageW(h, 5, 0, (right - left) | ((bottom - top) << 16))
time.sleep(0.4)
user.ShowWindow(h, 4)
'@ | uv run --locked python -
```

**Each command below sends 20 real prompts to Grok Bot.** Run the first with Grok Bot fully covered. After it finishes, minimize Grok Bot before running the second.

```powershell
powershell.exe -NoProfile -File probes/grok/observe.ps1 -Window covered -SwitchAndSendLog covered.log |
    Tee-Object -FilePath covered-witness.log

powershell.exe -NoProfile -File probes/grok/observe.ps1 -Window minimized -SwitchAndSendLog minimized.log |
    Tee-Object -FilePath minimized-witness.log
```

## Earlier series with an exposed edge

On December 14, 2026, [the probe](send.py) switched to **Grok Bot** and delivered **20 consecutive prompts** in the Windows desktop app 1.11.2.0. Discord stayed in front. Both global foreground hooks recorded zero events.

The [sender log](switch/runs.log) shows four rounds through samwise, Claudia, Renfield, Renfield (old), and Jarvis. Each run confirmed a different starting chat from the target. The probe only selected those bots. It wrote and submitted each unique prompt in Grok Bot, matched the exact visible `You <prompt>` row, checked that the composer cleared, and observed a Grok Bot reply before moving on.

The [independent recorder](switch/witness.log) ran from 03:59:36.490 through 04:01:07.967 UTC−03:00. It covered the Python hook from 03:59:36.807 through 04:01:07.917, including setup and the two-second tail. Two reply reads encountered expired elements. Neither caused a second submission.

This `PrintWindow` crop shows the last five complete prompts and their replies after the series.

![Grok Bot chat with prompts 16 through 20 and an empty composer](switch/chat.png)

Two [interrupted attempts](switch/interrupted.log) delivered 14 more prompts to Grok Bot, for 34 total. On run 4, the foreground moved through the taskbar, Explorer and Firefox while the sender awaited a reply. On run 10 of the next attempt, Firefox lost focus to Discord after submission. Both hooks reported the same event ticks. Neither recorded Grok Bot in front. A later window class lookup identified the taskbar. I confirmed each final prompt and reply in Grok Bot and an empty draft before restarting at run 1.

During the passing series, I also read the active heading and recent test messages twice from a separate process. Those reads made no changes. The sender checked for a reply after each prompt without requiring specific reply text.

### Repeating the exposed-edge test

Run `check.cmd` to [verify the saved logs](../../tests/test_grok_proof.py) offline. CI runs the same check. It sends no messages.

For a live run, leave the signed-in Grok Bot window restored behind another app. Keep a narrow edge visible. In a selection-only trial, Chromium hid its renderer when another window fully covered Grok. The heading still read Renfield after a switch to Grok Bot. Exposing an edge refreshed the heading without another selection. The probe stops if it detects a hidden renderer, a minimized or maximized window, or a foreground change.

**This command sends 20 real prompts to Grok Bot.** Run it from the repository root with fresh log paths. Keep the same foreground window throughout. Do not change chats or edit the composer during the test.

```powershell
powershell.exe -NoProfile -File probes/grok/observe.ps1 -SwitchAndSendLog runs.log |
    Tee-Object -FilePath witness.log
```

The PowerShell process starts its own [C# hook](Foreground.cs) before launching Python and stops it after Python exits. Check the exit code and both logs. A passing run ends with `PASS runs=20 events=0` in the sender log and `hook stopped events=0` in the witness log. The repository copies use UTF-8. Windows PowerShell writes the witness log in UTF-16.

The sender takes the starting names from **Bot list** once and looks up the buttons again by name on every switch. It ignores the `Working` and `Unread activity` suffixes for identity. It waits for the target to be idle. It checks the active sidebar marker and conversation heading before writing and before submitting. If an element expires during a read, the probe polls the new UI Automation tree. The probe never repeats a write or a send.

If a run fails, inspect the draft, transcript and both logs before starting a new series.

## Earlier runs with Grok Bot already selected

On December 14, 2026, [the probe](send.py) sent three consecutive prompts to **Grok Bot** in the Windows desktop app 1.11.2.0. Grok Bot was already selected for these three runs. Discord held the foreground throughout. Both recorders saw zero foreground events during the batch. Each prompt appeared in a new visible user row and received an "ok" reply. One separate Firefox run verified switching from another chat before sending.

These two crops come from the same `PrintWindow` capture. They omit unrelated chat history. The last three prompts belong to the consecutive run. A [later UIA read](transcript.log) confirmed all five exact messages under the Grok Bot heading and an empty composer.

![Grok Bot heading](heading.png)

![Five test prompts with their replies](chat.png)

### What the recorders saw

The [send log](runs.log) spans 03:30:51.049 to 03:31:01.715, UTC−03:00. A global out-of-context `EVENT_SYSTEM_FOREGROUND` hook ran before window discovery, between sends, and for two seconds after the last confirmation. The probe rejects any event, including a switch away and back. It never restores focus.

A [second process](observe.ps1) ran a [separate event loop](Foreground.cs) throughout the test. Its [75-second log](witness.log) contains five events. The last event before the batch selected Discord at 03:30:48.542. The next selected Firefox at 03:31:11.032. Neither recorder filters by process or window.

In a [separate control](calibration.log), `NotifyWinEvent` announced the current foreground window. The Python recorder rejected that synthetic event even though the window handle stayed the same. This control sent no messages.

| Foreground | Test | Result |
| --- | --- | --- |
| Firefox | [Pilot](legacy-first.log) | One recorder saw zero events. The pilot matched `ba9db` by substring. Its exact comparison omitted the `You ` prefix. |
| Firefox | [Start in another chat](setup.log), then [select and send](failures.log#L53-L71) | `c823f7` appeared with zero events. Run 2 found no matching idle sidebar button and stopped before writing. The [independent log](independent.log) covers the switch and delivery. |
| Discord | [Three runs with Grok Bot already selected](runs.log) | `dec1b8`, `a93502`, and `baa19f` appeared with zero events. Each run selected the named sidebar entry. |

### Evidence limits

The [original terminal excerpts](failures.log) include the errors from two sidebar lookups. In the Firefox batch, the selector returned no match on run 2. The probe did not record the actual label, so the cause is unknown. Before the Discord batch, a separate setup command could not find the previous chat. That left Grok Bot selected.

The screenshots show delivery. They came after the batch and after another foreground change. The event logs establish focus during the sends. The independent recorder detected real switches between processes. The Python control tested a synthetic event only.

The logs use UTF-8. The failure excerpts use repository-relative paths in stack traces. The successful batch log matches the original console output. The retained probe reproduces the successful method.

## What worked

The probe gets `IUIAutomationLegacyIAccessiblePattern` from each UIA element. It calls `DoDefaultAction` on the sidebar entry, `SetValue` on **Prompt**, then `DoDefaultAction` on **Send message**. It uses the standard Value pattern only to read the draft. The [initial sidebar trial](select-legacy.log) shows the legacy method. The pilot wrapper logged “Invoke” before dispatching either method.

The probe waits for one idle **Grok Bot, Main Bot** button, allowing the **Unread activity** suffix. It checks the exact conversation heading before writing and again before submitting. It requires an empty draft, a new prompt ID, exact composer readback, and a visible `sand-message` named `You <prompt>` in a user row. It checks that the composer cleared.

The earlier [51 trials](../../docs/platform-facts.md) used other UIA patterns. Standard sidebar `Invoke` still caused foreground events when the probe disabled the [main window](failures.log#L1-L15) or the [renderer child](failures.log#L17-L33), or acquired a [foreground lock](failures.log#L35-L51). The child trial began and ended in Firefox. [Both recorders](observe.log) caught three transitions. These tests sent no messages.

## Repeat the three-send test

Leave the signed-in Grok Bot window restored behind another app. Keep the foreground window unchanged. The probe uses the project's pinned `comtypes` development dependency. From the repository root, run the following command to send three real test messages.

```powershell
uv run --locked python probes/grok/send.py --send 3
```

Without arguments, the script only records foreground events. To collect a second log, start `powershell.exe -NoProfile -File probes/grok/observe.ps1` before the test. It records for 75 seconds.

This is a proof of concept for the pinned Grok Bot chat. It does not establish behavior for minimized or parked windows, other bots, or other versions. If a run stops after writing, check the draft and transcript before rerunning. The probe never retries a write automatically.
