# Sending to Grok Bot and reading replies

## Show a reply in Jarvis

The [six live overlay recordings](overlays/README.md) include the reply text, screen crops, window snapshots and input receipts. Both foreground hooks and the independent focus hook counted zero events in each passing exchange.

Select the pinned **Grok Bot** chat and leave its latest text reply at the end of the conversation. Run the following command from the repository root.

```powershell
uv run --locked python probes/grok/show_reply.py
```

The command reads the latest user and bot pair twice after the bot goes idle. It sends nothing. It displays the reply on Grok Bot's monitor for at least eight seconds. It rejects voice memos, inconsistent reads, and text that cannot fit on screen.

### Record one live overlay check

**This sends one real prompt to Grok Bot and uses the mouse and keyboard in the background cases.** Wait until the PC is free. Start with an empty Grok Bot draft. Use a separate, fresh directory for each attempt.

Arrange Grok Bot before recording. The recorder never adjusts its window. For `front`, Grok Bot must already be restored and focused. For `partial`, place the restored window across the middle of the primary display. For `covered`, fit it inside the primary work area. Use the primary display for `maximized` and `minimized`. For `secondary`, fit the restored window entirely inside the secondary work area.

```powershell
$out = Join-Path $env:TEMP ("jarvis-overlay-" + [guid]::NewGuid())
$state = 'covered'
powershell.exe -NoProfile -File probes/grok/observe-overlay.ps1 -State $state -Directory "$out/$state"
```

The test app takes focus during setup for each background case. It covers the right half of the primary work area for `partial` and the full work area for the other background cases. If Windows denies activation, the test app checks the window under the pointer and clicks its own surface. Both recorders start after setup.

The probe checks the actual state before it sends a prompt. It clicks through the center of the overlay and presses F23 and F24 only with the test app focused. That app logs the mouse and key events it receives. The `front` recording skips input because Grok Bot must retain focus.

Each attempt writes `runs.log` and `witness.log`. The probe saves `overlay.png` only when the visible crop matches the full rendered reply pixel for pixel. Even one focus event during delivery fails the recording. Keep failed attempts separate.

Check the visible text against the reply in the log. The offline verifier redraws the recorded text and compares the pixels again. Use the recording PC because a different font or Windows rendering setting can change those pixels. To check all six recordings, run the following command with the parent directory.

```powershell
uv run --locked python probes/grok/overlay_check.py $out
```

The older evidence below covers delivery and playback only. It predates the overlay.

## One delivery path across six window states

On December 14, 2026, the same [reply probe](replies.py) completed four exchanges in each state. In every series it read two exact `ok` replies and played two new voice memos once each at 1x. Both global hooks recorded zero `EVENT_SYSTEM_FOREGROUND` events in all six passing series. All 24 before and after pairs matched.

| Grok Bot window | Foreground | Runs and snapshots | Independent hook | Default output |
| --- | --- | --- | --- | --- |
| Restored with focus | Grok Bot | [4 exchanges](windows/front/runs.log) | [0 events](windows/front/witness.log) | [2 bursts](windows/front/audio.log) |
| Restored, partly covered | Discord | [4 exchanges](windows/partial/runs.log) | [0 events](windows/partial/witness.log) | [2 bursts](windows/partial/audio.log) |
| Restored, fully covered | T3 Code | [4 exchanges](windows/covered/runs.log) | [0 events](windows/covered/witness.log) | [2 bursts](windows/covered/audio.log) |
| Maximized, fully covered | T3 Code | [4 exchanges](windows/maximized/runs.log) | [0 events](windows/maximized/witness.log) | [2 bursts](windows/maximized/audio.log) |
| Minimized | T3 Code | [4 exchanges](windows/minimized/runs.log) | [0 events](windows/minimized/witness.log) | [2 bursts](windows/minimized/audio.log) |
| Restored on DISPLAY1, fully covered | Discord | [4 exchanges](windows/secondary/runs.log) | [0 events](windows/secondary/witness.log) | [2 bursts](windows/secondary/audio.log) |

### How delivery works

[The sender](send.py) uses the same MSAA actions for visible and hidden renderers. It refreshes the accessibility tree by calling `accHitTest` at the center of the document's current screen rectangle. The old fixed point `(1, 1)` missed a covered document. An interior hit test revealed the pending selection without a second action. The new point follows negative screen coordinates and display scaling.

Only the recorder inspects window state. Delivery takes no state argument and never moves, restores, raises or activates Grok Bot. The sender checks the active sidebar entry and exact heading before writing to the empty draft and again before submitting. It matches the new user row and classifies the following Grok Bot row by its controls. Only reads retry. Before Play, it rechecks the memo against the prompt and records its runtime ID. A new invocation uses fresh prompts and never resumes an earlier reply.

### What the recordings establish

[Window snapshots](window_state.py) bracket each exchange in `runs.log`. They include physical bounds, restore bounds, placement flags, min/max state, both immediate neighbors in z-order, visible windows above Grok, the foreground and keyboard focus root, and the monitor. All eight snapshots matched within each series.

For non-minimized windows, nine inset points sample the visible frame. All nine hit the covering app in the fully covered series, whose foreground frame contained Grok's frame. In the partial series, Grok straddled the two monitors. Discord covered the left 222 pixels of Grok's frame on DISPLAY1. Three points hit Discord and six hit Grok on DISPLAY2.

The restored, fully covered series started in another chat. The other five started with Grok Bot selected. Every exchange selected and verified Grok Bot before typing.

DISPLAY1 spans x = -1920 to 0 at 96 DPI. Grok's entire secondary window was inside that display. DISPLAY2 reports 2560 by 1440 physical pixels at 120 DPI, equivalent to 2048 by 1152 logical pixels. Window arrangement happened outside the recordings. The covered, maximized, minimized and secondary recordings all began with a hidden renderer. No renderer preparation was needed.

[The offline checks](../../tests/test_grok_proof.py) match each Play to one advancing slider, the return to idle and one burst on the default multimedia endpoint. The audio session belonged to Grok Bot.exe PID 22056, a child of window PID 26920. Other apps made sound too. The checks reject Grok signal outside the playback windows, including during the two-second tail. The meter establishes Windows mixer output. It cannot verify the spoken words or physical speaker output.

### Excluded attempts

- [Fixed refresh point](windows/fixed-point/runs.log) timed out on selection before any write. The document-center fix preceded all six passing series.
- [First DISPLAY1 attempt](windows/interrupted/runs.log) stopped during the first memo. [Both hooks](windows/interrupted/witness.log) caught Discord losing focus to T3 Code at tick 299911687. The [meter](windows/interrupted/audio.log) stopped before playback ended. The next run used fresh prompts.
- [Second DISPLAY1 attempt](windows/neighbor/runs.log) stopped after one text exchange. The next window handle changed from 4132162 to 131728. The [witness](windows/neighbor/witness.log) saw zero foreground events. The third series passed with the same strict comparison.

### Repeat one series

Run `check.cmd` from the repository root to verify the saved evidence offline. The command below sends **four real prompts to Grok Bot**. Leave the signed-in window in the state to test with an empty Grok Bot draft. Leave the desktop untouched during recording. Use a fresh directory for each series.

```powershell
$out = Join-Path $env:TEMP ("grok-replies-" + [guid]::NewGuid())
powershell.exe -NoProfile -File probes/grok/observe.ps1 -ReplyDirectory $out |
    Set-Content -LiteralPath "$out-witness.log" -Encoding UTF8
$code = $LASTEXITCODE
Move-Item -LiteralPath "$out-witness.log" -Destination "$out/witness.log"
if ($code) { throw "Probe failed. Check $out before running again." }
```

## Earlier minimized replies and playback

On December 14, 2026, Grok Bot 1.11.2.0 returned five text replies and five voice memos in one [ten-prompt run](replies/runs.log). Each text body was exactly `ok`. Each memo played once in Grok Bot at 1x. Discord stayed in front. The sender and [independent recorder](replies/witness.log) both recorded zero `EVENT_SYSTEM_FOREGROUND` events. A separate pilot memo preceded the series.

The original probe in commit `f163384` checked `IsIconic` before actions and while polling. It refreshes the hidden renderer with MSAA hit tests. It waits for the pinned chat to go idle and matches the final two transcript rows to the exact new prompt and Grok Bot. The requested format does not select the reply type.

- A text reply has a `sand-message` group. The probe reads the body with UI Automation TextPattern and checks the entire group name against the author and body. This covers plain text with one body node. It rejects ambiguous layouts.
- A memo has a separate `Grok Bot voice memo` group. The probe rechecks its identity and calls the scoped Play button's MSAA default action once. Only reads can retry. One slider read expired in run 6. The next read saw Play again with the slider gone.

The slider started at zero each time. Each last reading fell within 133 ms of the loaded duration. The player then returned to Play. The [offline checks](../../tests/test_grok_proof.py) allow 250 ms for slider updates and require at least the full duration between the first Pause reading and the return to Play.

| Prompt ID | Duration, ms | Last position, ms | Positive Grok samples |
| --- | ---: | ---: | ---: |
| `97fac52f3f` | 2280 | 2201 | 119 |
| `0b6ea0d4d8` | 1968 | 1835 | 103 |
| `c5b1d11661` | 1968 | 1857 | 103 |
| `12cf1705d2` | 2280 | 2177 | 118 |
| `ad070a51a5` | 2280 | 2184 | 118 |

The [Core Audio recorder](audio_meter.py) sampled the default multimedia render endpoint, `Speakers (Realtek(R) Audio)`. The [audio log](replies/audio.log) ties the session to Grok Bot.exe PID 22056, a child of the window's PID 26920. Other applications also produced sound. The recorder checked both the Grok session and the endpoint for signal, volume and mute state. It saved peaks only, without recording audio.

All 561 positive Grok samples fell in five continuous bursts. Each began within 200 ms of the first Pause reading and ended within 200 ms of Play returning. The recorder logged every positive sample and periodic silence across 3,674 polls. The longest polling gap was 55.9 ms. This establishes output at the Windows mixer. Physical headset output and spoken content were outside the test.

The verifier counts even faint tails when checking for replays. To reject near-silence, it also requires at least half of each burst's samples to reach 1% of full scale during playback. The five Grok session peaks ranged from 40% to 51%. The recorder recognizes the app and its direct children with the same executable name.

## Background sends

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

For covered mode, fit the entire restored Grok Bot window behind the foreground app. The current sender refreshes hidden renderers without setup.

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

For a live run, leave the signed-in Grok Bot window restored behind another app. Keep a narrow edge visible. In a selection-only trial, Chromium hid its renderer when another window fully covered Grok. The heading still read Renfield after a switch to Grok Bot. Exposing an edge refreshed the heading without another selection. This older series required a visible renderer. The current switch probe still checks for a restored window and rejects foreground changes.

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

The original probe got `IUIAutomationLegacyIAccessiblePattern` from each UIA element. It calls `DoDefaultAction` on the sidebar entry, `SetValue` on **Prompt**, then `DoDefaultAction` on **Send message**. It uses the standard Value pattern only to read the draft. The [initial sidebar trial](select-legacy.log) shows the legacy method. The pilot wrapper logged “Invoke” before dispatching either method.

The probe waits for one idle **Grok Bot, Main Bot** button, allowing the **Unread activity** suffix. It checks the exact conversation heading before writing and again before submitting. It requires an empty draft, a new prompt ID, exact composer readback, and a visible `sand-message` named `You <prompt>` in a user row. It checks that the composer cleared.

The earlier [51 trials](../../docs/platform-facts.md) used other UIA patterns. Standard sidebar `Invoke` still caused foreground events when the probe disabled the [main window](failures.log#L1-L15) or the [renderer child](failures.log#L17-L33), or acquired a [foreground lock](failures.log#L35-L51). The child trial began and ended in Firefox. [Both recorders](observe.log) caught three transitions. These tests sent no messages.

## Repeat the three-send test

Leave the signed-in Grok Bot window restored behind another app. Keep the foreground window unchanged. The probe uses the project's pinned `comtypes` development dependency. From the repository root, run the following command to send three real test messages.

```powershell
uv run --locked python probes/grok/send.py --send 3
```

Without arguments, the script only records foreground events. To collect a second log, start `powershell.exe -NoProfile -File probes/grok/observe.ps1` before the test. It records for 75 seconds.

This is a proof of concept for the pinned Grok Bot chat. It does not establish behavior for minimized or parked windows, other bots, or other versions. If a run stops after writing, check the draft and transcript before rerunning. The probe never retries a write automatically.
