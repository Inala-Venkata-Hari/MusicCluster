from contextlib import asynccontextmanager
from urllib.parse import quote

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel, Field

from classifier.clustering import classify_new_tracks, classify_tracks
from database.store import (
    assign_track_to_cluster, create_single_track_cluster, import_tracks, initialize,
    list_clusters, list_tracks, list_unassigned_tracks, mark_track_published,
    published_track_ids, rename_cluster, save_clusters, set_cluster_playlist,
)
from youtube.music_api import (
    YouTubeMusicError, add_playlist_items, create_playlist, library_playlist_ids,
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    initialize()
    yield


app = FastAPI(title="MusicCluster", version="0.7.0", lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"(chrome|moz)-extension://.*",  # pin to your extension ID before Phase 2
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Authorization"],
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": app.version}


class TrackInput(BaseModel):
    video_id: str = Field(min_length=1, max_length=32)
    title: str = Field(min_length=1, max_length=500)
    artist: str | None = Field(default=None, max_length=500)
    album: str | None = Field(default=None, max_length=500)
    duration_seconds: int | None = Field(default=None, ge=0)


class TrackImport(BaseModel):
    tracks: list[TrackInput] = Field(min_length=1, max_length=20000)


@app.post("/tracks/import")
def import_liked_tracks(payload: TrackImport) -> dict[str, int]:
    total = import_tracks([track.model_dump() for track in payload.tracks])
    return {"imported": len(payload.tracks), "total": total}


@app.get("/tracks")
def get_tracks() -> dict[str, list[dict]]:
    return {"tracks": list_tracks()}


@app.post("/classify")
def classify() -> dict:
    tracks = list_tracks()
    if not tracks:
        raise HTTPException(status_code=400, detail="Import liked songs before classifying.")
    existing = list_clusters()
    new_tracks = list_unassigned_tracks()
    if not existing:
        saved = save_clusters(classify_tracks(tracks))
        return {
            "clusters": saved, "track_count": len(tracks), "new_track_count": len(tracks),
            "assigned": len(tracks), "pending": 0, "initial": True,
        }

    decisions = classify_new_tracks(new_tracks, existing)
    assigned = 0
    for decision in decisions:
        cluster_id = decision["cluster_id"]
        if cluster_id and assign_track_to_cluster(decision["track"]["video_id"], cluster_id):
            assigned += 1
    return {
        "clusters": list_clusters(), "track_count": len(tracks),
        "new_track_count": len(new_tracks), "assigned": assigned,
        "pending": len(decisions) - assigned, "initial": False,
    }


@app.get("/clusters")
def get_clusters() -> dict[str, list[dict]]:
    return {"clusters": list_clusters()}


@app.get("/tracks/unassigned")
def get_unassigned_tracks() -> dict[str, list[dict]]:
    decisions = classify_new_tracks(list_unassigned_tracks(), list_clusters())
    return {"tracks": decisions}


class ClusterRename(BaseModel):
    name: str = Field(min_length=1, max_length=150)


class UnassignedPlacement(BaseModel):
    cluster_id: str | None = None
    create_playlist: bool = False
    playlist_name: str | None = Field(default=None, max_length=150)


@app.post("/tracks/{video_id}/placement")
def place_unassigned_track(video_id: str, payload: UnassignedPlacement) -> dict[str, str]:
    unassigned = {track["video_id"]: track for track in list_unassigned_tracks()}
    track = unassigned.get(video_id)
    if not track:
        raise HTTPException(status_code=409, detail="This song is already assigned or no longer exists.")
    if payload.create_playlist:
        if payload.cluster_id:
            raise HTTPException(status_code=422, detail="Choose an existing playlist or create a new one.")
        name = (payload.playlist_name or "").strip()
        if not name:
            name = f"{track['artist']} Mix" if track.get("artist") else track["title"][:150]
        cluster = create_single_track_cluster(video_id, name[:150])
        if not cluster:
            raise HTTPException(status_code=404, detail="Song not found.")
        return cluster
    if not payload.cluster_id:
        raise HTTPException(status_code=422, detail="Choose a playlist or create a new playlist for this song.")
    if not assign_track_to_cluster(video_id, payload.cluster_id):
        raise HTTPException(status_code=404, detail="Song or playlist not found.")
    name = next((cluster["name"] for cluster in list_clusters()
                 if cluster["id"] == payload.cluster_id), "Playlist")
    return {"id": payload.cluster_id, "name": name}


@app.put("/clusters/{cluster_id}")
def update_cluster(cluster_id: str, payload: ClusterRename) -> dict[str, str]:
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Playlist name cannot be blank.")
    if not rename_cluster(cluster_id, name):
        raise HTTPException(status_code=404, detail="Cluster not found.")
    return {"id": cluster_id, "name": name}


class PublishRequest(BaseModel):
    cookie: str = Field(min_length=1, max_length=20000)


@app.post("/clusters/publish")
async def publish_clusters(payload: PublishRequest | None = None):
    if payload is None:
        raise HTTPException(
            status_code=400,
            detail="This dashboard did not send your YouTube Music session. Reload the extension and open a new dashboard tab.",
        )
    clusters = list_clusters()
    if not clusters:
        raise HTTPException(status_code=400, detail="Classify your imported songs first.")
    results = []
    try:
        saved_native_ids = {
            cluster["playlist_id"] for cluster in clusters
            if cluster["playlist_provider"] == "youtube_music" and cluster["playlist_id"]
        }
        existing_native_ids = await library_playlist_ids(payload.cookie) if saved_native_ids else set()
        for cluster in clusters:
            playlist_id = cluster["playlist_id"]
            done = published_track_ids(cluster["id"])
            track_ids = [track["video_id"] for track in cluster["tracks"]]
            created = (
                cluster["playlist_provider"] != "youtube_music"
                or not playlist_id
                or playlist_id not in existing_native_ids
            )
            if created:
                playlist_id = await create_playlist(
                    payload.cookie,
                    cluster["name"][:150],
                    "Created from your liked songs with MusicCluster.",
                    track_ids,
                )
                set_cluster_playlist(cluster["id"], playlist_id, "youtube_music")
                for video_id in track_ids:
                    mark_track_published(cluster["id"], video_id)
                added = len(track_ids)
            else:
                new_ids = [video_id for video_id in track_ids if video_id not in done]
                await add_playlist_items(payload.cookie, playlist_id, new_ids)
                for video_id in new_ids:
                    mark_track_published(cluster["id"], video_id)
                added = len(new_ids)
            results.append({
                "id": cluster["id"], "name": cluster["name"], "playlist_id": playlist_id,
                "url": f"https://music.youtube.com/playlist?list={quote(playlist_id)}",
                "added": added, "created": created,
            })
    except YouTubeMusicError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {"playlists": results}
