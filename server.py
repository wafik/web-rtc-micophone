"""WebRTC microphone broadcast server.

One broadcaster (browser) shares their microphone; the server relays that single
audio track to any number of listeners via aiortc's MediaRelay. Listeners can be
browsers or the bundled Python client (client.py) that runs speech-to-text.

Signaling is plain HTTP POST offer/answer (non-trickle ICE).
"""

import argparse
import asyncio
import logging
import os
import ssl

from aiohttp import web
from aiortc import RTCPeerConnection, RTCSessionDescription
from aiortc.contrib.media import MediaRelay

ROOT = os.path.dirname(__file__)
STATIC = os.path.join(ROOT, "static")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("webrtc-server")

relay = MediaRelay()
listener_pcs = set()


class Broadcast:
    """Holds the single active broadcaster's relayed audio track."""

    track = None          # relay-subscribed source shared with every listener
    pc = None             # broadcaster's RTCPeerConnection


broadcast = Broadcast()


async def _drop_listeners():
    coros = [pc.close() for pc in list(listener_pcs)]
    listener_pcs.clear()
    if coros:
        await asyncio.gather(*coros, return_exceptions=True)


async def close_broadcaster():
    pc = broadcast.pc
    broadcast.track = None
    broadcast.pc = None
    if pc is not None:
        await pc.close()
    # When the source ends, tear down listeners so they don't hang on silence.
    await _drop_listeners()


async def handle_broadcast(request):
    """Broadcaster offer -> server answer. Server receives the mic track."""
    if broadcast.track is not None:
        return web.json_response(
            {"error": "a broadcast is already active"}, status=409
        )

    params = await request.json()
    offer = RTCSessionDescription(sdp=params["sdp"], type=params["type"])

    pc = RTCPeerConnection()
    broadcast.pc = pc

    @pc.on("connectionstatechange")
    async def on_connectionstatechange():
        logger.info("broadcaster connection state: %s", pc.connectionState)
        if pc.connectionState in ("failed", "closed", "disconnected"):
            if broadcast.pc is pc:
                await close_broadcaster()

    @pc.on("track")
    def on_track(track):
        logger.info("broadcaster track received: %s", track.kind)
        if track.kind != "audio":
            return
        broadcast.track = relay.subscribe(track)

        @track.on("ended")
        async def on_ended():
            logger.info("broadcaster track ended")
            if broadcast.pc is pc:
                await close_broadcaster()

    await pc.setRemoteDescription(offer)
    answer = await pc.createAnswer()
    await pc.setLocalDescription(answer)
    return web.json_response(
        {"sdp": pc.localDescription.sdp, "type": pc.localDescription.type}
    )


async def handle_listen(request):
    """Listener offer -> server answer. Server sends the relayed mic track."""
    if broadcast.track is None:
        return web.json_response({"error": "no active broadcast"}, status=409)

    params = await request.json()
    offer = RTCSessionDescription(sdp=params["sdp"], type=params["type"])

    pc = RTCPeerConnection()
    listener_pcs.add(pc)

    @pc.on("connectionstatechange")
    async def on_connectionstatechange():
        logger.info("listener connection state: %s", pc.connectionState)
        if pc.connectionState in ("failed", "closed", "disconnected"):
            listener_pcs.discard(pc)
            await pc.close()

    await pc.setRemoteDescription(offer)
    pc.addTrack(relay.subscribe(broadcast.track))
    answer = await pc.createAnswer()
    await pc.setLocalDescription(answer)
    return web.json_response(
        {"sdp": pc.localDescription.sdp, "type": pc.localDescription.type}
    )


async def handle_status(request):
    return web.json_response(
        {"broadcasting": broadcast.track is not None, "listeners": len(listener_pcs)}
    )


async def handle_index(request):
    return web.FileResponse(os.path.join(STATIC, "index.html"))


async def on_shutdown(app):
    await _drop_listeners()
    if broadcast.pc is not None:
        await broadcast.pc.close()


def create_app():
    app = web.Application()
    app.on_shutdown.append(on_shutdown)
    app.router.add_get("/", handle_index)
    app.router.add_post("/broadcast", handle_broadcast)
    app.router.add_post("/listen", handle_listen)
    app.router.add_get("/status", handle_status)
    app.router.add_static("/static/", STATIC)
    return app


def main():
    parser = argparse.ArgumentParser(description="WebRTC mic broadcast server")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--cert", help="TLS certificate file (enables HTTPS)")
    parser.add_argument("--key", help="TLS private key file")
    args = parser.parse_args()

    ssl_context = None
    if args.cert:
        ssl_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ssl_context.load_cert_chain(args.cert, args.key)

    web.run_app(create_app(), host=args.host, port=args.port, ssl_context=ssl_context)


if __name__ == "__main__":
    main()
