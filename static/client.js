// Shared WebRTC helper: non-trickle offer/answer over HTTP.

const ICE_SERVERS = [{ urls: "stun:stun.l.google.com:19302" }];

// Resolve once ICE gathering has finished, so the offer carries all candidates.
function waitForIceComplete(pc) {
  if (pc.iceGatheringState === "complete") return Promise.resolve();
  return new Promise((resolve) => {
    function check() {
      if (pc.iceGatheringState === "complete") {
        pc.removeEventListener("icegatheringstatechange", check);
        resolve();
      }
    }
    pc.addEventListener("icegatheringstatechange", check);
  });
}

// Create an offer, exchange it with `endpoint`, and apply the answer.
async function negotiate(pc, endpoint) {
  const offer = await pc.createOffer();
  await pc.setLocalDescription(offer);
  await waitForIceComplete(pc);

  const res = await fetch(endpoint, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      sdp: pc.localDescription.sdp,
      type: pc.localDescription.type,
    }),
  });

  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.error || `server returned ${res.status}`);
  }

  const answer = await res.json();
  await pc.setRemoteDescription(answer);
}

function newPeerConnection() {
  return new RTCPeerConnection({ iceServers: ICE_SERVERS });
}
