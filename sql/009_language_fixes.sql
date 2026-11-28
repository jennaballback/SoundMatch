-- =====================================================================
-- 009_language_fixes.sql : your own corrections to the language guesses
--
-- sql/006 guesses each song's language, and sometimes guesses wrong.
-- This file keeps a list of corrections in the table language_fixes
-- (song name, artist, the right language) and writes them into tracks.
--
-- To fix another song: add a line to the INSERT below and run this
-- whole file again in the Neon SQL Editor.
-- If you ever run 006 again, run this file right after it, so your
-- corrections win over the guesses.
--
-- Safe to run again: songs already in the list are just updated.
-- =====================================================================

-- The list of corrections. The song and artist are kept in lower case
-- so "QARAN" and "Qaran" count as the same artist.
CREATE TABLE IF NOT EXISTS language_fixes (
    song     text NOT NULL,
    artist   text NOT NULL,
    language text NOT NULL,
    PRIMARY KEY (song, artist)
);

INSERT INTO language_fixes (song, artist, language) VALUES
    (lower('Haaye Oye (feat. Ash King)'), lower('QARAN'),              'Punjabi'),
    (lower('Orasaadha - Madras Gig'),     lower('Vivek - Mervin'),     'Tamil'),
    (lower('High On Love'),               lower('Yuvan Shankar Raja'), 'Tamil'),
    (lower('Step On Me'),                 lower('The Cardigans'),      'English'),
    (lower('Apocalypse'),                 lower('Cigarettes After Sex'), 'English')
ON CONFLICT (song, artist) DO UPDATE SET language = EXCLUDED.language;

-- Write the corrections into tracks. A song counts when its name matches
-- and the artist is any of the song's artists. Every copy of the song
-- gets fixed (the catalog often lists a song once per genre).
UPDATE tracks t
SET language = f.language
FROM language_fixes f, track_artists ta, artists a
WHERE ta.track_id = t.track_id
  AND a.artist_id = ta.artist_id
  AND lower(t.name) = f.song
  AND lower(a.name) = f.artist
  AND t.language IS DISTINCT FROM f.language;

-- Check: every correction and how many copies of the song now have it.
-- A 0 means the name or artist is spelled differently in the catalog.
SELECT f.song, f.artist, f.language, count(t.track_id) AS songs_fixed
FROM language_fixes f
LEFT JOIN artists a ON lower(a.name) = f.artist
LEFT JOIN track_artists ta ON ta.artist_id = a.artist_id
LEFT JOIN tracks t ON t.track_id = ta.track_id AND lower(t.name) = f.song
                  AND t.language = f.language
GROUP BY f.song, f.artist, f.language
ORDER BY f.song;
