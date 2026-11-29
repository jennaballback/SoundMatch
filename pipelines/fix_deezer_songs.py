"""Find chart songs that were saved with the wrong Deezer song.

Before the artist-and-title check in analyze_chart_songs.py, Deezer's search
sometimes handed back a different song, and its id, cover, clip and sound were
saved under the chart song's name (e.g. "My Moon My Man" by Feist got
Madonna's "Read My Lips").

This asks Deezer what each "deezer:" song really is and compares it with the
name and artist in the catalog, using the same check as analyze_chart_songs.

    python pipelines/fix_deezer_songs.py            # only lists the wrong ones
    python pipelines/fix_deezer_songs.py --delete   # also removes them

After --delete, run python pipelines/analyze_chart_songs.py and the songs are
looked up again with the check, so they come back right (or are skipped).
"""

import argparse
import os
import time

import psycopg
import requests
from dotenv import load_dotenv

from analyze_chart_songs import DEFAULT_DSN, ROOT, same_song

DEEZER_SONGS_SQL = """
SELECT t.track_id, t.name, coalesce(a.name, '')
FROM tracks t
LEFT JOIN track_artists ta ON ta.track_id = t.track_id AND ta.position = 1
LEFT JOIN artists a ON a.artist_id = ta.artist_id
WHERE t.track_id LIKE 'deezer:%'
ORDER BY t.name
"""


def main() -> None:
    load_dotenv(ROOT / ".env")
    parser = argparse.ArgumentParser(description="Find songs saved with the wrong Deezer song.")
    parser.add_argument("--delete", action="store_true", help="remove the wrong ones")
    parser.add_argument("--dsn", default=os.environ.get("DATABASE_URL", DEFAULT_DSN))
    args = parser.parse_args()

    with psycopg.connect(args.dsn) as conn, conn.cursor() as cur:
        cur.execute(DEEZER_SONGS_SQL)
        songs = cur.fetchall()
        print(f"Checking {len(songs)} Deezer songs...\n")

        wrong = []
        for track_id, name, artist in songs:
            response = requests.get("https://api.deezer.com/track/" + track_id.removeprefix("deezer:"),
                                    timeout=30)
            found = response.json()
            time.sleep(0.15)  # Deezer allows about 50 requests per 5 seconds
            if "error" in found:
                print(f"  could not check {name} by {artist} ({found['error'].get('message', '')})")
                continue
            if not same_song(found, name, artist):
                wrong.append(track_id)
                got = f"{found.get('title', '?')} by {found.get('artist', {}).get('name', '?')}"
                print(f"  WRONG  {name} by {artist}  ->  Deezer has: {got}")

        print(f"\n{len(wrong)} of {len(songs)} are the wrong song.")
        if not wrong:
            return
        if not args.delete:
            print("Nothing changed. Run again with --delete to remove them.")
            return
        # Chart rows point at these songs without ON DELETE CASCADE, so
        # unlink them first. Deleting from tracks removes the artist, genre
        # and sound rows too (those tables cascade).
        cur.execute("UPDATE chart_entries SET track_id = NULL WHERE track_id = ANY(%s)", (wrong,))
        cur.execute("DELETE FROM tracks WHERE track_id = ANY(%s)", (wrong,))
        conn.commit()
        print(f"Removed {len(wrong)}. Now run: python pipelines/analyze_chart_songs.py")


if __name__ == "__main__":
    main()
