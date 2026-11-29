"""Add songs you pick to the catalog, the same way the daily job adds new
chart songs (analyze_chart_songs.py): find the song on Deezer (artist and
title must match), measure its 30 second clip, estimate the moods with the
trained model, and save it marked "estimated".

Three ways to say which songs:

    python pipelines/add_songs.py --songs data/my_songs.txt
        a text file, one song per line:  Song - Artist

    python pipelines/add_songs.py --album "Prima" --artist "ADELA"
        every song on an album

    python pipelines/add_songs.py --album-link LINK1 LINK2 LINK3
        every song on one or more Deezer album links

No duplicates: a song is skipped if the catalog already has it (same
title and main artist, ignoring case, accents and bits like "(feat. X)"
or " - Remastered"), if its Deezer id is already saved, or if it came up
earlier in the same list.
"""

import argparse
import os
import re
import sys
import time

import joblib
import numpy as np
import psycopg
import requests
from dotenv import load_dotenv

from analyze_chart_songs import ADD_SOURCE_SQL, DEFAULT_DSN, ROOT, analyze, plain, save

# Every song the catalog already has, as (title, main artist), to compare
# with plain() so small spelling differences still count as the same song.
KNOWN_SQL = """
SELECT t.name, a.name
FROM tracks t
JOIN track_artists ta ON ta.track_id = t.track_id AND ta.position = 1
JOIN artists a ON a.artist_id = ta.artist_id
"""


def from_file(path: str) -> list[tuple[str, str]]:
    songs = []
    for line in open(path, encoding="utf-8-sig"):
        if " - " in line:
            name, artist = line.rsplit(" - ", 1)
            songs.append((name.strip(), artist.strip()))
        elif line.strip():
            print(f"  skipped line (needs 'Song - Artist'): {line.strip()}")
    return songs


def album_songs(album_id: str) -> list[tuple[str, str]]:
    data = requests.get(f"https://api.deezer.com/album/{album_id}", timeout=30).json()
    if "error" in data:
        sys.exit(f"Deezer has no album {album_id}")
    print(f"Album: {data['title']} by {data['artist']['name']}")
    return [(t["title"], t["artist"]["name"]) for t in data["tracks"]["data"]]


def find_album(album: str, artist: str) -> str:
    results = requests.get("https://api.deezer.com/search/album",
                           params={"q": f'artist:"{artist}" album:"{album}"'}, timeout=30).json()
    for result in results.get("data", []):
        if plain(result["artist"]["name"]) == plain(artist) and plain(album) in plain(result["title"]):
            return str(result["id"])
    sys.exit(f"Couldn't find the album {album} by {artist} on Deezer")


def main() -> None:
    load_dotenv(ROOT / ".env")
    parser = argparse.ArgumentParser(description="Add songs you pick to the catalog.")
    parser.add_argument("--songs", help="text file, one 'Song - Artist' per line")
    parser.add_argument("--album", help="album name (use with --artist)")
    parser.add_argument("--artist", help="the album's artist")
    parser.add_argument("--album-link", nargs="+", help="one or more Deezer album links")
    parser.add_argument("--dsn", default=os.environ.get("DATABASE_URL", DEFAULT_DSN))
    args = parser.parse_args()

    if args.songs:
        wanted = from_file(args.songs)
    elif args.album_link:
        wanted = []
        for link in args.album_link:
            match = re.search(r"album/(\d+)", link)
            if not match:
                sys.exit(f"This link has no album number in it: {link}")
            wanted += album_songs(match.group(1))
    elif args.album and args.artist:
        wanted = album_songs(find_album(args.album, args.artist))
    else:
        sys.exit("Say which songs: --songs FILE, --album NAME --artist NAME, or --album-link LINK")

    model_path = ROOT / "models" / "mood_model.joblib"
    if not model_path.exists():
        sys.exit("No trained model yet. Run first: python pipelines/train_mood_model.py")
    bundle = joblib.load(model_path)
    api_key = os.environ.get("LASTFM_API_KEY", "").strip()

    added = 0
    with psycopg.connect(args.dsn) as conn, conn.cursor() as cur:
        cur.execute(ADD_SOURCE_SQL)  # the 'estimated' marker column, if it's missing
        cur.execute(KNOWN_SQL)
        known = {(plain(n), plain(a)) for n, a in cur.fetchall()}
        cur.execute("SELECT track_id FROM tracks WHERE track_id LIKE 'deezer:%'")
        known_ids = {r[0] for r in cur.fetchall()}
        print(f"{len(wanted)} songs to check.\n")
        for i, (name, artist) in enumerate(wanted, start=1):
            label = f"{i:>3}/{len(wanted)}  {name} by {artist}"
            if (plain(name), plain(artist)) in known:
                print(f"{label}: already in the catalog")
                continue
            known.add((plain(name), plain(artist)))  # no repeats within the list
            try:
                result = analyze(name, artist, api_key, bundle)
            except Exception as error:  # one bad song shouldn't stop the rest
                print(f"{label}: skipped ({error})")
                continue
            if result is None:
                print(f"{label}: not on Deezer (or no preview), skipped")
                continue
            found, genre, sound, moods = result
            if f"deezer:{found['id']}" in known_ids:
                print(f"{label}: already in the catalog")
                continue
            known_ids.add(f"deezer:{found['id']}")
            if np.isnan(sound["tempo"]):
                sound["tempo"] = None
            save(cur, {"track_id": f"deezer:{found['id']}", "name": name, "artist": artist,
                       "genre": genre, "duration_ms": int(found["duration"]) * 1000,
                       "chart_name": name, "chart_artist": artist, **sound, **moods})
            conn.commit()
            added += 1
            print(f"{label}: added ({genre}, {sound['tempo'] or 0:.0f} BPM)")
            time.sleep(0.2)  # be polite to the free APIs

        # The ranked search view is a saved snapshot; refresh it so the new
        # songs show up in similar-song searches.
        cur.execute("SELECT to_regclass('features_ranked') IS NOT NULL")
        if added and cur.fetchone()[0]:
            cur.execute("REFRESH MATERIALIZED VIEW features_ranked")
        conn.commit()
    print(f"\nAdded {added} songs.")


if __name__ == "__main__":
    main()
