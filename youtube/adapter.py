"""Interface that every YouTube integration must satisfy. No implementation yet."""
from abc import ABC, abstractmethod
from collections.abc import Iterator
from dataclasses import dataclass


@dataclass(frozen=True)
class Track:
    video_id: str
    title: str
    artist: str | None = None
    album: str | None = None
    duration_seconds: int | None = None


class YouTubeAdapter(ABC):
    @abstractmethod
    def liked_tracks(self) -> Iterator[Track]: ...

    @abstractmethod
    def create_playlist(self, title: str, description: str = "") -> str: ...

    @abstractmethod
    def add_to_playlist(self, playlist_id: str, video_id: str) -> None: ...
