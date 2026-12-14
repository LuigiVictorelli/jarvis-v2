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
3. Check the J icon in the notification area or its overflow menu. Hover to verify the mode. A second launch leaves the first instance and its mode unchanged.
4. To quit or switch modes, right-click the J and choose **Quit**. This ends the speech worker too. A send already submitted cannot be recalled.

## Speak a request

Wait for `listening` in `jarvis.log`. Start with a bot name and pause for three seconds at the end. Finish with "never mind" to cancel before the pause. Jarvis ignores unaddressed speech and a name alone.

These examples send real prompts in a live session.

- "Grok Bot, reply in text with blue sky."
- "Grok Bot, reply with a voice memo saying good morning."

Wait for the reply before speaking again. Jarvis closes the microphone during transcription and each exchange. It discards overrun audio and turns longer than a minute through the next silence. A foreground change can interrupt the exchange. Check for a draft before trying again.

The actual reply determines the output. Jarvis plays a new memo once. A text card replaces the previous card for ten seconds above the taskbar. Replies that cannot fit are logged and skipped. Change `MONITOR` in [jarvis/tray.py](jarvis/tray.py) from `"primary"` to a Windows device name such as `r"\\.\DISPLAY2"` and restart to use a different screen.

## Check the log

Use `Get-Content .\jarvis.log -Tail 30 -Wait` from the repository root. The log includes startup, exchanges, card and playback outcomes, failures, global foreground and keyboard focus events, and totals at Quit. Compare window and process IDs with the chat entry. Other programs and your own input also contribute events.

Run `.\check.cmd` for the offline suite. The historical [speech](probes/speech/README.md) and [Grok Bot](probes/grok/README.md) probes remain separate. Some probe commands have live effects.
