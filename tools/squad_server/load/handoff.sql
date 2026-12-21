-- Disposable PostgreSQL experiment, one synthetic campaign. All writes below
-- come from a trusted coordinator under READ COMMITTED. No game connection.
BEGIN;
CREATE SCHEMA s3_lab;

-- Each process start gets a new identity, even when reusing the same map.
CREATE TABLE s3_lab.instance (
    boot_id bigint PRIMARY KEY,
    location text NOT NULL,
    capacity integer NOT NULL CHECK (capacity > 0)
);

CREATE TABLE s3_lab.avatar (
    character_id bigint PRIMARY KEY,
    account_id bigint NOT NULL UNIQUE,
    owner_boot bigint NOT NULL REFERENCES s3_lab.instance,
    epoch bigint NOT NULL DEFAULT 1 CHECK (epoch > 0),
    revision bigint NOT NULL DEFAULT 0 CHECK (revision >= 0),
    cash bigint NOT NULL CHECK (cash >= 0),
    pending uuid UNIQUE
);

-- A transfer changes authority over the character. It never grants a second
-- inventory. IDs here represent persistent items, not the engine's u16 IDs.
CREATE TABLE s3_lab.item (
    persistent_id bigint PRIMARY KEY,
    character_id bigint NOT NULL REFERENCES s3_lab.avatar,
    section text NOT NULL
);

CREATE TABLE s3_lab.handoff (
    ticket uuid PRIMARY KEY,
    character_id bigint NOT NULL REFERENCES s3_lab.avatar,
    source_boot bigint NOT NULL REFERENCES s3_lab.instance,
    target_boot bigint NOT NULL REFERENCES s3_lab.instance,
    source_epoch bigint NOT NULL,
    revision bigint NOT NULL,
    state text NOT NULL CHECK (state IN ('prepared', 'accepted', 'cancelled')),
    UNIQUE (character_id, source_epoch),
    CHECK (source_boot <> target_boot)
);

ALTER TABLE s3_lab.avatar ADD FOREIGN KEY (pending) REFERENCES s3_lab.handoff;
CREATE INDEX ON s3_lab.avatar (owner_boot);
CREATE UNIQUE INDEX ON s3_lab.handoff (character_id) WHERE state = 'prepared';
CREATE INDEX ON s3_lab.handoff (target_boot) WHERE state = 'prepared';

-- Includes frozen players at the source, preserving their place on rollback.
CREATE VIEW s3_lab.slots AS
SELECT i.boot_id, i.capacity,
       (SELECT count(*) FROM s3_lab.avatar a WHERE a.owner_boot = i.boot_id) +
       (SELECT count(*) FROM s3_lab.handoff t WHERE t.target_boot = i.boot_id AND t.state = 'prepared') AS used
FROM s3_lab.instance i;

-- A delayed or retried save must identify both this authority and this exact
-- state. The updated row is the acknowledgement. No row means rejection.
CREATE FUNCTION s3_lab.save_cash(p_actor bigint, p_boot bigint, p_epoch bigint,
                               p_revision bigint, p_cash bigint)
RETURNS bigint LANGUAGE sql AS $$
    UPDATE s3_lab.avatar SET cash = p_cash, revision = revision + 1
    WHERE character_id = p_actor AND owner_boot = p_boot AND epoch = p_epoch
      AND revision = p_revision AND pending IS NULL
    RETURNING revision
$$;

-- Source has already stopped accepting gameplay and flushed its final report.
-- The target must be ready to load the character. Never wait for a network
-- response inside this transaction.
CREATE FUNCTION s3_lab.prepare_move(p_ticket uuid, p_actor bigint, p_from bigint,
                                   p_to bigint, p_epoch bigint, p_revision bigint)
RETURNS text LANGUAGE plpgsql STRICT AS $$
DECLARE
    a s3_lab.avatar%ROWTYPE;
    previous s3_lab.handoff%ROWTYPE;
BEGIN
    SELECT * INTO a FROM s3_lab.avatar WHERE character_id = p_actor FOR UPDATE;
    IF NOT FOUND THEN RETURN 'unknown'; END IF;
    SELECT * INTO previous FROM s3_lab.handoff WHERE ticket = p_ticket;
    IF FOUND THEN
        IF (previous.character_id, previous.source_boot, previous.target_boot,
            previous.source_epoch, previous.revision) =
           (p_actor, p_from, p_to, p_epoch, p_revision) THEN
            RETURN 'replay-' || previous.state;
        END IF;
        RETURN 'ticket-conflict';
    END IF;
    IF a.owner_boot <> p_from OR a.epoch <> p_epoch OR a.revision <> p_revision
       OR a.pending IS NOT NULL THEN RETURN 'stale'; END IF;
    IF p_from = p_to THEN RETURN 'same-server'; END IF;

    -- Serialize contenders for a destination. Read occupancy with a fresh
    -- READ COMMITTED snapshot after acquiring the lock.
    PERFORM 1 FROM s3_lab.instance WHERE boot_id = p_to FOR UPDATE;
    IF NOT FOUND THEN RETURN 'unknown'; END IF;
    IF EXISTS (SELECT 1 FROM s3_lab.slots WHERE boot_id = p_to AND used >= capacity)
    THEN RETURN 'full'; END IF;

    INSERT INTO s3_lab.handoff VALUES (p_ticket, p_actor, p_from, p_to, p_epoch, p_revision, 'prepared')
        ON CONFLICT (ticket) DO NOTHING;
    IF NOT FOUND THEN RETURN 'ticket-conflict'; END IF;
    UPDATE s3_lab.avatar SET pending = p_ticket, epoch = epoch + 1 WHERE character_id = p_actor;
    RETURN 'prepared';
END $$;

-- The coordinator accepts a target readiness report or cancels an unclaimed
-- reservation. The old epoch is invalid even when the source regains control.
CREATE FUNCTION s3_lab.finish_move(p_ticket uuid, p_target bigint, p_accept boolean)
RETURNS text LANGUAGE plpgsql STRICT AS $$
DECLARE
    t s3_lab.handoff%ROWTYPE;
    a s3_lab.avatar%ROWTYPE;
BEGIN
    SELECT * INTO t FROM s3_lab.handoff WHERE ticket = p_ticket FOR UPDATE;
    IF NOT FOUND OR t.target_boot <> p_target THEN RETURN 'stale'; END IF;
    IF t.state <> 'prepared' THEN RETURN 'replay-' || t.state; END IF;
    SELECT * INTO a FROM s3_lab.avatar WHERE character_id = t.character_id FOR UPDATE;
    IF a.pending IS DISTINCT FROM p_ticket OR a.owner_boot <> t.source_boot
       OR a.epoch <> t.source_epoch + 1 OR a.revision <> t.revision THEN RETURN 'stale'; END IF;
    UPDATE s3_lab.avatar SET pending = NULL, epoch = epoch + 1,
        owner_boot = CASE WHEN p_accept THEN t.target_boot ELSE t.source_boot END
        WHERE character_id = a.character_id;
    UPDATE s3_lab.handoff SET state = CASE WHEN p_accept THEN 'accepted' ELSE 'cancelled' END
        WHERE ticket = p_ticket RETURNING state INTO t.state;
    RETURN t.state;
END $$;
COMMIT;
