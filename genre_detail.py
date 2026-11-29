"""One genre's page (app.py calls show when a genre is picked).

  1. The green fade header with the genre's name and four stat tiles:
     songs in the catalog, songs on the US chart, average tempo and
     average loudness.
  2. Two columns:
       left:  the genre's most popular songs, with covers. Click one to
              open its song page.
       right: the genre's sound, each bar marked with how far it is from
              the average song in the catalog ("+5 vs avg"), and the 4
              genres that sound closest, each with small sound bars.
"""

import html
from urllib.parse import quote

import streamlit as st

from results_page import covers, picture

# The genre's average sound, plus tempo and loudness.
PROFILE_SQL = """
SELECT avg(f.danceability), avg(f.energy), avg(f.valence), avg(f.acousticness),
       avg(f.speechiness), avg(f.instrumentalness), avg(f.tempo), avg(f.loudness)
FROM genres g
JOIN track_genres tg ON tg.genre_id = g.genre_id
JOIN audio_features f ON f.track_id = tg.track_id
WHERE g.name = %(genre)s
"""

# How many different songs of this genre have been on the US chart.
CHART_SQL = """
SELECT count(DISTINCT lower(c.lastfm_track_name))
FROM chart_entries c
JOIN track_genres tg ON tg.track_id = c.track_id
JOIN genres g ON g.genre_id = tg.genre_id
WHERE g.name = %(genre)s
"""

# The genres that sound most like this one: every genre's average sound,
# then the distance from this genre to each other one (tempo and loudness
# scaled to 0-1, like similar_songs). Each comes back with its own
# energy, dance and happy averages for the small bars.
CLOSEST_SQL = """
WITH avgs AS (
    SELECT g.name,
           avg(f.danceability) AS dance, avg(f.energy) AS energy,
           avg(f.valence) AS happy, avg(f.acousticness) AS acoustic,
           avg(f.speechiness) AS speech, avg(f.instrumentalness) AS instr,
           avg(f.tempo) / 250 AS tempo, (avg(f.loudness) + 60) / 60 AS loud
    FROM genres g
    JOIN track_genres tg ON tg.genre_id = g.genre_id
    JOIN audio_features f ON f.track_id = tg.track_id
    GROUP BY g.name
)
SELECT other.name,
       sqrt(power(me.dance - other.dance, 2) + power(me.energy - other.energy, 2)
          + power(me.happy - other.happy, 2) + power(me.acoustic - other.acoustic, 2)
          + power(me.speech - other.speech, 2) + power(me.instr - other.instr, 2)
          + power(me.tempo - other.tempo, 2) + power(me.loud - other.loud, 2)) AS distance,
       other.energy, other.dance, other.happy
FROM avgs me
JOIN avgs other ON other.name <> me.name
WHERE me.name = %(genre)s
ORDER BY distance
LIMIT 4
"""

# The genre's most popular songs, one copy of each.
SONGS_SQL = """
SELECT track_id, name, artist, popularity
FROM (
    SELECT DISTINCT ON (lower(t.name), lower(a.name))
           t.track_id, t.name, a.name AS artist, t.popularity
    FROM genres g
    JOIN track_genres tg ON tg.genre_id = g.genre_id
    JOIN tracks t ON t.track_id = tg.track_id
    JOIN track_artists ta ON ta.track_id = t.track_id AND ta.position = 1
    JOIN artists a ON a.artist_id = ta.artist_id
    WHERE g.name = %(genre)s
    ORDER BY lower(t.name), lower(a.name), t.popularity DESC NULLS LAST
) AS songs
ORDER BY popularity DESC NULLS LAST, name
LIMIT 12
"""

LABELS = ["Danceability", "Energy", "Happiness", "Acousticness",
          "Speechiness", "Instrumentalness"]


def stat(value: str, label: str) -> str:
    return f'<div class="gd-stat"><div class="v">{value}</div><div class="l">{label}</div></div>'


def header(genre: str, songs: int, charted: int, profile) -> None:
    tiles = stat(f"{songs:,}", "SONGS") + stat(f"{charted:,}", "ON THE US CHART")
    if profile[0] is not None:
        tiles += stat(f"{float(profile[6]):.0f}", "AVG BPM")
        tiles += stat(f"{float(profile[7]):.1f} dB", "AVG LOUDNESS")
    st.markdown(
        '<div class="chart-hero"><div class="kicker">GENRE</div>'
        f'<div class="title">{html.escape(genre)}</div>'
        f'<div class="gd-stats">{tiles}</div></div>',
        unsafe_allow_html=True)


def song_list(run_query, album_cover, genre: str) -> None:
    songs = run_query(SONGS_SQL, {"genre": genre})
    found = covers(album_cover, tuple((s[0], s[1], s[2] or "") for s in songs))
    rows = "".join(
        f'<a class="gd-song" href="?song={quote(s[0])}" target="_self">'
        f'<div class="n">{i}</div>{picture(url, "gd-cover")}'
        f'<div class="gd-text"><div class="name">{html.escape(s[1])}</div>'
        f'<div class="sub">{html.escape(s[2] or "")}</div></div>'
        f'<div class="pop">{s[3] if s[3] is not None else ""}</div></a>'
        for i, (s, url) in enumerate(zip(songs, found), start=1))
    st.markdown('<div class="section-title">Top songs</div>'
                + (rows or '<div class="your-note">No songs found.</div>'),
                unsafe_allow_html=True)


def sound_card(profile, catalog_avg) -> None:
    lines = ""
    for label, mine, avg in zip(LABELS, profile[:6], catalog_avg[:6]):
        mine, avg = 100 * float(mine), 100 * float(avg)
        diff = round(mine) - round(avg)
        lines += (
            f'<div class="gd-bar"><span>{label}</span><div class="track">'
            f'<div class="fill" style="width:{mine:.0f}%"></div>'
            f'<div class="tick" style="left:{avg:.0f}%"></div></div>'
            f'<b>{mine:.0f}</b><i class="{"up" if diff > 0 else ""}">'
            f'{"+" if diff > 0 else ""}{diff} vs avg</i></div>')
    st.markdown('<div class="gd-card"><div class="gd-label">SOUND &middot; VS THE AVERAGE SONG</div>'
                + lines + '<div class="gd-note">White tick = the average song in the catalog.</div></div>',
                unsafe_allow_html=True)


def closest(run_query, genre: str) -> None:
    close = run_query(CLOSEST_SQL, {"genre": genre})
    if not close:
        return
    cards = ""
    for name, distance, energy, dance, happy in close:
        minis = "".join(
            f'<div>{label}<div class="track"><div class="fill" style="width:{100 * float(v or 0):.0f}%"></div></div></div>'
            for label, v in (("Energy", energy), ("Dance", dance), ("Happy", happy)))
        cards += (f'<a class="gd-genre" href="?page=Genres&genre={quote(name)}" target="_self">'
                  f'<div class="top"><span>{html.escape(name)}</span>'
                  f'<i>{max(0, round(100 * (1 - float(distance))))}%</i></div>'
                  f'<div class="gd-mini">{minis}</div></a>')
    st.markdown('<div class="gd-label gd-gap">SOUNDS CLOSEST TO</div>' + cards,
                unsafe_allow_html=True)


def show(run_query, album_cover, genre: str, songs: int, catalog_avg) -> None:
    profile = run_query(PROFILE_SQL, {"genre": genre})[0]
    charted = run_query(CHART_SQL, {"genre": genre})[0][0]
    header(genre, songs, charted, profile)
    left, right = st.columns([1.5, 1], gap="large")
    with left:
        song_list(run_query, album_cover, genre)
    with right:
        if profile[0] is not None:
            sound_card(profile, catalog_avg)
        closest(run_query, genre)
