-- Character ownership between map servers. One row owns one whole character:
-- money, health and inventory live in its record and change hands together.
-- Trusted coordinator only, READ COMMITTED. The game never connects here.
BEGIN;
CREATE SCHEMA s3;
-- The first version. Later changes are in migrations/, one file for each step.
CREATE TABLE s3.version AS SELECT 1 AS number;

-- Each process start gets a new identity, even when reusing the same map.
CREATE TABLE s3.instance (
    boot_id bigint PRIMARY KEY,
    location text NOT NULL,
    capacity integer NOT NULL CHECK (capacity > 0)
);

-- Who may log in to a lasting world. Other players can see the account number,
-- so a secret key of the client proves it. Only its hash is stored.
CREATE TABLE s3.account (
    account_id bigint PRIMARY KEY,
    nickname text NOT NULL,
    key_hash bytea NOT NULL CHECK (length(key_hash) = 32),
    created timestamptz NOT NULL DEFAULT now(),
    last_login timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX ON s3.account (lower(nickname));

CREATE TABLE s3.character (
    character_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    account_id bigint NOT NULL UNIQUE,
    nickname text NOT NULL,
    owner_boot bigint NOT NULL REFERENCES s3.instance,
    epoch bigint NOT NULL DEFAULT 1 CHECK (epoch > 0),
    revision bigint NOT NULL DEFAULT 0 CHECK (revision >= 0),
    record bytea NOT NULL,
    pending uuid UNIQUE,
    -- False from an accepted move until the new owner has saved its world. Until
    -- then the record here is the only copy, and a restarted owner must load it.
    settled boolean NOT NULL DEFAULT true
);

CREATE TABLE s3.handoff (
    ticket uuid PRIMARY KEY,
    character_id bigint NOT NULL REFERENCES s3.character,
    source_boot bigint NOT NULL REFERENCES s3.instance,
    target_boot bigint NOT NULL REFERENCES s3.instance,
    source_epoch bigint NOT NULL,
    revision bigint NOT NULL,
    state text NOT NULL CHECK (state IN ('prepared', 'accepted', 'cancelled')),
    UNIQUE (character_id, source_epoch),
    CHECK (source_boot <> target_boot)
);

ALTER TABLE s3.character ADD FOREIGN KEY (pending) REFERENCES s3.handoff;
-- The engine treats nicknames as case-insensitive keys.
CREATE UNIQUE INDEX ON s3.character (lower(nickname));
CREATE INDEX ON s3.character (owner_boot);
CREATE UNIQUE INDEX ON s3.handoff (character_id) WHERE state = 'prepared';
CREATE INDEX ON s3.handoff (target_boot) WHERE state = 'prepared';

-- Who plays together, on whichever map each of them is. Keyed by account, since
-- a player can join before the first crossing enrolls the character. Never a
-- unit of ownership: characters move and are saved one by one.
CREATE TABLE s3.squad (
    squad_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY
);
CREATE TABLE s3.squad_member (
    account_id bigint PRIMARY KEY,
    nickname text NOT NULL,
    squad_id integer NOT NULL REFERENCES s3.squad ON DELETE CASCADE
);
CREATE INDEX ON s3.squad_member (squad_id);

-- Includes frozen players at the source, preserving their place on rollback.
CREATE VIEW s3.slots AS
SELECT i.boot_id, i.capacity,
       (SELECT count(*) FROM s3.character c WHERE c.owner_boot = i.boot_id) +
       (SELECT count(*) FROM s3.handoff h WHERE h.target_boot = i.boot_id AND h.state = 'prepared') AS used
FROM s3.instance i;

-- First sight of a character. No row means that this account or name already
-- exists, so a second world can never introduce a copy.
CREATE FUNCTION s3.enroll(p_account bigint, p_nickname text, p_boot bigint, p_record bytea)
RETURNS TABLE (character_id bigint, epoch bigint, revision bigint) LANGUAGE sql AS $$
    INSERT INTO s3.character AS c (account_id, nickname, owner_boot, record)
    VALUES (p_account, p_nickname, p_boot, p_record)
    ON CONFLICT DO NOTHING
    RETURNING c.character_id, c.epoch, c.revision
$$;

-- A delayed or retried save must identify both this authority and this exact
-- state. The updated row is the acknowledgement. No row means rejection.
CREATE FUNCTION s3.save_record(p_actor bigint, p_boot bigint, p_epoch bigint,
                              p_revision bigint, p_record bytea)
RETURNS bigint LANGUAGE sql AS $$
    UPDATE s3.character SET record = p_record, revision = revision + 1
    WHERE character_id = p_actor AND owner_boot = p_boot AND epoch = p_epoch
      AND revision = p_revision AND pending IS NULL
    RETURNING revision
$$;

-- Source has already stopped accepting gameplay and flushed its final report.
-- The target must be ready to load the character. Never wait for a network
-- response inside this transaction.
CREATE FUNCTION s3.prepare_move(p_ticket uuid, p_actor bigint, p_from bigint,
                               p_to bigint, p_epoch bigint, p_revision bigint)
RETURNS text LANGUAGE plpgsql STRICT AS $$
DECLARE
    c s3.character%ROWTYPE;
    previous s3.handoff%ROWTYPE;
BEGIN
    SELECT * INTO c FROM s3.character WHERE character_id = p_actor FOR UPDATE;
    IF NOT FOUND THEN RETURN 'unknown'; END IF;
    SELECT * INTO previous FROM s3.handoff WHERE ticket = p_ticket;
    IF FOUND THEN
        IF (previous.character_id, previous.source_boot, previous.target_boot,
            previous.source_epoch, previous.revision) =
           (p_actor, p_from, p_to, p_epoch, p_revision) THEN
            RETURN 'replay-' || previous.state;
        END IF;
        RETURN 'ticket-conflict';
    END IF;
    IF c.owner_boot <> p_from OR c.epoch <> p_epoch OR c.revision <> p_revision
       OR c.pending IS NOT NULL THEN RETURN 'stale'; END IF;
    IF p_from = p_to THEN RETURN 'same-server'; END IF;

    -- Serialize contenders for a destination. Read occupancy with a fresh
    -- READ COMMITTED snapshot after acquiring the lock.
    PERFORM 1 FROM s3.instance WHERE boot_id = p_to FOR UPDATE;
    IF NOT FOUND THEN RETURN 'unknown'; END IF;
    IF EXISTS (SELECT 1 FROM s3.slots WHERE boot_id = p_to AND used >= capacity)
    THEN RETURN 'full'; END IF;

    INSERT INTO s3.handoff VALUES (p_ticket, p_actor, p_from, p_to, p_epoch, p_revision, 'prepared')
        ON CONFLICT (ticket) DO NOTHING;
    IF NOT FOUND THEN RETURN 'ticket-conflict'; END IF;
    UPDATE s3.character SET pending = p_ticket, epoch = epoch + 1 WHERE character_id = p_actor;
    RETURN 'prepared';
END $$;

-- The coordinator accepts a target readiness report or cancels an unclaimed
-- reservation. The old epoch is invalid even when the source regains control.
CREATE FUNCTION s3.finish_move(p_ticket uuid, p_target bigint, p_accept boolean)
RETURNS text LANGUAGE plpgsql STRICT AS $$
DECLARE
    h s3.handoff%ROWTYPE;
    c s3.character%ROWTYPE;
BEGIN
    SELECT * INTO h FROM s3.handoff WHERE ticket = p_ticket FOR UPDATE;
    IF NOT FOUND OR h.target_boot <> p_target THEN RETURN 'stale'; END IF;
    IF h.state <> 'prepared' THEN RETURN 'replay-' || h.state; END IF;
    SELECT * INTO c FROM s3.character WHERE character_id = h.character_id FOR UPDATE;
    IF c.pending IS DISTINCT FROM p_ticket OR c.owner_boot <> h.source_boot
       OR c.epoch <> h.source_epoch + 1 OR c.revision <> h.revision THEN RETURN 'stale'; END IF;
    UPDATE s3.character SET pending = NULL, epoch = epoch + 1, settled = settled AND NOT p_accept,
        owner_boot = CASE WHEN p_accept THEN h.target_boot ELSE h.source_boot END
        WHERE character_id = c.character_id;
    UPDATE s3.handoff SET state = CASE WHEN p_accept THEN 'accepted' ELSE 'cancelled' END
        WHERE ticket = p_ticket RETURNING state INTO h.state;
    RETURN h.state;
END $$;

-- Whoever the last process of this map owned belongs to p_boot: a process that
-- replaces it, or the same one under a new coordinator. The higher epoch rejects
-- what the old side may still write. Characters on the way stay with their ticket.
CREATE FUNCTION s3.take_over(p_boot bigint)
RETURNS TABLE (account_id bigint, character_id bigint, epoch bigint, revision bigint, settled boolean)
LANGUAGE sql AS $$
    UPDATE s3.character AS c SET owner_boot = p_boot, epoch = c.epoch + 1
    FROM s3.instance o, s3.instance n
    WHERE c.owner_boot = o.boot_id AND n.boot_id = p_boot AND o.location = n.location AND c.pending IS NULL
    RETURNING c.account_id, c.character_id, c.epoch, c.revision, c.settled
$$;

-- The first login creates the account. A name can change until it has a character,
-- which the map may already have saved under the name before.
CREATE FUNCTION s3.login(p_account bigint, p_nickname text, p_key_hash bytea)
RETURNS text LANGUAGE plpgsql STRICT AS $$
DECLARE
    a s3.account%ROWTYPE;
BEGIN
    INSERT INTO s3.account VALUES (p_account, p_nickname, p_key_hash) ON CONFLICT DO NOTHING;
    SELECT * INTO a FROM s3.account WHERE account_id = p_account FOR UPDATE;
    IF NOT FOUND THEN RETURN 'taken'; END IF;
    IF a.key_hash <> p_key_hash THEN RETURN 'key'; END IF;
    IF EXISTS (SELECT 1 FROM s3.character WHERE account_id = p_account AND nickname <> p_nickname) THEN
        RETURN 'renamed';
    END IF;
    UPDATE s3.account SET nickname = p_nickname, last_login = now() WHERE account_id = p_account;
    RETURN 'ok';
EXCEPTION WHEN unique_violation THEN
    RETURN 'taken';
END $$;

-- Join the squad of another player, who gets a new one if still alone.
CREATE FUNCTION s3.join_squad(p_account bigint, p_nickname text, p_with bigint,
                              p_with_nickname text, p_limit integer)
RETURNS text LANGUAGE plpgsql STRICT AS $$
DECLARE
    s integer;
BEGIN
    IF p_account = p_with THEN RETURN 'same-player'; END IF;
    -- Changes are rare. One at a time keeps the limit and lone squads simple.
    LOCK TABLE s3.squad_member IN SHARE ROW EXCLUSIVE MODE;
    IF EXISTS (SELECT 1 FROM s3.squad_member WHERE account_id = p_account) THEN RETURN 'member'; END IF;
    SELECT squad_id INTO s FROM s3.squad_member WHERE account_id = p_with;
    IF NOT FOUND THEN
        INSERT INTO s3.squad DEFAULT VALUES RETURNING squad_id INTO s;
        INSERT INTO s3.squad_member VALUES (p_with, p_with_nickname, s);
    ELSIF (SELECT count(*) FROM s3.squad_member WHERE squad_id = s) >= p_limit THEN
        RETURN 'full';
    END IF;
    INSERT INTO s3.squad_member VALUES (p_account, p_nickname, s);
    RETURN 'joined';
END $$;

-- A squad of one is no squad, so the last two part together.
CREATE FUNCTION s3.leave_squad(p_account bigint)
RETURNS text LANGUAGE plpgsql STRICT AS $$
DECLARE
    s integer;
BEGIN
    LOCK TABLE s3.squad_member IN SHARE ROW EXCLUSIVE MODE;
    DELETE FROM s3.squad_member WHERE account_id = p_account RETURNING squad_id INTO s;
    IF NOT FOUND THEN RETURN 'alone'; END IF;
    IF (SELECT count(*) FROM s3.squad_member WHERE squad_id = s) < 2 THEN
        DELETE FROM s3.squad WHERE squad_id = s;
    END IF;
    RETURN 'left';
END $$;
COMMIT;
