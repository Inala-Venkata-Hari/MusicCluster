# MusicCluster (local playlist workflow)

Needs Python 3.10+ and a Chromium browser. Run these from this folder.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r backend/requirements.txt
uvicorn backend.main:app --host 127.0.0.1 --port 8000
python -m pytest                   # tests
```

Load the extension: open `chrome://extensions`, turn on Developer mode,
choose **Load unpacked**, and select `extension/`. The packaged extension is
also available at `dist/musiccluster-chromium.zip` after running
`./package_extension.sh`.

For Zen, run `./package_extension.sh`, then open `about:debugging#/runtime/this-firefox`.
Choose **This Firefox** → **Load Temporary Add-on…** and select
`dist/zen/manifest.json`. This temporary install is removed when Zen closes.
After rebuilding, reload the add-on on that page. Keep the local API running at
`127.0.0.1:8000` for import and storage.

## Import liked songs
1. Sign in to YouTube Music in the browser.
2. Open the **Liked Music** playlist (`https://music.youtube.com/playlist?list=LM`).
3. Open MusicCluster and click **Import liked songs**. Leave the playlist tab
   active while it scans the loaded list.
4. Imported track metadata is stored in `database/musiccluster.sqlite3`.

The extension reads track rows rendered by YouTube Music and sends only their
video IDs, titles, artist/album labels, and durations to the local API. It does
not read or store Google credentials. Very large libraries may take a while to
scan because YouTube Music loads rows as the page scrolls.

## Classify and publish
1. Click **Classify imported songs** in the extension. The first run creates
   starter groups from titles, artists, and albums.
2. Later runs preserve existing groups and playlist IDs. A local incremental
   text model compares each new track with each playlist's existing songs and
   automatically places only clear matches.
3. Songs without a confident match appear separately under **Needs individual
   review**. Assign each song to an existing playlist or create a separate
   playlist for that song; unassigned songs are never bundled together.
4. Review the groups in the dashboard and rename any playlist titles.
5. Make sure you are signed into YouTube Music in the same browser, then click
   **Create YouTube Music playlists**. MusicCluster creates one private playlist
   for each new group and adds newly assigned songs to existing playlists.

The `files/` folder contains the starter project rather than labeled music
examples. The model therefore learns from the tracks already assigned to each
playlist in the local database. It uses no downloaded song audio or external
training service, and keeps uncertain songs for individual review.

Publishing uses the browser's active YouTube Music session with the open-source
`ytmusicapi` adapter. The extension sends the Music site cookies to the local
backend for the publish request; the backend uses them in memory and does not
save or log them. This is an unofficial integration with YouTube Music's
undocumented web API and can need updates if YouTube changes it. Keep the local
backend bound to `127.0.0.1`.

## Try the prototype on another device
The extension currently connects to `127.0.0.1`, so run the backend on the
same computer as the browser. Send your friend `dist/musiccluster-prototype.zip`
and have them extract it before following these steps.

### Linux or macOS
```bash
cd musiccluster
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

### Windows PowerShell
```powershell
cd musiccluster
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r backend/requirements.txt
uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

In Zen, open `about:debugging#/runtime/this-firefox`, choose **This Firefox** →
**Load Temporary Add-on…**, and select `dist/zen/manifest.json` from the
extracted folder. Then sign into YouTube Music, open **Liked Music**, and use
**Import liked songs**, **Classify imported songs**, and **Review playlists**.

To publish playlists, your friend signs into their YouTube Music account in
that browser and clicks **Create YouTube Music playlists** in the dashboard.

## Layout
`extension/` UI, `backend/` API, `classifier/` clustering, `youtube/` adapters,
`database/` persistence, `tests/`.

## Status
Working: popup, tab detection, liked-song page import, local SQLite storage,
initial text clustering, incremental playlist-aware classification, individual
review for unmatched songs, and YouTube Music playlist creation through the
browser session.
