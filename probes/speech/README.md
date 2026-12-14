# Speech decision probe

This probe stops at a local decision. It has no delivery code. The two inputs share the same 16 kHz, 512-sample listener, Whisper worker and turn state. The expected answers in [script.json](script.json) are for scoring only.

## Headset results

Luigi read the same ten lines twice on the default Realtek microphone on December 14, 2026. Each reading covered all six names, cancellation, an unaddressed sentence and a held prompt split across two cues. The second live reading and both offline replays passed every check. The second replay reproduced every live transcript, including "um" for "ummm".

All times below are milliseconds after subtracting 3,000 ms. Each row has nine final decisions and one intermediate hold. Each log includes the script, transcript, expected decision and actual output side by side.

| Run on GTX 1080 Ti | Checks | p50 | p95 | Hold | Largest worker VRAM sample |
| --- | ---: | ---: | ---: | ---: | ---: |
| [First headset recording replayed after the fix](headset-replay.jsonl) | 10/10 | 627 | 807 | 560 | 1,367 MiB |
| [Second headset recording replayed](live-replay.jsonl) | 10/10 | 460 | 589 | 532 | 1,335 MiB |
| [Second live reading](live.jsonl) | 10/10 | 435 | 485 | 435 | 1,143 MiB |

Across both offline headset runs, the 18 final decisions took 413 to 811 ms, with p50 of 556 ms and p95 of 802 ms. Whisper decoding accounted for a median 546 ms. The median remaining time per decision was 10 ms. The two runs cover one speaker and the same script. These percentiles describe this sample.

The [first live reading](live-first.jsonl) passed 8 of 10 checks. Whisper wrote "uh..." on line 9. The original parser released the partial prompt and ignored line 10. The new parser holds on that spelling too. This also means a literal final "uh" can hold the floor. The first transcript repeated "never mind" on line 7, but cancellation worked. Discard the first live latency values. The original callback estimated the block end in the future on this device, which made reported latency shorter than decoding.

The first live idle measurement had five quiet windows totaling 10.24 seconds. Median CPU was 2.3% of one logical core, with a range of 2.2% to 3.8%. The worker used 0% GPU and 1,143 MiB of dedicated memory in each sample. The detector flagged speech during the second idle measurement, so we excluded it. The original flag stayed set for the rest of the measurement after any speech. Future logs flag each window independently.

The earlier [synthesized baseline](offline.jsonl) passed 20 checks. Both voices produced "said a timer" instead of "set a timer" on a canceled turn. The two holds took 795 and 427 ms. The early logs scored prompt words only. New logs also compare the whole transcript with the script.

## Run on Windows

Install Python 3.12 and uv. Cache the Systran faster-whisper-medium.en model locally before the run. The worker uses only the local cache and requires CUDA with int8_float32. The optional cuda extra supplies the CUDA 12 DLLs and cuDNN 9.11.1.4 for the 1080 Ti.

Run these commands from the checkout. Windows PowerShell writes 20 synthesized WAV files with Microsoft David and Zira.

```powershell
powershell.exe -NoProfile -File probes/speech/synthesize.ps1
uv run --locked --extra cuda python -m probes.speech offline
```

For the headset check, run this command. Stay quiet during the idle measurement. At each "Speak now", read the displayed line once, then wait for the next cue. Say "Renfield old" as one name. Hold the "um" sound on line 9. Wait for line 10 before you finish the sentence.

```powershell
uv run --locked --extra cuda python -m probes.speech live
```

The live check opens the default input for each line for up to 30 seconds. It writes numbered WAV files and decisions.jsonl under .speech/live-YYYYMMDD-HHMMSS. Git ignores this directory. To replay a headset session, pass its directory after `offline`. Each run creates a new log. No microphone audio leaves this PC.

## Rules and measurements

- The first words must name a bot. Whisper can join "Grok Bot" as "Grokbot". "Renfield old" selects the old bot. "Renfield, old logs" keeps "old" in the prompt. That distinction depends on Whisper's punctuation.
- A bare name does not open a turn. A trailing "never mind" or "nevermind" cancels an addressed turn. A trailing "um" holds across silence. Whisper also wrote "uh..." for a held sound in the [first headset trial](live-first.jsonl), so a final "uh" now holds too. The next utterance continues the same prompt. Earlier words provide Whisper context on that continuation. The parser removes the address, trailing control words and their separators, preserves prompt text and joins held parts with one space.
- Silero VAD runs on the CPU. The listener waits for 94 consecutive quiet blocks, or 3.008 seconds. The child loads medium.en once. The supervisor retries the same audio once on a worker exit or timeout. A second failure stops the run.
- Replay feeds WAV blocks in real time. Its latency clock starts at the scheduled end of the last voiced block. Live timing starts when sounddevice delivers the last voiced block, so it excludes device buffering. Both clocks stop when the parent has the decision. The log subtracts exactly 3 seconds. The independent waveform check starts at the final sample above 0.003 full scale in clean synthesized audio. Microphone noise makes that threshold unreliable for live recordings.
- A hold is an intermediate check. The summary lists holds separately. Only final decisions enter p50 and p95. The strict check compares the decision, bot and prompt exactly, including case and punctuation. Errors and missed turns fail the run. `words_match` checks the decision and prompt words. `transcript_words_match` compares the full transcript against the script even for canceled or ignored speech.
- WDDM reports the worker's dedicated GPU memory after each decision and the busiest GPU engine for that process. The largest sample can miss a transient peak. CPU adds the parent and child as a percentage of one logical core. Each idle window uses 64 blocks. Offline uses paced zeros. Live uses the default microphone.
