const api = globalThis.browser ?? globalThis.chrome;
const $ = (id) => document.getElementById(id);

async function checkTab() {
  const [tab] = await api.tabs.query({ active: true, currentWindow: true });
  $("site").textContent = tab?.url?.startsWith("https://music.youtube.com/")
    ? "YouTube Music is open in this tab."
    : "Open music.youtube.com to get started.";
}

async function checkServer() {
  $("server").textContent = "Checking the local server…";
  try {
    const cookies = await api.cookies.getAll({ url: "https://music.youtube.com/" });
    const signedIn = cookies.some(({ name }) => name === "__Secure-3PAPISID");
    $("account").textContent = signedIn
      ? "YouTube Music sign-in detected."
      : "Sign into YouTube Music before publishing playlists.";
    $("musicLogin").hidden = signedIn;
  } catch {
    $("account").textContent = "Sign into YouTube Music before publishing playlists.";
    $("musicLogin").hidden = false;
  }
  try {
    const res = await fetch("http://127.0.0.1:8000/health", { signal: AbortSignal.timeout(3000) });
    if (!res.ok) throw new Error(res.status);
    $("server").textContent = "Local server is running.";
    const [trackResponse, clusterResponse] = await Promise.all([
      fetch("http://127.0.0.1:8000/tracks"),
      fetch("http://127.0.0.1:8000/clusters"),
    ]);
    const tracks = await trackResponse.json();
    const clusters = await clusterResponse.json();
    $("classify").disabled = !tracks.tracks?.length;
    $("clusters").disabled = !clusters.clusters?.length;
    $("import").disabled = false;
  } catch {
    $("server").textContent = "Local server isn't reachable. Start it, then check again.";
    $("import").disabled = true;
    $("classify").disabled = true;
    $("clusters").disabled = true;
  }
}

async function importLikedSongs() {
  const button = $("import");
  const result = $("result");
  button.disabled = true;
  result.textContent = "Reading the liked songs page…";
  try {
    const [tab] = await api.tabs.query({ active: true, currentWindow: true });
    if (!tab?.id || !tab.url?.startsWith("https://music.youtube.com/playlist")) {
      throw new Error("Open your YouTube Music Liked Music playlist first.");
    }
    let response;
    try {
      response = await api.tabs.sendMessage(tab.id, { type: "MUSICCLUSTER_IMPORT" });
    } catch (error) {
      const noReceiver = /receiving end|could not establish connection|message port closed/i.test(error.message || "");
      if (!noReceiver) throw error;
      await api.scripting.executeScript({ target: { tabId: tab.id }, files: ["importer.js"] });
      response = await api.tabs.sendMessage(tab.id, { type: "MUSICCLUSTER_IMPORT" });
    }
    if (!response?.tracks?.length) {
      const detail = response?.videoLinks
        ? `Saw ${response.videoLinks} video links but couldn't read a song title.`
        : "YouTube Music exposed no song links on this page.";
      throw new Error(`${detail} Reload the Liked Music page and try again.`);
    }
    const saved = await fetch("http://127.0.0.1:8000/tracks/import", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tracks: response.tracks }),
      signal: AbortSignal.timeout(10000),
    });
    const payload = await saved.json();
    if (!saved.ok) throw new Error(payload.detail || `Import failed (${saved.status}).`);
    result.textContent = `Imported ${payload.imported} liked songs (${payload.total} saved).`;
    await checkServer();
  } catch (error) {
    result.textContent = error.message || "Import failed. Reload YouTube Music and try again.";
  } finally {
    button.disabled = false;
  }
}

async function classifyLikedSongs() {
  const result = $("result");
  $("classify").disabled = true;
  result.textContent = "Finding similar songs…";
  try {
    const response = await fetch("http://127.0.0.1:8000/classify", { method: "POST" });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.detail || "Classification failed.");
    if (payload.initial) {
      result.textContent = `Created ${payload.clusters.length} starting groups from ${payload.track_count} songs.`;
    } else if (!payload.new_track_count) {
      result.textContent = "No new songs to classify. Your existing playlists were kept.";
    } else {
      result.textContent = `Matched ${payload.assigned} new songs to existing playlists; ${payload.pending} need individual review.`;
    }
    await api.tabs.create({ url: api.runtime.getURL("dashboard.html") });
  } catch (error) {
    result.textContent = error.message || "Classification failed.";
  } finally {
    $("classify").disabled = false;
  }
}

async function openClusters() {
  await api.tabs.create({ url: api.runtime.getURL("dashboard.html") });
}

$("retry").addEventListener("click", checkServer);
$("musicLogin").addEventListener("click", () => api.tabs.create({ url: "https://music.youtube.com/" }));
$("import").addEventListener("click", importLikedSongs);
$("classify").addEventListener("click", classifyLikedSongs);
$("clusters").addEventListener("click", openClusters);
checkTab();
checkServer();
