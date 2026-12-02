"""Save today's Apple Music US top 100 as a dated snapshot in Postgres.

Usage:
    python pipelines/fetch_chart.py --file data/sample_lastfm_chart.json   # offline test
    python pipelines/fetch_chart.py                                         # the real thing (no key needed)
    python pipelines/fetch_chart.py --date 2026-09-20 --file data/sample_lastfm_chart.json
                                                                            # pretend the sample is another day

What it does, in one transaction:
    1. EXTRACT    get Apple Music's US most-played chart, or read a saved JSON file with --file
    2. LOAD       store the chart JSON in staging.lastfm_chart_raw (one row per day)
    3. TRANSFORM  run sql/003_transform_chart.sql: raw JSON -> chart_entries rows   <- you write this
    4. MATCH      run sql/004_match_chart.sql: link chart rows to catalog tracks    <- you write this
    5. Print what's in chart_entries for that day

Safe to run as many times as you like: every step upserts, so a second run
on the same day replaces that day's snapshot instead of duplicating it.
Steps 3 and 4 are skipped with a message until you've written those files,
so you can run this right away and watch the raw JSON land first.

Where the chart comes from: until 2026-12-01 it was Last.fm's US top tracks,
until Last.fm made that list paid. Since then it's Apple Music's free daily
US top 100 (most played songs), reshaped to look like Last.fm's answer so
sql/003 and everything after it work unchanged. That's why the tables and
columns still say "lastfm".
"""

import argparse
import json
import os
import re
import sys
from datetime import date
from pathlib import Path

import psycopg
import requests
from dotenv import load_dotenv
from psycopg.types.json import Jsonb

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_SQL = ROOT / "sql" / "001_schema.sql"
TRANSFORM_SQL = ROOT / "sql" / "003_transform_chart.sql"
MATCH_SQL = ROOT / "sql" / "004_match_chart.sql"

# Apple's free chart feeds. The second address is the older one, tried if
# the first ever stops answering.
APPLE_URLS = [
    "https://rss.marketingtools.apple.com/api/v2/us/music/most-played/100/songs.json",
    "https://rss.applemarketingtools.com/api/v2/us/music/most-played/100/songs.json",
]
DEFAULT_DSN = "postgresql://music:music@localhost:5432/music"


def fetch_from_apple() -> dict:
    """Apple Music's US top 100 most-played songs, shaped like Last.fm's chart.

    Apple's free feed (no key) has a "results" list, best first, with
    "name" and "artistName". sql/003 reads Last.fm's layout:
    tracks.track[], each with name, artist.name and @attr.rank counting
    from 0. Apple has no listener counts, so listeners is left empty.
    """
    last_error = None
    for url in APPLE_URLS:
        try:
            response = requests.get(url, timeout=30)
            response.raise_for_status()
            songs = response.json()["feed"]["results"]
            break
        except (requests.RequestException, ValueError, KeyError) as e:
            last_error = e
    else:
        sys.exit(f"Couldn't get Apple Music's chart. Try again in a minute. Details: {last_error}")
    tracks = [{"name": song["name"],
               "artist": {"name": song["artistName"]},
               "listeners": None,
               "@attr": {"rank": str(i)},
               "apple_id": song.get("id"),
               "url": song.get("url"),
               "genres": [g.get("name") for g in song.get("genres", [])]}
              for i, song in enumerate(songs)]
    return {"source": "apple_music", "tracks": {"track": tracks}}


def main_artist(credit: str, known: set[str]) -> str:
    """The main artist from Apple's full credit.

    Apple lists everyone on a song as one name, like "Justice, Tame Impala,
    SZA & King Gizzard & The Lizard Wizard"; Last.fm (and the catalog)
    only had the first one, "Justice". Names can contain ", " or " & "
    themselves ("Tyler, The Creator", "Simon & Garfunkel"), so the longest
    start of the credit that's already an artist in the catalog wins.
    A new artist the catalog doesn't know gets the part before the first
    ", " or " & ".
    """
    pieces = re.split(r"(, | & )", credit)
    starts = ["".join(pieces[:i]) for i in range(len(pieces), 0, -2)]  # longest first
    for start in starts:
        if start.lower() in known:
            return start
    return pieces[0]


def has_sql(path: Path) -> bool:
    """True if the file contains something besides comments and blank lines."""
    if not path.exists():
        return False
    without_comments = re.sub(r"--[^\n]*", "", path.read_text(encoding="utf-8-sig"))
    return without_comments.strip() != ""


def run_sql_file(cur: psycopg.Cursor, path: Path, step: str) -> None:
    if has_sql(path):
        cur.execute(path.read_text(encoding="utf-8-sig"))
        print(f"{step}: ran {path.name}")
    else:
        print(f"{step}: skipped, {path.name} has no SQL yet (see WEEK2.md)")


def main() -> None:
    load_dotenv(ROOT / ".env")

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--file", type=Path, help="read the chart from a saved JSON file instead of calling the API")
    parser.add_argument("--date", type=date.fromisoformat, default=date.today(),
                        help="which chart_date to store it under, YYYY-MM-DD (default: today)")
    parser.add_argument("--dsn", default=os.environ.get("DATABASE_URL", DEFAULT_DSN),
                        help="Postgres connection string (default: $DATABASE_URL)")
    args = parser.parse_args()

    # 1. EXTRACT
    if args.file:
        payload = json.loads(args.file.read_text(encoding="utf-8"))
        print(f"Extract: read {args.file}")
    else:
        payload = fetch_from_apple()
        print("Extract: got Apple Music's US top 100")

    n_tracks = len(payload.get("tracks", {}).get("track", []))
    if n_tracks == 0:
        sys.exit("The chart came back empty, so nothing was saved. Try again in a minute.")
    print(f"         got {n_tracks} tracks for {args.date}")

    with psycopg.connect(args.dsn) as conn, conn.cursor() as cur:
        cur.execute(SCHEMA_SQL.read_text(encoding="utf-8-sig"))

        # Apple credits every artist on a song; keep just the main one so
        # it matches the catalog (see main_artist).
        if payload.get("source") == "apple_music":
            tracks = payload["tracks"]["track"]
            cur.execute("SELECT lower(name) FROM artists")
            known = {row[0] for row in cur.fetchall()}
            for track in tracks:
                track["apple_artist"] = track["artist"]["name"]
                track["artist"]["name"] = main_artist(track["apple_artist"], known)
            # Christmas votes from Apple's genres (sql/010_christmas.sql).
            cur.execute("SELECT to_regclass('christmas_votes') IS NOT NULL")
            if cur.fetchone()[0]:
                for track in tracks:
                    if any(g and ("holiday" in g.lower() or "christmas" in g.lower())
                           for g in track.get("genres", [])):
                        cur.execute("""
                            INSERT INTO christmas_votes VALUES (lower(%s), lower(%s), 'apple', true)
                            ON CONFLICT DO NOTHING""", (track["name"], track["artist"]["name"]))

        # 2. LOAD: one row per day. Re-running the same day overwrites it.
        cur.execute(
            """
            INSERT INTO staging.lastfm_chart_raw (chart_date, payload)
            VALUES (%s, %s)
            ON CONFLICT (chart_date) DO UPDATE
                SET payload = EXCLUDED.payload,
                    fetched_at = now()
            """,
            (args.date, Jsonb(payload)),
        )
        print("Load: saved the raw JSON in staging.lastfm_chart_raw")

        # 3. TRANSFORM and 4. MATCH: your SQL
        run_sql_file(cur, TRANSFORM_SQL, "Transform")
        run_sql_file(cur, MATCH_SQL, "Match")

        # 5. Summary
        cur.execute(
            "SELECT count(*), count(track_id) FROM chart_entries WHERE chart_date = %s",
            (args.date,),
        )
        total, matched = cur.fetchone()
        cur.execute(
            """
            SELECT rank, lastfm_track_name, lastfm_artist_name, track_id IS NOT NULL
            FROM chart_entries
            WHERE chart_date = %s
            ORDER BY rank
            LIMIT 10
            """,
            (args.date,),
        )
        top = cur.fetchall()

    print()
    if total == 0:
        print(f"chart_entries has no rows for {args.date} yet.")
        return
    print(f"chart_entries for {args.date}: {total} rows, {matched} matched to the catalog ({matched / total:.0%})")
    for rank, track, artist, is_matched in top:
        print(f"  {rank:>3}. {track} - {artist}{'' if is_matched else '   (no match)'}")


if __name__ == "__main__":
    main()
