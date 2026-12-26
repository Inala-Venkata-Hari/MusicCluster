"""Deterministic text-similarity clustering for locally imported tracks."""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from collections.abc import Iterable

STOP_WORDS = {
    "a", "an", "and", "are", "audio", "feat", "featuring", "ft", "in", "is",
    "it", "live", "lyrics", "official", "of", "on", "remaster", "the", "to",
    "vevo", "video", "with", "you", "your",
}
TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokens(value: str | None) -> list[str]:
    if not value:
        return []
    return [token for token in TOKEN_RE.findall(value.casefold()) if token not in STOP_WORDS]


def _features(track: dict) -> Counter[str]:
    result: Counter[str] = Counter()
    result.update(f"t:{word}" for word in _tokens(track.get("title")))
    result.update(f"a:{word}" for word in _tokens(track.get("artist")) for _ in range(2))
    result.update(f"l:{word}" for word in _tokens(track.get("album")) for _ in range(2))
    return result


def _tfidf(documents: list[Counter[str]]) -> list[dict[str, float]]:
    document_frequency: Counter[str] = Counter()
    for document in documents:
        document_frequency.update(document.keys())
    count = max(1, len(documents))
    vectors = []
    for document in documents:
        vector = {
            term: (1 + math.log(weight)) * (math.log((1 + count) / (1 + document_frequency[term])) + 1)
            for term, weight in document.items()
        }
        norm = math.sqrt(sum(value * value for value in vector.values()))
        vectors.append({term: value / norm for term, value in vector.items()} if norm else {})
    return vectors


def _cosine(left: dict[str, float], right: dict[str, float]) -> float:
    if len(left) > len(right):
        left, right = right, left
    return sum(value * right.get(term, 0.0) for term, value in left.items())


def _centroid(vectors: Iterable[dict[str, float]]) -> dict[str, float]:
    total: defaultdict[str, float] = defaultdict(float)
    size = 0
    for vector in vectors:
        size += 1
        for term, value in vector.items():
            total[term] += value
    if not size:
        return {}
    norm = math.sqrt(sum(value * value for value in total.values()))
    return {term: value / norm for term, value in total.items()} if norm else {}


def _kmeans(vectors: list[dict[str, float]], k: int) -> list[list[int]]:
    first = max(range(len(vectors)), key=lambda index: (len(vectors[index]), -index))
    seeds = [first]
    while len(seeds) < k:
        candidate = max(
            (index for index in range(len(vectors)) if index not in seeds),
            key=lambda index: (min(1 - _cosine(vectors[index], vectors[seed]) for seed in seeds), -index),
        )
        seeds.append(candidate)
    centers = [vectors[index] for index in seeds]
    assignments = [-1] * len(vectors)
    for _ in range(30):
        groups = [[] for _ in range(k)]
        current = []
        for index, vector in enumerate(vectors):
            group = max(range(k), key=lambda center: (_cosine(vector, centers[center]), -center))
            groups[group].append(index)
            current.append(group)
        updated = [_centroid(vectors[index] for index in group) if group else centers[i]
                   for i, group in enumerate(groups)]
        if current == assignments:
            break
        assignments, centers = current, updated
    return [group for group in groups if group]


def _label(tracks: list[dict], indices: list[int], number: int) -> str:
    subset = [tracks[index] for index in indices]
    artists = Counter((track.get("artist") or "").strip() for track in subset)
    artist, artist_count = artists.most_common(1)[0] if artists else ("", 0)
    if artist and artist_count >= max(2, math.ceil(len(subset) * 0.6)):
        return f"{artist} Mix"
    albums = Counter((track.get("album") or "").strip() for track in subset)
    album, album_count = albums.most_common(1)[0] if albums else ("", 0)
    if album and album_count >= max(2, math.ceil(len(subset) * 0.6)):
        return album
    if len(tracks) == 1:
        return "Liked songs"
    return f"Similar songs {number}"


def classify_tracks(tracks: list[dict]) -> list[dict]:
    ordered = sorted(tracks, key=lambda track: (track.get("video_id", ""), track.get("title", "")))
    if not ordered:
        return []
    if len(ordered) == 1:
        groups = [[0]]
    else:
        target = min(8, max(2, round(math.sqrt(len(ordered) / 2))))
        documents = [_features(track) for track in ordered]
        vectors = _tfidf(documents)
        if not any(vectors):
            groups = [list(range(len(ordered)))]
        else:
            groups = _kmeans(vectors, min(target, len(ordered)))
    result = []
    used_names: Counter[str] = Counter()
    for number, indices in enumerate(sorted(groups, key=lambda group: min(group)), 1):
        name = _label(ordered, indices, number)
        used_names[name.casefold()] += 1
        if used_names[name.casefold()] > 1:
            name = f"{name} {used_names[name.casefold()]}"
        result.append({"name": name, "tracks": [ordered[index] for index in indices]})
    return result


def _jaccard(left: set[str], right: set[str]) -> float:
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


class PlaylistTextModel:
    """Playlist-aware TF-IDF nearest-centroid model trained from current groups."""

    def __init__(self, groups: list[dict], minimum_score: float = 0.34,
                 minimum_margin: float = 0.06):
        self.minimum_score = minimum_score
        self.minimum_margin = minimum_margin
        self.profiles = []
        documents = [_features(member) for group in groups for member in group["tracks"]]
        frequency: Counter[str] = Counter()
        for document in documents:
            frequency.update(document.keys())
        self.document_count = len(documents) + 1
        self.frequency = frequency

        offset = 0
        for group in groups:
            members = group["tracks"]
            size = len(members)
            vectors = [self._vector(document) for document in documents[offset:offset + size]]
            self.profiles.append({
                "group": group,
                "center": _centroid(vectors),
                "artists": {token for member in members for token in _tokens(member.get("artist"))},
                "albums": {token for member in members for token in _tokens(member.get("album"))},
                "titles": {token for member in members for token in _tokens(member.get("title"))},
            })
            offset += size

    def _vector(self, document: Counter[str]) -> dict[str, float]:
        weighted = {
            term: (1 + math.log(weight)) *
            (math.log((1 + self.document_count) / (1 + self.frequency[term])) + 1)
            for term, weight in document.items()
        }
        norm = math.sqrt(sum(value * value for value in weighted.values()))
        return {term: value / norm for term, value in weighted.items()} if norm else {}

    def predict(self, track: dict) -> dict:
        if not self.profiles:
            return {"cluster_id": None, "confidence": 0.0, "suggestions": []}
        vector = self._vector(_features(track))
        artists = set(_tokens(track.get("artist")))
        albums = set(_tokens(track.get("album")))
        titles = set(_tokens(track.get("title")))
        ranked = []
        for profile in self.profiles:
            text_similarity = _cosine(vector, profile["center"])
            score = (
                0.55 * text_similarity
                + 0.25 * _jaccard(artists, profile["artists"])
                + 0.15 * _jaccard(albums, profile["albums"])
                + 0.05 * _jaccard(titles, profile["titles"])
            )
            ranked.append((profile["group"], score))
        ranked.sort(key=lambda item: (-item[1], item[0]["id"]))
        suggestions = [
            {"cluster_id": group["id"], "name": group["name"], "score": round(score, 3)}
            for group, score in ranked[:3]
        ]
        best_score = ranked[0][1]
        next_score = ranked[1][1] if len(ranked) > 1 else 0.0
        accepted = (
            best_score >= self.minimum_score
            and best_score - next_score >= self.minimum_margin
        )
        return {
            "cluster_id": ranked[0][0]["id"] if accepted else None,
            "confidence": round(best_score, 3),
            "suggestions": suggestions,
        }


def suggest_group(track: dict, groups: list[dict], minimum_score: float = 0.34,
                  minimum_margin: float = 0.06) -> dict:
    return PlaylistTextModel(groups, minimum_score, minimum_margin).predict(track)


def classify_new_tracks(tracks: list[dict], groups: list[dict]) -> list[dict]:
    """Train once from current playlist members and decide independently per song."""
    model = PlaylistTextModel(groups)
    return [{"track": track, **model.predict(track)} for track in tracks]
