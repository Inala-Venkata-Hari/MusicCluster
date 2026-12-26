"""Local Google OAuth and YouTube Data API helpers."""
from __future__ import annotations

import json
import secrets
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent
CLIENT_FILE = ROOT / "client_secret.json"
TOKEN_FILE = ROOT.parent / "database" / "youtube_token.json"
REDIRECT_URI = "http://127.0.0.1:8000/auth/callback"
SCOPE = "https://www.googleapis.com/auth/youtube"
AUTHORIZATION_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
API_ROOT = "https://www.googleapis.com/youtube/v3"
pending_states: set[str] = set()


class OAuthSetupError(Exception):
    pass


def client_credentials() -> dict[str, str]:
    if not CLIENT_FILE.exists():
        raise OAuthSetupError(
            "Add your Google OAuth client JSON at youtube/client_secret.json. "
            "See the OAuth setup instructions in README.md."
        )
    try:
        raw = json.loads(CLIENT_FILE.read_text())
        client = raw.get("installed") or raw.get("web") or raw
        client_id = client["client_id"]
        client_secret = client["client_secret"]
    except (ValueError, KeyError, TypeError) as exc:
        raise OAuthSetupError("The Google OAuth client JSON is invalid.") from exc
    return {"client_id": client_id, "client_secret": client_secret}


def authorization_url() -> str:
    from urllib.parse import urlencode

    credentials = client_credentials()
    state = secrets.token_urlsafe(32)
    pending_states.add(state)
    return AUTHORIZATION_ENDPOINT + "?" + urlencode({
        "client_id": credentials["client_id"],
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "scope": SCOPE,
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
    })


def verify_state(state: str | None) -> bool:
    if not state or state not in pending_states:
        return False
    pending_states.remove(state)
    return True


def save_token(token: dict) -> None:
    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    token["saved_at"] = int(time.time())
    TOKEN_FILE.write_text(json.dumps(token, indent=2))
    TOKEN_FILE.chmod(0o600)


def is_connected() -> bool:
    return TOKEN_FILE.exists()


async def exchange_code(code: str) -> None:
    credentials = client_credentials()
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(TOKEN_ENDPOINT, data={
            "code": code,
            "client_id": credentials["client_id"],
            "client_secret": credentials["client_secret"],
            "redirect_uri": REDIRECT_URI,
            "grant_type": "authorization_code",
        })
    if response.is_error:
        raise OAuthSetupError(f"Google token exchange failed: {response.text[:500]}")
    save_token(response.json())


async def access_token() -> str:
    if not TOKEN_FILE.exists():
        raise OAuthSetupError("Connect your Google account before publishing playlists.")
    token = json.loads(TOKEN_FILE.read_text())
    if token.get("access_token") and int(token.get("saved_at", 0)) + int(token.get("expires_in", 0)) > time.time() + 60:
        return token["access_token"]
    refresh_token = token.get("refresh_token")
    if not refresh_token:
        raise OAuthSetupError("Google did not provide a refresh token. Reconnect the account.")
    credentials = client_credentials()
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(TOKEN_ENDPOINT, data={
            "client_id": credentials["client_id"],
            "client_secret": credentials["client_secret"],
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        })
    if response.is_error:
        raise OAuthSetupError("Google token refresh failed. Reconnect the account.")
    refreshed = response.json()
    refreshed["refresh_token"] = refresh_token
    save_token(refreshed)
    return refreshed["access_token"]


async def youtube_request(method: str, endpoint: str, *, params: dict | None = None,
                          body: dict | None = None) -> dict:
    token = await access_token()
    async with httpx.AsyncClient(timeout=40) as client:
        response = await client.request(
            method,
            f"{API_ROOT}/{endpoint}",
            params=params,
            json=body,
            headers={"Authorization": f"Bearer {token}"},
        )
    if response.status_code == 401:
        TOKEN_FILE.unlink(missing_ok=True)
        raise OAuthSetupError("Google authorization expired. Reconnect your account.")
    if response.is_error:
        try:
            message = response.json().get("error", {}).get("message", response.text)
        except ValueError:
            message = response.text
        raise OAuthSetupError(f"YouTube API error ({response.status_code}): {message[:400]}")
    return response.json()
