# WebRTC Microphone Broadcast Server — Plan

## Goal
One broadcaster shares their microphone; many listeners receive the live audio
in their browsers. The Python server acts as a **relay (SFU-lite)**: it is a
WebRTC peer that receives the broadcaster's audio track and forwards it to every
connected listener. No mixing, no recording — just live one-to-many audio.

## Architecture

```
                        +------------------------+
   Broadcaster          |     Python Server      |          Listeners
  (browser mic)         |  aiohttp + aiortc      |        (browser audio)
                        |                        |
  getUserMedia ──audio──▶  RTCPeerConnection (in) |
                        |         │              |
                        |         ▼              |
                        |    MediaRelay ─────────┼──audio──▶ RTCPeerConnection
                        |     (fan-out)          |          (listener 1..N)
                        +------------------------+
```

- **Signaling**: HTTP POST endpoints for SDP offer/answer exchange (simplest for
  aiortc). ICE candidates handled via non-trickle (offer already contains
  gathered candidates) to keep the first version simple.
- **Media relay**: `aiortc.contrib.media.MediaRelay` subscribes each listener's
  outgoing connection to the single broadcaster track. If the broadcaster
  disconnects, listener tracks end.
- **Single-room model** for v1 (one active broadcaster). Rooms can be added later.

## Tech Stack
- Python 3.10+
- `aiortc` — WebRTC peer implementation (media + ICE/DTLS/SRTP)
- `aiohttp` — HTTP server + static file serving + signaling endpoints
- Vanilla HTML/JS for `broadcaster.html` and `listener.html`
- STUN: `stun:stun.l.google.com:19302` (public). TURN optional/later for
  restrictive NATs.

## Project Structure
```
webrtc-server/
├── docs/
│   └── PLAN.md
├── server.py              # aiohttp app: routes, signaling, relay
├── requirements.txt       # aiortc, aiohttp
├── static/
│   ├── index.html         # landing: links to broadcast / listen
│   ├── broadcaster.html   # capture mic, POST offer, play local meter
│   ├── listener.html      # POST offer, receive + play audio
│   └── client.js          # shared WebRTC helper (offer/answer flow)
└── README.md              # run instructions
```

## Signaling Protocol (HTTP)
- `POST /broadcast` — body `{sdp, type}` (listener→server offer? no: broadcaster
  offer). Server creates inbound `RTCPeerConnection`, stores the received track,
  returns answer SDP.
- `POST /listen` — body `{sdp, type}` broadcaster... (listener offer). Server
  creates outbound `RTCPeerConnection`, attaches relayed broadcaster track,
  returns answer SDP.
- `GET /status` — `{broadcasting: bool, listeners: int}` for the UI.

Flow per peer (offer/answer):
1. Browser creates `RTCPeerConnection`, adds/receives track, `createOffer()`,
   `setLocalDescription`, waits for ICE gathering complete.
2. Browser POSTs the offer SDP to the server endpoint.
3. Server sets remote description, creates answer, returns it.
4. Browser `setRemoteDescription(answer)`. Connected.

## Server State
- `broadcast_track`: the single relayed audio track (or `None`).
- `pcs`: set of active `RTCPeerConnection`s (for graceful shutdown cleanup).
- `relay = MediaRelay()`.
- On broadcaster `track` event → store `relay.subscribe(track)` source.
- On broadcaster connection close → clear `broadcast_track`, close listener PCs.

## Implementation Steps
1. **Scaffold**: `requirements.txt`, `server.py` with aiohttp app + static routes.
2. **Broadcaster path**: `/broadcast` endpoint; on `track` event, capture the
   audio track into the relay; add `pc` to `pcs`; handle connection state.
3. **Listener path**: `/listen` endpoint; if `broadcast_track` exists,
   `pc.addTrack(relay.subscribe(broadcast_track))`; else return 409.
4. **Frontend**: `broadcaster.html` (`getUserMedia({audio:true})`, offer flow,
   simple audio-level meter + status), `listener.html` (offer flow, `<audio>`
   autoplay), `client.js` shared offer/answer helper, `index.html` landing.
5. **Lifecycle**: `/status` endpoint; cleanup on shutdown (`on_shutdown` closes
   all PCs); handle broadcaster leaving (drop listeners cleanly).
6. **Docs**: `README.md` with `pip install -r requirements.txt` and
   `python server.py`, plus browser autoplay-policy note (listener may need a
   click to start audio).

## Edge Cases & Notes
- **Autoplay policy**: browsers block audio autoplay; listener page needs a
  user gesture (a "Start listening" button) before playback.
- **One broadcaster**: v1 rejects a second broadcaster (or replaces). Decide:
  reject with 409 to keep it predictable.
- **HTTPS**: `getUserMedia` requires a secure context. `localhost` is exempt,
  so local dev over `http://localhost` works; remote access needs TLS
  (reverse proxy or self-signed cert + `python server.py --cert`).
- **Codec**: Opus is negotiated automatically by aiortc for audio.
- **Reconnect**: v1 has no auto-reconnect; refresh to rejoin.

## Out of Scope (v1)
- Multiple rooms / room codes
- Authentication
- TURN server (needed only for hard NAT traversal)
- Recording, transcription, video
- Trickle ICE (using full gather instead)

## Possible v2 Enhancements
- Room codes + multiple concurrent broadcasts
- WebSocket signaling with trickle ICE (faster connect)
- TURN integration for reliability behind symmetric NAT
- Listener count / presence UI, reconnect logic
- Optional server-side recording
```
