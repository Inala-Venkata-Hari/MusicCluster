const api = globalThis.browser ?? globalThis.chrome;
const API = "http://127.0.0.1:8000";
const $ = (id) => document.getElementById(id);
let musicSessionAvailable = false;
let hasClusters = false;
const sessionCookieNames = new Set([
  "SID", "HSID", "SSID", "APISID", "SAPISID", "LSID", "__Host-GAPS",
  "__Secure-1PAPISID", "__Secure-3PAPISID", "__Secure-1PSID", "__Secure-3PSID",
  "__Secure-1PSIDTS", "__Secure-3PSIDTS", "SIDCC", "__Secure-1PSIDCC",
  "__Secure-3PSIDCC",
]);

async function jsonRequest(path, options = {}) {
  const response = await fetch(`${API}${path}`, options);
  const data = await response.json();
  if (!response.ok) {
    const detail = Array.isArray(data.detail)
      ? data.detail.map((item) => `${item.loc?.join(".") || "request"}: ${item.msg}`).join("; ")
      : data.detail;
    throw new Error(detail || `Request failed (${response.status}).`);
  }
  return data;
}

function renderGroup(group) {
  const card = document.createElement("section");
  card.className = "group";
  const head = document.createElement("div");
  head.className = "group-head";
  const name = document.createElement("input");
  name.value = group.name;
  name.maxLength = 150;
  name.setAttribute("aria-label", "Playlist name");
  name.addEventListener("change", async () => {
    const value = name.value.trim();
    if (!value) { name.value = group.name; return; }
    try {
      await jsonRequest(`/clusters/${encodeURIComponent(group.id)}`, {
        method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: value }),
      });
      group.name = value;
      setMessage("Playlist name saved.");
    } catch (error) {
      setMessage(error.message);
      name.value = group.name;
    }
  });
  const count = document.createElement("span");
  count.className = "count";
  count.textContent = `${group.tracks.length} songs`;
  head.append(name, count);
  card.append(head);
  const songs = document.createElement("ul");
  songs.className = "songs";
  for (const track of group.tracks) {
    const item = document.createElement("li");
    item.append(document.createTextNode(track.title));
    if (track.artist) {
      const artist = document.createElement("span");
      artist.className = "artist";
      artist.textContent = track.artist;
      item.append(artist);
    }
    songs.append(item);
  }
  card.append(songs);
  if (group.playlist_id) {
    const published = document.createElement("p");
    published.className = "published";
    const link = document.createElement("a");
    link.href = `https://music.youtube.com/playlist?list=${encodeURIComponent(group.playlist_id)}`;
    link.target = "_blank";
    link.rel = "noreferrer";
    link.textContent = "Open YouTube Music playlist";
    published.append(link);
    card.append(published);
  }
  return card;
}

function renderPending(decision, clusters) {
  const track = decision.track;
  const card = document.createElement("article");
  card.className = "pending-song";
  const title = document.createElement("h3");
  title.textContent = track.title;
  const artist = document.createElement("p");
  artist.textContent = track.artist || track.album || "Artist not available";
  const suggestion = document.createElement("p");
  suggestion.className = "suggestions";
  suggestion.textContent = decision.suggestions.length
    ? `Closest playlist matches: ${decision.suggestions.map((item) => `${item.name} (${Math.round(item.score * 100)}%)`).join(", ")}`
    : "No existing playlist has enough matching information.";

  const controls = document.createElement("div");
  controls.className = "placement-controls";
  const select = document.createElement("select");
  select.setAttribute("aria-label", `Choose a playlist for ${track.title}`);
  const choose = document.createElement("option");
  choose.value = "";
  choose.textContent = "Choose an existing playlist…";
  select.append(choose);
  for (const cluster of clusters) {
    const option = document.createElement("option");
    option.value = cluster.id;
    const match = decision.suggestions.find((item) => item.cluster_id === cluster.id);
    option.textContent = match
      ? `${cluster.name} — suggested ${Math.round(match.score * 100)}%`
      : cluster.name;
    select.append(option);
  }
  const createOption = document.createElement("option");
  createOption.value = "__create__";
  createOption.textContent = "Create a separate playlist for this song";
  select.append(createOption);

  const newName = document.createElement("input");
  newName.maxLength = 150;
  newName.setAttribute("aria-label", `New playlist name for ${track.title}`);
  newName.value = track.artist ? `${track.artist} Mix` : track.title;
  newName.hidden = true;
  select.addEventListener("change", () => { newName.hidden = select.value !== "__create__"; });

  const save = document.createElement("button");
  save.type = "button";
  save.textContent = "Save placement";
  save.addEventListener("click", async () => {
    if (!select.value) {
      setMessage("Choose a playlist for this song first.");
      return;
    }
    save.disabled = true;
    try {
      const createPlaylist = select.value === "__create__";
      const result = await jsonRequest(`/tracks/${encodeURIComponent(track.video_id)}/placement`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          cluster_id: createPlaylist ? null : select.value,
          create_playlist: createPlaylist,
          playlist_name: createPlaylist ? newName.value.trim() : null,
        }),
      });
      await load();
      setMessage(createPlaylist
        ? `Created the new group “${result.name}” for this song. Publish to create its YouTube Music playlist.`
        : `Added “${track.title}” to “${result.name}”. Publish to sync it to YouTube Music.`);
    } catch (error) {
      setMessage(error.message);
      save.disabled = false;
    }
  });
  controls.append(select, newName, save);
  card.append(title, artist, suggestion, controls);
  return card;
}

function setMessage(text) { $("message").textContent = text; }

async function load() {
  try {
    const [{ clusters }, { tracks: pending }] = await Promise.all([
      jsonRequest("/clusters"), jsonRequest("/tracks/unassigned"),
    ]);
    hasClusters = clusters.length > 0;
    await checkMusicSession();
    $("groups").replaceChildren(...clusters.map(renderGroup));
    $("pending-section").hidden = pending.length === 0;
    $("pending-groups").replaceChildren(...pending.map((decision) => renderPending(decision, clusters)));
    const songCount = clusters.reduce((sum, group) => sum + group.tracks.length, 0);
    $("summary").textContent = `${songCount + pending.length} imported songs: ${songCount} assigned across ${clusters.length} groups, ${pending.length} need review.`;
    $("publish").disabled = !hasClusters || !musicSessionAvailable;
    if (!musicSessionAvailable) {
      setMessage("Sign into YouTube Music in this browser before publishing.");
    } else if (pending.length) {
      setMessage("Review each unmatched song individually. They won’t be grouped together automatically.");
    } else {
      setMessage("All imported songs are assigned to a playlist group.");
    }
  } catch (error) {
    $("summary").textContent = "Could not load your groups.";
    setMessage(error.message);
  }
}

async function checkMusicSession() {
  const cookies = await api.cookies.getAll({ url: "https://music.youtube.com/" });
  musicSessionAvailable = cookies.some(({ name }) => name === "__Secure-3PAPISID");
  $("musicLogin").hidden = musicSessionAvailable;
  return musicSessionAvailable;
}

$("musicLogin").addEventListener("click", () => api.tabs.create({ url: "https://music.youtube.com/" }));
window.addEventListener("focus", () => {
  checkMusicSession().then((available) => {
    if (available) {
      $("publish").disabled = !hasClusters;
      setMessage("YouTube Music sign-in detected. You can publish your playlists now.");
    }
  }).catch(() => {});
});

$("publish").addEventListener("click", async () => {
  if (!window.confirm("Create or update private YouTube playlists for these groups?")) return;
  $("publish").disabled = true;
  setMessage("Creating private playlists in YouTube Music… this may take a while for a large library.");
  try {
    const allCookies = await api.cookies.getAll({ url: "https://music.youtube.com/" });
    const cookies = allCookies.filter(({ name }) => sessionCookieNames.has(name));
    const cookie = cookies.map(({ name, value }) => `${name}=${value}`).join("; ");
    if (!cookies.some(({ name }) => name === "__Secure-3PAPISID")) {
      musicSessionAvailable = false;
      $("musicLogin").hidden = false;
      throw new Error("YouTube Music sign-in cookie is unavailable. Sign in, then return here and try again.");
    }
    const { playlists } = await jsonRequest("/clusters/publish", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ cookie }),
    });
    const created = playlists.filter((playlist) => playlist.created).length;
    const added = playlists.reduce((sum, playlist) => sum + playlist.added, 0);
    await load();
    const playlistNames = playlists.map((playlist) => `• ${playlist.name}`).join("\n");
    const confirmation = `YouTube Music confirmed the publish.\n\n${created} new playlist(s) created; ${playlists.length - created} existing playlist(s) updated; ${added} song(s) added.\n\n${playlistNames}`;
    setMessage(confirmation.replaceAll("\n", " "));
    window.alert(confirmation);
  } catch (error) {
    setMessage(error.message);
    $("publish").disabled = !musicSessionAvailable;
  }
});

load();
