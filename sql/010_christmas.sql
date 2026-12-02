-- Christmas songs: mark them, so they only suggest each other.
--
-- A song counts as a Christmas song when ANY of these says so:
--   1. its title has a Christmas word (Christmas, Xmas, Santa, Jingle, ...)
--   2. a vote in christmas_votes: Apple's chart genre (source 'apple') or
--      the Deezer album genre (source 'deezer') said Holiday/Christmas
--   3. a hand fix in christmas_votes (source 'hand'), which also wins
--      the other way: is_christmas = false un-marks a song the words got wrong
--
-- tracks.is_christmas stores the answer so searches stay fast.
-- refresh_christmas() recomputes it; the daily job calls it after adding
-- new songs. Safe to run this file again at any time.

CREATE TABLE IF NOT EXISTS christmas_votes (
    title        text    NOT NULL,   -- lower-cased song title
    artist       text    NOT NULL,   -- lower-cased main artist
    source       text    NOT NULL,   -- 'apple', 'deezer' or 'hand'
    is_christmas boolean NOT NULL,
    PRIMARY KEY (title, artist, source)
);

ALTER TABLE tracks ADD COLUMN IF NOT EXISTS is_christmas boolean NOT NULL DEFAULT false;

-- Title words. \m and \M mean "start/end of a word", so "Santa" matches but
-- "Santana" doesn't. "(feat. Katie Noel)" parts are ignored. Plain "Santa"
-- is skipped when it's Spanish/Portuguese for "holy/saint" ("La Santa",
-- "Mala Santa", "Santa Catarina"); "Santa Claus" always counts.
CREATE OR REPLACE FUNCTION christmas_title(title text) RETURNS boolean
LANGUAGE sql IMMUTABLE AS $$
  WITH t AS (SELECT regexp_replace(coalesce(title, ''),
                    '[(\[] *(feat|ft|with)\M[^)\]]*[)\]]', '', 'gi') AS x)
  SELECT x ~* ('\m(christmas|xmas)'
            || '|\m(jingle|mistletoe|sleigh|navidad|reindeer|rudolph|snowman|yuletide|noel)\M'
            || '|silent night|let it snow|winter wonderland|deck the hall|holly jolly|santa claus')
      OR (x ~* '\msanta\M'
          AND x !~* '\m(la|mala|m.o|lapa|em|de|una|mi|tu|sua|minha|nossa|virgem|santa)\s+santa\M'
          AND x !~* '\msanta\s+(luc.a|catarina|monica|barbara|fe|cruz|ana|clara|rosa|maria|marta|teresa|muerte|ceia|borrachera|madre|mar.a)\M'
          AND x !~* '^santa$')
  FROM t
$$;

CREATE OR REPLACE FUNCTION christmas_song(title text, artist text) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT coalesce(
    (SELECT v.is_christmas FROM christmas_votes v
     WHERE v.source = 'hand' AND v.title = lower(christmas_song.title)
       AND v.artist = lower(coalesce(christmas_song.artist, ''))),
    christmas_title(christmas_song.title)
    OR EXISTS (SELECT 1 FROM christmas_votes v
               WHERE v.source <> 'hand' AND v.is_christmas
                 AND v.title = lower(christmas_song.title)
                 AND v.artist = lower(coalesce(christmas_song.artist, ''))))
$$;

-- Recompute tracks.is_christmas; returns how many songs changed.
CREATE OR REPLACE FUNCTION refresh_christmas() RETURNS integer
LANGUAGE sql AS $$
  WITH changed AS (
    UPDATE tracks t
    SET is_christmas = christmas_song(t.name, a.name)
    FROM track_artists ta
    JOIN artists a ON a.artist_id = ta.artist_id
    WHERE ta.track_id = t.track_id AND ta.position = 1
      AND t.is_christmas IS DISTINCT FROM christmas_song(t.name, a.name)
    RETURNING 1
  )
  SELECT count(*)::integer FROM changed
$$;

-- Hand fixes: Christmas songs with no Christmas word in the title.
-- Add a row here (is_christmas false to un-mark one) and run this file again.
INSERT INTO christmas_votes (title, artist, source, is_christmas) VALUES
    ('underneath the tree', 'kelly clarkson', 'hand', true),
    ('it''s the most wonderful time of the year', 'andy williams', 'hand', true),
    ('little saint nick', 'the beach boys', 'hand', true),
    ('my only wish (this year)', 'britney spears', 'hand', true),
    ('linus and lucy', 'vince guaraldi trio', 'hand', true),
    ('a holly jolly christmas', 'burl ives', 'hand', true),
    -- not Christmas songs, even with a Christmas word in the title
    ('silent night, bodom night', 'children of bodom', 'hand', false),
    ('jingle jingle', 'pritam', 'hand', false)
ON CONFLICT (title, artist, source) DO UPDATE SET is_christmas = EXCLUDED.is_christmas;

SELECT refresh_christmas();
