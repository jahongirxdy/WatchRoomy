// A seekable same-origin URL for the native player. Each pull asks the owning
// tab for one bounded slice over its authenticated host connection.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", event => event.waitUntil(self.clients.claim()));

async function serve(event, url) {
  const client = await self.clients.get(event.clientId);
  if (!client) return new Response(null, {status: 410});
  const mime = url.searchParams.get("mime") || "";
  if (!/^video\/[a-z0-9.+-]+$/i.test(mime)) return new Response(null, {status: 415});
  const size = Number(url.searchParams.get("size"));
  const range = event.request.headers.get("Range");
  const match = /^bytes=(\d*)-(\d*)$/.exec(range);
  let start = 0, end = size - 1;
  if (range) {
    if (match?.[1]) {
      start = Number(match[1]);
      if (match[2]) end = Math.min(end, Number(match[2]));
    } else if (match?.[2]) {
      start = Math.max(0, size - Number(match[2]));
    } else start = size;
  }
  if (!Number.isSafeInteger(size) || start > end) {
    return new Response(null, {status: 416, headers: {"Content-Range": 'bytes */' + size}});
  }
  const headers = {
    "Content-Type": mime,
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; sandbox",
    "Content-Length": String(end - start + 1),
    "Accept-Ranges": "bytes",
    "Cache-Control": "no-store",
  };
  if (range) headers["Content-Range"] = `bytes ${start}-${end}/${size}`;
  // Pipeline a small window so each round trip overlaps playback and transfer.
  // Keep offsets as Numbers: a seek may be beyond the 32-bit range.
  let next = start;
  let cancelled = false;
  const pending = [];
  function requestSlice(offset, length) {
    const {port1, port2} = new MessageChannel();
    let finish;
    const ready = new Promise(resolve => {
      const timer = setTimeout(() => finish(null), 20000);
      finish = data => {
        clearTimeout(timer);
        port1.close();
        resolve(data?.byteLength === length ? data : null);
      };
      port1.onmessage = event => finish(event.data);
      try {
        client.postMessage({
          type: "movie_range", stream: url.searchParams.get("stream"), start: offset, length,
        }, [port2]);
      } catch {
        finish(null);
      }
    });
    return {ready, cancel: () => finish(null)};
  }
  function fillWindow() {
    while (pending.length < 3 && next <= end) {
      const length = Math.min(256 * 1024, end - next + 1);
      pending.push(requestSlice(next, length));
      next += length;
    }
  }
  function cancel() {
    cancelled = true;
    for (const slice of pending.splice(0)) slice.cancel();
  }
  const body = new ReadableStream({
    async pull(controller) {
      fillWindow();
      const data = await pending[0].ready;
      if (cancelled) return;
      pending.shift();
      if (!data) {
        cancel();
        controller.error(new Error("Movie peer unavailable"));
        return;
      }
      controller.enqueue(new Uint8Array(data));
      if (!pending.length && next > end) controller.close();
    },
    cancel,
  });
  return new Response(body, {status: range ? 206 : 200, headers});
}

self.addEventListener("fetch", event => {
  const url = new URL(event.request.url);
  if (url.origin === self.location.origin && url.pathname === "/peer-movie") {
    event.respondWith(serve(event, url));
  }
});
