# WebRTC Mic Sharing + Speech-to-Text

One person shares their microphone from the browser; the Python server relays
the live audio to any number of listeners. Listeners can be browsers (just hear
the audio) or the bundled **Python client**, which transcribes the speech to
text in real time using [faster-whisper](https://github.com/SYSTRAN/faster-whisper).

```
Broadcaster (browser mic)  ──▶  server.py (aiortc relay)  ──▶  listener.html (browser audio)
                                                           └──▶  client.py (faster-whisper → text)
```

## Components
- **server.py** — aiohttp + aiortc relay server (`/broadcast`, `/listen`, `/status`).
- **static/** — browser broadcaster and listener pages.
- **client.py** — Python listener that runs speech-to-text.

## Install

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate

pip install -r requirements.txt
```

> `faster-whisper` downloads the chosen model automatically on first run.
> `aiortc` needs the native FFmpeg/Opus libraries; on Windows they ship with the
> `av` wheel, so `pip install` is usually enough.

## Run

**1. Start the server**
```bash
python server.py                 # http://localhost:8080
```

**2. Broadcast your mic**
Open <http://localhost:8080> in a browser, click **Broadcast**, then
**Start broadcasting** and allow microphone access.

**3a. Listen in a browser**
Open <http://localhost:8080> elsewhere, click **Listen** → **Start listening**.

**3b. Transcribe with the Python client**
```bash
python client.py                             # auto language, base model
python client.py --language id               # force Indonesian
python client.py --model small --language id # more accurate, slower
```
Transcribed text prints to the terminal as `📝 ...`.

### Python client options
| Flag | Default | Notes |
|------|---------|-------|
| `--server` | `http://localhost:8080` | Server base URL |
| `--model` | `base` | `tiny` / `base` / `small` / `medium` / `large-v3` |
| `--language` | auto | e.g. `id`, `en` |
| `--device` | `cpu` | `cuda` if you have a GPU + CUDA build |
| `--compute-type` | `int8` | `int8` (CPU) / `float16` (GPU) |
| `--chunk-seconds` | `5.0` | Audio buffered per transcription |

## Notes & caveats
- **Microphone needs a secure context.** `getUserMedia` only works on
  `localhost` or over HTTPS. For remote broadcasters, run with TLS:
  ```bash
  python server.py --cert cert.pem --key key.pem
  ```
- **Browser autoplay policy.** The listener page requires a click
  (**Start listening**) before audio plays.
- **One broadcaster at a time.** A second `/broadcast` request is rejected with
  HTTP 409 until the first one disconnects.
- **Latency vs. accuracy.** Smaller `--chunk-seconds` = faster text but more
  fragmented sentences. Larger models = better accuracy, more CPU/GPU.
- **No trickle ICE** — the client waits for full ICE gathering before sending
  the offer, which adds a second or two to connection setup but keeps signaling
  to a single HTTP round-trip.

## Architecture / roadmap
See [docs/PLAN.md](docs/PLAN.md).
