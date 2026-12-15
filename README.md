# Jarvis for Windows

Jarvis listens on the default microphone and sends addressed speech to an existing Grok Bot desktop session. It runs in the notification area.

## Prepare the shortcuts

Use Windows 11 x64, Python 3.12, uv and an NVIDIA GPU with a CUDA 12 compatible driver. Install the Visual Studio **Desktop development with C++** workload with a Windows 11 SDK to build Frost. Enable desktop microphone access in Windows. Speech recognition requires a locally cached `Systran/faster-whisper-medium.en` model and CUDA `int8_float32`.

Quit Jarvis before rebuilding. From the repository root, run this command to install the locked dependencies, compile Frost and write both shortcuts here. It does not launch Jarvis.

```powershell
uv run --locked --extra cuda python prepare.py
```

If the model is missing, download it once with `.\.venv\Scripts\hf.exe download Systran/faster-whisper-medium.en`. Jarvis only loads local weights. Repeat preparation if you move the checkout.

## Start and quit

1. Leave one signed-in Grok Bot window open with the bot list available and the target draft empty. Jarvis leaves the window where it is.
2. For a restricted session, double-click **Jarvis - Grok Bot only.lnk**. It rejects other addresses before chat access. **Jarvis.lnk** permits Grok Bot, Samwise, Claudia, Renfield, Renfield old and Jarvis.
3. Wait for **Listening** above the taskbar. Hover over the J icon in the notification area to check the mode. Starting Jarvis twice leaves the first instance and its mode unchanged.
4. To quit or switch modes, right-click the J and choose **Quit**. This also ends the speech worker. Quitting during a send can leave an unsent draft. It cannot recall a submitted prompt.

## Speak a request

Start with a bot name and pause for three seconds at the end. Finish with "never mind" to cancel before the pause. Jarvis ignores unaddressed speech and a name alone.

These examples send real prompts in a live session.

- "Grok Bot, reply in text with blue sky."
- "Grok Bot, reply with a voice memo saying good morning."

Wait for the reply or the end of memo playback before speaking again. Jarvis closes the microphone during transcription and each exchange. It discards overrun audio and turns longer than a minute through the next silence. Jarvis leaves existing drafts alone. It waits up to two minutes for a reply and never retries a send.

## Read a reply

Frost stays visible from startup until Quit. It shows when Jarvis hears you, sends your request, waits for a reply and plays a new memo. The latest text stays in place while Jarvis listens again or plays a memo. The next text reply replaces it and starts at the top.

When a scroll bar appears, point at the reply and roll the wheel without clicking. Clicks go to the app underneath, even over the scroll bar. Modified wheel gestures and scrolling outside the reply pass through too. The height limit is `MaxReplyHeight` in [scene.h](jarvis/frost/scene.h). See the [live captures and input checks](docs/frost/README.md).

## Choose a monitor

By default, Frost appears at the bottom right of the primary monitor, regardless of where Grok Bot is. To change it, set the Windows user environment variable `JARVIS_MONITOR` to a device name such as `DISPLAY1`, then restart Jarvis. Set it to `primary` to restore the default. If the selected monitor disconnects, Jarvis uses the primary monitor.

## Check the log

Open `jarvis.log` in the checkout. The `speech ignore` line includes the transcript when Jarvis hears no address or only a bot name. Jarvis omits the transcript for canceled, refused and routed requests.

Check `listening ended` for focus changes while the microphone is open. For routed requests, `voice turn ended` and `exchange end` cover the same interval, from the start of the send through the reply or failure. The session totals in `overlay closed` also include changes during transcription and routing after **Heard you**. A memo should log one `memo play`, advancing slider readings, `memo idle` and `memo complete`.

With another app in front and no user input, expect `foreground=0 focus=0 grok_focus=0 raw_focus=0`. When Grok Bot is already in front, Jarvis sends and plays immediately. Grok can move focus between Prompt and the memo button. Those events count toward `grok_focus` only while the same Grok window stays in front. On turn and overlay lines, `focus` counts all other focus events and `raw_focus` includes both.

The right-click menu takes foreground on request. Jarvis logs menu events and includes them in the lifetime totals. Global hooks also see other programs and your own input. Use the event timestamps to distinguish those actions from Jarvis activity.

Quit Jarvis before running `.\check.cmd`. It rebuilds Frost and runs the offline suite. The historical [speech](probes/speech/README.md) and [Grok Bot](probes/grok/README.md) probes remain separate. Some probe commands have live effects.
