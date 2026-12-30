"""Data models for MassTamilan MCP server."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Quality = Literal["320kbps", "128kbps"]
SearchType = Literal["all", "movie", "track", "music", "artist", "lyricist"]


class DownloadOption(BaseModel):
    """A downloadable file option (MP3 or ZIP) for a specific bitrate."""

    quality: str = Field(description="Bitrate label such as '320kbps' or '128kbps'")
    size: str | None = Field(default=None, description="Human-readable file size if listed")
    download_path: str = Field(description="Site-relative download path (/d/...)")


class TrackInfo(BaseModel):
    """Metadata and download options for a single song."""

    track_number: int | None = None
    title: str
    song_url: str | None = None
    track_id: str | None = None
    artists: str | None = None
    length: str | None = None
    downloads: str | None = None
    options: list[DownloadOption] = Field(default_factory=list)


class AlbumSummary(BaseModel):
    """Compact album card returned in search results, latest updates, and listings."""

    title: str
    url: str
    poster_url: str | None = None
    starring: str | None = None
    music: str | None = None
    director: str | None = None
    lyricists: str | None = None


class AlbumDetails(BaseModel):
    """Full album details including metadata, ZIP archives, and track list."""

    title: str
    url: str
    description: str | None = None
    poster_url: str | None = None
    starring: str | None = None
    music: str | None = None
    director: str | None = None
    lyricists: str | None = None
    year: str | None = None
    language: str | None = None
    zip_options: list[DownloadOption] = Field(default_factory=list)
    tracks: list[TrackInfo] = Field(default_factory=list)


class SongDetails(BaseModel):
    """Full details for an individual song page."""

    title: str
    url: str
    album_title: str | None = None
    album_url: str | None = None
    poster_url: str | None = None
    metadata: dict[str, str] = Field(default_factory=dict)
    track: TrackInfo | None = None
    album_zip_options: list[DownloadOption] = Field(default_factory=list)


class SearchItem(BaseModel):
    """A non-movie search result item (song, music director, actor, or lyricist)."""

    name: str
    url: str
    subtitle: str | None = None
    language: str = "Tamil"


class SearchResults(BaseModel):
    """Structured results from MassTamilan search."""

    query: str
    search_type: str
    page: int = 1
    movies: list[AlbumSummary] = Field(default_factory=list)
    songs: list[SearchItem] = Field(default_factory=list)
    music_directors: list[SearchItem] = Field(default_factory=list)
    actors: list[SearchItem] = Field(default_factory=list)
    lyricists: list[SearchItem] = Field(default_factory=list)
    other_languages: list[SearchItem] = Field(default_factory=list)
    pagination_info: str | None = None
    total_pages: int | None = None


class ListingPage(BaseModel):
    """Paginated listing of albums (latest updates, music director, year, etc.)."""

    title: str | None = None
    url: str
    page: int = 1
    pagination_info: str | None = None
    total_pages: int | None = None
    albums: list[AlbumSummary] = Field(default_factory=list)


class PlaylistSummary(BaseModel):
    """Summary of a curated playlist."""

    name: str
    url: str
    description: str | None = None
    meta: str | None = None
    poster_url: str | None = None


class PlaylistTrack(BaseModel):
    """A single entry inside a curated playlist."""

    position: int
    title: str
    album_title: str | None = None
    album_url: str | None = None
    artists: str | None = None
    track_id: str | None = None


class PlaylistDetails(BaseModel):
    """Full curated playlist with ordered tracks."""

    name: str
    url: str
    description: str | None = None
    meta: str | None = None
    poster_url: str | None = None
    tracks: list[PlaylistTrack] = Field(default_factory=list)


class DownloadResult(BaseModel):
    """Result of downloading a single MP3 or ZIP file."""

    title: str
    quality: str
    file_path: str
    file_name: str
    bytes_written: int
    skipped: bool = False
    source_url: str
    resolved_cdn_url: str | None = None
    message: str | None = None


class AlbumDownloadResult(BaseModel):
    """Result of downloading an album (as ZIP or individual tracks)."""

    album_title: str
    album_url: str
    mode: Literal["zip", "tracks"]
    quality: str
    output_dir: str
    files: list[DownloadResult] = Field(default_factory=list)
    failed_tracks: list[str] = Field(default_factory=list)
