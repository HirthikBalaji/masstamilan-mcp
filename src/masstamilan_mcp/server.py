"""MCP server for searching, browsing, and downloading songs from masstamilan.dev."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Annotated, Literal, cast

from mcp.server.mcpserver import Context, MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field

from .client import MassTamilanClient, MassTamilanError

__version__ = "0.1.0"
from .models import (
    AlbumDetails,
    AlbumDownloadResult,
    DownloadResult,
    ListingPage,
    PlaylistDetails,
    PlaylistSummary,
    Quality,
    SearchResults,
    SearchType,
    SongDetails,
)


@dataclass
class AppContext:
    """Shared server state initialized during lifespan."""

    client: MassTamilanClient


@asynccontextmanager
async def app_lifespan(_server: MCPServer[AppContext]) -> AsyncIterator[AppContext]:
    """Create and cleanly close the shared MassTamilan HTTP client."""
    async with MassTamilanClient() as client:
        yield AppContext(client=client)


mcp = MCPServer(
    name="masstamilan",
    instructions=(
        "Search, browse, and download Tamil movie songs and albums from masstamilan.dev. "
        "Always search or inspect an album/song first to obtain exact URLs before downloading. "
        "Default audio quality is 320kbps with automatic fallback if only 128kbps is available."
    ),
    version=__version__,
    lifespan=app_lifespan,
)

READ_ONLY_WEB = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=True,
)

DOWNLOAD_FILE = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=False,
    idempotent_hint=False,
    open_world_hint=True,
)


def _client(ctx: Context[object, AppContext] | None) -> MassTamilanClient:
    if ctx is not None and ctx.request_context is not None:
        lifespan_ctx = ctx.request_context.lifespan_context
        if isinstance(lifespan_ctx, AppContext):
            return lifespan_ctx.client
    raise MassTamilanError("Server context is not initialized.")


@mcp.tool(annotations=READ_ONLY_WEB)
async def search_songs(
    query: Annotated[
        str, Field(description="Movie, song, music director, actor, or lyricist name")
    ],
    search_type: Annotated[
        SearchType,
        Field(
            description="Filter results: 'all', 'movie', 'track', 'music', 'artist', or 'lyricist'"
        ),
    ] = "all",
    page: Annotated[int, Field(ge=1, description="Page number for full search results")] = 1,
    quick: Annotated[
        bool,
        Field(
            description=(
                "If true, use the fast autocomplete JSON endpoint (top matches per category)"
            )
        ),
    ] = False,
    ctx: Context[object, AppContext] | None = None,
) -> SearchResults:
    """Search masstamilan.dev for movies/albums, songs, music directors, actors, and lyricists."""
    return await _client(ctx).search(query=query, search_type=search_type, page=page, quick=quick)


@mcp.tool(annotations=READ_ONLY_WEB)
async def get_latest_albums(
    page: Annotated[int, Field(ge=1, description="Page number (10 albums per page)")] = 1,
    ctx: Context[object, AppContext] | None = None,
) -> ListingPage:
    """List the latest Tamil movie/album song releases on masstamilan.dev."""
    return await _client(ctx).get_latest_albums(page=page)


@mcp.tool(annotations=READ_ONLY_WEB)
async def browse_artist_or_category(
    url_or_path: Annotated[
        str,
        Field(
            description=(
                "Path or URL for a music director, actor, lyricist, or year listing "
                "(e.g., '/music/anirudh-ravichander', '/browse-by-year/2026', '/movie-index')"
            )
        ),
    ],
    page: Annotated[int, Field(ge=1, description="Page number")] = 1,
    ctx: Context[object, AppContext] | None = None,
) -> ListingPage:
    """Browse paginated albums on a music director, actor, lyricist, or year page."""
    return await _client(ctx).browse_listing(url_or_path=url_or_path, page=page)


@mcp.tool(annotations=READ_ONLY_WEB)
async def get_playlists(ctx: Context[object, AppContext] | None = None) -> list[PlaylistSummary]:
    """List curated playlists available on masstamilan.dev (e.g., Top 100, artist Top 50)."""
    return await _client(ctx).get_playlists()


@mcp.tool(annotations=READ_ONLY_WEB)
async def get_playlist_tracks(
    playlist_url: Annotated[
        str,
        Field(description="Playlist path or URL (e.g., '/playlists/top-100-trending-7d')"),
    ],
    ctx: Context[object, AppContext] | None = None,
) -> PlaylistDetails:
    """Get all ordered tracks and their album links from a curated masstamilan.dev playlist."""
    return await _client(ctx).get_playlist_details(playlist_url)


@mcp.tool(annotations=READ_ONLY_WEB)
async def get_album_details(
    album_url: Annotated[
        str,
        Field(
            description="Album path or URL (e.g., '/master-songs' or 'https://www.masstamilan.dev/master-songs')"
        ),
    ],
    ctx: Context[object, AppContext] | None = None,
) -> AlbumDetails:
    """Get full album metadata, ZIP download options, and the track list for a movie/album."""
    return await _client(ctx).get_album_details(album_url)


@mcp.tool(annotations=READ_ONLY_WEB)
async def get_song_details(
    song_url: Annotated[
        str,
        Field(
            description="Song page path or URL (e.g., '/794/kanave-kanave-starmusiq-mp3-song-2')"
        ),
    ],
    ctx: Context[object, AppContext] | None = None,
) -> SongDetails:
    """Get metadata, parent album link, and available bitrates for an individual song page."""
    return await _client(ctx).get_song_details(song_url)


@mcp.tool(annotations=DOWNLOAD_FILE)
async def download_song(
    url_or_path: Annotated[
        str,
        Field(
            description=(
                "Song page URL/path (e.g., '/794/kanave-kanave-starmusiq-mp3-song-2') "
                "OR an album page URL/path when paired with track_number or track_name."
            )
        ),
    ],
    quality: Annotated[
        Quality, Field(description="Preferred MP3 bitrate: '320kbps' or '128kbps'")
    ] = "320kbps",
    output_dir: Annotated[
        str | None,
        Field(
            description=(
                "Destination directory path. Defaults to MASSTAMILAN_DOWNLOAD_DIR env var "
                "or './downloads' in the server working directory."
            )
        ),
    ] = None,
    track_number: Annotated[
        int | None,
        Field(ge=1, description="1-based track number when downloading from an album URL"),
    ] = None,
    track_name: Annotated[
        str | None,
        Field(
            description="Track title (exact or partial match) when downloading from an album URL"
        ),
    ] = None,
    filename: Annotated[
        str | None,
        Field(
            description=(
                "Optional custom filename (e.g., 'my-song.mp3'); defaults to server filename"
            )
        ),
    ] = None,
    overwrite: Annotated[bool, Field(description="Whether to overwrite an existing file")] = False,
    ctx: Context[object, AppContext] | None = None,
) -> DownloadResult:
    """Download a single MP3 song from masstamilan.dev to local disk."""

    async def report(written: int, total: int | None) -> None:
        if ctx is not None and total:
            await ctx.report_progress(progress=written, total=total)

    return await _client(ctx).download_song(
        url_or_path=url_or_path,
        quality=quality,
        output_dir=output_dir,
        track_number=track_number,
        track_name=track_name,
        filename=filename,
        overwrite=overwrite,
        progress_cb=report,
    )


@mcp.tool(annotations=DOWNLOAD_FILE)
async def download_album(
    album_url: Annotated[
        str,
        Field(description="Album page path or URL (e.g., '/master-songs')"),
    ],
    quality: Annotated[
        Quality, Field(description="Preferred bitrate: '320kbps' or '128kbps'")
    ] = "320kbps",
    output_dir: Annotated[
        str | None,
        Field(
            description=(
                "Destination directory path. Defaults to MASSTAMILAN_DOWNLOAD_DIR env var "
                "or './downloads' in the server working directory."
            )
        ),
    ] = None,
    as_zip: Annotated[
        bool,
        Field(
            description=(
                "If true (default), download the full album ZIP archive when available. "
                "If false, download every track individually into an album subfolder."
            )
        ),
    ] = True,
    overwrite: Annotated[bool, Field(description="Whether to overwrite existing files")] = False,
    ctx: Context[object, AppContext] | None = None,
) -> AlbumDownloadResult:
    """Download an entire album from masstamilan.dev either as a ZIP archive or individual MP3s."""

    async def report(done: int, total: int | None) -> None:
        if ctx is not None and total:
            await ctx.report_progress(progress=done, total=total)

    return await _client(ctx).download_album(
        url_or_path=album_url,
        quality=quality,
        output_dir=output_dir,
        as_zip=as_zip,
        overwrite=overwrite,
        progress_cb=report,
    )


def _configure_logging(level_name: str) -> None:
    level = getattr(logging, level_name.upper(), logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        stream=sys.stderr,
        force=True,
    )


def main(argv: list[str] | None = None) -> None:
    """Run the MassTamilan MCP server."""
    parser = argparse.ArgumentParser(
        prog="masstamilan-mcp",
        description=(
            "MCP server for searching, browsing, and downloading songs from masstamilan.dev"
        ),
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "--transport",
        choices=["stdio", "sse", "streamable-http"],
        default=os.environ.get("MASSTAMILAN_TRANSPORT", "stdio"),
        help="MCP transport protocol (default: stdio)",
    )
    parser.add_argument(
        "--download-dir",
        default=None,
        help="Default download directory (overrides MASSTAMILAN_DOWNLOAD_DIR)",
    )
    parser.add_argument(
        "--log-level",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        default=os.environ.get("MASSTAMILAN_LOG_LEVEL", "WARNING"),
        help="Logging level written to stderr (default: WARNING)",
    )
    args = parser.parse_args(argv)

    if args.download_dir:
        os.environ["MASSTAMILAN_DOWNLOAD_DIR"] = args.download_dir

    _configure_logging(args.log_level)
    transport = cast(Literal["stdio", "sse", "streamable-http"], args.transport)
    mcp.run(transport=transport)
