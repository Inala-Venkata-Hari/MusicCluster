const api = globalThis.browser ?? globalThis.chrome;

const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function collectVisibleTracks() {
  const tracks = new Map();
  const links = document.querySelectorAll('a[href*="watch?v="]');
  for (const link of links) {
    const row = link.closest([
      "ytmusic-responsive-list-item-renderer",
      "ytmusic-playlist-video-renderer",
      "ytmusic-player-queue-item",
      "ytmusic-two-row-item-renderer",
    ].join(", ")) || link.parentElement;
    let videoId;
    try {
      videoId = new URL(link.href, location.origin).searchParams.get("v");
    } catch {
      continue;
    }
    if (!videoId || tracks.has(videoId)) continue;
    const titleNode = row?.querySelector("yt-formatted-string.title, .title, [class*='title']") || link;
    const title = (
      titleNode.getAttribute("title") ||
      titleNode.getAttribute("aria-label") ||
      titleNode.textContent ||
      link.getAttribute("aria-label") ||
      link.textContent ||
      ""
    ).trim();
    if (!title) continue;
    const metadata = [...(row?.querySelectorAll([
      ".secondary-flex-columns a",
      ".secondary-flex-columns yt-formatted-string",
      "ytmusic-responsive-list-item-renderer .subtitle a",
      "ytmusic-responsive-list-item-renderer .subtitle yt-formatted-string",
    ].join(", ")) || [])]
      .map((node) => (node.textContent || "").trim())
      .filter(Boolean);
    const durationText = row?.querySelector("ytmusic-duration, .duration");
    tracks.set(videoId, {
      video_id: videoId,
      title,
      artist: metadata[0] || null,
      album: metadata.length > 1 ? metadata.at(-1) : null,
      duration_seconds: parseDuration(durationText?.textContent || ""),
    });
  }
  return tracks;
}

function parseDuration(value) {
  const parts = value.trim().split(":").map(Number);
  if (parts.length < 2 || parts.some((part) => !Number.isFinite(part))) return null;
  return parts.reduce((total, part) => total * 60 + part, 0);
}

async function readPlaylist() {
  const allTracks = new Map();
  const initialVideoLinks = document.querySelectorAll('a[href*="watch?v="]').length;
  const initialRows = document.querySelectorAll([
    "ytmusic-responsive-list-item-renderer",
    "ytmusic-playlist-video-renderer",
    "ytmusic-player-queue-item",
    "ytmusic-two-row-item-renderer",
  ].join(", ")).length;
  const scroller = document.scrollingElement || document.documentElement;
  let stagnant = 0;
  let previousCount = 0;
  for (let step = 0; step < 100 && stagnant < 5; step += 1) {
    for (const [id, track] of collectVisibleTracks()) allTracks.set(id, track);
    if (allTracks.size === previousCount) stagnant += 1;
    else stagnant = 0;
    previousCount = allTracks.size;
    if (scroller.scrollTop + window.innerHeight >= scroller.scrollHeight - 8) {
      await wait(450);
      for (const [id, track] of collectVisibleTracks()) allTracks.set(id, track);
      if (allTracks.size === previousCount) stagnant += 1;
      else stagnant = 0;
      previousCount = allTracks.size;
    }
    scroller.scrollTop = Math.min(scroller.scrollTop + Math.max(700, window.innerHeight * 0.8), scroller.scrollHeight);
    await wait(350);
  }
  for (const [id, track] of collectVisibleTracks()) allTracks.set(id, track);
  return {
    tracks: [...allTracks.values()],
    videoLinks: Math.max(initialVideoLinks, document.querySelectorAll('a[href*="watch?v="]').length),
    rows: Math.max(initialRows, document.querySelectorAll([
      "ytmusic-responsive-list-item-renderer",
      "ytmusic-playlist-video-renderer",
      "ytmusic-player-queue-item",
      "ytmusic-two-row-item-renderer",
    ].join(", ")).length),
  };
}

api.runtime.onMessage.addListener((message) => {
  if (message?.type !== "MUSICCLUSTER_IMPORT") return undefined;
  return readPlaylist();
});
