# Jarvis for Windows

Jarvis listens on the default microphone and sends addressed speech to an existing Grok Bot desktop session. It runs in the notification area.

## Prepare the shortcuts

Use Windows x64, Python 3.12, uv and an NVIDIA GPU with a CUDA 12 compatible driver. Enable desktop microphone access in Windows. Speech recognition requires a locally cached `Systran/faster-whisper-medium.en` model and CUDA `int8_float32`.

From the repository root, run this command to install the locked dependencies and write both shortcuts here. It does not launch Jarvis.

```powershell
uv run --locked --extra cuda python prepare.py
```

If the model is missing, download it once with `.\.venv\Scripts\hf.exe download Systran/faster-whisper-medium.en`. Jarvis only loads local weights. Repeat preparation if you move the checkout.

## Start and quit

1. Leave one signed-in Grok Bot window open with the bot list available and the target draft empty. Jarvis leaves the window where it is.
2. For a restricted session, double-click **Jarvis - Grok Bot only.lnk**. It rejects other addresses before chat access. **Jarvis.lnk** permits Grok Bot, Samwise, Claudia, Renfield, Renfield old and Jarvis.
3. Find the J icon in the notification area or under the hidden-icons arrow. Hover over it to check the mode and wait for **listening**. Starting Jarvis twice leaves the first instance and its mode unchanged.
4. To quit or switch modes, right-click the J and choose **Quit**. This also ends the speech worker. Quitting during a send can leave an unsent draft. It cannot recall a submitted prompt.

## Speak a request

Start with a bot name and pause for three seconds at the end. Finish with "never mind" to cancel before the pause. Jarvis ignores unaddressed speech and a name alone.

These examples send real prompts in a live session.

- "Grok Bot, reply in text with blue sky."
- "Grok Bot, reply with a voice memo saying good morning."

Wait for the reply or the end of memo playback before speaking again. Jarvis closes the microphone during transcription and each exchange. It discards overrun audio and turns longer than a minute through the next silence. Jarvis leaves existing drafts alone. It waits up to two minutes for a reply and never retries a send.

Jarvis plays a new memo once. Each text reply replaces the previous card and starts a fresh ten seconds above the taskbar. An ellipsis marks a reply too long to fit. The full reply stays in the chat.

## Choose a monitor

By default, the card appears at the bottom right of the primary monitor, regardless of where Grok Bot is. To change it, set the Windows user environment variable `JARVIS_MONITOR` to a device name such as `DISPLAY1`, then restart Jarvis. Set it to `primary` to restore the default. If the selected monitor disconnects, Jarvis uses the primary monitor.

## Check the log

After Quit, open `jarvis.log` in the checkout. Check `voice turn ended` for listening through the exchange and `card closed` for display through dismissal. Look for `foreground=0 focus=0` in both. A memo completes inside the voice turn. Each event includes the window and process IDs. The log keeps three older files.

The right-click menu takes foreground on request. Jarvis logs menu events and includes them in the lifetime totals. Global hooks also see other programs and your own input. Use the event timestamps to distinguish those actions from Jarvis activity.

Run `.\check.cmd` for the offline suite. The historical [speech](probes/speech/README.md) and [Grok Bot](probes/grok/README.md) probes remain separate. Some probe commands have live effects.
