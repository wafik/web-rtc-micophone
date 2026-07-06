"""WebRTC listener + speech-to-text client.

Connects to the broadcast server as a listener, receives the shared microphone
audio, resamples it to 16 kHz mono, and transcribes it in fixed-length chunks
with faster-whisper. Transcribed text is printed to the terminal as it arrives.

Usage:
    python client.py --server http://localhost:8080 --model base --language id
"""

import argparse
import asyncio
import sys

import aiohttp
import av
import numpy as np
from aiortc import RTCPeerConnection, RTCSessionDescription, RTCConfiguration, RTCIceServer
from faster_whisper import WhisperModel

TARGET_RATE = 16000  # faster-whisper expects 16 kHz mono float32


async def wait_ice_complete(pc):
    if pc.iceGatheringState == "complete":
        return
    done = asyncio.Event()

    @pc.on("icegatheringstatechange")
    def _():
        if pc.iceGatheringState == "complete":
            done.set()

    await done.wait()


async def negotiate(pc, session, endpoint):
    offer = await pc.createOffer()
    await pc.setLocalDescription(offer)
    await wait_ice_complete(pc)

    async with session.post(
        endpoint,
        json={"sdp": pc.localDescription.sdp, "type": pc.localDescription.type},
    ) as resp:
        if resp.status != 200:
            body = await resp.json()
            raise RuntimeError(body.get("error", f"server returned {resp.status}"))
        answer = await resp.json()

    await pc.setRemoteDescription(
        RTCSessionDescription(sdp=answer["sdp"], type=answer["type"])
    )


class Transcriber:
    """Buffers resampled audio and transcribes it chunk by chunk."""

    def __init__(self, model, chunk_seconds, language):
        self.model = model
        self.language = language
        self.chunk_samples = int(TARGET_RATE * chunk_seconds)
        self.resampler = av.AudioResampler(format="s16", layout="mono", rate=TARGET_RATE)
        self.buffer = np.zeros(0, dtype=np.float32)
        self.loop = asyncio.get_event_loop()

    def _frame_to_samples(self, frame):
        out = []
        for resampled in self.resampler.resample(frame):
            arr = resampled.to_ndarray().flatten().astype(np.float32) / 32768.0
            out.append(arr)
        return np.concatenate(out) if out else np.zeros(0, dtype=np.float32)

    def _transcribe(self, audio):
        segments, _ = self.model.transcribe(
            audio,
            language=self.language,
            vad_filter=True,
            beam_size=1,
        )
        return " ".join(seg.text.strip() for seg in segments).strip()

    async def add_frame(self, frame):
        self.buffer = np.concatenate([self.buffer, self._frame_to_samples(frame)])
        while len(self.buffer) >= self.chunk_samples:
            chunk = self.buffer[: self.chunk_samples]
            self.buffer = self.buffer[self.chunk_samples :]
            text = await self.loop.run_in_executor(None, self._transcribe, chunk)
            if text:
                print(f"📝 {text}", flush=True)


async def consume(track, transcriber):
    while True:
        try:
            frame = await track.recv()
        except Exception:
            break
        await transcriber.add_frame(frame)


async def run(args):
    print(f"Loading faster-whisper model '{args.model}' ({args.device})…", flush=True)
    model = WhisperModel(args.model, device=args.device, compute_type=args.compute_type)
    transcriber = Transcriber(model, args.chunk_seconds, args.language)

    config = RTCConfiguration(
        iceServers=[RTCIceServer(urls="stun:stun.l.google.com:19302")]
    )
    pc = RTCPeerConnection(configuration=config)
    finished = asyncio.Event()

    @pc.on("track")
    def on_track(track):
        print(f"Receiving {track.kind} track — transcribing…", flush=True)
        if track.kind == "audio":
            asyncio.ensure_future(consume(track, transcriber))

        @track.on("ended")
        def _():
            finished.set()

    @pc.on("connectionstatechange")
    async def _():
        print(f"Connection: {pc.connectionState}", flush=True)
        if pc.connectionState in ("failed", "closed", "disconnected"):
            finished.set()

    pc.addTransceiver("audio", direction="recvonly")

    async with aiohttp.ClientSession() as session:
        try:
            await negotiate(pc, session, f"{args.server.rstrip('/')}/listen")
        except RuntimeError as e:
            print(f"Could not connect: {e}", file=sys.stderr)
            await pc.close()
            return

    print("Connected. Listening for speech…", flush=True)
    try:
        await finished.wait()
    finally:
        await pc.close()
    print("Disconnected.", flush=True)


def main():
    parser = argparse.ArgumentParser(description="WebRTC listener with faster-whisper STT")
    parser.add_argument("--server", default="http://localhost:8080", help="server base URL")
    parser.add_argument("--model", default="base", help="whisper model (tiny/base/small/medium/large-v3)")
    parser.add_argument("--language", default=None, help="language code, e.g. 'id' or 'en' (default: auto)")
    parser.add_argument("--device", default="cpu", help="cpu or cuda")
    parser.add_argument("--compute-type", default="int8", help="int8/float16/float32")
    parser.add_argument("--chunk-seconds", type=float, default=5.0, help="audio chunk length per transcription")
    args = parser.parse_args()

    try:
        asyncio.run(run(args))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
