"""The lower part of the sidebar, under the menu (app.py calls show at the end).

  1. Recently viewed: the last 5 songs, artists and genres you opened.
     Your browser remembers them (recent_store/index.html), so the list
     stays when you click links or reload. Each page calls remember().
  2. Chart pulse: the biggest climber, how many songs are new today and
     the genre with the most songs on the newest chart.
  3. A small footer: when the chart was last updated, plus links to the
     project on GitHub.
"""

import html
import time
from pathlib import Path
from urllib.parse import quote

import streamlit as st
import streamlit.components.v1 as components

from artists_page import photos
from genres_page import chart_genres

GITHUB = "https://github.com/jennaballback/soundmatch"

# The invisible page that remembers the list in your browser.
recent_store = components.declare_component(
    "recent_store", path=str(Path(__file__).resolve().parent / "recent_store"))

# The newest saved chart and the one before it.
CHART_DAYS_SQL = """
SELECT max(chart_date),
       (SELECT max(chart_date) FROM chart_entries
        WHERE chart_date < (SELECT max(chart_date) FROM chart_entries))
FROM chart_entries
"""

# The song that moved up the most since the previous chart. A song is
# matched on its lower-cased name and artist, like the chart arrows.
CLIMBER_SQL = """
SELECT c.lastfm_track_name, c.lastfm_artist_name, c.track_id, o.rank - c.rank AS gain
FROM chart_entries c
JOIN chart_entries o ON lower(o.lastfm_track_name) = lower(c.lastfm_track_name)
                    AND lower(o.lastfm_artist_name) = lower(c.lastfm_artist_name)
WHERE c.chart_date = %(day)s AND o.chart_date = %(prev)s AND o.rank > c.rank
ORDER BY gain DESC, c.rank
LIMIT 1
"""

# How many songs on the newest chart weren't on the previous one.
NEW_SONGS_SQL = """
SELECT count(*)
FROM chart_entries c
WHERE c.chart_date = %(day)s
  AND NOT EXISTS (SELECT 1 FROM chart_entries o
                  WHERE o.chart_date = %(prev)s
                    AND lower(o.lastfm_track_name) = lower(c.lastfm_track_name)
                    AND lower(o.lastfm_artist_name) = lower(c.lastfm_artist_name))
"""


def remember(kind: str, name: str, sub: str, url: str, track_id: str = "", artist: str = "") -> None:
    # A page calls this to say "this is what's open now". kind is "song",
    # "artist" or "genre"; sub is the gray line under the name.
    st.session_state["viewed_now"] = {"kind": kind, "name": name, "sub": sub, "url": url,
                                      "track_id": track_id, "artist": artist}


@st.cache_data(ttl=600)
def chart_pulse(_run_query) -> dict:
    # The _ in front of _run_query tells Streamlit's cache not to look at it.
    day, prev = _run_query(CHART_DAYS_SQL)[0]
    pulse = {"day": day, "climber": None, "new": None, "genre": None}
    if day is None:
        return pulse
    if prev is not None:
        found = _run_query(CLIMBER_SQL, {"day": day, "prev": prev})
        pulse["climber"] = found[0] if found else None
        pulse["new"] = _run_query(NEW_SONGS_SQL, {"day": day, "prev": prev})[0][0]
    top = chart_genres(_run_query)
    pulse["genre"] = top[0] if top else None
    return pulse


def picture(item: dict, album_cover) -> str:
    # A song gets its album cover, an artist their photo (both from Deezer),
    # a genre a green square with its first letter.
    url = None
    if item.get("kind") == "song":
        url = album_cover(item.get("track_id") or None, item.get("name", ""), item.get("artist", ""))
    elif item.get("kind") == "artist":
        url = photos((item.get("name", ""),))[0]
    shape = " round" if item.get("kind") == "artist" else ""
    if url:
        tag = "img"
        return f'<{tag} class="recent-pic{shape}" src="{html.escape(url)}" alt="">'
    letter = html.escape((item.get("name") or "?")[0].upper())
    return f'<div class="recent-pic{shape} letter">{letter}</div>'


def show(run_query, album_cover) -> None:
    # 1. Recently viewed. The box remembers what's open now and sends back
    # the whole list.
    with st.container(key="recent_panel"):
        head, clear = st.columns([3, 1], vertical_alignment="center")
        head.markdown('<div class="panel-title">Recently viewed</div>', unsafe_allow_html=True)
        if clear.button("Clear", key="recent_clear", type="tertiary"):
            st.session_state["recent_cleared"] = time.time()
        recent = recent_store(item=st.session_state.get("viewed_now"),
                              clear=st.session_state.get("recent_cleared", 0),
                              key="recent_store", default=[]) or []
        if recent:
            rows = '<div class="recent-list">' + "".join(
                f'<a class="recent-row" href="{html.escape(item.get("url", ""))}" target="_self">'
                f'{picture(item, album_cover)}<div class="recent-text">'
                f'<div class="name">{html.escape(item.get("name", ""))}</div>'
                f'<div class="sub">{html.escape(item.get("sub", ""))}</div></div></a>'
                for item in recent
            ) + "</div>"
            st.markdown(rows, unsafe_allow_html=True)
        else:
            st.markdown('<div class="recent-empty">Songs, artists and genres you open '
                        'will show up here.</div>', unsafe_allow_html=True)

    # 2. Chart pulse, only once there are two saved charts to compare.
    pulse = chart_pulse(run_query)
    lines = []
    if pulse["climber"]:
        name, artist, track_id, gain = pulse["climber"]
        url = ("?song=" + quote(track_id) if track_id
               else "?chart_song=" + quote(name) + "&artist=" + quote(artist))
        lines.append(("Biggest climber",
                      f'<a href="{url}" target="_self">{html.escape(name)}</a> '
                      f'<span class="up">&#9650;{gain}</span>'))
    if pulse["new"] is not None:
        lines.append(("New today", f'{pulse["new"]} song{"" if pulse["new"] == 1 else "s"}'))
    if pulse["genre"]:
        genre, count = pulse["genre"]
        lines.append(("Top genre", f'<a href="?page=Genres&genre={quote(genre)}" target="_self">'
                                   f'{html.escape(genre)}</a> - {count} songs'))
    if lines:
        st.markdown('<div class="sidebar-panel"><div class="panel-label">CHART PULSE</div>'
                    + "".join(f'<div class="pulse-row"><span>{label}</span><b>{value}</b></div>'
                              for label, value in lines)
                    + "</div>", unsafe_allow_html=True)

    # 3. Footer. f"{day:%b} {day.day}" gives "Nov 28" on every computer.
    day = pulse["day"]
    updated = f"Chart updated {day:%b} {day.day}" if day else "No chart saved yet"
    st.markdown(f'<div class="sidebar-foot"><span class="live-dot"></span>{updated}<br>'
                f'<a href="{GITHUB}#readme" target="_blank">About this project</a> - '
                f'<a href="{GITHUB}" target="_blank">GitHub</a></div>', unsafe_allow_html=True)
