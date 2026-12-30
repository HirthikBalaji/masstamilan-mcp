"""Tests for the MassTamilan MCP server using the official MCP Client."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
import respx
from mcp import Client
from mcp.types import TextContent

from masstamilan_mcp.server import mcp

SAMPLE_ALBUM_HTML = """
<html>
<body>
  <header>
    <h1>Por Paravai Tamil Mp3 Songs Download</h1>
    <p>Download Por Paravai 2026 tamil movie mp3 songs from MassTamilan.com.</p>
  </header>
  <article class="post-content">
    <div class="ih">
      <figure class="ib"><img src="/i/por-paravai-tamil-2026.jpg" /></figure>
      <fieldset>
        <legend>Movie Information</legend>
        <b>Music:</b> Midhun Narayanan<br/>
        <b>Year:</b> 2026<br/>
        <b>Language:</b> Tamil
      </fieldset>
    </div>
    <h2 class="za normal">
      <a class="dlink" href="/d/TOKEN/1798726331/zip320/6595"><span><b>320kbps ZIP</b> (41.0&nbsp;MB)</span></a>
    </h2>
    <table id="tl">
      <tbody>
        <tr><th>Track Name</th><th>Play</th><th>Download</th></tr>
        <tr>
          <td>
            <span>1</span>.
            <span><h2 class="nostyle"><span><a href="/6595/vinnum-mannum-mp3-song">Vinnum Mannum</a></span></h2><br/>
            <b>Artists: </b><span>Midhun Narayanan, Chinmayi</span><br/>
            <b>Length: </b><span>04:59</span></span>
          </td>
          <td><button type="button" data-play="47945"></button></td>
          <td>
            <a class="dlink" href="/d/TOKEN/1798726331/d320_cdn/47945/0"><span><b>320kbps</b> (11.4&nbsp;MB)</span></a>
          </td>
        </tr>
      </tbody>
    </table>
  </article>
</body>
</html>
"""


@pytest.mark.asyncio
async def test_mcp_lists_expected_tools() -> None:
    tools = await mcp.list_tools()
    names = {t.name for t in tools}
    assert names == {
        "search_songs",
        "get_latest_albums",
        "browse_artist_or_category",
        "get_playlists",
        "get_playlist_tracks",
        "get_album_details",
        "get_song_details",
        "download_song",
        "download_album",
    }


@pytest.mark.asyncio
@respx.mock
async def test_mcp_client_end_to_end_album_and_download(tmp_path: Path) -> None:
    respx.get("https://www.masstamilan.dev/por-paravai-2026-songs").mock(
        return_value=httpx.Response(200, text=SAMPLE_ALBUM_HTML)
    )
    respx.get("https://www.masstamilan.dev/d/TOKEN/1798726331/d320_cdn/47945/0").mock(
        return_value=httpx.Response(
            200,
            content=b"MP3-DATA",
            headers={"Content-Disposition": 'attachment; filename="Vinnum-Mannum.mp3"'},
        )
    )

    async with Client(mcp) as client:
        listed = await client.list_tools()
        assert len(listed.tools) == 9

        album_res = await client.call_tool(
            "get_album_details",
            {"album_url": "/por-paravai-2026-songs"},
        )
        assert not album_res.is_error
        assert isinstance(album_res.content[0], TextContent)
        album_data = json.loads(album_res.content[0].text)
        assert album_data["title"] == "Por Paravai"
        assert len(album_data["tracks"]) == 1

        dl_res = await client.call_tool(
            "download_song",
            {
                "url_or_path": "/por-paravai-2026-songs",
                "track_number": 1,
                "output_dir": str(tmp_path),
            },
        )
        assert not dl_res.is_error
        assert isinstance(dl_res.content[0], TextContent)
        dl_data = json.loads(dl_res.content[0].text)
        assert dl_data["file_name"] == "Vinnum-Mannum.mp3"
        assert (tmp_path / "Vinnum-Mannum.mp3").read_bytes() == b"MP3-DATA"
