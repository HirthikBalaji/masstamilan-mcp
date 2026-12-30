"""Unit tests for masstamilan_mcp.client parsers, validation, and downloads."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
import respx

from masstamilan_mcp.client import (
    CloudflareChallengeError,
    InvalidURLError,
    MassTamilanClient,
    MassTamilanError,
    NotFoundError,
    normalize_site_url,
    parse_album_html,
    parse_autocomplete_json,
    parse_listing_html,
    parse_playlist_detail_html,
    parse_playlists_html,
    parse_search_html,
    parse_song_html,
    sanitize_filename,
)

ALBUM_HTML = """
<html>
<body>
  <header>
    <h1>Por Paravai Tamil Mp3 Songs Download</h1>
    <p>Download Por Paravai 2026 tamil movie mp3 songs from MassTamilan.com.</p>
  </header>
  <article class="post-content">
    <div class="ih">
      <figure class="ib">
        <img src="/i/por-paravai-tamil-2026.jpg" alt="Por Paravai" />
      </figure>
      <fieldset>
        <legend>Movie Information</legend>
        <b>Starring:</b> <a href="/artist/vasanth-selvam">Vasanth Selvam</a>, <a href="/artist/dhanaya-ananya">Dhanaya Ananya</a><br/>
        <b>Music:</b> <a href="/music/midhun-narayanan">Midhun Narayanan</a><br/>
        <b>Director:</b> Muthukrishnan Palani<br/>
        <b>Lyricists:</b> <a href="/lyricist/yugabharathi">Yugabharathi</a><br/>
        <b>Year:</b> <a href="/browse-by-year/2026">2026</a><br/>
        <b>Language:</b> <a href="/tamil-songs">Tamil</a>
      </fieldset>
    </div>
    <h2 class="za normal">
      <a class="dlink" href="/d/TOKEN/1798726331/zip320/6595"><span><b>320kbps ZIP</b> (41.0&nbsp;MB)</span></a>
      <a class="dlink" href="/d/TOKEN/1798726331/zip128/6595"><span><b>128kbps ZIP</b> (16.5&nbsp;MB)</span></a>
    </h2>
    <table id="tl">
      <tbody>
        <tr><th>Track Name</th><th>Play</th><th>Download</th></tr>
        <tr>
          <td>
            <span>1</span>.
            <span><h2 class="nostyle"><span><a href="/6595/vinnum-mannum-mp3-song">Vinnum Mannum</a></span></h2><br/>
            <b>Artists: </b><span>Midhun Narayanan, Chinmayi</span><br/>
            <b>Length: </b><span>04:59</span><br/>
            <b>Downloads: </b><span class="dl-count">1,698</span></span>
          </td>
          <td><button type="button" data-play="47945"></button></td>
          <td>
            <a class="dlink" href="/d/TOKEN/1798726331/d128_cdn/47945/0"><span><b>128kbps</b> (4.6&nbsp;MB)</span></a>
            <a class="dlink" href="/d/TOKEN/1798726331/d320_cdn/47945/0"><span><b>320kbps</b> (11.4&nbsp;MB)</span></a>
          </td>
        </tr>
        <tr>
          <td>
            <span>2</span>.
            <span><h2 class="nostyle"><span><a href="/6595/aayiram-poo-mp3-song">Aayiram Poo</a></span></h2><br/>
            <b>Artists: </b><span>Haricharan</span><br/>
            <b>Length: </b><span>04:17</span>
          </td>
          <td><button type="button" data-play="47946"></button></td>
          <td>
            <a class="dlink" href="/d/TOKEN/1798726331/d128_cdn/47946/0"><span><b>128kbps</b> (4.0&nbsp;MB)</span></a>
          </td>
        </tr>
      </tbody>
    </table>
  </article>
</body>
</html>
"""

SONG_HTML = """
<html>
<body>
  <header>
    <h1>Kanave Kanave Song Download from David (2013)</h1>
    <p>Download Kanave Kanave from <a href="/david-songs-2">David</a>.</p>
  </header>
  <article class="post-content">
    <div class="ih">
      <figure class="ib"><img src="/i/david-2013.jpg" /></figure>
      <fieldset>
        <legend>Track Information</legend>
        <b>Music:</b> Anirudh<br/>
        <b>Year:</b> 2013<br/>
        <b>Length:</b> 04:46<br/>
      </fieldset>
    </div>
    <table id="tl">
      <tbody>
        <tr><th>Track Name</th><th>Play</th><th>Download</th></tr>
        <tr>
          <td>
            <h2 class="nostyle"><span>Kanave Kanave </span></h2><br/>
            <b>Artists: </b><span>Anirudh</span><br/>
            <b>Length: </b><span>04:46</span><br/>
            <b>Downloads: </b><span class="dl-count">59,84,708</span>
          </td>
          <td><button type="button" data-play="15780"></button></td>
          <td>
            <a class="dlink" href="/d/T2/1798726365/d128_cdn/15780/0"><span><b>128kbps</b> (5.3&nbsp;MB)</span></a>
            <a class="dlink" href="/d/T2/1798726365/d320_cdn/15780/0"><span><b>320kbps</b> (9.1&nbsp;MB)</span></a>
          </td>
        </tr>
      </tbody>
    </table>
    <h2 class="za normal">
      <a class="dlink" href="/d/T2/1798726365/zip320/794"><span><b>320kbps ZIP</b> (65.9&nbsp;MB)</span></a>
    </h2>
  </article>
</body>
</html>
"""

SEARCH_HTML = """
<html>
<body>
  <section class="srg">
    <h2 class="srh">Music Directors</h2>
    <ul class="srl">
      <li><a href="/music/anirudh-ravichander?ref=search">Anirudh Ravichander</a><span class="sm srm">81 movies</span></li>
    </ul>
  </section>
  <section class="srg">
    <h2 class="srh">Movies</h2>
    <div class="gw">
      <div class="a-i">
        <a href="/master-songs?ref=search">
          <img src="/i/master-tamil-2021.jpg" />
          <div class="mw0">
            <h2>Master</h2>
            <p><b>Starring:</b> Vijay<br/><b>Music:</b> Anirudh Ravichander</p>
          </div>
        </a>
      </div>
    </div>
  </section>
  <section class="srg">
    <h2 class="srh">Songs</h2>
    <ul class="srl">
      <li><a href="/794/kanave-kanave-starmusiq-mp3-song-2?ref=search">Kanave Kanave</a><span class="sm srm">David · 2013</span></li>
      <li><a href="https://mp3chetta.com/4892/kanave?ref=search">Kanave</a><span class="lgp">Malayalam</span><span class="sm srm">Pallotty · 2024</span></li>
    </ul>
  </section>
</body>
</html>
"""

PLAYLISTS_HTML = """
<html><body>
  <a href="/playlists/top-100-songs" class="pl-box">
    <div><img src="/pi/all-time-songs.jpg" /></div>
    <div class="pl-info">
      <p class="bold pl-name">Top 100</p>
      <p class="pl-desc">All time top 100 tracks</p>
      <p class="pl-meta i">100 songs</p>
    </div>
  </a>
</body></html>
"""

PLAYLIST_DETAIL_HTML = """
<html><body>
  <header class="pl-head">
    <picture class="pl-cover"><img src="/pi/anirudh.jpg" /></picture>
    <div class="pl-about">
      <h1>Anirudh Maxxx</h1>
      <p>Top 50 Anirudh hits</p>
      <p class="pl-meta">50 songs</p>
    </div>
  </header>
  <ol class="pl-queue">
    <li>
      <span class="pl-n">1</span>
      <span class="pl-t">
        <span class="pl-name">Veramaari</span>
        <span class="pl-sub"><a href="/jailer-2-2026-songs">Jailer 2</a> · Anirudh Ravichander</span>
      </span>
      <button type="button" data-play="45934"></button>
    </li>
  </ol>
</body></html>
"""


def test_url_normalization_and_validation() -> None:
    assert normalize_site_url("/master-songs") == "https://www.masstamilan.dev/master-songs"
    assert (
        normalize_site_url("http://masstamilan.dev/master-songs")
        == "https://www.masstamilan.dev/master-songs"
    )
    with pytest.raises(InvalidURLError):
        normalize_site_url("https://evil.example.com/foo")
    with pytest.raises(InvalidURLError):
        normalize_site_url("file:///etc/passwd")
    with pytest.raises(InvalidURLError):
        normalize_site_url("   ")


def test_sanitize_filename() -> None:
    assert sanitize_filename("../evil/song:1?.mp3") == "song_1_.mp3"
    assert sanitize_filename("...", fallback="track.mp3") == "track.mp3"


def test_parse_album_html() -> None:
    album = parse_album_html(ALBUM_HTML, "https://www.masstamilan.dev/por-paravai-2026-songs")
    assert album.title == "Por Paravai"
    assert album.music == "Midhun Narayanan"
    assert album.year == "2026"
    assert album.language == "Tamil"
    assert len(album.zip_options) == 2
    assert album.zip_options[0].quality == "320kbps"
    assert album.zip_options[0].size == "41.0 MB"
    assert len(album.tracks) == 2
    assert album.tracks[0].track_number == 1
    assert album.tracks[0].title == "Vinnum Mannum"
    assert album.tracks[0].track_id == "47945"
    assert [o.quality for o in album.tracks[0].options] == ["128kbps", "320kbps"]


def test_parse_song_html() -> None:
    song = parse_song_html(
        SONG_HTML, "https://www.masstamilan.dev/794/kanave-kanave-starmusiq-mp3-song-2"
    )
    assert song.title == "Kanave Kanave"
    assert song.album_title == "David"
    assert song.album_url == "https://www.masstamilan.dev/david-songs-2"
    assert song.metadata["length"] == "04:46"
    assert song.track is not None
    assert len(song.track.options) == 2


def test_parse_search_and_autocomplete() -> None:
    res = parse_search_html(SEARCH_HTML, "anirudh", "all", 1)
    assert len(res.music_directors) == 1
    assert res.movies[0].title == "Master"
    assert len(res.songs) == 2
    assert res.songs[1].language == "Malayalam"

    ac = parse_autocomplete_json(
        [{"t": "movie", "i": [{"n": "Master", "s": "2021", "l": "/master-songs"}]}],
        "master",
    )
    assert ac.movies[0].url == "https://www.masstamilan.dev/master-songs"


def test_parse_filtered_movie_and_track_search() -> None:
    filtered_movie_html = """
    <html><body><div class="break">
      <p class="p-y">Found 1 results. Showing page 1/1.</p>
      <div class="gw"><div class="a-i">
        <a href="/om-chapter-1-udhiram-the-blood-wood-2026-songs?ref=search">
          <h2>OM Chapter 1</h2><p><b>Music:</b> Sai Abhyankkar</p>
        </a>
      </div></div>
      <section class="srg">
        <h2 class="srh">In other languages</h2>
        <div class="gw"><div class="a-i">
          <div class="rbn">telugu</div>
          <a href="https://masstelugu.com/om-telugu?ref=search"><h2>OM Chapter 1</h2><p><b>Music:</b> Sai</p></a>
        </div></div>
      </section>
    </div></body></html>
    """
    res = parse_search_html(filtered_movie_html, "OM chapter", "movie", 1)
    assert len(res.movies) == 1
    assert res.movies[0].url.startswith("https://www.masstamilan.dev/")
    assert len(res.other_languages) == 1
    assert res.other_languages[0].language == "Telugu"
    assert res.total_pages == 1


def test_parse_listing_and_playlists() -> None:
    listing_html = """
    <html><body>
      <h1>Latest Updates</h1>
      <span class="pagy info">Displaying items 1-10 of 25 in total</span>
      <nav class="pagy nav"><a href="/latest-updates?page=2">2</a><a href="/latest-updates?page=3">3</a></nav>
      <div class="gw"><div class="a-i"><a href="/a-songs"><h2>Album A</h2><p><b>Music:</b> ARR</p></a></div></div>
    </body></html>
    """
    listing = parse_listing_html(listing_html, "https://www.masstamilan.dev/latest-updates", 1)
    assert listing.total_pages == 3
    assert listing.albums[0].title == "Album A"

    playlists = parse_playlists_html(PLAYLISTS_HTML)
    assert playlists[0].name == "Top 100"

    detail = parse_playlist_detail_html(
        PLAYLIST_DETAIL_HTML, "https://www.masstamilan.dev/playlists/anirudh"
    )
    assert detail.name == "Anirudh Maxxx"
    assert detail.tracks[0].title == "Veramaari"
    assert detail.tracks[0].album_title == "Jailer 2"


@pytest.mark.asyncio
@respx.mock
async def test_download_song_and_fallback_quality(tmp_path: Path) -> None:
    respx.get("https://www.masstamilan.dev/por-paravai-2026-songs").mock(
        return_value=httpx.Response(200, text=ALBUM_HTML)
    )
    respx.get("https://www.masstamilan.dev/d/TOKEN/1798726331/d128_cdn/47946/0").mock(
        return_value=httpx.Response(
            302,
            headers={"Location": "https://masstamilan.download/t/2026/Aayiram-Poo.mp3?h=abc"},
        )
    )
    respx.get("https://masstamilan.download/t/2026/Aayiram-Poo.mp3?h=abc").mock(
        return_value=httpx.Response(200, content=b"FAKE-MP3-DATA")
    )

    async with MassTamilanClient() as client:
        # Track 2 only has 128kbps; requesting 320kbps falls back cleanly to 128kbps
        res = await client.download_song(
            "/por-paravai-2026-songs",
            quality="320kbps",
            track_number=2,
            output_dir=tmp_path,
        )
        assert res.quality == "128kbps"
        assert res.file_name == "Aayiram-Poo.mp3"
        assert Path(res.file_path).read_bytes() == b"FAKE-MP3-DATA"

        # Second download with overwrite=False skips without overwriting
        res2 = await client.download_song(
            "/por-paravai-2026-songs",
            quality="320kbps",
            track_name="aayiram",
            output_dir=tmp_path,
            overwrite=False,
        )
        assert res2.skipped is True


@pytest.mark.asyncio
@respx.mock
async def test_download_album_zip_and_tracks_mode(tmp_path: Path) -> None:
    respx.get("https://www.masstamilan.dev/por-paravai-2026-songs").mock(
        return_value=httpx.Response(200, text=ALBUM_HTML)
    )
    respx.get("https://www.masstamilan.dev/d/TOKEN/1798726331/zip320/6595").mock(
        return_value=httpx.Response(
            200,
            content=b"PK-ZIP-BYTES",
            headers={"Content-Disposition": 'attachment; filename="Por-Paravai-320kbps.zip"'},
        )
    )
    respx.get("https://www.masstamilan.dev/d/TOKEN/1798726331/d320_cdn/47945/0").mock(
        return_value=httpx.Response(200, content=b"MP3-1")
    )
    respx.get("https://www.masstamilan.dev/d/TOKEN/1798726331/d128_cdn/47946/0").mock(
        return_value=httpx.Response(200, content=b"MP3-2")
    )

    async with MassTamilanClient() as client:
        zip_res = await client.download_album(
            "/por-paravai-2026-songs", output_dir=tmp_path, as_zip=True
        )
        assert zip_res.mode == "zip"
        assert zip_res.files[0].file_name == "Por-Paravai-320kbps.zip"
        assert Path(zip_res.files[0].file_path).read_bytes() == b"PK-ZIP-BYTES"

        tracks_res = await client.download_album(
            "/por-paravai-2026-songs", output_dir=tmp_path, as_zip=False
        )
        assert tracks_res.mode == "tracks"
        assert len(tracks_res.files) == 2
        assert tracks_res.failed_tracks == []


@pytest.mark.asyncio
@respx.mock
async def test_cloudflare_challenge_and_404_errors() -> None:
    respx.get("https://www.masstamilan.dev/search?keyword=test").mock(
        return_value=httpx.Response(
            403, text="<!DOCTYPE html><html><title>Just a moment...</title></html>"
        )
    )
    respx.get("https://www.masstamilan.dev/missing-album").mock(
        return_value=httpx.Response(404, text="Not found")
    )
    respx.get("https://www.masstamilan.dev/por-paravai-2026-songs").mock(
        return_value=httpx.Response(200, text=ALBUM_HTML)
    )

    async with MassTamilanClient() as client:
        with pytest.raises(CloudflareChallengeError):
            await client.search("test")
        with pytest.raises(NotFoundError):
            await client.get_album_details("/missing-album")
        with pytest.raises(MassTamilanError, match="Specify track_number or track_name"):
            await client.download_song("/por-paravai-2026-songs")
