"""The Artists page when no artist is picked yet (app.py calls show_overview).

Two rows of round artist photos:
  1. "On the US chart today": the 8 artists with the most songs on the
     newest saved chart.
  2. "Most popular in the catalog": the 16 artists with the most popular songs.

The photos come from Deezer's free artist search (no key needed), the same
service the song pages use for album covers. When Deezer has no photo, the
circle shows the artist's initials instead. Clicking a circle opens that
artist's page (?page=Artists&artist=...).
"""

import html
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

import requests
import streamlit as st

# The artists with the most songs on the newest saved chart. The catalog's
# spelling of the name is used when the song is in the catalog
# (in_catalog is then true), otherwise Last.fm's spelling.
CHART_ARTISTS_SQL = """
SELECT coalesce(a.name, c.lastfm_artist_name) AS artist,
       count(DISTINCT lower(c.lastfm_track_name)) AS songs,
       min(c.rank) AS best,
       bool_or(a.name IS NOT NULL) AS in_catalog
FROM chart_entries c
LEFT JOIN track_artists ta ON ta.track_id = c.track_id AND ta.position = 1
LEFT JOIN artists a ON a.artist_id = ta.artist_id
WHERE c.chart_date = (SELECT max(chart_date) FROM chart_entries)
GROUP BY 1
ORDER BY songs DESC, best
LIMIT 8
"""

# The artists whose best song is the most popular, with how many songs
# they have (each song counted once).
POPULAR_ARTISTS_SQL = """
SELECT a.name, count(DISTINCT lower(t.name)) AS songs
FROM artists a
JOIN track_artists ta ON ta.artist_id = a.artist_id
JOIN tracks t ON t.track_id = ta.track_id
GROUP BY a.name
ORDER BY max(t.popularity) DESC NULLS LAST, a.name
LIMIT 16
"""


@st.cache_data(ttl=600)
def chart_artists(_run_query) -> list[tuple]:
    # The _ in front of _run_query tells Streamlit's cache not to look at it.
    return _run_query(CHART_ARTISTS_SQL)


@st.cache_data(ttl=3600)
def popular_artists(_run_query) -> list[tuple]:
    return _run_query(POPULAR_ARTISTS_SQL)


def artist_photo(name: str) -> str | None:
    # Ask Deezer for artists with this name and take the photo of the one
    # whose name is exactly the same (ignoring upper/lower case), so we
    # never show a different artist's face.
    # Returns None if Deezer is unreachable, finds nobody, or has no photo.
    try:
        results = requests.get("https://api.deezer.com/search/artist",
                               params={"q": name, "limit": 5}, timeout=5).json().get("data") or []
    except (requests.RequestException, ValueError):
        return None
    for result in results:
        picture = result.get("picture_medium") or ""
        # Deezer's "no photo" picture has an empty spot in its address: /artist//
        if (result.get("name") or "").casefold() == name.casefold() and picture \
                and "/artist//" not in picture:
            return picture
    return None


def initials(name: str) -> str:
    # "Taylor Swift" -> "TS", "SZA" -> "S"
    return "".join(word[0] for word in name.split()[:2] if word[0].isalnum()).upper() or "?"


def circle(name: str, photo: str | None, note: str, link: bool = True) -> str:
    # One artist: a round photo (or their initials), the name, and a gray note.
    if photo:
        tag = "img"
        picture = f'<{tag} class="artist-photo" src="{html.escape(photo)}" alt="">'
    else:
        picture = f'<div class="artist-photo initials">{html.escape(initials(name))}</div>'
    inside = (f'{picture}<div class="name">{html.escape(name)}</div>'
              f'<div class="note">{html.escape(note)}</div>')
    if not link:
        return f'<div class="artist-circle">{inside}</div>'
    url = "?page=Artists&artist=" + quote(name)
    return f'<a class="artist-circle" href="{url}" target="_self">{inside}</a>'


@st.cache_data(ttl=24 * 3600)
def photos(names: tuple[str, ...]) -> list[str | None]:
    # Look up all the photos at the same time (8 at once) instead of one
    # after another, so the first visit doesn't wait on 24 lookups in a row.
    # The whole list is remembered for a day.
    with ThreadPoolExecutor(max_workers=8) as pool:
        return list(pool.map(artist_photo, names))


def show_overview(run_query) -> None:
    on_chart = chart_artists(run_query)
    popular = popular_artists(run_query)
    pics = photos(tuple(r[0] for r in on_chart) + tuple(r[0] for r in popular))
    chart_pics, popular_pics = pics[:len(on_chart)], pics[len(on_chart):]

    if on_chart:
        # Chart artists that aren't in the catalog have no artist page,
        # so their circle isn't a link.
        row = "".join(
            circle(name, pic, f"{songs} song{'' if songs == 1 else 's'} on the chart",
                   link=in_catalog)
            for (name, songs, best, in_catalog), pic in zip(on_chart, chart_pics)
        )
        st.markdown('<div class="section-title">On the US chart today</div>'
                    f'<div class="artist-row">{row}</div>', unsafe_allow_html=True)

    row = "".join(
        circle(name, pic, f"{songs:,} song{'' if songs == 1 else 's'}")
        for (name, songs), pic in zip(popular, popular_pics)
    )
    st.markdown('<div class="section-title">Most popular in the catalog</div>'
                f'<div class="artist-row">{row}</div>', unsafe_allow_html=True)
