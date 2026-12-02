"""One song's page (app.py's song_page calls show).

  1. The green fade header: the album cover, the song's name, a line of
     links (artist, genres) and facts (language, album), stat tiles
     (popularity, BPM, best chart rank, days on the chart), then three
     buttons: Play preview (Deezer's 30 second clip, played right on the
     page by the play_clip component), Open in Spotify and Apple Music.
  2. Two columns:
       left:  the 10 songs that sound most like it, with covers and a
              "% match". Click one to open its song page.
       right: its sound, each bar marked with how far it is from the
              average song ("+5 vs avg"), and its run on the US chart as
              a line.
The sound card and song rows reuse the genre page's styles (genre_detail.py).
"""

import html
from urllib.parse import quote

import altair as alt
import streamlit as st

from genre_detail import sound_card, stat
from results_page import covers, listen_link, picture, play_clip

# The newest chart day, to tell "now #12" from "last seen Oct 3".
LATEST_SQL = "SELECT max(chart_date) FROM chart_entries"


def link(text: str, url: str) -> str:
    return f'<a href="{html.escape(url)}" target="_self">{html.escape(text)}</a>'


def facts_line(artist, language, genres, album) -> str:
    # The artist and each genre are links to their pages, the rest is text.
    parts = []
    if artist:
        parts.append(link(artist, "?page=Artists&artist=" + quote(artist)))
    genre_links = [link(g, "?page=Genres&genre=" + quote(g))
                   for g in (genres or "").split(", ") if g]
    if genre_links:
        parts.append(", ".join(genre_links))
    if language:
        parts.append(html.escape(language))
    if album:
        parts.append("from " + html.escape(album))
    return '<span class="dot">&middot;</span>'.join(parts)


def header(song: tuple, cover, days: list, spotify_link, christmas: bool = False) -> None:
    (track_id, name, artist, language, popularity, album, *features, genres) = song
    tiles = stat(str(popularity), "POPULARITY") if popularity is not None else ""
    if features[6] is not None:
        tiles += stat(f"{float(features[6]):.0f}", "BPM")
    if days:
        tiles += stat(f"#{min(r[1] for r in days)}", "BEST RANK")
        tiles += stat(f"{len(days):,}", "CHART DAYS")

    # A box (key "song_hero", CSS class st-key-song_hero) with the cover on
    # the left and everything else on the right. The buttons are Streamlit
    # pieces, not plain HTML, so the header can't be one st.markdown.
    with st.container(key="song_hero"):
        left, right = st.columns([1, 4], vertical_alignment="bottom", gap="medium")
        left.markdown(picture(cover, "sd-cover"), unsafe_allow_html=True)
        with right:
            st.markdown(
                '<div class="chart-hero sd-head"><div class="kicker">SONG</div>'
                f'<div class="title">{html.escape(name)}{" &#127876;" if christmas else ""}</div>'
                f'<div class="sd-facts">{facts_line(artist, language, genres, album)}</div>'
                + (f'<div class="gd-stats">{tiles}</div>' if tiles else "") + '</div>',
                unsafe_allow_html=True)
            play_spot, link_spot = st.columns([1, 3], gap="small")
            with play_spot:
                play_clip(track_id=track_id, name=name, artist=artist or "",
                          label="Play preview",
                          fallback_url=listen_link(track_id, name, artist or "", spotify_link),
                          key="play_page_" + track_id, default=None)
            apple = "https://music.apple.com/us/search?term=" + quote(f"{name} {artist or ''}")
            link_spot.markdown(
                f'<div class="sd-links"><a class="sd-btn" href="{html.escape(spotify_link(track_id, name, artist or ""))}" '
                f'target="_blank">Spotify</a><a class="sd-btn" href="{html.escape(apple)}" '
                f'target="_blank">Apple Music</a></div>',
                unsafe_allow_html=True)


def match_list(album_cover, rows: list) -> None:
    # rows: (name, artist, language, distance, track_id), closest first.
    found = covers(album_cover, tuple((r[4], r[0], r[1] or "") for r in rows))
    lines = "".join(
        f'<a class="gd-song" href="?song={quote(r[4])}" target="_self">'
        f'<div class="n">{i}</div>{picture(url, "gd-cover")}'
        f'<div class="gd-text"><div class="name">{html.escape(r[0])}</div>'
        f'<div class="sub">{html.escape(r[1] or "")}</div></div>'
        f'<div class="sd-pct">{max(0, round(100 * (1 - float(r[3]))))}%</div></a>'
        for i, (r, url) in enumerate(zip(rows, found), start=1))
    st.markdown('<div class="section-title">Sounds like</div>'
                + (lines or '<div class="your-note">No close matches found.</div>'),
                unsafe_allow_html=True)


def chart_card(run_query, days: list) -> None:
    # days rows: (chart_date, best rank that day), oldest first.
    latest = run_query(LATEST_SQL)[0][0]
    last_day, last_rank = days[-1]
    where = f"now #{last_rank}" if last_day == latest else f"last seen {last_day:%b %d}"
    count = f'{len(days)} day{"" if len(days) == 1 else "s"}'
    with st.container(key="song_chart"):
        st.markdown('<div class="gd-label">ON THE US CHART</div>'
                    f'<div class="sd-run"><b>{count}</b> &middot; best #{min(r[1] for r in days)}'
                    f' &middot; {where}</div>', unsafe_allow_html=True)
        # Rank 1 is the top, so the y axis is flipped. y2 fills the green
        # area from the line down to the bottom of the chart.
        bottom = max(r[1] for r in days) + 2
        data = [{"Day": f"{d:%b %d}", "Rank": r} for d, r in days]
        # Up to 4 day labels under the line: the first, the last and
        # evenly spaced ones between them.
        step = max(1, (len(days) - 1) // 3)
        labels = [f"{d:%b %d}" for d, _ in days[::step][:3] + [days[-1]]]
        area = alt.Chart(alt.Data(values=data)).mark_area(
            color="#1ed760", opacity=0.12,
            line={"color": "#1ed760", "strokeWidth": 2.5},
            point=alt.OverlayMarkDef(color="#1ed760", size=40),
        ).encode(
            x=alt.X("Day:O", title=None, sort=None,
                    axis=alt.Axis(labelAngle=0, labelColor="#777777", grid=False,
                                  values=labels, domain=False, ticks=False)),
            y=alt.Y("Rank:Q", title=None,
                    scale=alt.Scale(reverse=True, domain=[1, bottom]),
                    axis=alt.Axis(tickMinStep=1, format="d", labelColor="#777777",
                                  gridColor="#2a2a2a", domain=False, ticks=False)),
            y2=alt.datum(bottom),
            tooltip=["Day:O", "Rank:Q"],
        ).properties(height=170, background="transparent").configure_view(stroke=None)
        st.altair_chart(area, width="stretch")


def show(run_query, album_cover, spotify_link, song: tuple, days: list,
         matches: list, catalog_avg, christmas: bool = False) -> None:
    (track_id, name, artist, language, popularity, album, *features, genres) = song
    header(song, album_cover(track_id, name, artist or ""), days, spotify_link, christmas)
    left, right = st.columns([1.5, 1], gap="large")
    with left:
        match_list(album_cover, matches)
    with right:
        if features[0] is not None:
            sound_card(features, catalog_avg)
            if track_id.startswith("deezer:"):
                st.markdown('<div class="gd-note">Mood scores estimated from the 30 second '
                            'preview.</div>', unsafe_allow_html=True)
        if days:
            chart_card(run_query, days)

