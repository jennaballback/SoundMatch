"""One artist's page (app.py calls show when an artist is picked).

  1. The green fade header: the artist's round photo (from Deezer), name
     and stat tiles: songs in the catalog, songs on the US chart, best
     chart rank and days on the chart in total.
  2. Two columns:
       left:  the artist's songs with covers and each song's chart run
              ("52 days - best #1"). Click one to open its song page.
       right: the artist's sound, each bar marked with how far it is from
              the average song ("+5 vs avg"), and similar artists with
              their photos.
The sound card and song rows reuse the genre page's styles (genre_detail.py).
"""

import html
from urllib.parse import quote

import streamlit as st

from artists_page import initials, photos
from genre_detail import sound_card, stat
from results_page import covers, picture

SHOWN = 20  # songs in the list


def photo_html(name: str, url, css_class: str) -> str:
    # A round photo, or the artist's initials when Deezer has none.
    if url:
        tag = "img"
        return f'<{tag} class="{css_class}" src="{html.escape(url)}" alt="">'
    return f'<div class="{css_class} ad-initials">{html.escape(initials(name))}</div>'


def header(artist: str, songs: list, photo) -> None:
    charted = [s for s in songs if s[4]]
    tiles = stat(f"{len(songs):,}", "SONGS") + stat(f"{len(charted):,}", "ON THE US CHART")
    if charted:
        tiles += stat(f"#{min(s[5] for s in charted)}", "BEST RANK")
        tiles += stat(f"{sum(s[4] for s in charted):,}", "CHART DAYS")
    st.markdown(
        f'<div class="chart-hero ad-hero">{photo_html(artist, photo, "ad-photo")}<div>'
        '<div class="kicker">ARTIST</div>'
        f'<div class="title">{html.escape(artist)}</div>'
        f'<div class="gd-stats">{tiles}</div></div></div>',
        unsafe_allow_html=True)


def song_list(album_cover, artist: str, songs: list) -> None:
    # songs rows: (track_id, name, popularity, position, days, best, last_seen)
    shown = songs[:SHOWN]
    found = covers(album_cover, tuple((s[0], s[1], artist) for s in shown))
    rows = ""
    for i, (s, url) in enumerate(zip(shown, found), start=1):
        run = (f'<b>{s[4]} day{"s" if s[4] != 1 else ""}</b> &middot; best #{s[5]}'
               if s[4] else "")
        featured = '<div class="sub">featured</div>' if s[3] and s[3] > 1 else ""
        rows += (f'<a class="gd-song" href="?song={quote(s[0])}" target="_self">'
                 f'<div class="n">{i}</div>{picture(url, "gd-cover")}'
                 f'<div class="gd-text"><div class="name">{html.escape(s[1])}</div>{featured}</div>'
                 f'<div class="ad-run">{run}</div>'
                 f'<div class="pop">{s[2] if s[2] is not None else ""}</div></a>')
    more = (f'<div class="gd-note">Showing the top {SHOWN} of {len(songs)} songs.</div>'
            if len(songs) > SHOWN else "")
    st.markdown('<div class="section-title">Songs</div>'
                + (rows or '<div class="your-note">No songs found.</div>') + more,
                unsafe_allow_html=True)


def similar(close: list) -> None:
    # close rows: (name, distance), closest first.
    if not close:
        return
    names = tuple(c[0] for c in close[:6])
    lines = "".join(
        f'<a class="ad-similar" href="?page=Artists&artist={quote(name)}" target="_self">'
        f'{photo_html(name, url, "ad-small")}<span>{html.escape(name)}</span>'
        f'<i>{max(0, round(100 * (1 - float(d))))}%</i></a>'
        for (name, d), url in zip(close[:6], photos(names)))
    st.markdown('<div class="gd-label gd-gap">SIMILAR ARTISTS</div>' + lines,
                unsafe_allow_html=True)


def show(album_cover, artist: str, songs: list, profile, catalog_avg, close: list) -> None:
    header(artist, songs, photos((artist,))[0])
    left, right = st.columns([1.5, 1], gap="large")
    with left:
        song_list(album_cover, artist, songs)
    with right:
        if profile[0] is not None:
            sound_card(profile, catalog_avg)
        similar(close)
