"""The US top tracks page (app.py calls show).

  1. A green fade across the top of the page with the title.
  2. The little chart date calendar (chart_calendar/index.html) beside the
     title. Days without a saved chart are grey.
  3. Two columns:
       left:  the chart, one row per song (chart_list/index.html): rank,
              arrow vs the previous saved chart, best rank so far and
              days on the chart. Click a row to show it on the right.
       right: the song you clicked, in a panel as tall as the screen: its
              cover across the top with the name, artist, today's rank
              and days on the chart, play button (the same Deezer clip
              button as the Search page), Song page and Artist page
              buttons, its sound bars and 4 songs that sound like it.

On a phone the two columns would stack, so the panel ended up under all
100 songs. There the panel is hidden (style.css) and the same song facts
open right under the song you tap, inside the chart list.
"""

import html
from datetime import date
from pathlib import Path
from urllib.parse import quote

import streamlit as st
import streamlit.components.v1 as components

from results_page import SOUND_SQL, covers, play_clip

# The chart list: a tiny page of its own, so a click doesn't reload anything.
chart_list = components.declare_component(
    "chart_list", path=str(Path(__file__).resolve().parent / "chart_list"))

# The chart date calendar: click the box and a month opens.
chart_calendar = components.declare_component(
    "chart_calendar", path=str(Path(__file__).resolve().parent / "chart_calendar"))

# Every day the daily job has saved, newest first.
DATES_SQL = "SELECT DISTINCT chart_date FROM chart_entries ORDER BY chart_date DESC"

# The newest saved chart before a day (usually yesterday).
# Christmas songs on one day's chart (sql/010). A song not in the catalog
# yet is judged by its title words and votes.
CHRISTMAS_SQL = """
SELECT c.rank, coalesce(t.is_christmas, christmas_song(c.lastfm_track_name, c.lastfm_artist_name))
FROM chart_entries c LEFT JOIN tracks t ON t.track_id = c.track_id
WHERE c.chart_date = %s
"""

PREV_DATE_SQL = "SELECT max(chart_date) FROM chart_entries WHERE chart_date < %s"

# For every song: its best rank and how many days it was on the chart, up
# to the day you're looking at. Matched on lower-cased name and artist,
# like the arrows.
HISTORY_SQL = """
SELECT lower(lastfm_track_name), lower(lastfm_artist_name),
       min(rank), count(DISTINCT chart_date)
FROM chart_entries
WHERE chart_date <= %s
GROUP BY 1, 2
"""

# The songs that sound most like the one you clicked.
SIMILAR_SQL = "SELECT name, artist, language, distance, track_id FROM similar_songs(%s, %s, %s)"


def song_key(name: str, artist: str) -> str:
    return (name or "").lower() + "|" + (artist or "").lower()


def header(day: date, count: int, prev_day) -> None:
    compared = " &middot; arrows compare with " + f"{prev_day:%B} {prev_day.day}" if prev_day else ""
    st.markdown(
        '<div class="chart-hero"><div class="kicker">CHART</div>'
        '<div class="title">US Top Tracks</div>'
        f'<div class="sub">{day:%B} {day.day}, {day.year} &middot; {count} songs{compared}</div></div>',
        unsafe_allow_html=True)


def movement(rank: int, prev_rank) -> tuple:
    if prev_rank is None:
        return "new", 0
    if prev_rank > rank:
        return "up", prev_rank - rank
    if prev_rank < rank:
        return "down", rank - prev_rank
    return "same", 0


def panel(run_query, album_cover, spotify_link, song_page_link, row, stats) -> dict:
    # row is one CHART_SQL row: (rank, name, artist, listeners, track_id,
    # language, prev_rank, link_artist).
    # Gives back the same facts as a small dict, for the phone layout
    # (it opens them under the song you tap in the chart list).
    rank, name, artist, _, track_id, language, _, link_artist = row
    _, days = stats
    artist_url = "?page=Artists&artist=" + quote(link_artist or artist or "")
    phone = {"key": song_key(name, artist), "track_id": track_id or "chart-song",
             "song_url": song_page_link(track_id, name, artist), "artist_url": artist_url,
             "spotify": spotify_link(track_id, name, artist or ""),
             "bars": [], "matches": [], "waiting": not track_id}
    with st.container(key="chart_panel"):
        # The cover runs edge to edge across the panel's top, with the
        # name, artist and chart facts on a dark fade at its bottom.
        cover = album_cover(track_id, name, artist)
        tag = "img"
        picture_html = (f'<{tag} src="{html.escape(cover)}" alt="">' if cover
                        else '<div class="no-cover"></div>')
        st.markdown(
            f'<div class="panel-hero{"" if track_id else " tall"}">{picture_html}<div class="fade"></div>'
            f'<div class="over"><div class="your-name">{html.escape(name)}</div>'
            f'<div><a href="{artist_url}" target="_self">{html.escape(artist or "")}</a></div>'
            f'<div>#{rank} today &middot; {days} day{"s" if days != 1 else ""} on the chart</div>'
            f'</div></div>',
            unsafe_allow_html=True)

        button_spot, link_spot = st.columns([1, 3], vertical_alignment="center", gap="small")
        with button_spot:
            # Chart songs that aren't in the catalog have no track_id; the
            # button then finds the clip by name and artist.
            play_clip(track_id=track_id or "chart-song", name=name, artist=artist or "",
                      fallback_url=spotify_link(track_id, name, artist or ""),
                      key="chart_play_" + song_key(name, artist), default=None)
        link_spot.markdown(
            f'<div class="your-links"><a class="outline-button" '
            f'href="{html.escape(song_page_link(track_id, name, artist))}" target="_self">Song page</a>'
            f'<a class="outline-button" href="{artist_url}" target="_self">Artist page</a></div>',
            unsafe_allow_html=True)

        if not track_id:
            # Not measured yet: a bigger cover, the sound bars as empty
            # tracks, and a note on when they fill in.
            empty = "".join(f'<div class="your-bar"><span>{label}</span><div class="track"></div></div>'
                            for label in ["Energy", "Dance", "Happy", "Acoustic"])
            st.markdown('<div class="panel-bars panel-empty"><div class="your-label panel-label">SOUND</div>'
                        + empty + '</div>', unsafe_allow_html=True)
            st.markdown('<div class="panel-wait"><b>Not analyzed yet.</b> New chart songs get their '
                        'sound measured in the daily update, usually by the next morning.</div>',
                        unsafe_allow_html=True)
            return phone

        sound = run_query(SOUND_SQL, (track_id,))
        bars = ""
        if sound and sound[0][0] is not None:
            bars = "".join(
                f'<div class="your-bar"><span>{label}</span><div class="track">'
                f'<div class="fill" style="width:{min(100, 100 * float(value or 0)):.0f}%"></div>'
                f'</div></div>'
                for label, value in zip(["Energy", "Dance", "Happy", "Acoustic"], sound[0]))
            phone["bars"] = [[label, min(100, round(100 * float(value or 0)))]
                             for label, value in zip(["Energy", "Dance", "Happy", "Acoustic"], sound[0])]
        matches = run_query(SIMILAR_SQL, (track_id, 4, False))
        found = covers(album_cover, tuple((m[4], m[0], m[1] or "") for m in matches))
        lines = "".join(
            f'<a class="panel-match" href="?song={quote(m[4])}" target="_self">'
            + (f'<{tag} class="panel-match-cover" src="{html.escape(url)}" alt="">' if url
               else '<div class="panel-match-cover"></div>') +
            f'<div class="match-text"><div class="name">{html.escape(m[0])}</div>'
            f'<div class="sub">{html.escape(m[1] or "")}</div></div>'
            f'<div class="pct">{max(0, round(100 * (1 - float(m[3]))))}%</div></a>'
            for m, url in zip(matches, found))
        # Bars and matches are two separate blocks, so the panel can spread
        # its blocks evenly down its height (style.css).
        if bars:
            st.markdown(f'<div class="panel-bars">{bars}</div>', unsafe_allow_html=True)
        st.markdown(
            '<div class="panel-sounds"><div class="your-label panel-label">SOUNDS LIKE</div>'
            + (lines or '<div class="your-note">No close matches found.</div>') + '</div>',
            unsafe_allow_html=True)
        phone["matches"] = [{"name": m[0], "artist": m[1] or "", "url": "?song=" + quote(m[4]),
                             "cover": url or "", "pct": max(0, round(100 * (1 - float(m[3]))))}
                            for m, url in zip(matches, found)]
    return phone


def show(run_query, album_cover, spotify_link, song_page_link, chart_sql: str) -> None:
    dates = [r[0] for r in run_query(DATES_SQL)]
    if not dates:
        st.info("No chart saved yet. Run pipelines/fetch_chart.py first.")
        return

    # The header and the calendar sit side by side. The header shows the
    # day you pick, so it's filled in after the calendar (st.empty keeps
    # its spot). The calendar sends back a day as text like "2026-11-28".
    # Until you click one, the newest chart is shown.
    head_spot, date_spot = st.columns([4, 1.2])
    top = head_spot.empty()
    saved = [d.isoformat() for d in dates]
    with date_spot, st.container(key="chart_date_box"):
        clicked = chart_calendar(dates=saved, selected=st.session_state.get("chart_day"),
                                 key="chart_day", default=None)
    day = date.fromisoformat(clicked) if clicked in saved else dates[0]

    prev_day = run_query(PREV_DATE_SQL, (day,))[0][0]
    chart = run_query(chart_sql, {"day": day, "prev_day": prev_day})
    history = {(r[0], r[1]): (r[2], r[3]) for r in run_query(HISTORY_SQL, (day,))}
    with top:
        header(day, len(chart), prev_day)

    xmas = {r[0]: r[1] for r in run_query(CHRISTMAS_SQL, (day,))}
    rows = []
    for r in chart:
        move, moved = movement(r[0], r[6]) if prev_day else (None, 0)
        best, days = history.get(((r[1] or "").lower(), (r[2] or "").lower()), (r[0], 1))
        rows.append({"key": song_key(r[1], r[2]), "rank": r[0], "name": r[1],
                     "artist": r[2] or "", "track_id": r[4] or "", "move": move,
                     "moved": moved, "peak": best, "days": days, "xmas": bool(xmas.get(r[0]))})

    # Which song is open on the right: the one you clicked last, or the
    # number one song until you click (or when it's not on this day's chart).
    clicked = st.session_state.get("chart_pick")
    keys = [row["key"] for row in rows]
    picked = clicked if clicked in keys else keys[0]

    # The panel is filled in first so its facts can go to the chart list
    # too (the phone layout shows them under the song you tap). It still
    # shows on the right.
    left, right = st.columns([1.7, 1], gap="large")
    with right:
        i = keys.index(picked)
        detail = panel(run_query, album_cover, spotify_link, song_page_link, chart[i],
                       (rows[i]["peak"], rows[i]["days"]))
    with left:
        chart_list(rows=rows, picked=picked, detail=detail, key="chart_pick", default=None)
