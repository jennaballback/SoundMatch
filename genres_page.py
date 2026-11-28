"""The Genres page when no genre is picked yet (app.py calls show_overview).

Two parts:
  1. "Big on the US chart today": the 4 genres with the most songs on the
     newest saved chart.
  2. A card for every genre with its song count and three small bars
     (Energy, Dance, Happy). Two dropdowns filter the cards by family
     (Pop, Rock, ...) and sort them.

Clicking a card or a chart tile opens that genre's page, the same way the
old genre chips did (?page=Genres&genre=...).
"""

import html
from urllib.parse import quote

import streamlit as st

# Every genre with its number of songs and its average energy,
# danceability and happiness (valence), biggest genre first.
GENRE_CARDS_SQL = """
SELECT g.name, count(DISTINCT lower(t.name)) AS songs,
       avg(f.energy), avg(f.danceability), avg(f.valence)
FROM genres g
JOIN track_genres tg ON tg.genre_id = g.genre_id
JOIN tracks t ON t.track_id = tg.track_id
LEFT JOIN audio_features f ON f.track_id = t.track_id
GROUP BY g.name
ORDER BY songs DESC, g.name
"""

# The genres with the most songs on the newest saved chart. Songs not
# matched to the catalog have no genre, so they aren't counted.
CHART_GENRES_SQL = """
SELECT g.name, count(DISTINCT lower(c.lastfm_track_name)) AS on_chart
FROM chart_entries c
JOIN track_genres tg ON tg.track_id = c.track_id
JOIN genres g ON g.genre_id = tg.genre_id
WHERE c.chart_date = (SELECT max(chart_date) FROM chart_entries)
GROUP BY g.name
ORDER BY on_chart DESC, g.name
LIMIT 4
"""

# Which family each genre belongs to. A genre that isn't listed here
# (for example one added later from Last.fm tags) shows under "Other".
FAMILIES = {
    "Pop": "pop indie-pop power-pop synth-pop k-pop j-pop mandopop cantopop "
           "j-idol pop-film dance",
    "Rock": "rock alt-rock alternative indie hard-rock punk punk-rock psych-rock "
            "grunge emo j-rock rock-n-roll rockabilly british goth ska guitar",
    "Metal and heavy": "metal heavy-metal black-metal death-metal metalcore "
                       "grindcore hardcore industrial",
    "Electronic and dance": "edm electronic electro house deep-house chicago-house "
                            "progressive-house techno detroit-techno minimal-techno "
                            "trance dubstep drum-and-bass breakbeat hardstyle idm "
                            "trip-hop club party j-dance garage",
    "Hip-hop, R&B and soul": "hip-hop r-n-b soul funk groove disco gospel blues "
                             "dancehall reggae dub afrobeat",
    "Latin and Brazil": "latin latino reggaeton salsa samba tango brazil mpb "
                        "pagode sertanejo forro spanish",
    "Around the world": "indian iranian turkish malay french german swedish world-music",
    "Folk, country and acoustic": "folk country bluegrass honky-tonk acoustic "
                                  "singer-songwriter songwriter",
    "Classical, jazz and stage": "classical opera piano jazz show-tunes new-age ambient",
    "Moods and moments": "happy sad chill sleep study romance kids children disney "
                         "comedy anime",
}
FAMILY_OF = {g: family for family, names in FAMILIES.items() for g in names.split()}

SORTS = ["Most songs", "Energy", "Danceability", "Happiness", "A to Z"]

# How many cards show before you press "Show all".
FIRST_CARDS = 16


@st.cache_data(ttl=3600)
def genre_cards(_run_query) -> list[tuple]:
    # The _ in front of _run_query tells Streamlit's cache not to look at it.
    return _run_query(GENRE_CARDS_SQL)


@st.cache_data(ttl=600)
def chart_genres(_run_query) -> list[tuple]:
    return _run_query(CHART_GENRES_SQL)


def genre_url(name: str) -> str:
    return "?page=Genres&genre=" + quote(name)


def card(name: str, songs: int, energy, dance, happy) -> str:
    # One card: the name, the song count, then three thin green bars.
    # A genre with no sound numbers gets empty bars (None counts as 0).
    bars = "".join(
        f'<div class="mini-bar">{label}<div class="track">'
        f'<div class="fill" style="width:{100 * float(value or 0):.0f}%"></div></div></div>'
        for label, value in [("Energy", energy), ("Dance", dance), ("Happy", happy)]
    )
    return (f'<a class="genre-card" href="{genre_url(name)}" target="_self">'
            f'<div class="name">{html.escape(name)}</div>'
            f'<div class="count">{songs:,} songs</div>'
            f'<div class="mini-bars">{bars}</div></a>')


def show_overview(run_query) -> None:
    cards = genre_cards(run_query)
    songs_in = {row[0]: row[1] for row in cards}

    # Part 1: the genres that are big on the chart today.
    top = chart_genres(run_query)
    if top:
        tiles = "".join(
            f'<a class="chart-genre" href="{genre_url(name)}" target="_self">'
            f'<div><div class="name">{html.escape(name)}</div>'
            f'<div class="count">{songs_in.get(name, 0):,} songs</div></div>'
            f'<div class="on-chart">{on_chart}<span>on the chart</span></div></a>'
            for name, on_chart in top
        )
        st.markdown('<div class="section-title">Big on the US chart today</div>'
                    f'<div class="chart-genres">{tiles}</div>', unsafe_allow_html=True)

    # Part 2: every genre as a card. The title sits on the left and the two
    # dropdowns on the right, lined up along the bottom.
    title, family_box, sort_box = st.columns([2, 1, 1], vertical_alignment="bottom")
    families = list(FAMILIES)
    if any(row[0] not in FAMILY_OF for row in cards):
        families.append("Other")
    # label_visibility="collapsed" hides the labels above the boxes;
    # format_func writes "Family: ..." and "Sort: ..." inside them instead.
    family = family_box.selectbox("Family", ["All"] + families, key="genre_family",
                                  label_visibility="collapsed",
                                  format_func=lambda f: f"Family: {f}")
    sort = sort_box.selectbox("Sort", SORTS, key="genre_sort", label_visibility="collapsed",
                              format_func=lambda s: f"Sort: {s}")

    if family != "All":
        cards = [row for row in cards if FAMILY_OF.get(row[0], "Other") == family]
    # The rows come from the database biggest first, so "Most songs" needs
    # no sorting. reverse=True puts the highest numbers first.
    if sort == "Energy":
        cards = sorted(cards, key=lambda row: row[2] or 0, reverse=True)
    elif sort == "Danceability":
        cards = sorted(cards, key=lambda row: row[3] or 0, reverse=True)
    elif sort == "Happiness":
        cards = sorted(cards, key=lambda row: row[4] or 0, reverse=True)
    elif sort == "A to Z":
        cards = sorted(cards, key=lambda row: row[0])

    heading = "All genres" if family == "All" else family
    title.markdown(f'<div class="section-title">{html.escape(heading)} '
                   f'<span class="section-count">{len(cards)}</span></div>',
                   unsafe_allow_html=True)

    # Only the first 16 cards until you press "Show all". Picking a family
    # always shows all of its genres.
    show_all = family != "All" or st.session_state.get("genres_show_all", False)
    shown = cards if show_all else cards[:FIRST_CARDS]
    st.markdown('<div class="genre-grid">' + "".join(card(*row) for row in shown) + "</div>",
                unsafe_allow_html=True)
    if not show_all and len(cards) > FIRST_CARDS:
        st.button(f"Show all {len(cards)}", key="genres_more",
                  on_click=lambda: st.session_state.update(genres_show_all=True))
