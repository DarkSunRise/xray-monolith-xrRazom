-- Dungeons that belong to a squad. A copy is a map of its own, and its name is the location of
-- whoever is in it. Rows go when the copy does.
BEGIN;
CREATE TABLE s3.copy (
    number bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    level text NOT NULL,
    name text NOT NULL UNIQUE GENERATED ALWAYS AS (level || '_' || number) STORED,
    made timestamptz NOT NULL DEFAULT now(),
    seen timestamptz NOT NULL DEFAULT now()  -- when somebody last played there or was on the way
);
CREATE TABLE s3.copy_visit (
    name text NOT NULL REFERENCES s3.copy (name) ON DELETE CASCADE,
    account_id bigint NOT NULL,
    squad_id integer,  -- of that visit. It may have ended since
    visited timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (name, account_id)
);

-- What somebody's task wants in a dungeon. Every copy that they enter gets it once, until they have it.
CREATE TABLE s3.copy_wish (
    wish_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    level text NOT NULL,
    account_id bigint NOT NULL,
    words text NOT NULL,
    told timestamptz NOT NULL DEFAULT now(),
    UNIQUE (level, account_id, words)
);
CREATE TABLE s3.copy_granted (
    name text NOT NULL REFERENCES s3.copy (name) ON DELETE CASCADE,
    wish_id bigint NOT NULL REFERENCES s3.copy_wish ON DELETE CASCADE,
    PRIMARY KEY (name, wish_id)
);

-- New errands for this copy from the tasks of these players, in the order of the tasks.
CREATE FUNCTION s3.grant_wishes(p_name text, p_accounts bigint[])
RETURNS TABLE (number bigint, wish text) LANGUAGE plpgsql STRICT AS $$
DECLARE
    w s3.copy_wish%ROWTYPE;
BEGIN
    FOR w IN SELECT one.* FROM s3.copy_wish one JOIN s3.copy c ON c.level = one.level
             WHERE c.name = p_name AND one.account_id = ANY (p_accounts) ORDER BY one.wish_id
    LOOP
        INSERT INTO s3.copy_granted VALUES (p_name, w.wish_id) ON CONFLICT DO NOTHING;
        CONTINUE WHEN NOT FOUND;
        INSERT INTO s3.errand (level, words) VALUES ('@' || p_name, w.words) RETURNING errand_id INTO number;
        wish := w.words;
        RETURN NEXT;
    END LOOP;
END $$;
UPDATE s3.version SET number = 4;
COMMIT;
