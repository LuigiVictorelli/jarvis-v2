# Sending to Grok Bot in the background

On December 14, 2026, [the probe](send.py) sent three consecutive prompts to **Grok Bot** in the Windows desktop app 1.11.2.0. Grok Bot was already selected for these three runs. Discord held the foreground throughout. Both recorders saw zero foreground events during the batch. Each prompt appeared in a new visible user row and received an "ok" reply. One separate Firefox run verified switching from another chat before sending.

These two crops come from the same `PrintWindow` capture. They omit unrelated chat history. The last three prompts belong to the consecutive run. A [later UIA read](transcript.log) confirmed all five exact messages under the Grok Bot heading and an empty composer.

![Grok Bot heading](heading.png)

![Five test prompts with their replies](chat.png)

## What the recorders saw

The [send log](runs.log) spans 03:30:51.049 to 03:31:01.715, UTC−03:00. A global out-of-context `EVENT_SYSTEM_FOREGROUND` hook ran before window discovery, between sends, and for two seconds after the last confirmation. The probe rejects any event, including a switch away and back. It never restores focus.

A [second process](observe.ps1) ran a [separate event loop](Foreground.cs) throughout the test. Its [75-second log](witness.log) contains five events. The last event before the batch selected Discord at 03:30:48.542. The next selected Firefox at 03:31:11.032. Neither recorder filters by process or window.

In a [separate control](calibration.log), `NotifyWinEvent` announced the current foreground window. The Python recorder rejected that synthetic event even though the window handle stayed the same. This control sent no messages.

| Foreground | Test | Result |
| --- | --- | --- |
| Firefox | [Pilot](legacy-first.log) | One recorder saw zero events. The pilot matched `ba9db` by substring. Its exact comparison omitted the `You ` prefix. |
| Firefox | [Start in another chat](setup.log), then [select and send](failures.log#L53-L71) | `c823f7` appeared with zero events. Run 2 found no matching idle sidebar button and stopped before writing. The [independent log](independent.log) covers the switch and delivery. |
| Discord | [Three runs with Grok Bot already selected](runs.log) | `dec1b8`, `a93502`, and `baa19f` appeared with zero events. Each run selected the named sidebar entry. |

## Evidence limits

The [original terminal excerpts](failures.log) include the errors from two sidebar lookups. In the Firefox batch, the selector returned no match on run 2. The probe did not record the actual label, so the cause is unknown. Before the Discord batch, a separate setup command could not find the previous chat. That left Grok Bot selected. Repeated switches between chats remain untested.

The screenshots show delivery. They came after the batch and after another foreground change. The event logs establish focus during the sends. The independent recorder detected real switches between processes. The Python control tested a synthetic event only.

The logs use UTF-8. The failure excerpts use repository-relative paths in stack traces. The successful batch log matches the original console output. The retained probe reproduces the successful method.

## What worked

The probe gets `IUIAutomationLegacyIAccessiblePattern` from each UIA element. It calls `DoDefaultAction` on the sidebar entry, `SetValue` on **Prompt**, then `DoDefaultAction` on **Send message**. It uses the standard Value pattern only to read the draft. The [initial sidebar trial](select-legacy.log) shows the legacy method. The pilot wrapper logged “Invoke” before dispatching either method.

The probe waits for one idle **Grok Bot, Main Bot** button, allowing the **Unread activity** suffix. It checks the exact conversation heading before writing and again before submitting. It requires an empty draft, a new prompt ID, exact composer readback, and a visible `sand-message` named `You <prompt>` in a user row. It checks that the composer cleared.

The earlier [51 trials](../../docs/platform-facts.md) used other UIA patterns. Standard sidebar `Invoke` still caused foreground events when the probe disabled the [main window](failures.log#L1-L15) or the [renderer child](failures.log#L17-L33), or acquired a [foreground lock](failures.log#L35-L51). The child trial began and ended in Firefox. [Both recorders](observe.log) caught three transitions. These tests sent no messages.

## Repeat the test

Leave the signed-in Grok Bot window restored behind another app. Keep the foreground window unchanged. The probe uses the project's pinned `comtypes` development dependency. From the repository root, run the following command to send three real test messages.

```powershell
uv run --locked python probes/grok/send.py --send 3
```

Without `--send`, the script only records foreground events. To collect a second log, start `powershell.exe -NoProfile -File probes/grok/observe.ps1` before the test. It records for 75 seconds.

This is a proof of concept for the pinned Grok Bot chat. It does not establish behavior for minimized or parked windows, other bots, or other versions. If a run stops after writing, check the draft and transcript before rerunning. The probe never retries a write automatically.
