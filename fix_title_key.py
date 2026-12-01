from pathlib import Path

FILE = Path(__file__).resolve().parent / "pipelines" / "analyze_chart_songs.py"

OLD = '''    wanted = plain(name)
    return next((track_id for track_id, title in cur.fetchall()
                 if wanted and plain(title) == wanted), None)
'''
NEW = '''    wanted = title_key(name)
    return next((track_id for track_id, title in cur.fetchall()
                 if wanted and title_key(title) == wanted), None)


def title_key(title: str) -> str:
    """A title with [square bracket] parts dropped, lowercased, for spotting
    a renamed song. "(feat. X)" stays: it can mean a different version."""
    return " ".join(re.sub(r"[\\W_]+", " ", re.sub(r"\\[.*?\\]", " ", title or "").casefold()).split())
'''

text = FILE.read_text(encoding="utf-8-sig").replace("\r\n", "\n")
if "def title_key" in text:
    raise SystemExit("analyze_chart_songs.py already has title_key. Nothing changed.")
if text.count(OLD) != 1:
    raise SystemExit("analyze_chart_songs.py doesn't look as expected. Nothing changed.")
FILE.write_text(text.replace(OLD, NEW), encoding="utf-8")
print("analyze_chart_songs.py updated: only [square bracket] parts are ignored.")
