// Custom inline SVG icon helpers (zero external icon CDNs)

const SVG_NS = "http://www.w3.org/2000/svg";

const ICON_PATHS = {
  play: ['<polygon points="6,4 20,12 6,20" fill="currentColor" stroke="none"/>'],
  pause: [
    '<rect x="6" y="4" width="4" height="16" fill="currentColor" stroke="none"/>',
    '<rect x="14" y="4" width="4" height="16" fill="currentColor" stroke="none"/>',
  ],
  replay10: [
    '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/>',
    '<path d="M3 3v5h5"/>',
    '<text x="12" y="15" text-anchor="middle" font-size="7" font-family="monospace" fill="currentColor" stroke="none">10</text>',
  ],
  forward10: [
    '<path d="M21 12a9 9 0 1 1-3-6.7L21 8"/>',
    '<path d="M21 3v5h-5"/>',
    '<text x="12" y="15" text-anchor="middle" font-size="7" font-family="monospace" fill="currentColor" stroke="none">10</text>',
  ],
  volumeHigh: [
    '<polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/>',
    '<path d="M15.5 8.5a5 5 0 0 1 0 7"/>',
    '<path d="M18.5 5.5a9 9 0 0 1 0 13"/>',
  ],
  volumeMute: [
    '<polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/>',
    '<line x1="22" y1="9" x2="16" y2="15"/>',
    '<line x1="16" y1="9" x2="22" y2="15"/>',
  ],
  captions: [
    '<rect x="2" y="4" width="20" height="16" rx="1"/>',
    '<path d="M10 10a2 2 0 0 0-3 1.7v.6a2 2 0 0 0 3 1.7"/>',
    '<path d="M17 10a2 2 0 0 0-3 1.7v.6a2 2 0 0 0 3 1.7"/>',
  ],
  fullscreen: [
    '<polyline points="15 3 21 3 21 9"/>',
    '<polyline points="9 21 3 21 3 15"/>',
    '<line x1="21" y1="3" x2="14" y2="10"/>',
    '<line x1="3" y1="21" x2="10" y2="14"/>',
  ],
  exitFullscreen: [
    '<polyline points="4 14 10 14 10 20"/>',
    '<polyline points="20 10 14 10 14 4"/>',
    '<line x1="14" y1="10" x2="21" y2="3"/>',
    '<line x1="3" y1="21" x2="10" y2="14"/>',
  ],
  chat: [
    '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
  ],
  users: [
    '<path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/>',
    '<circle cx="9" cy="7" r="4"/>',
    '<path d="M23 21v-2a4 4 0 0 0-3-3.87"/>',
    '<path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
  ],
  lock: [
    '<rect x="3" y="11" width="18" height="11" rx="1"/>',
    '<path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
  ],
  unlock: [
    '<rect x="3" y="11" width="18" height="11" rx="1"/>',
    '<path d="M7 11V7a5 5 0 0 1 9.9-1"/>',
  ],
  sync: [
    '<polyline points="23 4 23 10 17 10"/>',
    '<polyline points="1 20 1 14 7 14"/>',
    '<path d="M3.51 9a9 9 0 0 1 14.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0 0 20.49 15"/>',
  ],
  copy: [
    '<rect x="9" y="9" width="13" height="13" rx="1"/>',
    '<path d="M5 15H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v1"/>',
  ],
  check: ['<polyline points="20 6 9 17 4 12"/>'],
  upload: [
    '<path d="M21 15v4a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1v-4"/>',
    '<polyline points="17 8 12 3 7 8"/>',
    '<line x1="12" y1="3" x2="12" y2="15"/>',
  ],
  edit: [
    '<path d="M11 4H4a1 1 0 0 0-1 1v15a1 1 0 0 0 1 1h15a1 1 0 0 0 1-1v-7"/>',
    '<path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/>',
  ],
  send: [
    '<line x1="22" y1="2" x2="11" y2="13"/>',
    '<polygon points="22 2 15 22 11 13 2 9 22 2"/>',
  ],
  close: [
    '<line x1="18" y1="6" x2="6" y2="18"/>',
    '<line x1="6" y1="6" x2="18" y2="18"/>',
  ],
  alert: [
    '<polygon points="12 2 22 20 2 20"/>',
    '<line x1="12" y1="9" x2="12" y2="13"/>',
    '<line x1="12" y1="17" x2="12.01" y2="17"/>',
  ],
  chevronDown: ['<polyline points="6 9 12 15 18 9"/>'],
  help: [
    '<circle cx="12" cy="12" r="10"/>',
    '<path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3"/>',
    '<line x1="12" y1="17" x2="12.01" y2="17"/>',
  ],
  film: [
    '<rect x="2" y="4" width="20" height="16" rx="2"/>',
    '<line x1="7" y1="4" x2="7" y2="20"/>',
    '<line x1="17" y1="4" x2="17" y2="20"/>',
    '<line x1="2" y1="12" x2="22" y2="12"/>',
  ],
  folder: [
    '<path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/>',
  ],
  plus: [
    '<line x1="12" y1="5" x2="12" y2="19"/>',
    '<line x1="5" y1="12" x2="19" y2="12"/>',
  ],
  download: [
    '<path d="M21 15v4a2 2 0 0 1-1 1H4a2 2 0 0 1-1-1v-4"/>',
    '<polyline points="7 10 12 15 17 10"/>',
    '<line x1="12" y1="15" x2="12" y2="3"/>',
  ],
  youtube: [
    '<rect x="2" y="5" width="20" height="14" rx="4"/>',
    '<polygon points="10,9 16,12 10,15" fill="currentColor" stroke="none"/>',
  ],
  search: [
    '<circle cx="11" cy="11" r="7"/>',
    '<line x1="21" y1="21" x2="16.65" y2="16.65"/>',
  ],
  trash: [
    '<polyline points="3 6 5 6 21 6"/>',
    '<path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/>',
    '<path d="M10 11v6"/>',
    '<path d="M14 11v6"/>',
  ],
  skipNext: [
    '<polygon points="5,4 15,12 5,20" fill="currentColor" stroke="none"/>',
    '<line x1="19" y1="5" x2="19" y2="19"/>',
  ],
  power: [
    '<path d="M18.36 6.64a9 9 0 1 1-12.73 0"/>',
    '<line x1="12" y1="2" x2="12" y2="12"/>',
  ],
  terminal: [
    '<polyline points="4 17 10 11 4 5"/>',
    '<line x1="12" y1="19" x2="20" y2="19"/>',
  ],
};

export function createIcon(name, size = 16, className = "") {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("width", String(size));
  svg.setAttribute("height", String(size));
  svg.setAttribute("fill", "none");
  svg.setAttribute("stroke", "currentColor");
  svg.setAttribute("stroke-width", "1.8");
  svg.setAttribute("stroke-linecap", "square");
  svg.setAttribute("stroke-linejoin", "miter");
  svg.setAttribute("aria-hidden", "true");
  if (className) {
    svg.setAttribute("class", className);
  }
  const shapes = ICON_PATHS[name] || [];
  svg.innerHTML = shapes.join("");
  return svg;
}

export function setButtonIcon(button, name, size = 16) {
  const existing = button.querySelector("svg");
  const next = createIcon(name, size);
  if (existing) {
    existing.replaceWith(next);
  } else {
    button.prepend(next);
  }
}
