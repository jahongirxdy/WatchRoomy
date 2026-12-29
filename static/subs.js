// Safe client-side WebVTT cue parser and DOM renderer (never uses raw innerHTML)

const TS_LINE_RE =
  /^\s*(?:(\d{1,2}):)?(\d{2}):(\d{2})\.(\d{3})\s*-->\s*(?:(\d{1,2}):)?(\d{2}):(\d{2})\.(\d{3})(?:\s+(.*))?$/;
const TAG_TOKEN_RE = /<(\/?)(i|b|u)>/gi;

const ENTITY_MAP = {
  "&lt;": "<",
  "&gt;": ">",
  "&amp;": "&",
  "&quot;": '"',
  "&#39;": "'",
  "&apos;": "'",
  "&nbsp;": "\u00a0",
};

function decodeEntities(text) {
  return text.replace(/&(lt|gt|amp|quot|#39|apos|nbsp);/gi, (m) => {
    return ENTITY_MAP[m.toLowerCase()] ?? m;
  });
}

function toSeconds(h, m, s, ms) {
  const hours = h ? parseInt(h, 10) : 0;
  return hours * 3600 + parseInt(m, 10) * 60 + parseInt(s, 10) + parseInt(ms, 10) / 1000;
}

export function parseVtt(vttText) {
  const normalized = vttText.replace(/\r\n/g, "\n").replace(/\r/g, "\n").replace(/^\uFEFF/, "");
  const blocks = normalized.split(/\n[ \t]*\n+/);
  const cues = [];

  for (let i = 0; i < blocks.length; i += 1) {
    const lines = blocks[i]
      .split("\n")
      .map((l) => l.trimEnd())
      .filter((l) => l.trim() !== "");

    if (lines.length === 0) continue;

    const head = lines[0].trim().toUpperCase();
    if (i === 0 && head.startsWith("WEBVTT")) continue;
    if (head.startsWith("NOTE") || head.startsWith("STYLE") || head.startsWith("REGION")) continue;

    let tsIdx = 0;
    if (lines.length >= 2 && !TS_LINE_RE.test(lines[0]) && TS_LINE_RE.test(lines[1])) {
      tsIdx = 1;
    }

    const match = TS_LINE_RE.exec(lines[tsIdx]);
    if (!match) continue;

    const start = toSeconds(match[1], match[2], match[3], match[4]);
    const end = toSeconds(match[5], match[6], match[7], match[8]);
    const payload = lines.slice(tsIdx + 1).join("\n");
    if (!payload) continue;

    cues.push({ start, end, text: payload });
  }

  return cues;
}

function appendSafeStyledLine(container, lineText) {
  const stack = [container];
  let lastIndex = 0;
  TAG_TOKEN_RE.lastIndex = 0;

  let match;
  while ((match = TAG_TOKEN_RE.exec(lineText)) !== null) {
    const idx = match.index;
    if (idx > lastIndex) {
      const plain = decodeEntities(lineText.slice(lastIndex, idx));
      stack[stack.length - 1].appendChild(document.createTextNode(plain));
    }

    const isClose = match[1] === "/";
    const tagName = match[2].toLowerCase();

    if (!isClose) {
      const el = document.createElement(tagName);
      stack[stack.length - 1].appendChild(el);
      stack.push(el);
    } else if (stack.length > 1) {
      // Pop matching open tag if present on stack
      for (let s = stack.length - 1; s >= 1; s -= 1) {
        if (stack[s].tagName.toLowerCase() === tagName) {
          stack.length = s;
          break;
        }
      }
    }

    lastIndex = TAG_TOKEN_RE.lastIndex;
  }

  if (lastIndex < lineText.length) {
    const tail = decodeEntities(lineText.slice(lastIndex));
    stack[stack.length - 1].appendChild(document.createTextNode(tail));
  }
}

export class SubtitleRenderer {
  constructor(overlayEl) {
    this.overlayEl = overlayEl;
    this.cues = [];
    this.offsetSec = 0;
    this.fontSizePx = 24;
    this.bgOpacity = 0.72;
    this.enabled = false;
    this._lastRenderKey = "";
  }

  setCues(cues) {
    this.cues = Array.isArray(cues) ? cues : [];
    this.enabled = this.cues.length > 0;
    this._lastRenderKey = "";
    if (!this.enabled) {
      this.clear();
    }
  }

  disable() {
    this.cues = [];
    this.enabled = false;
    this._lastRenderKey = "";
    this.clear();
  }

  setOffset(offsetSec) {
    this.offsetSec = Number.isFinite(offsetSec) ? offsetSec : 0;
    this._lastRenderKey = "";
  }

  setStyle({ fontSizePx, bgOpacity }) {
    if (Number.isFinite(fontSizePx)) {
      this.fontSizePx = fontSizePx;
    }
    if (Number.isFinite(bgOpacity)) {
      this.bgOpacity = bgOpacity;
    }
    this._lastRenderKey = "";
  }

  clear() {
    this.overlayEl.replaceChildren();
    this.overlayEl.hidden = true;
  }

  renderAt(videoTimeSec) {
    if (!this.enabled || this.cues.length === 0) {
      if (!this.overlayEl.hidden) this.clear();
      return;
    }

    // Positive offsetSec delays subtitles (cue appears later: videoTime >= cue.start + offsetSec)
    const active = [];
    for (let i = 0; i < this.cues.length; i += 1) {
      const cue = this.cues[i];
      const start = cue.start + this.offsetSec;
      const end = cue.end + this.offsetSec;
      if (videoTimeSec >= start && videoTimeSec <= end) {
        active.push(cue);
      }
    }

    if (active.length === 0) {
      if (this._lastRenderKey !== "") {
        this._lastRenderKey = "";
        this.clear();
      }
      return;
    }

    const key =
      `${this.fontSizePx}|${this.bgOpacity}|` + active.map((c) => `${c.start}:${c.text}`).join("\x1f");
    if (key === this._lastRenderKey) {
      return;
    }
    this._lastRenderKey = key;

    const frag = document.createDocumentFragment();
    for (const cue of active) {
      const lines = cue.text.split("\n");
      for (const line of lines) {
        const box = document.createElement("div");
        box.className = "sub-line";
        box.style.fontSize = `${this.fontSizePx}px`;
        box.style.backgroundColor = `rgba(12, 12, 14, ${this.bgOpacity})`;
        appendSafeStyledLine(box, line);
        frag.appendChild(box);
      }
    }

    this.overlayEl.replaceChildren(frag);
    this.overlayEl.hidden = false;
  }
}
