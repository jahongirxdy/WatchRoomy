// WebRTC carries only selected movie bytes. The room WebSocket carries SDP/ICE.
export function moviePeers(send, onFailure) {
  const peers = new Map();
  let viewer = null;
  let nextRequest = 0;
  const signal = (peer, kind, value = "") => send({
    type: "movie_signal", to: peer.id, session: peer.session, kind, value,
  });

  function close(peer, notify = true) {
    if (peers.get(peer.id) !== peer) return;
    peers.delete(peer.id);
    if (notify) signal(peer, "close");
    peer.cancelOpen?.();
    peer.pc.close();
    if (viewer === peer) {
      viewer = null;
      for (const {port} of peer.pending.values()) port.postMessage(null);
      peer.pending.clear();
      onFailure();
    }
  }

  function make(id, session) {
    if (peers.has(id)) close(peers.get(id));
    const pc = new RTCPeerConnection({iceServers: [{urls: "stun:stun.l.google.com:19302"}]});
    const peer = {id, session, pc, chain: Promise.resolve()};
    peers.set(id, peer);
    pc.onicecandidate = ({candidate}) => {
      if (candidate) signal(peer, "ice", JSON.stringify(candidate));
    };
    pc.onconnectionstatechange = () => {
      if (pc.connectionState === "failed") close(peer);
    };
    return peer;
  }

  function hostChannel(peer, channel) {
    let queued = 0;
    let work = Promise.resolve();
    channel.onclose = () => close(peer);
    channel.onmessage = ({data}) => {
      if (++queued > 16 || typeof data !== "string") return close(peer);
      work = work.then(async () => {
        if (channel.readyState !== "open") return;
        const {id, stream, start, length} = JSON.parse(data);
        if (!Number.isSafeInteger(start) || start < 0 || !Number.isInteger(length) ||
            length < 1 || length > 256 * 1024 || !/^[a-f0-9]{24}$/.test(stream)) {
          throw new Error("Invalid movie range");
        }
        const response = await fetch("/api/video?stream=" + stream, {
          headers: {Range: `bytes=${start}-${start + length - 1}`},
        });
        if (response.status !== 206) throw new Error("Movie changed");
        const bytes = await response.arrayBuffer();
        if (bytes.byteLength !== length) throw new Error("Incomplete movie range");
        channel.send(JSON.stringify({id}));
        for (let offset = 0; offset < length; offset += 16384) {
          channel.send(bytes.slice(offset, offset + 16384));
        }
      }).catch(() => close(peer)).finally(() => queued--);
    };
  }

  function handle(msg, isHost) {
    let peer = peers.get(msg.peer);
    if (msg.kind === "offer" && isHost) {
      peer = make(msg.peer, msg.session);
      peer.pc.ondatachannel = ({channel}) => hostChannel(peer, channel);
    }
    if (!peer || msg.session !== peer.session) return;
    const {pc} = peer;
    peer.chain = peer.chain.then(async () => {
      if (msg.kind === "close") return close(peer, false);
      if (msg.kind === "ice") return pc.addIceCandidate(JSON.parse(msg.value));
      await pc.setRemoteDescription({type: msg.kind, sdp: msg.value});
      if (msg.kind === "offer") {
        const answer = await pc.createAnswer();
        signal(peer, "answer", answer.sdp);
        await pc.setLocalDescription(answer);
      }
    }).catch(() => close(peer));
  }

  navigator.serviceWorker?.addEventListener("message", event => {
    const {type, stream, start, length} = event.data || {};
    if (type !== "movie_range") return;
    const port = event.ports[0];
    if (viewer?.channel?.readyState !== "open" || viewer.stream !== stream) {
      port.postMessage(null);
      return;
    }
    const id = ++nextRequest;
    viewer.pending.set(id, {id, port, bytes: new Uint8Array(length), offset: 0});
    try {
      viewer.channel.send(JSON.stringify({id, stream, start, length}));
    } catch {
      close(viewer);
    }
  });

  async function open(host, info) {
    const peer = make(host, crypto.randomUUID());
    viewer = peer;
    peer.stream = info.stream_id;
    peer.pending = new Map();
    const channel = peer.channel = peer.pc.createDataChannel("movie-ranges");
    channel.binaryType = "arraybuffer";
    let receiving;
    channel.onmessage = ({data}) => {
      if (typeof data === "string") {
        receiving = peer.pending.get(JSON.parse(data).id);
        return;
      }
      if (!receiving || receiving.offset + data.byteLength > receiving.bytes.length) return close(peer);
      receiving.bytes.set(new Uint8Array(data), receiving.offset);
      receiving.offset += data.byteLength;
      if (receiving.offset === receiving.bytes.length) {
        const buffer = receiving.bytes.buffer;
        receiving.port.postMessage(buffer, [buffer]);
        peer.pending.delete(receiving.id);
        receiving = null;
      }
    };
    channel.onclose = () => close(peer);
    const connected = new Promise((resolve, reject) => {
      peer.cancelOpen = () => reject(new Error("Movie channel closed"));
      channel.onopen = resolve;
      channel.onerror = () => reject(new Error("Movie channel failed"));
    });
    await Promise.all([connected, (async () => {
      const offer = await peer.pc.createOffer();
      signal(peer, "offer", offer.sdp);
      await peer.pc.setLocalDescription(offer);
    })(), (async () => {
      await navigator.serviceWorker.register("/movie-worker.js");
      await navigator.serviceWorker.ready;
      if (!navigator.serviceWorker.controller) {
        await new Promise(resolve => navigator.serviceWorker.addEventListener("controllerchange", resolve, {once: true}));
      }
    })()]);
    return "/peer-movie?" + new URLSearchParams({stream: peer.stream, size: info.file_size, mime: info.mime_type});
  }

  return {handle, open, stop() {
    // Explicit source changes should not trigger a fallback.
    const old = viewer;
    viewer = null;
    if (old) {
      for (const {port} of old.pending.values()) port.postMessage(null);
      close(old);
    }
  }, prune(users) {
    for (const peer of peers.values()) {
      if (!users.some(user => user.client_id === peer.id)) close(peer);
    }
  }};
}
