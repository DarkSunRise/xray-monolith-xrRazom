-- What a squad has learned while one of its members was on another map or offline.
-- A row waits until that member's saved record says that it has heard it.
BEGIN;
CREATE TABLE s3.news (
    news_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    account_id bigint NOT NULL,
    words text NOT NULL,
    told timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON s3.news (account_id, news_id);
UPDATE s3.version SET number = 2;
COMMIT;
