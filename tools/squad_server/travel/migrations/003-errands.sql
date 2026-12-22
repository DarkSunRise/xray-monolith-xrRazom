-- What one map wants done on another, such as a squad that a task puts there.
-- A row waits until that map starts from a save in which it is done.
BEGIN;
CREATE TABLE s3.errand (
    errand_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    level text NOT NULL,
    words text NOT NULL,
    told timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON s3.errand (level, errand_id);
UPDATE s3.version SET number = 3;
COMMIT;
