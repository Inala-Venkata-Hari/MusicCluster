"""YouTube Music playlist operations using the active browser session.

ytmusicapi emulates YouTube Music's undocumented web API. The cookie header is
accepted per request and is never written to disk by this adapter.
"""
from __future__ import annotations

import asyncio

from ytmusicapi import YTMusic
from ytmusicapi.helpers import get_authorization, sapisid_from_cookie


class YouTubeMusicError(Exception):
    pass


def _client(cookie: str) -> YTMusic:
    if not cookie or "__Secure-3PAPISID=" not in cookie:
        raise YouTubeMusicError(
            "No active YouTube Music session was found. Sign in to music.youtube.com and try again."
        )
    origin = "https://music.youtube.com"
    auth = {
        "cookie": cookie,
        "origin": origin,
        "x-goog-authuser": "0",
        "authorization": get_authorization(sapisid_from_cookie(cookie) + " " + origin),
    }
    return YTMusic(auth=auth)


def _create_playlist(cookie: str, title: str, description: str, video_ids: list[str]) -> str:
    result = _client(cookie).create_playlist(
        title=title,
        description=description,
        privacy_status="PRIVATE",
        video_ids=video_ids,
    )
    if isinstance(result, str) and result:
        return result
    raise YouTubeMusicError(f"YouTube Music did not return a playlist ID: {result}")


def _add_playlist_items(cookie: str, playlist_id: str, video_ids: list[str]) -> None:
    if not video_ids:
        return
    result = _client(cookie).add_playlist_items(playlist_id, video_ids)
    if isinstance(result, dict) and "SUCCEEDED" not in str(result.get("status", "")):
        raise YouTubeMusicError(f"YouTube Music did not add the songs: {result}")
    if isinstance(result, str) and "SUCCEEDED" not in result:
        raise YouTubeMusicError(f"YouTube Music did not add the songs: {result}")


def _library_playlist_ids(cookie: str) -> set[str]:
    playlists = _client(cookie).get_library_playlists(limit=None)
    return {item["playlistId"] for item in playlists if item.get("playlistId")}


async def create_playlist(cookie: str, title: str, description: str, video_ids: list[str]) -> str:
    try:
        return await asyncio.to_thread(_create_playlist, cookie, title, description, video_ids)
    except YouTubeMusicError:
        raise
    except Exception as exc:
        raise YouTubeMusicError(f"YouTube Music playlist creation failed: {exc}") from exc


async def add_playlist_items(cookie: str, playlist_id: str, video_ids: list[str]) -> None:
    try:
        await asyncio.to_thread(_add_playlist_items, cookie, playlist_id, video_ids)
    except YouTubeMusicError:
        raise
    except Exception as exc:
        raise YouTubeMusicError(f"YouTube Music could not add songs: {exc}") from exc


async def library_playlist_ids(cookie: str) -> set[str]:
    try:
        return await asyncio.to_thread(_library_playlist_ids, cookie)
    except YouTubeMusicError:
        raise
    except Exception as exc:
        raise YouTubeMusicError(f"Could not check your YouTube Music playlists: {exc}") from exc
