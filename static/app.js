import { moviePeers } from "/static/movie-peer.js";
import { createIcon, setButtonIcon } from "/static/icons.js";
import { parseVtt, SubtitleRenderer } from "/static/subs.js";

const STORAGE_NAME_KEY = "watchroomy_display_name";
const MAX_NAME_LEN = 24;
const REMOTE_COOLDOWN_MS = 320;
const CONTROL_IDLE_MS = 2600;

// Hydrate inline SVG icon placeholders
document.querySelectorAll(".icon-slot[data-icon]").forEach((slot) => {
  const name = slot.getAttribute("data-icon");
  const size = parseInt(slot.getAttribute("data-size") || "16", 10);
  slot.replaceWith(createIcon(name, size));
});

// Capture query params cleanly; strip host token from address bar immediately after initial auth cookie is set
const initialParams = new URLSearchParams(window.location.search);
const initialRoomToken = initialParams.get("token") || "";
const initialHostToken = initialParams.get("host") || "";

if (initialHostToken) {
  const cleanParams = new URLSearchParams(window.location.search);
  cleanParams.delete("host");
  const qs = cleanParams.toString();
  const cleanUrl = `${window.location.pathname}${qs ? `?${qs}` : ""}${window.location.hash}`;
  window.history.replaceState({}, "", cleanUrl);
}

// DOM References
const appShell = document.getElementById("app-shell");
const joinGate = document.getElementById("join-gate");
const joinForm = document.getElementById("join-form");
const joinTitle = document.getElementById("join-title");
const joinMeta = document.getElementById("join-meta");
const joinNameInput = document.getElementById("join-name-input");
const joinError = document.getElementById("join-error");
const joinSubmitBtn = document.getElementById("join-submit-btn");

const mediaPill = document.getElementById("media-pill");
const mediaFilename = document.getElementById("media-filename");
const mediaSpecs = document.getElementById("media-specs");
const mediaPopover = document.getElementById("media-popover");
const mediaDetailsBody = document.getElementById("media-details-body");
const browserCodecCheck = document.getElementById("browser-codec-check");
const mediaWarnings = document.getElementById("media-warnings");
const remuxAudioRow = document.getElementById("remux-audio-row");
const remuxAudioSelect = document.getElementById("remux-audio-select");
const remuxBtn = document.getElementById("remux-btn");
const changeMovieBtn = document.getElementById("change-movie-btn");
const youtubeOpenBtn = document.getElementById("youtube-open-btn");
const queueCountBadge = document.getElementById("queue-count-badge");

const youtubeModal = document.getElementById("youtube-modal");
const ytCloseBtn = document.getElementById("yt-close-btn");
const ytLockNote = document.getElementById("yt-lock-note");
const ytSearchForm = document.getElementById("yt-search-form");
const ytQueryInput = document.getElementById("yt-query-input");
const ytSearchBtn = document.getElementById("yt-search-btn");
const ytError = document.getElementById("yt-error");
const ytUrlPreview = document.getElementById("yt-url-preview");
const ytPreviewThumb = document.getElementById("yt-preview-thumb");
const ytPreviewTitle = document.getElementById("yt-preview-title");
const ytPreviewChannel = document.getElementById("yt-preview-channel");
const ytPreviewPlayBtn = document.getElementById("yt-preview-play-btn");
const ytPreviewQueueBtn = document.getElementById("yt-preview-queue-btn");
const ytResultsSection = document.getElementById("yt-results-section");
const ytResultsList = document.getElementById("yt-results-list");
const ytQueueHeading = document.getElementById("yt-queue-heading");
const ytQueueClearBtn = document.getElementById("yt-queue-clear-btn");
const ytQueueList = document.getElementById("yt-queue-list");

const fileBrowserModal = document.getElementById("file-browser-modal");
const browserCurrentDir = document.getElementById("browser-current-dir");
const browserNativeBtn = document.getElementById("browser-native-btn");
const browserCloseBtn = document.getElementById("browser-close-btn");
const browserUpBtn = document.getElementById("browser-up-btn");
const browserVideosBtn = document.getElementById("browser-videos-btn");
const browserHomeBtn = document.getElementById("browser-home-btn");
const browserList = document.getElementById("browser-list");
const browserError = document.getElementById("browser-error");

const connDot = document.getElementById("conn-dot");
const rttReadout = document.getElementById("rtt-readout");
const driftReadout = document.getElementById("drift-readout");

const usersPill = document.getElementById("users-pill");
const usersCount = document.getElementById("users-count");
const usersDropdown = document.getElementById("users-dropdown");
const usersList = document.getElementById("users-list");

const hostLockBtn = document.getElementById("host-lock-btn");
const hostLockLabel = document.getElementById("host-lock-label");
const lockStatusBadge = document.getElementById("lock-status-badge");
const updatePill = document.getElementById("update-pill");
const updatePillLabel = document.getElementById("update-pill-label");
const resyncBtn = document.getElementById("resync-btn");
const statusGuideBtn = document.getElementById("status-guide-btn");
const statusGuidePopover = document.getElementById("status-guide-popover");
const statusChecksBody = document.getElementById("status-checks-body");
const reloadStreamBtn = document.getElementById("reload-stream-btn");
const checkUpdatesBtn = document.getElementById("check-updates-btn");
const checkUpdatesLabel = document.getElementById("check-updates-label");
const statusUpdateLink = document.getElementById("status-update-link");
const statusUpdateLinkLabel = document.getElementById("status-update-link-label");
const copyInviteBtn = document.getElementById("copy-invite-btn");
const copyInviteLabel = document.getElementById("copy-invite-label");
const chatToggleBtn = document.getElementById("chat-toggle-btn");
const chatUnread = document.getElementById("chat-unread");
const hostConsoleBtn = document.getElementById("host-console-btn");
const quitServerBtn = document.getElementById("quit-server-btn");

const hostConsoleModal = document.getElementById("host-console-modal");
const consoleCloseBtn = document.getElementById("console-close-btn");
const tunnelStatusBadge = document.getElementById("tunnel-status-badge");
const tunnelToggleBtn = document.getElementById("tunnel-toggle-btn");
const tunnelError = document.getElementById("tunnel-error");
const tunnelUrlRow = document.getElementById("tunnel-url-row");
const tunnelGuestUrlInput = document.getElementById("tunnel-guest-url-input");
const copyTunnelUrlBtn = document.getElementById("copy-tunnel-url-btn");
const localGuestUrlInput = document.getElementById("local-guest-url-input");
const copyLocalGuestBtn = document.getElementById("copy-local-guest-btn");
const localHostUrlInput = document.getElementById("local-host-url-input");
const copyLocalHostBtn = document.getElementById("copy-local-host-btn");
const consoleRefreshBtn = document.getElementById("console-refresh-btn");
const consoleClearBtn = document.getElementById("console-clear-btn");
const hostConsoleLogs = document.getElementById("host-console-logs");

const playerShell = document.getElementById("player-shell");
const videoEl = document.getElementById("video-el");
const ytPlayerWrap = document.getElementById("yt-player-wrap");
const controlsBar = document.getElementById("controls-bar");
const emptyStage = document.getElementById("empty-stage");
const emptyHostActions = document.getElementById("empty-host-actions");
const emptyGuestNote = document.getElementById("empty-guest-note");
const addMovieBtn = document.getElementById("add-movie-btn");
const browseFilesBtn = document.getElementById("browse-files-btn");
const emptyYoutubeBtn = document.getElementById("empty-youtube-btn");
const remuxProgressOverlay = document.getElementById("remux-progress-overlay");
const remuxProgressLabel = document.getElementById("remux-progress-label");
const remuxProgressFill = document.getElementById("remux-progress-fill");
const subOverlay = document.getElementById("sub-overlay");
const bufferingOverlay = document.getElementById("buffering-overlay");
const bufferingText = document.getElementById("buffering-text");
const toastBanner = document.getElementById("toast-banner");
const autoplayBanner = document.getElementById("autoplay-banner");
const autoplayStartBtn = document.getElementById("autoplay-start-btn");
const autoplayMutedBtn = document.getElementById("autoplay-muted-btn");
const playbackErrorBanner = document.getElementById("playback-error-banner");
const playbackErrorTitle = document.getElementById("playback-error-title");
const playbackErrorDetail = document.getElementById("playback-error-detail");
const errorReloadBtn = document.getElementById("error-reload-btn");
const errorRemuxBtn = document.getElementById("error-remux-btn");
const errorNextQueueBtn = document.getElementById("error-next-queue-btn");
const dropOverlay = document.getElementById("drop-overlay");

const scrubBar = document.getElementById("scrub-bar");
const scrubBuffered = document.getElementById("scrub-buffered");
const scrubProgress = document.getElementById("scrub-progress");
const scrubThumb = document.getElementById("scrub-thumb");
const scrubTooltip = document.getElementById("scrub-tooltip");

const playBtn = document.getElementById("play-btn");
const back10Btn = document.getElementById("back10-btn");
const fwd10Btn = document.getElementById("fwd10-btn");
const muteBtn = document.getElementById("mute-btn");
const volumeSlider = document.getElementById("volume-slider");
const timecodeEl = document.getElementById("timecode");

const subMenuBtn = document.getElementById("sub-menu-btn");
const subMenu = document.getElementById("sub-menu");
const subTrackList = document.getElementById("sub-track-list");
const subOffsetMinus = document.getElementById("sub-offset-minus");
const subOffsetInput = document.getElementById("sub-offset-input");
const subOffsetPlus = document.getElementById("sub-offset-plus");
const subOffsetReset = document.getElementById("sub-offset-reset");
const subOffsetVal = document.getElementById("sub-offset-val");
const subSizeSlider = document.getElementById("sub-size-slider");
const subSizeVal = document.getElementById("sub-size-val");
const subBgSlider = document.getElementById("sub-bg-slider");
const subBgVal = document.getElementById("sub-bg-val");
const subFileInput = document.getElementById("sub-file-input");
const subUploadBtn = document.getElementById("sub-upload-btn");
const fullscreenBtn = document.getElementById("fullscreen-btn");

const chatSidebar = document.getElementById("chat-sidebar");
const chatCloseBtn = document.getElementById("chat-close-btn");
const selfNameDisplay = document.getElementById("self-name-display");
const renameOpenBtn = document.getElementById("rename-open-btn");
const renameForm = document.getElementById("rename-form");
const renameInput = document.getElementById("rename-input");
const renameCancelBtn = document.getElementById("rename-cancel-btn");
const renameError = document.getElementById("rename-error");
const chatMessages = document.getElementById("chat-messages");
const jumpLatestBtn = document.getElementById("jump-latest-btn");
const chatForm = document.getElementById("chat-form");
const chatInput = document.getElementById("chat-input");

const subRenderer = new SubtitleRenderer(subOverlay);

const state = {
  joined: false,
  clientId: null,
  selfName: "",
  isHost: false,
  inviteToken: initialRoomToken,
  ws: null,
  reconnectAttempt: 0,
  reconnectTimer: null,
  intentionalClose: false,

  clockOffsetMs: 0,
  rttMs: null,
  pingBatch: [],
  pingIntervalId: null,
  driftIntervalId: null,

  roomState: {
    playing: false,
    position: 0,
    updated_at_ms: Date.now(),
    playback_rate: 1.0,
    seq: 0,
    host_locked: false,
  },
  mediaInfo: null,
  queue: [],
  ytSearchResults: [],
  ytPreviewItem: null,
  updateInfo: null,
  tunnelGuestUrl: null,
  tunnelStarting: false,
  tunnelError: null,
  lanGuestUrl: null,
  inviteWaitInFlight: false,
  lastPointerType: "mouse",
  consolePollTimer: null,
  users: [],
  subtitles: [],
  subState: { active_id: null, offset_sec: 0 },
  loadedSubId: null,

  isApplyingRemote: false,
  remoteCooldownUntil: 0,
  isNudging: false,
  localBufferingSent: false,

  unreadCount: 0,
  userScrolledUp: false,
  idleTimer: null,
  toastTimer: null,
  isScrubbing: false,
  subOffsetDebounce: null,
  ytUiTimerId: null,
  dragDepth: 0,
};

const ytState = {
  apiPromise: null,
  player: null,
  ready: false,
  currentVideoId: null,
  playerState: -1,
  lastSeekAt: 0,
  lastKnownTime: 0,
  lastKnownAtMs: 0,
  autoplayTimer: null,
  lastReportedDurVid: null,
  desiredVolume: 1,
  desiredMuted: false,
};

// --- Player Source Adapter (Local <video> + YouTube IFrame) ---

function isYouTubeActive() {
  return state.mediaInfo?.source_type === "youtube";
}

function getMediaDuration() {
  if (isYouTubeActive()) {
    const ytDur = ytState.ready && ytState.player?.getDuration ? Number(ytState.player.getDuration()) : 0;
    return ytDur > 0 ? ytDur : Number(state.mediaInfo?.duration || 0);
  }
  return videoEl.duration || state.mediaInfo?.duration || 0;
}

function getMediaCurrentTime() {
  if (isYouTubeActive()) {
    if (!ytState.ready || !ytState.player?.getCurrentTime) return 0;
    const t = Number(ytState.player.getCurrentTime());
    return Number.isFinite(t) ? t : 0;
  }
  return videoEl.currentTime || 0;
}

function isMediaPaused() {
  if (isYouTubeActive()) {
    return ytState.playerState !== 1 && ytState.playerState !== 3;
  }
  return videoEl.paused;
}

function isMediaReady() {
  if (isYouTubeActive()) {
    return ytState.ready && ytState.currentVideoId === state.mediaInfo?.video_id;
  }
  return videoEl.readyState >= 1;
}

function isMediaMuted() {
  if (isYouTubeActive()) {
    if (ytState.ready && ytState.player?.isMuted) {
      return Boolean(ytState.player.isMuted());
    }
    return ytState.desiredMuted || ytState.desiredVolume === 0;
  }
  return videoEl.muted || videoEl.volume === 0;
}

function setMediaMuted(muted) {
  ytState.desiredMuted = Boolean(muted);
  videoEl.muted = Boolean(muted);
  if (ytState.ready && ytState.player) {
    if (muted) ytState.player.mute();
    else ytState.player.unMute();
  }
}

function setMediaVolume(vol01) {
  const clamped = Math.max(0, Math.min(1, Number(vol01)));
  ytState.desiredVolume = clamped;
  ytState.desiredMuted = clamped === 0;
  videoEl.volume = clamped;
  videoEl.muted = clamped === 0;
  if (ytState.ready && ytState.player) {
    ytState.player.setVolume(Math.round(clamped * 100));
    if (clamped === 0) ytState.player.mute();
    else ytState.player.unMute();
  }
}

async function mediaPlay() {
  if (isYouTubeActive()) {
    if (ytState.ready && ytState.player?.playVideo) {
      ytState.player.playVideo();
    }
    return;
  }
  await videoEl.play();
}

function mediaPause() {
  if (isYouTubeActive()) {
    if (ytState.ready && ytState.player?.pauseVideo) {
      ytState.player.pauseVideo();
    }
    return;
  }
  videoEl.pause();
}

function mediaSeek(seconds) {
  const target = Math.max(0, Number(seconds) || 0);
  if (isYouTubeActive()) {
    if (ytState.ready && ytState.player?.seekTo) {
      const now = performance.now();
      ytState.lastSeekAt = now;
      ytState.lastKnownTime = target;
      ytState.lastKnownAtMs = now;
      ytState.player.seekTo(target, true);
    }
    return;
  }
  videoEl.currentTime = target;
}

// --- Helpers ---

function validateDisplayName(raw) {
  if (typeof raw !== "string") return null;
  const cleaned = raw.replace(/[\u0000-\u001f\u007f]/g, "").trim();
  if (!cleaned || cleaned.length > MAX_NAME_LEN) return null;
  return cleaned;
}

function formatTime(seconds) {
  if (!Number.isFinite(seconds) || seconds < 0) return "00:00";
  const total = Math.floor(seconds);
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const mm = String(m).padStart(2, "0");
  const ss = String(s).padStart(2, "0");
  return h > 0 ? `${String(h).padStart(2, "0")}:${mm}:${ss}` : `${mm}:${ss}`;
}

function formatClockTime(tsMs) {
  const d = new Date(tsMs);
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

function showToast(text, durationMs = 2600) {
  toastBanner.textContent = text;
  toastBanner.hidden = false;
  clearTimeout(state.toastTimer);
  state.toastTimer = setTimeout(() => {
    toastBanner.hidden = true;
  }, durationMs);
}

function setConnectionStatus(status) {
  connDot.classList.remove("online", "connecting", "offline");
  connDot.classList.add(status);
  if (status !== "online") {
    rttReadout.textContent = "-- ms";
    driftReadout.textContent = "";
  }
}

function canControlPlayback() {
  return !state.roomState.host_locked || state.isHost;
}

function updateLockUi() {
  const locked = Boolean(state.roomState.host_locked);
  if (state.isHost) {
    hostLockBtn.hidden = false;
    lockStatusBadge.hidden = true;
    hostLockLabel.textContent = locked ? "Unlock Controls" : "Lock Controls";
    hostLockBtn.classList.toggle("is-active", locked);
    setButtonIcon(hostLockBtn, locked ? "lock" : "unlock", 14);
  } else {
    hostLockBtn.hidden = true;
    lockStatusBadge.hidden = !locked;
  }

  const disabled = !canControlPlayback();
  playBtn.disabled = disabled;
  back10Btn.disabled = disabled;
  fwd10Btn.disabled = disabled;
  scrubBar.classList.toggle("is-locked", disabled);

  if (typeof renderYouTubePermissions === "function") {
    renderYouTubePermissions();
  }
}

function checkBrowserCodecSupport(info) {
  if (!info) return { ok: true, summary: "Waiting for media info…" };
  if (info.source_type === "youtube") {
    return {
      ok: true,
      summary: "YouTube adaptive stream (direct from YouTube CDN)",
    };
  }
  const videoCodecMap = {
    h264: "avc1.42E01E",
    hevc: "hvc1.1.6.L93.B0",
    h265: "hvc1.1.6.L93.B0",
    av1: "av01.0.04M.08",
    vp9: "vp9",
    vp8: "vp8",
  };
  const audioCodecMap = {
    aac: "mp4a.40.2",
    opus: "opus",
    vorbis: "vorbis",
    mp3: "mp4a.40.34",
    ac3: "ac-3",
    eac3: "ec-3",
  };

  const baseMime = info.mime_type === "video/x-matroska" ? "video/mp4" : info.mime_type || "video/mp4";
  const vTag = videoCodecMap[info.video_codec];
  const aTag = audioCodecMap[info.audio_codec];

  const containerPlay = videoEl.canPlayType(info.mime_type || "video/mp4");
  const vPlay = vTag ? videoEl.canPlayType(`${baseMime}; codecs="${vTag}"`) : "";
  const aPlay = aTag ? videoEl.canPlayType(`${baseMime}; codecs="${aTag}"`) : "";

  const issues = [];
  if (info.container.startsWith("MKV") && !containerPlay) {
    issues.push("MKV container not natively supported in this browser");
  }
  if (vTag && !vPlay) {
    issues.push(`Video (${info.video_codec.toUpperCase()}) unsupported in this browser`);
  }
  if (info.audio_codec && ((aTag && !aPlay) || (!aTag && info.audio_codec !== "aac"))) {
    issues.push(`Audio (${info.audio_codec.toUpperCase()}) may play silent`);
  }

  if (issues.length === 0) {
    return {
      ok: true,
      summary: `Browser decode check: OK (${info.video_codec.toUpperCase()}${info.audio_codec ? ` + ${info.audio_codec.toUpperCase()}` : ""})`,
    };
  }
  return { ok: false, summary: `Browser decode check: ${issues.join("; ")}` };
}

function getBufferAheadSec() {
  if (isYouTubeActive()) {
    if (!ytState.ready || !ytState.player?.getVideoLoadedFraction) return 0;
    const dur = getMediaDuration();
    const cur = getMediaCurrentTime();
    if (dur <= 0) return 0;
    return Math.max(0, Number(ytState.player.getVideoLoadedFraction()) * dur - cur);
  }
  const cur = videoEl.currentTime || 0;
  for (let i = 0; i < videoEl.buffered.length; i += 1) {
    const start = videoEl.buffered.start(i);
    const end = videoEl.buffered.end(i);
    if (cur >= start - 0.5 && cur <= end) {
      return Math.max(0, end - cur);
    }
  }
  return 0;
}

function renderStatusCheck() {
  const info = state.mediaInfo;
  const codecStatus = checkBrowserCodecSupport(info);
  const wsOnline = state.ws && state.ws.readyState === WebSocket.OPEN;
  const bufAhead = getBufferAheadSec();
  const isYt = info?.source_type === "youtube";
  const lines = [
    `WebSocket:      ${wsOnline ? "Connected" : "Offline"} (${state.rttMs !== null ? `${Math.round(state.rttMs)} ms RTT` : "--"})`,
    `Buffer Ahead:   ${bufAhead.toFixed(1)}s`,
    `Stream Source:  ${info ? (isYt ? "YouTube IFrame" : `${movieTransport} · ${info.total_bitrate_mbps} Mbps`) : "--"}`,
    `Container/Aud:  ${info ? (info.is_compatible ? "Browser-ready" : "Warnings present (check Media pill)") : "--"}`,
    `Client Decode:  ${codecStatus.ok ? "Supported" : "Warning"}`,
  ];
  if (!codecStatus.ok) {
    lines.push(`Detail:         ${codecStatus.summary.replace("Browser decode check: ", "")}`);
  }
  if (state.isHost && state.updateInfo) {
    const u = state.updateInfo;
    if (u.update_available && u.latest_version) {
      lines.push(`App Version:    v${u.current_version} (v${u.latest_version} available)`);
    } else if (u.checked) {
      lines.push(`App Version:    v${u.current_version} (Up to date)`);
    } else {
      lines.push(`App Version:    v${u.current_version}${u.error ? ` (${u.error})` : ""}`);
    }
  }
  statusChecksBody.textContent = lines.join("\n");
}

function applyUpdateStatus(info) {
  state.updateInfo = info;
  const showUpdate = Boolean(state.isHost && info && info.update_available && info.latest_version);
  if (showUpdate) {
    const verLabel = `v${info.latest_version}`;
    updatePill.href = info.release_url;
    updatePillLabel.textContent = `Update ${verLabel}`;
    updatePill.title = `WatchRoomy ${verLabel} is available — click to open GitHub Releases`;
    updatePill.hidden = false;

    statusUpdateLink.href = info.release_url;
    statusUpdateLinkLabel.textContent = `Download ${verLabel}`;
    statusUpdateLink.hidden = false;
  } else {
    updatePill.hidden = true;
    statusUpdateLink.hidden = true;
  }
  renderStatusCheck();
}

async function checkForUpdates(forceRefresh = false) {
  if (!state.isHost) return null;
  const params = new URLSearchParams();
  if (initialRoomToken) params.set("token", initialRoomToken);
  if (initialHostToken) params.set("host", initialHostToken);
  if (forceRefresh) params.set("refresh", "1");
  const qs = params.toString();
  try {
    const resp = await fetch(`/api/host/update-check${qs ? `?${qs}` : ""}`, {
      credentials: "same-origin",
    });
    if (!resp.ok) return null;
    const data = await resp.json();
    applyUpdateStatus(data);
    return data;
  } catch {
    return null;
  }
}

function updateMediaInfoUi(info) {
  state.mediaInfo = info;
  if (!info) {
    joinTitle.textContent = "Welcome to WatchRoomy";
    joinMeta.textContent = "Enter a display name to enter the screening room.";
    mediaFilename.textContent = "No movie selected";
    mediaSpecs.textContent = "";
    mediaPill.classList.remove("pill-warn");
    mediaDetailsBody.textContent = "Waiting for the host to select a movie.";
    browserCodecCheck.textContent = "No active media stream.";
    browserCodecCheck.classList.remove("is-ok", "is-warn");
    mediaWarnings.hidden = true;
    remuxAudioRow.hidden = true;
    remuxBtn.hidden = true;
    errorRemuxBtn.hidden = true;
    errorNextQueueBtn.hidden = true;
    changeMovieBtn.hidden = true;
    controlsBar.hidden = false;
    emptyStage.hidden = false;
    emptyHostActions.hidden = !state.isHost;
    emptyGuestNote.hidden = state.isHost;
    renderStatusCheck();
    return;
  }

  emptyStage.hidden = true;
  changeMovieBtn.hidden = !state.isHost;

  if (info.source_type === "youtube") {
    controlsBar.hidden = true;
    const title = info.title || info.filename || `YouTube (${info.video_id})`;
    joinTitle.textContent = title;
    joinMeta.textContent = info.channel ? `YouTube · ${info.channel}` : "YouTube";
    mediaFilename.textContent = title;
    mediaSpecs.textContent = info.channel ? `YouTube · ${info.channel}` : "YouTube";
    mediaPill.classList.remove("pill-warn");

    const ytLines = [
      `Source:    YouTube`,
      `Title:     ${title}`,
      `Channel:   ${info.channel || "Unknown"}`,
      `Duration:  ${info.duration > 0 ? formatTime(info.duration) : "Live / Loading"}`,
      `Added by:  ${info.added_by || "Room"}`,
      `Video ID:  ${info.video_id}`,
    ];
    mediaDetailsBody.textContent = ytLines.join("\n");
    const codecCheck = checkBrowserCodecSupport(info);
    browserCodecCheck.textContent = codecCheck.summary;
    browserCodecCheck.classList.add("is-ok");
    browserCodecCheck.classList.remove("is-warn");
    mediaWarnings.hidden = true;
    remuxAudioRow.hidden = true;
    remuxBtn.hidden = true;
    errorRemuxBtn.hidden = true;
    errorNextQueueBtn.hidden = !(state.queue.length > 0 && canControlPlayback());
    renderStatusCheck();
    return;
  }

  controlsBar.hidden = false;
  joinTitle.textContent = info.filename;
  joinMeta.textContent = `${info.container} · ${info.resolution} · ${info.video_codec.toUpperCase()} · ${info.total_bitrate_mbps} Mbps`;

  mediaFilename.textContent = info.filename;
  mediaSpecs.textContent = `${info.video_codec.toUpperCase()} ${info.resolution} · ${info.total_bitrate_mbps} Mbps`;
  mediaPill.classList.toggle("pill-warn", !info.is_compatible);

  const lines = [
    `File:      ${info.filename}`,
    `Container: ${info.container} (${info.mime_type})`,
    `Duration:  ${formatTime(info.duration)}`,
    `Bitrate:   ${info.total_bitrate_mbps} Mbps`,
    `Video:     ${info.video_codec} ${info.resolution} @ ${info.fps} fps`,
    `Audio:     ${info.audio_codec ? `${info.audio_codec} (${info.audio_channels} ch, ${info.audio_sample_rate} Hz)` : "none"}`,
  ];
  mediaDetailsBody.textContent = lines.join("\n");

  const codecCheck = checkBrowserCodecSupport(info);
  browserCodecCheck.textContent = codecCheck.summary;
  browserCodecCheck.classList.toggle("is-ok", codecCheck.ok);
  browserCodecCheck.classList.toggle("is-warn", !codecCheck.ok);

  if (info.warnings && info.warnings.length > 0) {
    mediaWarnings.replaceChildren();
    for (const w of info.warnings) {
      const p = document.createElement("div");
      p.textContent = `• ${w}`;
      mediaWarnings.appendChild(p);
    }
    mediaWarnings.hidden = false;
  } else {
    mediaWarnings.hidden = true;
  }

  const hasMultiAudio = Array.isArray(info.audio_streams) && info.audio_streams.length > 1;
  if (state.isHost && hasMultiAudio) {
    remuxAudioSelect.replaceChildren();
    for (const a of info.audio_streams) {
      const opt = document.createElement("option");
      opt.value = String(a.audio_index);
      const lang = a.language && a.language !== "und" ? a.language.toUpperCase() : "UND";
      const title = a.title ? ` — ${a.title}` : "";
      opt.textContent = `[${a.audio_index}] ${lang} · ${a.codec_name.toUpperCase()} ${a.channels}ch${title}`;
      if (a.audio_index === info.selected_audio_index) {
        opt.selected = true;
      }
      remuxAudioSelect.appendChild(opt);
    }
    remuxAudioRow.hidden = false;
  } else {
    remuxAudioRow.hidden = true;
  }

  const showRemux = state.isHost && ((info.needs_remux && !info.is_remuxed) || hasMultiAudio);
  remuxBtn.hidden = !showRemux;
  remuxBtn.disabled = false;
  remuxBtn.textContent = info.is_remuxed && hasMultiAudio ? "Re-mux with Selected Audio" : "Stream-Copy Remux to MP4";
  errorRemuxBtn.hidden = !(state.isHost && info.needs_remux && !info.is_remuxed);
  renderStatusCheck();
}

function renderUsers(users) {
  const hadHost = state.users.some(user => user.is_host);
  state.users = Array.isArray(users) ? users : [];
  moviePeer.prune(state.users);
  if (!hadHost && !state.isHost && movieTransport === "HTTP" &&
      state.mediaInfo?.source_type === "local" && state.users.some(user => user.is_host)) {
    activateMediaSource(state.mediaInfo);
  }
  usersCount.textContent = String(state.users.length);
  usersList.replaceChildren();

  const bufferingNames = [];
  for (const u of state.users) {
    if (u.client_id === state.clientId && u.name && u.name !== state.selfName) {
      state.selfName = u.name;
      selfNameDisplay.textContent = u.name;
      localStorage.setItem(STORAGE_NAME_KEY, u.name);
    }

    if (u.is_buffering) {
      bufferingNames.push(u.name);
    }

    const li = document.createElement("li");
    li.className = "user-row";

    const nameSpan = document.createElement("span");
    nameSpan.className = "user-row-name";
    nameSpan.textContent = u.name;
    li.appendChild(nameSpan);

    const badges = document.createElement("span");
    badges.className = "user-badges";

    if (u.is_buffering) {
      const buf = document.createElement("span");
      buf.className = "buf-badge";
      buf.textContent = "BUF";
      badges.appendChild(buf);
    }
    if (u.is_host) {
      const host = document.createElement("span");
      host.className = "host-badge";
      host.textContent = "HOST";
      badges.appendChild(host);
    }
    li.appendChild(badges);
    usersList.appendChild(li);
  }

  updateBufferingOverlay(bufferingNames);
}

function updateBufferingOverlay(names) {
  if (!names || names.length === 0) {
    bufferingOverlay.hidden = true;
    return;
  }
  if (names.length === 1) {
    bufferingText.textContent = `${names[0]} is buffering…`;
  } else {
    bufferingText.textContent = `${names.join(", ")} are buffering…`;
  }
  bufferingOverlay.hidden = false;
}

function appendChatEntry(entry, { scroll = true } = {}) {
  const wrapper = document.createElement("div");

  if (entry.type === "system") {
    wrapper.className = "chat-system";
    wrapper.textContent = `[${formatClockTime(entry.ts_ms)}] ${entry.text}`;
  } else {
    wrapper.className = "chat-msg";

    const head = document.createElement("div");
    head.className = "chat-msg-head";

    const author = document.createElement("span");
    author.className = "chat-author";
    if (entry.client_id && entry.client_id === state.clientId) {
      author.classList.add("is-self");
    }
    author.textContent = entry.name || "Guest";
    head.appendChild(author);

    if (entry.is_host) {
      const host = document.createElement("span");
      host.className = "host-badge";
      host.textContent = "HOST";
      head.appendChild(host);
    }

    const ts = document.createElement("span");
    ts.className = "chat-ts mono";
    ts.textContent = formatClockTime(entry.ts_ms);
    head.appendChild(ts);

    const body = document.createElement("div");
    body.className = "chat-body";
    body.textContent = entry.text;

    wrapper.appendChild(head);
    wrapper.appendChild(body);
  }

  chatMessages.appendChild(wrapper);

  if (scroll) {
    if (!state.userScrolledUp) {
      chatMessages.scrollTop = chatMessages.scrollHeight;
    } else {
      jumpLatestBtn.hidden = false;
    }
  }
}

function renderChatHistory(history) {
  chatMessages.replaceChildren();
  for (const entry of history || []) {
    appendChatEntry(entry, { scroll: false });
  }
  state.userScrolledUp = false;
  jumpLatestBtn.hidden = true;
  chatMessages.scrollTop = chatMessages.scrollHeight;
}

// --- Subtitles ---

async function loadSubtitleTrack(trackId) {
  if (isYouTubeActive()) {
    state.loadedSubId = null;
    subRenderer.disable();
    return;
  }
  if (!trackId) {
    state.loadedSubId = null;
    subRenderer.disable();
    subMenuBtn.classList.remove("is-active");
    return;
  }

  const track = state.subtitles.find((t) => t.id === trackId);
  if (!track) {
    state.loadedSubId = null;
    subRenderer.disable();
    subMenuBtn.classList.remove("is-active");
    return;
  }

  if (state.loadedSubId === track.id && subRenderer.enabled) {
    return;
  }

  try {
    const resp = await fetch(track.url, { credentials: "same-origin", cache: "no-store" });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const vttText = await resp.text();
    const cues = parseVtt(vttText);
    state.loadedSubId = track.id;
    subRenderer.setCues(cues);
    subRenderer.renderAt(getMediaCurrentTime());
    subMenuBtn.classList.add("is-active");
  } catch (err) {
    showToast(`Failed to load subtitle track: ${err.message}`);
  }
}

function renderSubtitleMenu() {
  subTrackList.replaceChildren();

  const offBtn = document.createElement("button");
  offBtn.type = "button";
  offBtn.className = "btn btn-ghost sub-track-btn";
  if (!state.subState.active_id) offBtn.classList.add("selected");
  const offLabel = document.createElement("span");
  offLabel.textContent = "Off";
  offBtn.appendChild(offLabel);
  offBtn.addEventListener("click", () => selectSubtitle(null));
  subTrackList.appendChild(offBtn);

  for (const track of state.subtitles) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "btn btn-ghost sub-track-btn";
    if (state.subState.active_id === track.id) btn.classList.add("selected");

    const lbl = document.createElement("span");
    lbl.textContent = track.label;
    btn.appendChild(lbl);

    const src = document.createElement("span");
    src.className = "mono muted-label";
    src.textContent = track.source.toUpperCase();
    btn.appendChild(src);

    btn.addEventListener("click", () => selectSubtitle(track.id));
    subTrackList.appendChild(btn);
  }

  const offset = Number(state.subState.offset_sec || 0);
  subOffsetInput.value = String(offset);
  subOffsetVal.textContent = `${offset >= 0 ? "+" : ""}${offset.toFixed(1)}s`;
  subRenderer.setOffset(offset);
  subRenderer.renderAt(getMediaCurrentTime());
  subMenuBtn.classList.toggle("is-active", Boolean(state.subState.active_id && state.loadedSubId));
}

function selectSubtitle(subId) {
  sendWs({
    type: "sub_select",
    id: subId,
    offset_sec: Number(state.subState.offset_sec || 0),
  });
}

function updateSubtitleOffset(nextOffset, { syncWs = true } = {}) {
  const clamped = Math.round(Math.max(-120, Math.min(120, nextOffset)) * 100) / 100;
  state.subState.offset_sec = clamped;
  subOffsetInput.value = String(clamped);
  subOffsetVal.textContent = `${clamped >= 0 ? "+" : ""}${clamped.toFixed(1)}s`;
  subRenderer.setOffset(clamped);
  subRenderer.renderAt(getMediaCurrentTime());

  if (syncWs) {
    clearTimeout(state.subOffsetDebounce);
    state.subOffsetDebounce = setTimeout(() => {
      sendWs({
        type: "sub_select",
        id: state.subState.active_id,
        offset_sec: clamped,
      });
    }, 150);
  }
}

async function uploadSubtitleFile(file) {
  if (!file || isYouTubeActive()) return;
  const lower = file.name.toLowerCase();
  if (!lower.endsWith(".srt") && !lower.endsWith(".vtt")) {
    showToast("Only .srt and .vtt subtitle files are supported.");
    return;
  }
  if (file.size > 5 * 1024 * 1024) {
    showToast("Subtitle file exceeds 5 MB limit.");
    return;
  }

  const formData = new FormData();
  formData.append("file", file);
  const uploadUrl = initialRoomToken
    ? `/api/subtitles?token=${encodeURIComponent(initialRoomToken)}`
    : "/api/subtitles";

  try {
    showToast(`Uploading ${file.name}…`, 4000);
    const resp = await fetch(uploadUrl, {
      method: "POST",
      body: formData,
      credentials: "same-origin",
    });
    const payload = await resp.json();
    if (!resp.ok) {
      throw new Error(payload.error || `Upload failed (${resp.status})`);
    }
    showToast(`Loaded subtitle: ${payload.label}`);
  } catch (err) {
    showToast(`Subtitle upload error: ${err.message}`);
  }
}

// --- Clock Sync & Playback Sync Engine ---

function expectedPosition(roomState) {
  let pos = Number(roomState.position || 0);
  if (roomState.playing) {
    const serverNow = Date.now() + state.clockOffsetMs;
    const elapsedSec = Math.max(0, (serverNow - Number(roomState.updated_at_ms || serverNow)) / 1000);
    pos += elapsedSec * Number(roomState.playback_rate || 1.0);
  }
  const dur = getMediaDuration();
  if (dur > 0) pos = Math.min(pos, dur);
  return Math.max(0, pos);
}

function startRemoteGuard(durationMs = 160) {
  state.isApplyingRemote = true;
  state.remoteCooldownUntil = performance.now() + Math.max(REMOTE_COOLDOWN_MS, durationMs);
}

function endRemoteGuardSoon(delayMs = 160) {
  setTimeout(() => {
    state.isApplyingRemote = false;
  }, delayMs);
}

function isRemoteGuarded() {
  return state.isApplyingRemote || performance.now() < state.remoteCooldownUntil;
}

function correctDrift(targetPos, forceSeek = false) {
  if (!Number.isFinite(targetPos) || !isMediaReady()) return;

  const currentPos = getMediaCurrentTime();
  const drift = targetPos - currentPos; // + means client behind, - means client ahead
  const absDrift = Math.abs(drift);
  const driftMs = Math.round(drift * 1000);
  driftReadout.textContent = `${driftMs >= 0 ? "+" : ""}${driftMs}ms`;

  if (isYouTubeActive()) {
    // YouTube IFrame API only supports discrete playbackRates; use seek-based sync with cooldown
    const sinceSeek = performance.now() - ytState.lastSeekAt;
    if (forceSeek || (absDrift > 1.5 && sinceSeek > 1800)) {
      startRemoteGuard(650);
      mediaSeek(targetPos);
      endRemoteGuardSoon(450);
    }
    return;
  }

  if (forceSeek || absDrift > 2.0) {
    startRemoteGuard();
    videoEl.currentTime = targetPos;
    videoEl.playbackRate = state.roomState.playback_rate || 1.0;
    state.isNudging = false;
    endRemoteGuardSoon();
    return;
  }

  if (absDrift >= 0.25) {
    videoEl.playbackRate = drift > 0 ? 1.04 : 0.96;
    state.isNudging = true;
  } else if (state.isNudging && absDrift <= 0.15) {
    videoEl.playbackRate = state.roomState.playback_rate || 1.0;
    state.isNudging = false;
  }
}

function scheduleYouTubeAutoplayCheck() {
  clearTimeout(ytState.autoplayTimer);
  ytState.autoplayTimer = setTimeout(() => {
    if (
      state.joined &&
      isYouTubeActive() &&
      state.roomState.playing &&
      ytState.ready &&
      ytState.playerState !== 1 &&
      ytState.playerState !== 3
    ) {
      autoplayBanner.hidden = false;
    }
  }, 1400);
}

async function applyServerState(nextState, { forceSeek = false } = {}) {
  if (!nextState) return;
  if (!forceSeek && !nextState.sync && Number(nextState.seq) < Number(state.roomState.seq)) {
    return;
  }

  state.roomState = { ...state.roomState, ...nextState };
  updateLockUi();

  const targetPos = expectedPosition(state.roomState);
  const ytMode = isYouTubeActive();
  startRemoteGuard(ytMode ? 650 : 160);

  try {
    if (state.roomState.playing) {
      const currentPos = getMediaCurrentTime();
      const diff = Math.abs(targetPos - currentPos);
      const paused = isMediaPaused();
      if (isMediaReady() && (forceSeek || diff > (ytMode ? 1.5 : 2.0) || (paused && diff > 0.35))) {
        mediaSeek(targetPos);
      }
      if (paused) {
        if (ytMode) {
          await mediaPlay();
          scheduleYouTubeAutoplayCheck();
        } else {
          try {
            await mediaPlay();
            autoplayBanner.hidden = true;
          } catch (_autoplayErr) {
            const wasHidden = autoplayBanner.hidden;
            autoplayBanner.hidden = false;
            if (wasHidden) {
              showToast("Browser blocked autoplay — tap Start Synced Playback.", 4000);
            }
          }
        }
      }
      correctDrift(targetPos, forceSeek);
    } else {
      clearTimeout(ytState.autoplayTimer);
      autoplayBanner.hidden = true;
      if (!isMediaPaused()) {
        mediaPause();
      }
      if (!ytMode) {
        videoEl.playbackRate = 1.0;
      }
      state.isNudging = false;
      driftReadout.textContent = "";
      if (isMediaReady() && (forceSeek || Math.abs(targetPos - getMediaCurrentTime()) > 0.35)) {
        mediaSeek(targetPos);
      }
    }
  } finally {
    endRemoteGuardSoon(ytMode ? 450 : 160);
    updatePlayIcon();
    updateTimeUi();
  }
}

// --- YouTube IFrame Player Controller ---

function ensureYouTubeApi() {
  if (window.YT && window.YT.Player) {
    return Promise.resolve(window.YT);
  }
  if (ytState.apiPromise) return ytState.apiPromise;

  ytState.apiPromise = new Promise((resolve, reject) => {
    const prevReady = window.onYouTubeIframeAPIReady;
    const timeout = setTimeout(() => {
      reject(new Error("Timed out loading YouTube player API."));
    }, 12000);

    window.onYouTubeIframeAPIReady = () => {
      clearTimeout(timeout);
      if (typeof prevReady === "function") prevReady();
      resolve(window.YT);
    };

    const existing = document.querySelector('script[src="https://www.youtube.com/iframe_api"]');
    if (!existing) {
      const tag = document.createElement("script");
      tag.src = "https://www.youtube.com/iframe_api";
      tag.async = true;
      tag.onerror = () => {
        clearTimeout(timeout);
        ytState.apiPromise = null;
        reject(new Error("Failed to load YouTube IFrame API (blocked by network/extension?)."));
      };
      document.head.appendChild(tag);
    }
  });
  return ytState.apiPromise;
}

function showYouTubeError(code) {
  let title = "YouTube Playback Error";
  let detail = "YouTube could not play this video in the embedded player.";
  if (code === 2) {
    detail = "Invalid YouTube video ID.";
  } else if (code === 5) {
    detail = "HTML5 player error inside YouTube embed. Try Reload Stream.";
  } else if (code === 100) {
    title = "Video Unavailable";
    detail = "This YouTube video was removed or set to private.";
  } else if (code === 101 || code === 150) {
    title = "Embedding Disabled";
    detail = "The video owner disabled playback on external websites.";
  }
  playbackErrorTitle.textContent = title;
  playbackErrorDetail.textContent = detail;
  errorRemuxBtn.hidden = true;
  errorNextQueueBtn.hidden = !(state.queue.length > 0 && canControlPlayback());
  playbackErrorBanner.hidden = false;
}

async function loadYouTubeVideo(info) {
  if (!info || !info.video_id) return;
  const videoId = info.video_id;
  playbackErrorBanner.hidden = true;
  autoplayBanner.hidden = true;

  let YT;
  try {
    YT = await ensureYouTubeApi();
  } catch (err) {
    playbackErrorTitle.textContent = "YouTube Player Unavailable";
    playbackErrorDetail.textContent = err.message;
    errorRemuxBtn.hidden = true;
    errorNextQueueBtn.hidden = true;
    playbackErrorBanner.hidden = false;
    return;
  }

  // Bail if room switched away from this video while API was loading
  if (!isYouTubeActive() || state.mediaInfo?.video_id !== videoId) return;

  const startAt = Math.floor(expectedPosition(state.roomState));
  ytState.currentVideoId = videoId;
  ytState.lastKnownTime = startAt;
  ytState.lastKnownAtMs = performance.now();
  ytState.lastSeekAt = performance.now();

  if (!ytState.player) {
    ytState.ready = false;
    ytState.player = new YT.Player("yt-player", {
      width: "100%",
      height: "100%",
      videoId,
      playerVars: {
        autoplay: state.roomState.playing ? 1 : 0,
        start: startAt,
        controls: 1,
        fs: 1,
        cc_load_policy: 0,
        disablekb: 0,
        modestbranding: 1,
        rel: 0,
        iv_load_policy: 3,
        playsinline: 1,
        origin: window.location.origin,
      },
      events: {
        onReady: () => {
          ytState.ready = true;
          ytState.player.setVolume(Math.round(ytState.desiredVolume * 100));
          if (ytState.desiredMuted) ytState.player.mute();
          else ytState.player.unMute();
          updateMuteIcon();
          if (isYouTubeActive()) {
            applyServerState(state.roomState, { forceSeek: true });
          }
        },
        onStateChange: (ev) => {
          if (!isYouTubeActive()) return;
          ytState.playerState = ev.data;
          const YTState = YT.PlayerState;
          const curTime = getMediaCurrentTime();

          if (ev.data === YTState.PLAYING) {
            clearTimeout(ytState.autoplayTimer);
            autoplayBanner.hidden = true;
            playbackErrorBanner.hidden = true;
            reportBuffering(false);
            updatePlayIcon();
            wakeControls();
            updateTimeUi();

            const actualDur = Number(ytState.player?.getDuration?.() || 0);
            const curVid = state.mediaInfo?.video_id;
            if (
              actualDur > 0 &&
              curVid &&
              ytState.lastReportedDurVid !== curVid &&
              Math.abs((state.mediaInfo?.duration || 0) - actualDur) >= 1.0
            ) {
              ytState.lastReportedDurVid = curVid;
              state.mediaInfo.duration = actualDur;
              sendWs({ type: "media_duration", video_id: curVid, duration: actualDur });
            }

            if (!isRemoteGuarded() && !state.roomState.playing) {
              if (canControlPlayback()) {
                sendControl("play", curTime);
              } else {
                showToast("Controls are locked to the host.");
                applyServerState(state.roomState, { forceSeek: true });
              }
            }
            ytState.lastKnownTime = curTime;
            ytState.lastKnownAtMs = performance.now();
          } else if (ev.data === YTState.PAUSED) {
            updatePlayIcon();
            wakeControls();
            reportBuffering(false);
            if (!isRemoteGuarded() && state.roomState.playing) {
              if (canControlPlayback()) {
                sendControl("pause", curTime);
              } else {
                showToast("Controls are locked to the host.");
                applyServerState(state.roomState, { forceSeek: true });
              }
            }
            ytState.lastKnownTime = curTime;
            ytState.lastKnownAtMs = performance.now();
          } else if (ev.data === YTState.BUFFERING) {
            if (state.roomState.playing) {
              reportBuffering(true);
            }
          } else if (ev.data === YTState.ENDED) {
            reportBuffering(false);
            updatePlayIcon();
            if (state.queue.length > 0 && canControlPlayback() && state.mediaInfo?.video_id) {
              sendWs({ type: "queue_advance", video_id: state.mediaInfo.video_id });
            }
          }
        },
        onError: (ev) => {
          if (!isYouTubeActive()) return;
          reportBuffering(false);
          showYouTubeError(Number(ev.data));
        },
      },
    });
    return;
  }

  if (ytState.ready) {
    startRemoteGuard(700);
    if (state.roomState.playing) {
      ytState.player.loadVideoById({ videoId, startSeconds: startAt });
      scheduleYouTubeAutoplayCheck();
    } else {
      ytState.player.cueVideoById({ videoId, startSeconds: startAt });
    }
    endRemoteGuardSoon(500);
  }
}

function detectYouTubeNativeSeek() {
  if (!state.joined || !isYouTubeActive() || !ytState.ready) return;
  if (ytState.currentVideoId !== state.mediaInfo?.video_id) return;
  if (ytState.playerState === -1 || ytState.playerState === 5) return;

  const now = performance.now();
  const cur = getMediaCurrentTime();
  if (isRemoteGuarded() || (now - ytState.lastSeekAt) < 1800) {
    ytState.lastKnownTime = cur;
    ytState.lastKnownAtMs = now;
    return;
  }

  const elapsed = Math.max(0, (now - ytState.lastKnownAtMs) / 1000);
  const predicted =
    ytState.playerState === 1
      ? ytState.lastKnownTime + elapsed * Number(state.roomState.playback_rate || 1.0)
      : ytState.lastKnownTime;

  if (Math.abs(cur - predicted) > 2.0) {
    ytState.lastKnownTime = cur;
    ytState.lastKnownAtMs = now;
    if (canControlPlayback()) {
      ytState.lastSeekAt = now;
      startRemoteGuard(800);
      sendControl("seek", cur);
      endRemoteGuardSoon(500);
    } else {
      showToast("Controls are locked to the host.");
      applyServerState(state.roomState, { forceSeek: true });
    }
    return;
  }

  ytState.lastKnownTime = cur;
  ytState.lastKnownAtMs = now;
}

let sourceGeneration = 0;
let peerTimer;
let movieTransport = "";
let httpMovieUrl;
const moviePeer = moviePeers(sendWs, useHttpMovie);

function useHttpMovie() {
  if (!httpMovieUrl || movieTransport === "HTTP") return;
  ++sourceGeneration;
  clearTimeout(peerTimer);
  movieTransport = "HTTP";
  moviePeer.stop();
  startRemoteGuard();
  videoEl.src = httpMovieUrl;
  endRemoteGuardSoon();
}

function activateMediaSource(info, { cacheBust = false } = {}) {
  const generation = ++sourceGeneration;
  clearTimeout(peerTimer);
  httpMovieUrl = null;
  movieTransport = "";
  moviePeer.stop();
  playbackErrorBanner.hidden = true;
  autoplayBanner.hidden = true;
  clearTimeout(ytState.autoplayTimer);
  controlsBar.hidden = Boolean(info && info.source_type === "youtube");

  if (!info) {
    startRemoteGuard();
    videoEl.pause();
    videoEl.removeAttribute("src");
    videoEl.load();
    videoEl.hidden = false;
    ytPlayerWrap.hidden = true;
    ytState.currentVideoId = null;
    endRemoteGuardSoon();
    return;
  }

  if (info.source_type === "youtube") {
    state.dragDepth = 0;
    dropOverlay.hidden = true;
    startRemoteGuard();
    videoEl.pause();
    videoEl.removeAttribute("src");
    videoEl.load();
    videoEl.hidden = true;
    ytPlayerWrap.hidden = false;
    endRemoteGuardSoon();
    loadYouTubeVideo(info);
    return;
  }

  // Local media file
  if (ytState.ready && ytState.player?.stopVideo) {
    startRemoteGuard();
    ytState.player.stopVideo();
  }
  ytState.currentVideoId = null;
  ytState.playerState = -1;
  ytPlayerWrap.hidden = true;
  videoEl.hidden = false;

  const bust = cacheBust ? `&v=${Date.now()}` : "";
  const vUrl = initialRoomToken
    ? `/api/video?token=${encodeURIComponent(initialRoomToken)}${bust}`
    : `/api/video${cacheBust ? `?v=${Date.now()}` : ""}`;
  startRemoteGuard();
  httpMovieUrl = vUrl;
  const host = state.users.find(user => user.is_host);
  if (!state.isHost && host && window.RTCPeerConnection && navigator.serviceWorker && crypto.randomUUID) {
    movieTransport = "Connecting WebRTC";
    videoEl.removeAttribute("src");
    videoEl.load();
    peerTimer = setTimeout(useHttpMovie, 5000);
    moviePeer.open(host.client_id, info).then(url => {
      if (generation !== sourceGeneration) return;
      clearTimeout(peerTimer);
      movieTransport = "Direct WebRTC";
      startRemoteGuard();
      videoEl.src = url;
      endRemoteGuardSoon();
    }).catch(() => {
      if (generation === sourceGeneration) useHttpMovie();
    });
  } else {
    useHttpMovie();
  }
  endRemoteGuardSoon();
}

function sendControl(action, position) {
  if (!state.joined) return;
  if (!canControlPlayback()) {
    showToast("Controls are locked to the host.");
    return;
  }
  sendWs({
    type: "control",
    action,
    position: Math.max(0, Number(position)),
    seq: state.roomState.seq,
  });
}

function runClockSync() {
  if (!state.ws || state.ws.readyState !== WebSocket.OPEN) return;
  state.pingBatch = [];
  for (let i = 0; i < 3; i += 1) {
    setTimeout(() => {
      if (state.ws && state.ws.readyState === WebSocket.OPEN) {
        sendWs({ type: "ping", t0: Date.now() });
      }
    }, i * 120);
  }
}

function handlePong(msg) {
  const t0 = Number(msg.t0);
  const serverMs = Number(msg.server_ms);
  const t1 = Date.now();
  if (!Number.isFinite(t0) || !Number.isFinite(serverMs)) return;

  const rtt = Math.max(0, t1 - t0);
  const offset = serverMs - (t0 + t1) / 2;
  state.pingBatch.push({ rtt, offset });

  if (state.pingBatch.length >= 1) {
    const best = state.pingBatch.reduce((a, b) => (b.rtt < a.rtt ? b : a));
    state.rttMs = best.rtt;
    state.clockOffsetMs = best.offset;
    rttReadout.textContent = `${Math.round(best.rtt)} ms`;
  }
}

// --- WebSocket Connection & Reconnect ---

function buildWsUrl(nameTokenOverride = null) {
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  const params = new URLSearchParams();
  if (initialRoomToken) params.set("token", initialRoomToken);
  if (initialHostToken) params.set("host", initialHostToken);
  if (nameTokenOverride) params.set("name", nameTokenOverride);
  const qs = params.toString();
  return `${proto}//${window.location.host}/ws${qs ? `?${qs}` : ""}`;
}

function sendWs(payload) {
  if (state.ws && state.ws.readyState === WebSocket.OPEN) {
    state.ws.send(JSON.stringify(payload));
  }
}

function connectWebSocket(displayName) {
  clearTimeout(state.reconnectTimer);
  if (state.ws) {
    state.intentionalClose = true;
    state.ws.close();
  }

  setConnectionStatus("connecting");
  state.intentionalClose = false;

  const ws = new WebSocket(buildWsUrl());
  state.ws = ws;

  ws.addEventListener("open", () => {
    state.reconnectAttempt = 0;
    setConnectionStatus("online");
    ws.send(JSON.stringify({ type: "hello", name: displayName }));
  });

  ws.addEventListener("message", async (ev) => {
    let msg;
    try {
      msg = JSON.parse(ev.data);
    } catch {
      return;
    }

    if (ws !== state.ws) return;
    switch (msg.type) {
      case "movie_signal":
        moviePeer.handle(msg, state.isHost);
        break;
      case "welcome": {
        state.joined = true;
        state.clientId = msg.client_id;
        state.selfName = msg.name;
        state.isHost = Boolean(msg.is_host);
        if (msg.invite_token) state.inviteToken = msg.invite_token;
        checkUpdatesBtn.hidden = !state.isHost;
        hostConsoleBtn.hidden = !state.isHost;
        quitServerBtn.hidden = !state.isHost;
        if (state.isHost) {
          checkForUpdates(false);
          refreshHostStatusAndTunnel();
        } else {
          applyUpdateStatus(null);
          state.tunnelGuestUrl = null;
          state.tunnelStarting = false;
          state.tunnelError = null;
          state.lanGuestUrl = null;
          updateInviteButtonUi();
        }

        localStorage.setItem(STORAGE_NAME_KEY, msg.name);
        selfNameDisplay.textContent = msg.name;
        joinGate.hidden = true;
        joinError.hidden = true;
        joinSubmitBtn.disabled = false;
        if (window.innerWidth <= 860) {
          chatSidebar.classList.add("collapsed");
        }

        state.queue = Array.isArray(msg.queue) ? msg.queue : [];
        updateMediaInfoUi(msg.media_info);
        renderQueue();
        renderUsers(msg.users);
        renderChatHistory(msg.chat_history);

        state.subtitles = msg.subtitles || [];
        state.subState = msg.sub_state || { active_id: null, offset_sec: 0 };
        renderSubtitleMenu();
        activateMediaSource(msg.media_info);
        await loadSubtitleTrack(state.subState.active_id);

        await applyServerState(msg.state, { forceSeek: true });
        runClockSync();
        startIntervals();
        break;
      }

      case "pong":
        handlePong(msg);
        break;

      case "keepalive":
        break;

      case "state":
        await applyServerState(msg, { forceSeek: false });
        break;

      case "users":
        renderUsers(msg.users);
        break;

      case "buffering":
        renderUsers(msg.users);
        break;

      case "chat":
        if (msg.message) {
          appendChatEntry(msg.message);
          if (
            msg.message.type === "chat" &&
            msg.message.client_id !== state.clientId &&
            chatSidebar.classList.contains("collapsed")
          ) {
            state.unreadCount += 1;
            chatUnread.textContent = String(state.unreadCount);
            chatUnread.hidden = false;
          }
        }
        break;

      case "subtitles_updated":
        state.subtitles = msg.subtitles || [];
        state.subState = msg.sub_state || { active_id: null, offset_sec: 0 };
        renderSubtitleMenu();
        await loadSubtitleTrack(state.subState.active_id);
        break;

      case "media_updated": {
        updateMediaInfoUi(msg.media_info);
        ytState.lastReportedDurVid = null;
        activateMediaSource(msg.media_info, { cacheBust: true });
        if (msg.media_info?.source_type !== "youtube") {
          videoEl.addEventListener(
            "loadedmetadata",
            () => {
              applyServerState(state.roomState, { forceSeek: true });
            },
            { once: true }
          );
        }
        break;
      }

      case "queue_updated": {
        state.queue = Array.isArray(msg.queue) ? msg.queue : [];
        renderQueue();
        if (state.mediaInfo?.source_type === "youtube") {
          errorNextQueueBtn.hidden = !(state.queue.length > 0 && canControlPlayback());
        }
        break;
      }

      case "media_duration": {
        if (
          state.mediaInfo?.source_type === "youtube" &&
          state.mediaInfo.video_id === msg.video_id &&
          Number(msg.duration) > 0
        ) {
          state.mediaInfo.duration = Number(msg.duration);
          updateMediaInfoUi(state.mediaInfo);
          updateTimeUi();
        }
        break;
      }

      case "remux_progress": {
        if (msg.active) {
          remuxProgressOverlay.hidden = false;
          const pct = Math.max(0, Math.min(100, Number(msg.pct || 0)));
          remuxProgressFill.style.width = `${pct}%`;
          remuxProgressLabel.textContent = msg.filename
            ? `Preparing ${msg.filename} (stream-copy): ${pct}%`
            : `Preparing stream: ${pct}%`;
        } else {
          remuxProgressOverlay.hidden = true;
        }
        break;
      }

      case "server_shutdown": {
        state.intentionalClose = true;
        if (state.reconnectTimer) {
          clearTimeout(state.reconnectTimer);
          state.reconnectTimer = null;
        }
        clearInterval(state.consolePollTimer);
        state.consolePollTimer = null;
        stopIntervals();
        setConnectionStatus("offline");
        mediaPause();
        quitServerBtn.disabled = true;
        tunnelToggleBtn.disabled = true;
        showToast(msg.message || "WatchRoomy server stopped. You can close this tab.", 60000);
        break;
      }

      case "error":
        if (!state.joined || msg.code === "invalid_name") {
          if (!state.joined) {
            joinError.textContent = msg.message || "Invalid display name.";
            joinError.hidden = false;
            joinSubmitBtn.disabled = false;
          } else {
            renameError.textContent = msg.message || "Invalid display name.";
            renameError.hidden = false;
          }
        } else {
          showToast(msg.message || "Action rejected.");
        }
        break;
    }
  });

  ws.addEventListener("close", () => {
    if (ws !== state.ws) return;
    moviePeer.prune([]);
    stopIntervals();
    setConnectionStatus("offline");
    if (state.intentionalClose) {
      return;
    }
    if (!state.joined) {
      joinSubmitBtn.disabled = false;
      joinError.textContent = "Could not connect to the room yet. Check the link/connection and tap Enter Room again.";
      joinError.hidden = false;
      return;
    }
    const delay = Math.min(10000, 1000 * 2 ** state.reconnectAttempt);
    state.reconnectAttempt += 1;
    showToast(`Connection lost. Reconnecting in ${(delay / 1000).toFixed(0)}s…`, delay);
    state.reconnectTimer = setTimeout(() => {
      connectWebSocket(state.selfName || joinNameInput.value);
    }, delay);
  });
}

function startIntervals() {
  stopIntervals();
  state.pingIntervalId = setInterval(runClockSync, 30000);
  state.driftIntervalId = setInterval(() => {
    if (state.joined && state.roomState.playing && !isMediaPaused()) {
      correctDrift(expectedPosition(state.roomState), false);
    }
  }, 1000);
  state.ytUiTimerId = setInterval(() => {
    if (state.joined && isYouTubeActive() && ytState.ready) {
      detectYouTubeNativeSeek();
      updateTimeUi();
    }
  }, 250);
}

function stopIntervals() {
  clearInterval(state.pingIntervalId);
  clearInterval(state.driftIntervalId);
  clearInterval(state.ytUiTimerId);
  state.pingIntervalId = null;
  state.driftIntervalId = null;
  state.ytUiTimerId = null;
}

// --- Video & Control Bar ---

function updatePlayIcon() {
  setButtonIcon(playBtn, isMediaPaused() ? "play" : "pause", 18);
}

function updateMuteIcon() {
  const muted = isMediaMuted();
  setButtonIcon(muteBtn, muted ? "volumeMute" : "volumeHigh", 18);
}

function updateTimeUi() {
  const dur = getMediaDuration();
  const cur = getMediaCurrentTime();
  timecodeEl.textContent = `${formatTime(cur)} / ${formatTime(dur)}`;

  if (!state.isScrubbing && dur > 0) {
    const pct = Math.max(0, Math.min(100, (cur / dur) * 100));
    scrubProgress.style.width = `${pct}%`;
    scrubThumb.style.left = `${pct}%`;
    scrubBar.setAttribute("aria-valuenow", String(Math.round(pct)));
  } else if (!state.isScrubbing && dur <= 0) {
    scrubProgress.style.width = "0%";
    scrubThumb.style.left = "0%";
  }

  if (isYouTubeActive()) {
    const frac = ytState.ready && ytState.player?.getVideoLoadedFraction
      ? Math.max(0, Math.min(1, Number(ytState.player.getVideoLoadedFraction()) || 0))
      : 0;
    scrubBuffered.style.width = `${frac * 100}%`;
  } else if (dur > 0 && videoEl.buffered.length > 0) {
    const bufEnd = videoEl.buffered.end(videoEl.buffered.length - 1);
    scrubBuffered.style.width = `${Math.min(100, (bufEnd / dur) * 100)}%`;
  } else {
    scrubBuffered.style.width = "0%";
  }
}

function togglePlayPause() {
  if (!state.mediaInfo) return;
  if (!canControlPlayback()) {
    showToast("Controls are locked to the host.");
    return;
  }
  if (isMediaPaused()) {
    sendControl("play", getMediaCurrentTime());
  } else {
    sendControl("pause", getMediaCurrentTime());
  }
}

function seekBy(deltaSec) {
  if (!state.mediaInfo) return;
  if (!canControlPlayback()) {
    showToast("Controls are locked to the host.");
    return;
  }
  const dur = getMediaDuration();
  const cur = getMediaCurrentTime();
  const target = Math.max(0, dur > 0 ? Math.min(dur, cur + deltaSec) : cur + deltaSec);
  sendControl("seek", target);
}

function reportBuffering(isBuffering) {
  if (!state.joined || state.localBufferingSent === isBuffering) return;
  state.localBufferingSent = isBuffering;
  sendWs({ type: "buffering", is_buffering: isBuffering });
}

function wakeControls() {
  playerShell.classList.remove("controls-hidden");
  clearTimeout(state.idleTimer);
  if (isYouTubeActive()) return;
  if (!isMediaPaused() && subMenu.hidden) {
    state.idleTimer = setTimeout(() => {
      playerShell.classList.add("controls-hidden");
    }, CONTROL_IDLE_MS);
  }
}

// Subtitle animation loop for crisp cue transitions
function tickSubtitles() {
  if (subRenderer.enabled) {
    subRenderer.renderAt(getMediaCurrentTime());
  }
  requestAnimationFrame(tickSubtitles);
}
requestAnimationFrame(tickSubtitles);

// Video events (strictly guarded against echoing remote updates!)
videoEl.addEventListener("loadedmetadata", () => {
  updateTimeUi();
  if (state.joined) {
    applyServerState(state.roomState, { forceSeek: true });
  }
});

videoEl.addEventListener("timeupdate", updateTimeUi);
videoEl.addEventListener("progress", updateTimeUi);

videoEl.addEventListener("play", () => {
  updatePlayIcon();
  wakeControls();
  if (!isRemoteGuarded()) {
    sendControl("play", videoEl.currentTime);
  }
});

videoEl.addEventListener("pause", () => {
  updatePlayIcon();
  wakeControls();
  reportBuffering(false);
  if (!isRemoteGuarded()) {
    sendControl("pause", videoEl.currentTime);
  }
});

videoEl.addEventListener("seeked", () => {
  updateTimeUi();
  subRenderer.renderAt(videoEl.currentTime);
  reportBuffering(false);
});

videoEl.addEventListener("waiting", () => {
  if (state.roomState.playing) {
    reportBuffering(true);
  }
});

function reloadVideoStream() {
  playbackErrorBanner.hidden = true;
  if (isYouTubeActive()) {
    if (state.mediaInfo) {
      loadYouTubeVideo(state.mediaInfo);
    }
    return;
  }
  activateMediaSource(state.mediaInfo, {cacheBust: true});
}

async function triggerHostRemux(btnEl = remuxBtn) {
  if (!state.isHost) return;
  btnEl.disabled = true;
  btnEl.textContent = "Remuxing (stream-copy)…";
  const url = initialRoomToken
    ? `/api/remux?token=${encodeURIComponent(initialRoomToken)}${initialHostToken ? `&host=${encodeURIComponent(initialHostToken)}` : ""}`
    : "/api/remux";
  const bodyPayload = remuxAudioRow.hidden
    ? null
    : JSON.stringify({ audio_index: parseInt(remuxAudioSelect.value || "0", 10) });

  try {
    const resp = await fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: bodyPayload ? { "Content-Type": "application/json" } : {},
      body: bodyPayload,
    });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.error || "Remux failed");
    showToast("Stream-copy MP4 remux complete.");
    mediaPopover.hidden = true;
    playbackErrorBanner.hidden = true;
  } catch (err) {
    showToast(`Remux failed: ${err.message}`, 4000);
    btnEl.disabled = false;
    btnEl.textContent = "Stream-Copy Remux to MP4";
  }
}

videoEl.addEventListener("playing", () => {
  autoplayBanner.hidden = true;
  playbackErrorBanner.hidden = true;
  reportBuffering(false);
  updatePlayIcon();
});

videoEl.addEventListener("error", () => {
  if (isYouTubeActive() || !videoEl.getAttribute("src")) return;
  if (movieTransport === "Direct WebRTC") {
    useHttpMovie();
    return;
  }
  const errCode = videoEl.error?.code;
  const info = state.mediaInfo;
  let title = "Video Playback Error";
  let detail = "The browser failed to decode or load this media stream.";

  const mediaErr = window.MediaError;
  if (errCode === (mediaErr?.MEDIA_ERR_SRC_NOT_SUPPORTED ?? 4) || errCode === (mediaErr?.MEDIA_ERR_DECODE ?? 3)) {
    if (info && info.container.startsWith("MKV")) {
      title = "Unsupported MKV Container";
      detail = "This browser cannot play MKV directly. Host should run --remux or click Stream-Copy Remux to MP4.";
    } else if (info && ["hevc", "h265", "av1"].includes(info.video_codec)) {
      title = `Unsupported Video Codec (${info.video_codec.toUpperCase()})`;
      detail = `This browser/OS cannot hardware-decode ${info.video_codec.toUpperCase()}. Try Chrome/Chromium with hardware decode enabled, or an H.264 release.`;
    } else {
      detail = "Codec or container is unsupported by this browser. Host can try Stream-Copy Remux to MP4, or try Chromium.";
    }
  } else if (errCode === (mediaErr?.MEDIA_ERR_NETWORK ?? 2)) {
    title = "Stream Network Interrupted";
    detail = "The video Range stream dropped or timed out. Click Reload Stream or check your connection/tunnel.";
  }

  playbackErrorTitle.textContent = title;
  playbackErrorDetail.textContent = detail;
  errorRemuxBtn.hidden = !(state.isHost && info && info.needs_remux && !info.is_remuxed);
  playbackErrorBanner.hidden = false;
});

autoplayStartBtn.addEventListener("click", async () => {
  autoplayBanner.hidden = true;
  if (isYouTubeActive() && ytState.ready && ytState.player) {
    ytState.player.playVideo();
  }
  await applyServerState(state.roomState, { forceSeek: true });
});

autoplayMutedBtn.addEventListener("click", async () => {
  setMediaMuted(true);
  updateMuteIcon();
  autoplayBanner.hidden = true;
  if (isYouTubeActive() && ytState.ready && ytState.player) {
    ytState.player.playVideo();
  }
  await applyServerState(state.roomState, { forceSeek: true });
});

errorReloadBtn.addEventListener("click", reloadVideoStream);
errorRemuxBtn.addEventListener("click", () => triggerHostRemux(errorRemuxBtn));
errorNextQueueBtn.addEventListener("click", () => {
  if (state.queue.length > 0 && state.mediaInfo?.video_id) {
    sendWs({ type: "queue_advance", video_id: state.mediaInfo.video_id });
  }
});
reloadStreamBtn.addEventListener("click", () => {
  closeAllPopovers();
  reloadVideoStream();
});

quitServerBtn.addEventListener("click", async () => {
  if (!state.isHost) return;
  if (!window.confirm("Stop the WatchRoomy server and close the room for all viewers?")) {
    return;
  }
  quitServerBtn.disabled = true;
  state.intentionalClose = true;
  if (state.reconnectTimer) {
    clearTimeout(state.reconnectTimer);
    state.reconnectTimer = null;
  }
  try {
    const res = await fetch(`/api/host/shutdown${hostAuthQuery()}`, {
      method: "POST",
      credentials: "same-origin",
    });
    if (!res.ok) {
      throw new Error(`HTTP ${res.status}`);
    }
    stopIntervals();
    setConnectionStatus("offline");
    mediaPause();
    showToast("WatchRoomy server stopped. You can close this tab.", 60000);
  } catch (err) {
    state.intentionalClose = false;
    quitServerBtn.disabled = false;
    showToast(`Could not stop server: ${err.message || "unknown error"}`);
  }
});

checkUpdatesBtn.addEventListener("click", async () => {
  if (!state.isHost) return;
  checkUpdatesBtn.disabled = true;
  checkUpdatesLabel.textContent = "Checking...";
  const data = await checkForUpdates(true);
  if (data && data.update_available && data.latest_version) {
    checkUpdatesLabel.textContent = `Update v${data.latest_version} available`;
  } else if (data && data.checked) {
    checkUpdatesLabel.textContent = `Up to date (v${data.current_version})`;
  } else {
    checkUpdatesLabel.textContent = "Check failed — try again";
  }
  checkUpdatesBtn.disabled = false;
  setTimeout(() => {
    checkUpdatesLabel.textContent = "Check for Updates";
  }, 4000);
});

videoEl.addEventListener("canplay", () => {
  reportBuffering(false);
});

videoEl.addEventListener("click", (e) => {
  if (e.target !== videoEl) return;
  if (state.lastPointerType === "touch" && playerShell.classList.contains("controls-hidden")) {
    wakeControls();
    return;
  }
  togglePlayPause();
});

videoEl.addEventListener("dblclick", () => {
  toggleFullscreen();
});

// Control bar buttons
playBtn.addEventListener("click", togglePlayPause);
back10Btn.addEventListener("click", () => seekBy(-10));
fwd10Btn.addEventListener("click", () => seekBy(10));

muteBtn.addEventListener("click", () => {
  setMediaMuted(!isMediaMuted());
  updateMuteIcon();
});

volumeSlider.addEventListener("input", () => {
  setMediaVolume(Number(volumeSlider.value));
  updateMuteIcon();
});

// Scrub bar interaction
function scrubPositionFromEvent(clientX) {
  const rect = scrubBar.getBoundingClientRect();
  const ratio = Math.max(0, Math.min(1, (clientX - rect.left) / Math.max(1, rect.width)));
  const dur = getMediaDuration();
  return { ratio, seconds: ratio * dur };
}

scrubBar.addEventListener("mousemove", (e) => {
  const { ratio, seconds } = scrubPositionFromEvent(e.clientX);
  scrubTooltip.textContent = formatTime(seconds);
  scrubTooltip.style.left = `${ratio * 100}%`;
  scrubTooltip.hidden = false;
});

scrubBar.addEventListener("mouseleave", () => {
  if (!state.isScrubbing) scrubTooltip.hidden = true;
});

scrubBar.addEventListener("pointerdown", (e) => {
  if (!canControlPlayback()) {
    showToast("Controls are locked to the host.");
    return;
  }
  state.isScrubbing = true;
  scrubBar.setPointerCapture(e.pointerId);
  const updatePreview = (clientX) => {
    const { ratio, seconds } = scrubPositionFromEvent(clientX);
    scrubProgress.style.width = `${ratio * 100}%`;
    scrubThumb.style.left = `${ratio * 100}%`;
    scrubTooltip.textContent = formatTime(seconds);
    scrubTooltip.style.left = `${ratio * 100}%`;
    scrubTooltip.hidden = false;
    return seconds;
  };
  updatePreview(e.clientX);

  const finishScrub = (ev, commitSeek) => {
    scrubBar.removeEventListener("pointermove", onMove);
    scrubBar.removeEventListener("pointerup", onUp);
    scrubBar.removeEventListener("pointercancel", onCancel);
    state.isScrubbing = false;
    scrubTooltip.hidden = true;
    if (commitSeek) {
      const targetSec = updatePreview(ev.clientX);
      sendControl("seek", targetSec);
    } else {
      updateTimeUi();
    }
  };
  const onMove = (ev) => updatePreview(ev.clientX);
  const onUp = (ev) => finishScrub(ev, true);
  const onCancel = (ev) => finishScrub(ev, false);
  scrubBar.addEventListener("pointermove", onMove);
  scrubBar.addEventListener("pointerup", onUp);
  scrubBar.addEventListener("pointercancel", onCancel);
});

// Fullscreen on outer #app-shell (keeps subtitles + chat sidebar accessible, with iOS Safari fallback)
function toggleFullscreen() {
  if (!document.fullscreenElement) {
    if (typeof appShell.requestFullscreen === "function") {
      appShell.requestFullscreen().catch(() => {
        if (!isYouTubeActive() && typeof videoEl.webkitEnterFullscreen === "function") {
          videoEl.webkitEnterFullscreen();
        }
      });
    } else if (!isYouTubeActive() && typeof videoEl.webkitEnterFullscreen === "function") {
      videoEl.webkitEnterFullscreen();
    }
  } else if (typeof document.exitFullscreen === "function") {
    document.exitFullscreen().catch(() => {});
  }
}

fullscreenBtn.addEventListener("click", toggleFullscreen);

document.addEventListener("fullscreenchange", () => {
  const inFs = Boolean(document.fullscreenElement);
  setButtonIcon(fullscreenBtn, inFs ? "exitFullscreen" : "fullscreen", 18);
});

// Idle mouse / touch hiding on player
playerShell.addEventListener("pointerdown", (e) => {
  state.lastPointerType = e.pointerType || "mouse";
  if (e.pointerType === "touch") {
    wakeControls();
  }
});
playerShell.addEventListener("mousemove", (e) => {
  state.lastPointerType = e.pointerType || "mouse";
  wakeControls();
});
playerShell.addEventListener("mouseenter", wakeControls);

// Drag & Drop Subtitles on playerShell (local movies only)
playerShell.addEventListener("dragenter", (e) => {
  if (isYouTubeActive() || !state.mediaInfo) return;
  e.preventDefault();
  state.dragDepth += 1;
  dropOverlay.hidden = false;
});
playerShell.addEventListener("dragover", (e) => {
  if (isYouTubeActive() || !state.mediaInfo) return;
  e.preventDefault();
});
playerShell.addEventListener("dragleave", (e) => {
  if (isYouTubeActive() || !state.mediaInfo) {
    state.dragDepth = 0;
    dropOverlay.hidden = true;
    return;
  }
  e.preventDefault();
  state.dragDepth = Math.max(0, state.dragDepth - 1);
  if (state.dragDepth === 0) dropOverlay.hidden = true;
});
playerShell.addEventListener("drop", (e) => {
  if (isYouTubeActive() || !state.mediaInfo) {
    state.dragDepth = 0;
    dropOverlay.hidden = true;
    return;
  }
  e.preventDefault();
  state.dragDepth = 0;
  dropOverlay.hidden = true;
  const file = e.dataTransfer?.files?.[0];
  if (file) uploadSubtitleFile(file);
});

// Top bar actions & Popovers
function closeAllPopovers(except = null) {
  if (except !== mediaPopover) mediaPopover.hidden = true;
  if (except !== usersDropdown) {
    usersDropdown.hidden = true;
    usersPill.setAttribute("aria-expanded", "false");
  }
  if (except !== statusGuidePopover) {
    statusGuidePopover.hidden = true;
    statusGuideBtn.setAttribute("aria-expanded", "false");
  }
  if (except !== subMenu) {
    subMenu.hidden = true;
    subMenuBtn.setAttribute("aria-expanded", "false");
  }
}

mediaPill.addEventListener("click", (e) => {
  e.stopPropagation();
  const nextHidden = !mediaPopover.hidden;
  closeAllPopovers(mediaPopover);
  mediaPopover.hidden = nextHidden;
});

usersPill.addEventListener("click", (e) => {
  e.stopPropagation();
  const nextHidden = !usersDropdown.hidden;
  closeAllPopovers(usersDropdown);
  usersDropdown.hidden = nextHidden;
  usersPill.setAttribute("aria-expanded", String(!nextHidden));
});

statusGuideBtn.addEventListener("click", (e) => {
  e.stopPropagation();
  const nextHidden = !statusGuidePopover.hidden;
  closeAllPopovers(statusGuidePopover);
  if (!nextHidden) renderStatusCheck();
  statusGuidePopover.hidden = nextHidden;
  statusGuideBtn.setAttribute("aria-expanded", String(!nextHidden));
});

subMenuBtn.addEventListener("click", (e) => {
  e.stopPropagation();
  const nextHidden = !subMenu.hidden;
  closeAllPopovers(subMenu);
  subMenu.hidden = nextHidden;
  subMenuBtn.setAttribute("aria-expanded", String(!nextHidden));
  wakeControls();
});

[mediaPopover, usersDropdown, statusGuidePopover, subMenu].forEach((el) => {
  el.addEventListener("click", (e) => e.stopPropagation());
});

document.addEventListener("click", () => closeAllPopovers());

hostLockBtn.addEventListener("click", () => {
  if (!state.isHost) return;
  sendWs({ type: "host_lock", locked: !state.roomState.host_locked });
});

resyncBtn.addEventListener("click", () => {
  runClockSync();
  applyServerState(state.roomState, { forceSeek: true });
  showToast("Resynced to room clock.");
});

function isLoopbackHostname(hostname) {
  const h = (hostname || "").toLowerCase();
  return h === "127.0.0.1" || h === "localhost" || h === "::1" || h === "[::1]";
}

async function copyTextToClipboard(text) {
  if (!text) return false;
  if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // Fall back to execCommand below (needed on plain HTTP LAN / strict mobile browsers)
    }
  }
  try {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.top = "-9999px";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    ta.setSelectionRange(0, text.length);
    const ok = document.execCommand("copy");
    ta.remove();
    return Boolean(ok);
  } catch {
    return false;
  }
}

function updateInviteButtonUi() {
  if (state.inviteWaitInFlight) return;
  copyInviteBtn.classList.toggle("is-tunnel-live", Boolean(state.isHost && state.tunnelGuestUrl));
  copyInviteBtn.classList.toggle("is-tunnel-starting", Boolean(state.isHost && !state.tunnelGuestUrl && state.tunnelStarting));

  if (!state.isHost) {
    copyInviteBtn.title = "Copy room invite link";
    return;
  }
  if (state.tunnelGuestUrl) {
    copyInviteBtn.title = "Copy public invite link (works anywhere, phones & laptops)";
  } else if (state.tunnelStarting) {
    copyInviteBtn.title = "Starting public invite link…";
  } else {
    copyInviteBtn.title = "Click to start & copy public invite link (works anywhere)";
  }
}

function applyHostUrls(urls) {
  if (!urls) return;
  state.lanGuestUrl = urls.lan_guest_url || null;
  localGuestUrlInput.value = urls.lan_guest_url || "";
  copyLocalGuestBtn.disabled = !urls.lan_guest_url;
  localHostUrlInput.value = urls.local_host_url || "";
}

async function waitForPublicTunnelUrl(timeoutMs = 150000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline && !state.intentionalClose) {
    const data = await refreshHostStatusAndTunnel();
    if (data && data.tunnel) {
      if (data.tunnel.active && data.tunnel.guest_url) {
        return { url: data.tunnel.guest_url, error: null };
      }
      if (data.tunnel.error && !data.tunnel.starting) {
        return { url: null, error: data.tunnel.error };
      }
    }
    await new Promise((resolve) => setTimeout(resolve, 350));
  }
  return { url: state.tunnelGuestUrl, error: state.tunnelError };
}

function flashInviteCopied(labelText, toastText) {
  copyInviteLabel.textContent = labelText;
  setButtonIcon(copyInviteBtn, "check", 14);
  if (toastText) showToast(toastText, 3500);
  setTimeout(() => {
    copyInviteLabel.textContent = "Invite";
    setButtonIcon(copyInviteBtn, "copy", 14);
    updateInviteButtonUi();
  }, 2000);
}

copyInviteBtn.addEventListener("click", async () => {
  if (state.inviteWaitInFlight) return;
  const token = state.inviteToken || initialRoomToken;

  if (!state.isHost) {
    if (isLoopbackHostname(window.location.hostname)) {
      showToast("Ask the host to click Invite to share the public link.", 4000);
      return;
    }
    const guestInvite = token
      ? `${window.location.origin}/?token=${encodeURIComponent(token)}`
      : `${window.location.origin}/`;
    const copied = await copyTextToClipboard(guestInvite);
    if (copied) {
      flashInviteCopied("Copied", "Invite link copied!");
    } else {
      showToast(`Invite URL: ${guestInvite}`, 6000);
    }
    return;
  }

  // Host flow: never silently copy a broken 127.0.0.1 link
  if (state.tunnelGuestUrl) {
    const copied = await copyTextToClipboard(state.tunnelGuestUrl);
    if (copied) {
      flashInviteCopied("Copied Public", "Public invite link copied.");
    } else {
      openHostConsoleModal();
      showToast(`Public Invite URL: ${state.tunnelGuestUrl}`, 6000);
    }
    return;
  }

  state.inviteWaitInFlight = true;
  copyInviteBtn.disabled = true;
  copyInviteBtn.setAttribute("aria-busy", "true");
  copyInviteBtn.setAttribute("aria-label", "Preparing invite link");
  copyInviteLabel.textContent = "Preparing invite…";
  showToast("Starting public invite link…", 4000);

  try {
    if (!state.tunnelStarting) {
      const startResp = await fetch(`/api/host/tunnel/start${hostAuthQuery()}`, {
        method: "POST",
        credentials: "same-origin",
      });
      if (startResp.ok) {
        const startData = await startResp.json();
        if (startData && startData.tunnel) applyTunnelUi(startData.tunnel);
      }
    }

    const { url, error } = await waitForPublicTunnelUrl();
    if (url) {
      const copied = await copyTextToClipboard(url);
      if (copied) {
        flashInviteCopied("Copied Public", "Public invite link copied.");
      } else {
        openHostConsoleModal();
        showToast(`Public Invite URL: ${url}`, 6000);
      }
      return;
    }

    openHostConsoleModal();
    showToast(
      error || "Could not start public link. Check Console for details.",
      5000
    );
  } catch {
    showToast("Could not prepare the invite. Check the room connection and try again.", 5000);
  } finally {
    state.inviteWaitInFlight = false;
    copyInviteBtn.removeAttribute("aria-busy");
    copyInviteBtn.removeAttribute("aria-label");
    copyInviteBtn.disabled = false;
    if (copyInviteLabel.textContent === "Preparing invite…") {
      copyInviteLabel.textContent = "Invite";
      setButtonIcon(copyInviteBtn, "copy", 14);
    }
    updateInviteButtonUi();
  }
});

function applyTunnelUi(tunnel) {
  if (!tunnel) return;
  const wasLive = Boolean(state.tunnelGuestUrl);
  state.tunnelGuestUrl = tunnel.active && tunnel.guest_url ? tunnel.guest_url : null;
  state.tunnelStarting = Boolean(tunnel.starting);
  state.tunnelError = tunnel.error || null;
  tunnelStatusBadge.classList.remove("is-live", "is-starting");

  if (tunnel.active && tunnel.guest_url) {
    tunnelStatusBadge.textContent = "Live";
    tunnelStatusBadge.classList.add("is-live");
    tunnelToggleBtn.textContent = "Stop Tunnel";
    tunnelToggleBtn.disabled = false;
    tunnelUrlRow.hidden = false;
    tunnelGuestUrlInput.value = tunnel.guest_url;
    if (!wasLive && state.joined && !state.inviteWaitInFlight) {
      showToast("Public invite link is live — click Invite to copy!", 3200);
    }
  } else if (tunnel.starting) {
    tunnelStatusBadge.textContent = "Starting…";
    tunnelStatusBadge.classList.add("is-starting");
    tunnelToggleBtn.textContent = "Stop Tunnel";
    tunnelToggleBtn.disabled = false;
    tunnelUrlRow.hidden = true;
    if (hostConsoleModal.hidden && !state.intentionalClose && !state.inviteWaitInFlight) {
      setTimeout(refreshHostStatusAndTunnel, 1200);
    }
  } else {
    tunnelStatusBadge.textContent = "Off";
    tunnelToggleBtn.textContent = "Start Public Tunnel";
    tunnelToggleBtn.disabled = false;
    tunnelUrlRow.hidden = true;
    tunnelGuestUrlInput.value = "";
  }

  if (tunnel.error) {
    tunnelError.textContent = tunnel.error;
    tunnelError.hidden = false;
  } else {
    tunnelError.hidden = true;
    tunnelError.textContent = "";
  }
  updateInviteButtonUi();
}

async function refreshHostStatusAndTunnel() {
  if (!state.isHost) return null;
  try {
    const resp = await fetch(`/api/host/status${hostAuthQuery()}`, { credentials: "same-origin" });
    if (!resp.ok) return null;
    const data = await resp.json();
    if (data && data.urls) {
      applyHostUrls(data.urls);
    }
    if (data && data.tunnel) {
      applyTunnelUi(data.tunnel);
    }
    return data;
  } catch {
    return null;
  }
}

async function refreshHostConsole() {
  if (!state.isHost) return;
  try {
    const resp = await fetch(`/api/host/logs${hostAuthQuery()}`, { credentials: "same-origin" });
    if (!resp.ok) return;
    const data = await resp.json();
    if (data.urls) {
      applyHostUrls(data.urls);
    }
    if (data.tunnel) {
      applyTunnelUi(data.tunnel);
    }
    const wasNearBottom =
      hostConsoleLogs.scrollHeight - hostConsoleLogs.scrollTop - hostConsoleLogs.clientHeight < 36;
    const lines = Array.isArray(data.lines) ? data.lines : [];
    hostConsoleLogs.textContent = lines.length ? lines.join("\n") : "(No server logs yet.)";
    if (wasNearBottom) {
      hostConsoleLogs.scrollTop = hostConsoleLogs.scrollHeight;
    }
  } catch {
    // Ignore transient poll errors
  }
}

function openHostConsoleModal() {
  if (!state.isHost) return;
  closeAllPopovers();
  hostConsoleModal.hidden = false;
  refreshHostConsole();
  clearInterval(state.consolePollTimer);
  state.consolePollTimer = setInterval(refreshHostConsole, 1500);
}

function closeHostConsoleModal() {
  hostConsoleModal.hidden = true;
  clearInterval(state.consolePollTimer);
  state.consolePollTimer = null;
}

async function copyFieldText(inputEl, btnEl) {
  if (!inputEl.value) return;
  const copied = await copyTextToClipboard(inputEl.value);
  if (copied) {
    const prev = btnEl.textContent;
    btnEl.textContent = "Copied";
    setTimeout(() => {
      btnEl.textContent = prev;
    }, 1500);
  } else {
    inputEl.select();
    showToast(inputEl.value, 5000);
  }
}

hostConsoleBtn.addEventListener("click", openHostConsoleModal);
consoleCloseBtn.addEventListener("click", closeHostConsoleModal);
hostConsoleModal.addEventListener("click", (e) => {
  if (e.target === hostConsoleModal) closeHostConsoleModal();
});
consoleRefreshBtn.addEventListener("click", refreshHostConsole);
consoleClearBtn.addEventListener("click", async () => {
  if (!state.isHost) return;
  await fetch(`/api/host/logs/clear${hostAuthQuery()}`, {
    method: "POST",
    credentials: "same-origin",
  });
  refreshHostConsole();
});
copyTunnelUrlBtn.addEventListener("click", () => copyFieldText(tunnelGuestUrlInput, copyTunnelUrlBtn));
copyLocalGuestBtn.addEventListener("click", () => copyFieldText(localGuestUrlInput, copyLocalGuestBtn));
copyLocalHostBtn.addEventListener("click", () => copyFieldText(localHostUrlInput, copyLocalHostBtn));

tunnelToggleBtn.addEventListener("click", async () => {
  if (!state.isHost) return;
  const stopping = tunnelToggleBtn.textContent.includes("Stop");
  tunnelToggleBtn.disabled = true;
  try {
    const endpoint = stopping ? "/api/host/tunnel/stop" : "/api/host/tunnel/start";
    const resp = await fetch(`${endpoint}${hostAuthQuery()}`, {
      method: "POST",
      credentials: "same-origin",
    });
    if (resp.ok) {
      const data = await resp.json();
      if (data.tunnel) applyTunnelUi(data.tunnel);
    }
  } finally {
    refreshHostConsole();
  }
});

remuxBtn.addEventListener("click", () => triggerHostRemux(remuxBtn));

// Subtitle menu controls
subOffsetMinus.addEventListener("click", () => {
  updateSubtitleOffset(Number(state.subState.offset_sec || 0) - 0.5);
});
subOffsetPlus.addEventListener("click", () => {
  updateSubtitleOffset(Number(state.subState.offset_sec || 0) + 0.5);
});
subOffsetReset.addEventListener("click", () => {
  updateSubtitleOffset(0);
});
subOffsetInput.addEventListener("change", () => {
  const val = parseFloat(subOffsetInput.value);
  if (Number.isFinite(val)) updateSubtitleOffset(val);
});

subSizeSlider.addEventListener("input", () => {
  const px = parseInt(subSizeSlider.value, 10);
  subSizeVal.textContent = `${px}px`;
  subRenderer.setStyle({ fontSizePx: px });
  subRenderer.renderAt(getMediaCurrentTime());
});

subBgSlider.addEventListener("input", () => {
  const op = parseFloat(subBgSlider.value);
  subBgVal.textContent = `${Math.round(op * 100)}%`;
  subRenderer.setStyle({ bgOpacity: op });
  subRenderer.renderAt(getMediaCurrentTime());
});

subUploadBtn.addEventListener("click", () => subFileInput.click());
subFileInput.addEventListener("change", () => {
  const file = subFileInput.files?.[0];
  if (file) uploadSubtitleFile(file);
  subFileInput.value = "";
});

// Chat sidebar & Rename
function toggleChatSidebar() {
  const collapsed = chatSidebar.classList.toggle("collapsed");
  if (!collapsed) {
    state.unreadCount = 0;
    chatUnread.hidden = true;
    chatUnread.textContent = "0";
    if (!state.userScrolledUp) {
      chatMessages.scrollTop = chatMessages.scrollHeight;
    }
  }
}

chatToggleBtn.addEventListener("click", toggleChatSidebar);
chatCloseBtn.addEventListener("click", toggleChatSidebar);

chatMessages.addEventListener("scroll", () => {
  const distFromBottom = chatMessages.scrollHeight - chatMessages.scrollTop - chatMessages.clientHeight;
  state.userScrolledUp = distFromBottom > 40;
  if (!state.userScrolledUp) {
    jumpLatestBtn.hidden = true;
  }
});

jumpLatestBtn.addEventListener("click", () => {
  state.userScrolledUp = false;
  chatMessages.scrollTop = chatMessages.scrollHeight;
  jumpLatestBtn.hidden = true;
});

chatForm.addEventListener("submit", (e) => {
  e.preventDefault();
  const text = chatInput.value.replace(/[\u0000-\u001f\u007f]/g, "").trim();
  if (!text) return;
  sendWs({ type: "chat", text });
  chatInput.value = "";
});

renameOpenBtn.addEventListener("click", () => {
  renameError.hidden = true;
  renameInput.value = state.selfName;
  renameForm.hidden = false;
  renameInput.focus();
  renameInput.select();
});

renameCancelBtn.addEventListener("click", () => {
  renameForm.hidden = true;
  renameError.hidden = true;
});

renameForm.addEventListener("submit", (e) => {
  e.preventDefault();
  const cleaned = validateDisplayName(renameInput.value);
  if (!cleaned) {
    renameError.textContent = "Display name must be 1–24 characters (no control chars).";
    renameError.hidden = false;
    return;
  }
  renameError.hidden = true;
  renameForm.hidden = true;
  sendWs({ type: "rename", name: cleaned });
});

renameInput.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    renameForm.hidden = true;
    renameError.hidden = true;
  }
});

// --- Host Add / Browse Movie Flow ---

let browserPaths = { parentDir: null, homeDir: null, videosDir: null };

function hostAuthQuery() {
  const params = new URLSearchParams();
  if (initialRoomToken) params.set("token", initialRoomToken);
  if (initialHostToken) params.set("host", initialHostToken);
  const qs = params.toString();
  return qs ? `?${qs}` : "";
}

function formatBytes(bytes) {
  if (!Number.isFinite(bytes) || bytes <= 0) return "";
  const gb = bytes / (1024 ** 3);
  if (gb >= 1) return `${gb.toFixed(2)} GiB`;
  const mb = bytes / (1024 ** 2);
  return `${mb.toFixed(0)} MiB`;
}

async function openNativeMoviePicker() {
  if (!state.isHost) return;
  addMovieBtn.disabled = true;
  changeMovieBtn.disabled = true;
  showToast("Opening file picker…", 4000);
  try {
    const resp = await fetch(`/api/host/pick-movie${hostAuthQuery()}`, {
      method: "POST",
      credentials: "same-origin",
    });
    const data = await resp.json();
    if (!resp.ok) {
      throw new Error(data.error || "Could not open native picker");
    }
    if (data.cancelled) {
      showToast("File selection cancelled.");
      return;
    }
    fileBrowserModal.hidden = true;
    showToast(`Loaded ${data.media_info.filename}`);
  } catch (err) {
    showToast(`Native picker unavailable (${err.message}); opening folder browser.`, 4000);
    await loadFolderBrowser();
  } finally {
    addMovieBtn.disabled = false;
    changeMovieBtn.disabled = false;
  }
}

async function loadFolderBrowser(dirPath = null) {
  if (!state.isHost) return;
  fileBrowserModal.hidden = false;
  browserError.hidden = true;
  browserList.replaceChildren();
  const loadingRow = document.createElement("div");
  loadingRow.className = "browser-entry";
  loadingRow.textContent = "Loading files…";
  browserList.appendChild(loadingRow);

  const params = new URLSearchParams();
  if (initialRoomToken) params.set("token", initialRoomToken);
  if (initialHostToken) params.set("host", initialHostToken);
  if (dirPath) params.set("path", dirPath);

  try {
    const resp = await fetch(`/api/host/browse?${params.toString()}`, {
      credentials: "same-origin",
      cache: "no-store",
    });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.error || "Failed to list directory");

    browserPaths = {
      parentDir: data.parent_dir,
      homeDir: data.home_dir,
      videosDir: data.videos_dir,
    };
    browserCurrentDir.textContent = data.current_dir;
    browserUpBtn.disabled = !data.parent_dir;

    browserList.replaceChildren();
    if (!data.entries || data.entries.length === 0) {
      const emptyRow = document.createElement("div");
      emptyRow.className = "browser-entry";
      emptyRow.textContent = "No video files or folders here.";
      browserList.appendChild(emptyRow);
      return;
    }

    for (const entry of data.entries) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "browser-entry";

      const left = document.createElement("div");
      left.className = "browser-entry-left";
      left.appendChild(createIcon(entry.kind === "dir" ? "folder" : "film", 15));

      const nameSpan = document.createElement("span");
      nameSpan.className = "browser-entry-name";
      nameSpan.textContent = entry.name;
      left.appendChild(nameSpan);

      const meta = document.createElement("span");
      meta.className = "browser-entry-meta mono";
      meta.textContent = entry.kind === "dir" ? "DIR" : formatBytes(entry.size_bytes);

      btn.appendChild(left);
      btn.appendChild(meta);

      btn.addEventListener("click", () => {
        if (entry.kind === "dir") {
          loadFolderBrowser(entry.path);
        } else {
          selectMovieFromBrowser(entry.path, entry.name);
        }
      });
      browserList.appendChild(btn);
    }
  } catch (err) {
    browserList.replaceChildren();
    browserError.textContent = err.message;
    browserError.hidden = false;
  }
}

async function selectMovieFromBrowser(filePath, fileName) {
  fileBrowserModal.hidden = true;
  showToast(`Loading ${fileName}…`, 4000);
  try {
    const resp = await fetch(`/api/host/select-movie${hostAuthQuery()}`, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path: filePath }),
    });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.error || "Failed to load movie");
    showToast(`Loaded ${data.media_info.filename}`);
  } catch (err) {
    showToast(`Error loading movie: ${err.message}`, 4500);
  }
}

addMovieBtn.addEventListener("click", openNativeMoviePicker);
changeMovieBtn.addEventListener("click", openNativeMoviePicker);
browseFilesBtn.addEventListener("click", () => loadFolderBrowser());
browserNativeBtn.addEventListener("click", openNativeMoviePicker);
browserCloseBtn.addEventListener("click", () => {
  fileBrowserModal.hidden = true;
});
browserUpBtn.addEventListener("click", () => {
  if (browserPaths.parentDir) loadFolderBrowser(browserPaths.parentDir);
});
browserVideosBtn.addEventListener("click", () => {
  if (browserPaths.videosDir) loadFolderBrowser(browserPaths.videosDir);
});
browserHomeBtn.addEventListener("click", () => {
  if (browserPaths.homeDir) loadFolderBrowser(browserPaths.homeDir);
});
fileBrowserModal.addEventListener("click", (e) => {
  if (e.target === fileBrowserModal) fileBrowserModal.hidden = true;
});

// --- YouTube Search, Link & Shared Queue Modal ---

function roomTokenQuery() {
  return initialRoomToken ? `?token=${encodeURIComponent(initialRoomToken)}` : "";
}

function looksLikeYouTubeInput(raw) {
  const s = (raw || "").trim();
  if (!s) return false;
  if (/^[A-Za-z0-9_-]{11}$/.test(s)) return true;
  return /^(https?:\/\/)?(www\.|m\.|music\.)?(youtube\.com|youtu\.be|youtube-nocookie\.com)\//i.test(s);
}

function renderYouTubePermissions() {
  const lockedGuest = Boolean(state.roomState.host_locked && !state.isHost);
  ytLockNote.hidden = !lockedGuest;
  ytPreviewPlayBtn.hidden = lockedGuest;
  ytQueueClearBtn.hidden = state.queue.length === 0 || lockedGuest;
  renderSearchResults();
  renderQueue();
}

function openYouTubeModal() {
  closeAllPopovers();
  ytError.hidden = true;
  youtubeModal.hidden = false;
  renderYouTubePermissions();
  ytQueryInput.focus();
}

function closeYouTubeModal() {
  youtubeModal.hidden = true;
}

function sendYtLoad(item, mode) {
  if (!item || !item.video_id) return;
  const lockedGuest = Boolean(state.roomState.host_locked && !state.isHost);
  const effectiveMode = mode === "play" && !lockedGuest ? "play" : "queue";

  sendWs({
    type: "yt_load",
    video_id: item.video_id,
    title: item.title || "",
    channel: item.channel || "",
    thumbnail: item.thumbnail || "",
    duration: Number(item.duration || 0),
    duration_text: item.duration_text || "",
    start_sec: Number(item.start_sec || 0),
    mode: effectiveMode,
  });

  if (effectiveMode === "play") {
    closeYouTubeModal();
    showToast(`Loading YouTube: ${item.title || item.video_id}`);
  } else {
    showToast(`Added to queue: ${item.title || item.video_id}`);
  }
}

function renderUrlPreview(item) {
  state.ytPreviewItem = item;
  if (!item) {
    ytUrlPreview.hidden = true;
    return;
  }
  const lockedGuest = Boolean(state.roomState.host_locked && !state.isHost);
  ytPreviewThumb.src = item.thumbnail || `https://i.ytimg.com/vi/${item.video_id}/hqdefault.jpg`;
  ytPreviewTitle.textContent = item.title || item.video_id;
  ytPreviewChannel.textContent = item.channel ? `${item.channel} · Ready to load` : "YouTube video";
  ytPreviewPlayBtn.hidden = lockedGuest;
  ytUrlPreview.hidden = false;
}

function createYouTubeRow(item, actions) {
  const row = document.createElement("div");
  row.className = "yt-item";

  const thumbWrap = document.createElement("div");
  thumbWrap.className = "yt-thumb-wrap";
  const img = document.createElement("img");
  img.className = "yt-thumb";
  img.loading = "lazy";
  img.alt = "";
  img.src = item.thumbnail || `https://i.ytimg.com/vi/${item.video_id}/hqdefault.jpg`;
  thumbWrap.appendChild(img);

  if (item.duration_text) {
    const dur = document.createElement("span");
    dur.className = "yt-dur-badge";
    dur.textContent = item.duration_text;
    thumbWrap.appendChild(dur);
  }

  const meta = document.createElement("div");
  meta.className = "yt-item-meta";
  const titleEl = document.createElement("div");
  titleEl.className = "yt-item-title";
  titleEl.textContent = item.title || item.video_id;
  const subEl = document.createElement("div");
  subEl.className = "yt-item-sub mono";
  const subParts = [];
  if (item.channel) subParts.push(item.channel);
  if (item.added_by) subParts.push(`queued by ${item.added_by}`);
  subEl.textContent = subParts.join(" · ") || "YouTube";
  meta.appendChild(titleEl);
  meta.appendChild(subEl);

  const actWrap = document.createElement("div");
  actWrap.className = "yt-item-actions";
  for (const act of actions) {
    actWrap.appendChild(act);
  }

  row.appendChild(thumbWrap);
  row.appendChild(meta);
  row.appendChild(actWrap);
  return row;
}

function renderSearchResults() {
  const items = state.ytSearchResults || [];
  if (items.length === 0) {
    ytResultsSection.hidden = true;
    ytResultsList.replaceChildren();
    return;
  }

  const lockedGuest = Boolean(state.roomState.host_locked && !state.isHost);
  ytResultsSection.hidden = false;
  ytResultsList.replaceChildren();

  for (const item of items) {
    const buttons = [];
    if (!lockedGuest) {
      const playNowBtn = document.createElement("button");
      playNowBtn.type = "button";
      playNowBtn.className = "btn btn-primary btn-xs";
      playNowBtn.textContent = "Play";
      playNowBtn.addEventListener("click", () => sendYtLoad(item, "play"));
      buttons.push(playNowBtn);
    }

    const addQueueBtn = document.createElement("button");
    addQueueBtn.type = "button";
    addQueueBtn.className = "btn btn-ghost btn-xs";
    addQueueBtn.textContent = "+ Queue";
    addQueueBtn.addEventListener("click", () => sendYtLoad(item, "queue"));
    buttons.push(addQueueBtn);

    ytResultsList.appendChild(createYouTubeRow(item, buttons));
  }
}

function renderQueue() {
  const q = state.queue || [];
  const count = q.length;
  ytQueueHeading.textContent = `UP NEXT (${count})`;
  queueCountBadge.textContent = String(count);
  queueCountBadge.hidden = count === 0;

  const lockedGuest = Boolean(state.roomState.host_locked && !state.isHost);
  ytQueueClearBtn.hidden = count === 0 || lockedGuest;

  ytQueueList.replaceChildren();
  if (count === 0) {
    const emptyNote = document.createElement("div");
    emptyNote.className = "yt-empty-note";
    emptyNote.textContent = "Queue is empty. Paste a YouTube link or search above to queue videos.";
    ytQueueList.appendChild(emptyNote);
    return;
  }

  for (const item of q) {
    const buttons = [];
    if (!lockedGuest) {
      const playBtnEl = document.createElement("button");
      playBtnEl.type = "button";
      playBtnEl.className = "btn btn-primary btn-xs";
      playBtnEl.textContent = "Play";
      playBtnEl.addEventListener("click", () => {
        sendWs({ type: "queue_play", id: item.id });
        closeYouTubeModal();
      });
      buttons.push(playBtnEl);
    }

    const canRemove = !lockedGuest || item.added_by_id === state.clientId;
    if (canRemove) {
      const rmBtn = document.createElement("button");
      rmBtn.type = "button";
      rmBtn.className = "icon-btn";
      rmBtn.title = "Remove from queue";
      rmBtn.setAttribute("aria-label", "Remove from queue");
      rmBtn.appendChild(createIcon("trash", 14));
      rmBtn.addEventListener("click", () => {
        sendWs({ type: "queue_remove", id: item.id });
      });
      buttons.push(rmBtn);
    }

    ytQueueList.appendChild(createYouTubeRow(item, buttons));
  }
}

async function handleYouTubeSubmit(e) {
  e.preventDefault();
  const raw = ytQueryInput.value.trim();
  if (!raw) return;

  ytError.hidden = true;
  ytSearchBtn.disabled = true;
  const origLabel = ytSearchBtn.querySelector("span:last-child");
  if (origLabel) origLabel.textContent = "Loading…";

  try {
    if (looksLikeYouTubeInput(raw)) {
      const resp = await fetch(`/api/youtube/resolve${roomTokenQuery()}`, {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url: raw }),
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.error || "Could not load YouTube link");
      renderUrlPreview(data);
    } else {
      renderUrlPreview(null);
      const qs = new URLSearchParams({ q: raw });
      if (initialRoomToken) qs.set("token", initialRoomToken);
      const resp = await fetch(`/api/youtube/search?${qs.toString()}`, {
        credentials: "same-origin",
        cache: "no-store",
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.error || "YouTube search failed");
      state.ytSearchResults = Array.isArray(data.results) ? data.results : [];
      renderSearchResults();
      if (state.ytSearchResults.length === 0) {
        ytError.textContent = "No playable YouTube videos found for that query.";
        ytError.hidden = false;
      }
    }
  } catch (err) {
    ytError.textContent = err.message;
    ytError.hidden = false;
  } finally {
    ytSearchBtn.disabled = false;
    if (origLabel) origLabel.textContent = "Search";
  }
}

youtubeOpenBtn.addEventListener("click", openYouTubeModal);
emptyYoutubeBtn.addEventListener("click", openYouTubeModal);
ytCloseBtn.addEventListener("click", closeYouTubeModal);
youtubeModal.addEventListener("click", (e) => {
  if (e.target === youtubeModal) closeYouTubeModal();
});
ytSearchForm.addEventListener("submit", handleYouTubeSubmit);
ytPreviewPlayBtn.addEventListener("click", () => {
  if (state.ytPreviewItem) sendYtLoad(state.ytPreviewItem, "play");
});
ytPreviewQueueBtn.addEventListener("click", () => {
  if (state.ytPreviewItem) sendYtLoad(state.ytPreviewItem, "queue");
});
ytQueueClearBtn.addEventListener("click", () => {
  sendWs({ type: "queue_clear" });
});

// Join Gate Initialization
const savedName = localStorage.getItem(STORAGE_NAME_KEY);
if (savedName) {
  joinNameInput.value = savedName;
} else if (initialHostToken) {
  joinNameInput.value = "Host";
}
joinNameInput.focus();

joinForm.addEventListener("submit", (e) => {
  e.preventDefault();
  const cleaned = validateDisplayName(joinNameInput.value);
  if (!cleaned) {
    joinError.textContent = "Enter a valid display name (1–24 characters, no control chars).";
    joinError.hidden = false;
    joinNameInput.focus();
    return;
  }
  joinError.hidden = true;
  joinSubmitBtn.disabled = true;
  connectWebSocket(cleaned);
});

// Keyboard Shortcuts (disabled inside inputs/textarea/select/contentEditable and when join gate is visible)
function isTypingElement(el) {
  if (!el) return false;
  const tag = el.tagName;
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || el.isContentEditable;
}

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !hostConsoleModal.hidden) {
    closeHostConsoleModal();
    return;
  }
  if (e.key === "Escape" && !youtubeModal.hidden) {
    closeYouTubeModal();
    return;
  }
  if (!joinGate.hidden || !state.joined) return;
  if (isTypingElement(document.activeElement)) return;
  if (e.metaKey || e.ctrlKey || e.altKey) return;

  switch (e.key) {
    case " ":
      e.preventDefault();
      togglePlayPause();
      break;
    case "ArrowLeft":
      e.preventDefault();
      seekBy(-5);
      break;
    case "ArrowRight":
      e.preventDefault();
      seekBy(5);
      break;
    case "m":
    case "M":
      e.preventDefault();
      setMediaMuted(!isMediaMuted());
      updateMuteIcon();
      break;
    case "f":
    case "F":
      e.preventDefault();
      toggleFullscreen();
      break;
    case "c":
    case "C":
      e.preventDefault();
      toggleChatSidebar();
      break;
  }
});
