"""What the Search page shows after you pick a song (app.py calls show).

Two columns:
  left:  your song, with its album cover, a play button that plays Deezer's
         30 second clip right on the page (play_clip/index.html), a link to
         its song page and its sound as bars (Energy, Dance, Happy,
         Acoustic, Tempo).
  right: the songs that sound most like it, one card each, with the album
         cover, the artist, the language, a genre and the match %.

The covers come from Deezer (album_cover in app.py). All the covers are
looked up at the same time, 8 at once, and remembered for a day.
"""

import html
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

import streamlit as st
import streamlit.components.v1 as components

# The green play button: a tiny page that plays the clip (see its notes).
play_clip = components.declare_component(
    "play_clip", path=str(Path(__file__).resolve().parent / "play_clip"))

# Your song's sound. Tempo is divided by 250 so it fits on a 0 to 1 bar.
SOUND_SQL = """
SELECT f.energy, f.danceability, f.valence, f.acousticness, f.tempo / 250.0
FROM audio_features f
WHERE f.track_id = %s
"""

# One genre for each matching song (the first one A to Z), for its tag.
GENRES_SQL = """
SELECT tg.track_id, min(g.name)
FROM track_genres tg
JOIN genres g ON g.genre_id = tg.genre_id
WHERE tg.track_id = ANY(%s)
GROUP BY tg.track_id
"""


@st.cache_data(ttl=24 * 3600)
def covers(_album_cover, songs: tuple) -> list:
    # songs is a list of (track_id, name, artist). album_cover is cached by
    # Streamlit, and cached functions can't run inside threads, so the
    # threads use the plain function under it (__wrapped__). The _ in front
    # of _album_cover tells the cache not to look at it.
    lookup = getattr(_album_cover, "__wrapped__", _album_cover)
    with ThreadPoolExecutor(max_workers=8) as pool:
        return list(pool.map(lambda song: lookup(*song), songs))


def picture(url, css_class: str) -> str:
    # The album cover, or a dark square when Deezer has none.
    if url:
        tag = "img"
        return f'<{tag} class="{css_class}" src="{html.escape(url)}" alt="">'
    return f'<div class="{css_class} empty"></div>'


def listen_link(track_id: str, name: str, artist: str, spotify_link) -> str:
    # Where the play button sends you when Deezer has no clip: songs added
    # from Deezer open on Deezer, every other song on Spotify.
    if track_id.startswith("deezer:"):
        return "https://www.deezer.com/track/" + track_id.removeprefix("deezer:")
    return spotify_link(track_id, name, artist)


def show(run_query, album_cover, spotify_link, track_id: str, name: str,
         artist: str, language: str, rows: list[tuple]) -> None:
    # rows are the matches: (name, artist, language, distance, track_id).
    found = covers(album_cover, ((track_id, name, artist or ""),)
                   + tuple((r[4], r[0], r[1] or "") for r in rows))
    my_cover, match_covers = found[0], found[1:]
    genre_of = dict(run_query(GENRES_SQL, ([r[4] for r in rows],))) if rows else {}
    sound = run_query(SOUND_SQL, (track_id,))

    # Left: your song.
    bars = ""
    if sound and sound[0][0] is not None:
        bars = '<div class="your-label">ITS SOUND</div>' + "".join(
            f'<div class="your-bar"><span>{label}</span><div class="track">'
            f'<div class="fill" style="width:{min(100, 100 * float(value or 0)):.0f}%"></div>'
            f'</div></div>'
            for label, value in zip(["Energy", "Dance", "Happy", "Acoustic", "Tempo"], sound[0])
        )
    estimated = ('<div class="your-note">Mood scores estimated from a preview</div>'
                 if track_id.startswith("deezer:") else "")
    artist_url = "?page=Artists&artist=" + quote(artist or "")

    # The two columns. The left one is a box (key "your_song" gives it the
    # CSS class st-key-your_song) holding the cover and name, then the play
    # button next to "Song page", then the sound bars.
    left, right = st.columns([1, 2.1], gap="large")
    with left, st.container(key="your_song"):
        st.markdown(
            f'<div>{picture(my_cover, "your-cover")}'
            f'<div class="your-name">{html.escape(name)}</div>'
            f'<div class="your-sub"><a href="{artist_url}" target="_self">'
            f'{html.escape(artist or "")}</a>'
            + (f' &middot; {html.escape(language)}' if language else "") + '</div></div>',
            unsafe_allow_html=True)
        button_spot, link_spot = st.columns([1, 3], vertical_alignment="center", gap="small")
        with button_spot:
            play_clip(track_id=track_id, name=name, artist=artist or "",
                      fallback_url=listen_link(track_id, name, artist or "", spotify_link),
                      key="play_" + track_id, default=None)
        link_spot.markdown(f'<div class="your-links"><a class="outline-button" href="?song={quote(track_id)}" '
                           f'target="_self">Song page</a><a class="outline-button" href="{artist_url}" target="_self">Artist page</a></div>', unsafe_allow_html=True)
        if bars or estimated:
            st.markdown(bars + estimated, unsafe_allow_html=True)

    # Right: one card per match. The whole card opens that song's page.
    cards = "".join(
        f'<a class="match-card" href="?song={quote(r[4])}" target="_self">'
        f'{picture(cover, "match-cover")}'
        f'<div class="match-text"><div class="name">{html.escape(r[0])}</div>'
        f'<div class="sub">{html.escape(" - ".join(x for x in (r[1], r[2]) if x))}</div></div>'
        + (f'<span class="match-tag">{html.escape(genre_of[r[4]])}</span>' if r[4] in genre_of else "")
        + f'<div class="match-pct">{max(0, round(100 * (1 - float(r[3]))))}%<span>match</span></div></a>'
        for r, cover in zip(rows, match_covers)
    )
    right.markdown(f'<div class="matches"><div class="matches-title">Songs that sound like it</div>'
                   f'{cards or "No close matches found."}</div>', unsafe_allow_html=True)
