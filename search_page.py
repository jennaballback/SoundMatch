"""The parts of the Search page around the search box (app.py calls these).

  1. headline: a big centered "Find songs that sound alike" and a line
     saying how many songs it compares against.
  2. chart_chips: "Or try a song from today's US chart", 5 songs from the
     newest chart that are in the catalog. Each opens its song page, which
     shows the songs that sound most like it.
  3. stat_line: one quiet line with the catalog totals.
"""

import html
from urllib.parse import quote

import streamlit as st

# The best-ranked songs on the newest saved chart that are in the catalog
# (track_id is filled in), each song once.
CHART_PICKS_SQL = """
SELECT lastfm_track_name, lastfm_artist_name, track_id
FROM (
    SELECT DISTINCT ON (lower(lastfm_track_name), lower(lastfm_artist_name))
           lastfm_track_name, lastfm_artist_name, track_id, rank
    FROM chart_entries
    WHERE chart_date = (SELECT max(chart_date) FROM chart_entries)
      AND track_id IS NOT NULL
    ORDER BY lower(lastfm_track_name), lower(lastfm_artist_name), rank
) songs
ORDER BY rank
LIMIT 5
"""


@st.cache_data(ttl=600)
def chart_picks(_run_query) -> list[tuple]:
    # The _ in front of _run_query tells Streamlit's cache not to look at it.
    return _run_query(CHART_PICKS_SQL)


def headline(songs: int) -> None:
    st.markdown(
        '<div class="hero"><div class="hero-title">Find songs that<br>'
        '<span>sound alike</span></div>'
        f'<div class="hero-sub">Pick a song you love. SoundMatch compares how it '
        f'sounds to {songs:,} others.</div></div>',
        unsafe_allow_html=True)


def chart_chips(run_query) -> None:
    picks = chart_picks(run_query)
    if not picks:
        return
    chips = "".join(
        f'<a class="try-chip" href="?song={quote(track_id)}" target="_self">'
        f'{html.escape(name)} <small>{html.escape(artist)}</small></a>'
        for name, artist, track_id in picks
    )
    st.markdown('<div class="try-title">Or try a song from today\'s US chart</div>'
                f'<div class="try-chips">{chips}</div>', unsafe_allow_html=True)


def stat_line(songs: int, artists: int, from_chart: int) -> None:
    st.markdown(
        f'<div class="stat-line"><b>{songs:,}</b> songs &middot; <b>{artists:,}</b> artists'
        f' &middot; <span class="up">+{from_chart:,}</span> added from the US chart</div>',
        unsafe_allow_html=True)


def small_brand() -> None:
    # After you pick a song the big headline goes away; this small
    # SoundMatch title takes its place above the search box.
    st.markdown('<div class="mini-brand">Sound<span>Match</span></div>', unsafe_allow_html=True)
