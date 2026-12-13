-- migrate:up
-- What Review needs to store (slice 2b; D-052, D-053, D-055, D-075, D-112, D-118 to D-120).

-- Accounts: a password hash for the maintainer and the reviewer (hashlib.scrypt, set by
-- app/accounts.py, never in a file), and a practice reviewer with no password (D-120).
-- The seed's sample users have no hash.
ALTER TABLE users DROP CONSTRAINT users_role_check;
ALTER TABLE users ADD CONSTRAINT users_role_check CHECK (role IN ('reviewer', 'maintainer', 'practice'));
ALTER TABLE users ADD COLUMN password_hash text;
ALTER TABLE users ADD CONSTRAINT users_practice_has_no_password_check
    CHECK (role <> 'practice' OR password_hash IS NULL);

-- A practice run is a copy of another run's review items for the practice reviewer (D-075). It makes
-- no model call, is never approved, and so never reaches the Dataset or an export. Deleting the run
-- it copies deletes the practice runs too.
ALTER TABLE runs ADD COLUMN practice_of_run_id integer REFERENCES runs (id) ON DELETE CASCADE;
ALTER TABLE runs ADD CONSTRAINT runs_practice_is_never_approved_check
    CHECK (practice_of_run_id IS NULL OR status <> 'approved');
ALTER TABLE runs ADD CONSTRAINT runs_not_a_practice_of_itself_check CHECK (practice_of_run_id <> id);
CREATE INDEX runs_practice_of_run_id_idx ON runs (practice_of_run_id);

-- Every answer is kept and the latest one counts (D-052), so the one-answer-per-item rule goes.
-- Latest means the highest id: two answers in one transaction share a timestamp.
ALTER TABLE decisions DROP CONSTRAINT decisions_review_item_id_key;
CREATE INDEX decisions_review_item_id_idx ON decisions (review_item_id, id);

-- One review item covers several facts, such as all three trip blanks (D-118). Items that cover facts
-- are kind 'fact'; the link table replaces review_items.fact_id.
CREATE TABLE review_item_facts (
    review_item_id integer NOT NULL REFERENCES review_items (id) ON DELETE CASCADE,
    fact_id        integer NOT NULL REFERENCES facts (id) ON DELETE CASCADE,
    PRIMARY KEY (review_item_id, fact_id)
);
CREATE INDEX review_item_facts_fact_id_idx ON review_item_facts (fact_id);
INSERT INTO review_item_facts (review_item_id, fact_id)
    SELECT id, fact_id FROM review_items WHERE fact_id IS NOT NULL;
ALTER TABLE review_items DROP CONSTRAINT review_items_check;  -- kind 'fact' needs a fact_id
ALTER TABLE review_items DROP COLUMN fact_id;

-- A value no page states, such as 220113-I1-JT01's sample type (D-112): the item names the sample, and its
-- page is the one that lists it.
ALTER TABLE review_items DROP CONSTRAINT review_items_kind_check;
ALTER TABLE review_items ADD CONSTRAINT review_items_kind_check CHECK (kind IN (
    'fact', 'disagreement', 'copies_differ', 'transcription_check', 'unstated_value'));
ALTER TABLE review_items ADD COLUMN sample_id integer REFERENCES samples (id) ON DELETE RESTRICT;
CREATE INDEX review_items_sample_id_idx ON review_items (sample_id);
ALTER TABLE review_items ADD CONSTRAINT review_items_spot_check_has_a_result_check
    CHECK (kind <> 'transcription_check' OR result_id IS NOT NULL);
ALTER TABLE review_items ADD CONSTRAINT review_items_unstated_value_has_a_sample_check
    CHECK (kind <> 'unstated_value' OR sample_id IS NOT NULL);

-- The maintainer's context for an item whose latest answer is Can't tell (D-055): a note, with the pages
-- it cites. The item then returns to the reviewer, who answers again.
CREATE TABLE context_notes (
    id             integer     GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    review_item_id integer     NOT NULL REFERENCES review_items (id) ON DELETE CASCADE,
    written_by     integer     NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
    note           text        NOT NULL CHECK (btrim(note) <> ''),
    written_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX context_notes_review_item_id_idx ON context_notes (review_item_id, id);
CREATE INDEX context_notes_written_by_idx ON context_notes (written_by);

CREATE TABLE context_note_pages (
    context_note_id integer NOT NULL REFERENCES context_notes (id) ON DELETE CASCADE,
    page_id         integer NOT NULL REFERENCES pages (id) ON DELETE RESTRICT,
    PRIMARY KEY (context_note_id, page_id)
);
CREATE INDEX context_note_pages_page_id_idx ON context_note_pages (page_id);

-- The app reads the new tables and adds rows to them. It still cannot change or delete an answer, note or
-- account, and it cannot add an account: the owner role does that with app/accounts.py.
GRANT SELECT, INSERT ON review_item_facts, context_notes, context_note_pages TO results_app;

-- migrate:down
