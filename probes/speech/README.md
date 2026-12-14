# Speech decision probe

Three seconds of silence ends the turn. Each transcript produces one decision to route, cancel, or ignore. The probe stops there and never sends a prompt. Live input and WAV replay use the same listener and Whisper worker. Only the scorer reads the expected answers in [script.json](script.json).

## Headset results

Luigi recorded two readings on the default Realtek microphone on December 14, 2026. The live logs below keep the eight cues in the current script. They cover all six names, a cancellation, and an unaddressed sentence. The replays use the original WAVs.

Both replays reproduced every retained live transcript and decision. The table shows latency in milliseconds after subtracting the three-second wait. Each row covers eight decisions on the GTX 1080 Ti.

| Run | Checks | p50 | p95 | Largest worker VRAM sample |
| --- | ---: | ---: | ---: | ---: |
| [First headset replay](headset-replay.jsonl) | 8/8 | 440 | 465 | 1,367 MiB |
| [Second headset replay](live-replay.jsonl) | 8/8 | 441 | 512 | 1,367 MiB |
| [Second live reading](live.jsonl) | 8/8 | 450 | 485 | 1,143 MiB |

Across both headset replays, the 16 decisions took 364 to 542 ms, with p50 of 440 ms and p95 of 490 ms. Whisper decoding took a median 431 ms. The median remaining time per decision was 9 ms. These results cover one speaker reading the same script twice.

The [first live reading](live-first.jsonl) passed all eight checks. Its callback put the end of each block in the future, so the table excludes its latency. Whisper repeated "never mind" on line 7 of the first reading. The probe still canceled the turn.

The first live idle measurement had five quiet windows totaling 10.24 seconds. Median CPU was 2.3% of one logical core, with a range of 2.2% to 3.8%. The worker used 0% GPU and 1,143 MiB of dedicated memory in each sample. The detector flagged speech during the second idle measurement, so we excluded it. The original flag stayed set for the rest of the measurement after any speech. New logs flag each window independently.

The [synthesized set](offline.jsonl) passed all 16 checks across David and Zira. Whisper wrote "said a timer" instead of "set a timer" for both voices on line 7. Both turns ended in cancellation.

## Run on Windows

Install Python 3.12 and uv. Cache the Systran faster-whisper-medium.en model locally before the run. The worker uses only the local cache and requires CUDA with int8_float32. The optional cuda extra supplies the CUDA 12 DLLs and cuDNN 9.11.1.4 for the 1080 Ti.

Run these commands from the checkout. Windows PowerShell writes 16 synthesized WAV files with Microsoft David and Zira.

```powershell
powershell.exe -NoProfile -File probes/speech/synthesize.ps1
uv run --locked --extra cuda python -m probes.speech offline
```

For the headset check, run this command. Stay quiet during the idle measurement. At each "Speak now", read the displayed line once, then wait for the next cue. Say "Renfield old" as one name.

```powershell
uv run --locked --extra cuda python -m probes.speech live
```

The live check opens the default input for each line for up to 30 seconds. It writes numbered WAV files and decisions.jsonl under .speech/live-YYYYMMDD-HHMMSS. Git ignores this directory. To replay a headset session, pass its directory after `offline`. Each run creates a new log. No microphone audio leaves this PC.

## Rules and measurements

- The first words must name a bot. Whisper can join "Grok Bot" as "Grokbot". "Renfield old" selects the old bot. "Renfield, old logs" keeps "old" in the prompt. That distinction depends on Whisper's punctuation.
- The parser ignores a bare name. A trailing "never mind" or "nevermind" cancels an addressed turn. Otherwise the parser removes the address and its separators and keeps the prompt verbatim.
- Silero VAD runs on the CPU. Each voiced block resets the silence timer. At 16 kHz, 94 consecutive quiet blocks of 512 samples end the turn after 3.008 seconds. The child loads medium.en once. The supervisor retries the same audio once on a worker exit or timeout. A second failure stops the run.
- Replay feeds WAV blocks in real time. Its latency clock starts at the scheduled end of the last voiced block. Live timing starts when sounddevice delivers the last voiced block, so it excludes device buffering. Both clocks stop when the parent has the decision. The log subtracts exactly 3 seconds. The independent waveform check starts at the final sample above 0.003 full scale in clean synthesized audio. Microphone noise makes that threshold unreliable for live recordings.
- The strict check compares the decision, bot and prompt exactly, including case and punctuation. Errors and missed turns fail the run. `words_match` checks the decision and prompt words. `transcript_words_match` compares the full transcript against the script even for canceled or ignored speech.
- WDDM reports the worker's dedicated GPU memory after each decision and the busiest GPU engine for that process. The largest sample can miss a transient peak. CPU adds the parent and child as a percentage of one logical core. Each idle window uses 64 blocks. Offline uses paced zeros. Live uses the default microphone.
