-- migrate:up
CREATE EXTENSION IF NOT EXISTS vector;

-- One person who uses the app with a role: a reviewer or the maintainer.
CREATE TABLE users (
    id   integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name text NOT NULL UNIQUE,
    role text NOT NULL CHECK (role IN ('reviewer', 'maintainer'))
);

-- One public report from the archive catalog, such as DOC-0041.
CREATE TABLE documents (
    id       integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    doc_code text NOT NULL UNIQUE CHECK (doc_code ~ '^DOC-[0-9]{4}$'),
    title    text NOT NULL,
    url      text NOT NULL
);

-- One page of a document, with its extracted text.
CREATE TABLE pages (
    id          integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id integer NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    page_number integer NOT NULL CHECK (page_number >= 1),
    text        text    NOT NULL,
    UNIQUE (document_id, page_number)
);

-- One piece of a page's text with its embedding, for passage search.
CREATE TABLE passages (
    id              integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    page_id         integer NOT NULL REFERENCES pages (id) ON DELETE CASCADE,
    passage_number  integer NOT NULL CHECK (passage_number >= 1),
    text            text    NOT NULL,
    hash            text    NOT NULL,
    embedding       vector(1536) NOT NULL,
    UNIQUE (page_id, passage_number)
);

-- One lab batch: a Navy sample delivery group or a DOH lab job, such as C22A016.
CREATE TABLE batches (
    id             integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    batch_code     text    NOT NULL UNIQUE,
    lab            text    NOT NULL,
    agency         text    NOT NULL CHECK (agency IN ('Navy', 'DOH')),
    flushing_stage integer NOT NULL CHECK (flushing_stage IN (2, 4))
);

-- Links one batch to one of its documents, with the document's role for that batch.
CREATE TABLE batch_documents (
    batch_id    integer NOT NULL REFERENCES batches (id) ON DELETE CASCADE,
    document_id integer NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    role        text    NOT NULL CHECK (role IN (
                    'lab_report', 'validation_report', 'review_report',
                    'validated_table', 'other_copy')),
    PRIMARY KEY (batch_id, document_id)
);
CREATE INDEX batch_documents_document_id_idx ON batch_documents (document_id);

-- One sampling location: a Navy location ID or a DOH street intersection.
CREATE TABLE locations (
    id            integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    location_code text NOT NULL UNIQUE,
    address       text,
    latitude      double precision CHECK (latitude BETWEEN -90 AND 90),
    longitude     double precision CHECK (longitude BETWEEN -180 AND 180),
    CHECK ((latitude IS NULL) = (longitude IS NULL))
);

-- One sample, such as 220113-I1-HT03, with its type, condition and where it was taken (R4, R13).
CREATE TABLE samples (
    id                 integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    sample_code        text NOT NULL UNIQUE,
    location_id        integer REFERENCES locations (id) ON DELETE RESTRICT,
    sample_type        text NOT NULL CHECK (sample_type IN ('normal', 'field_duplicate', 'trip_blank')),
    sampling_condition text CHECK (sampling_condition IN ('24_hour_post_flush', '72_hour_stagnation')),
    collected_on       date,
    location_status    text NOT NULL CHECK (location_status IN (
                           'located', 'approximate_intersection', 'not_applicable_trip_blank',
                           'not_in_navy_results_table', 'conflicting_sources', 'other')),
    location_note      text,
    CHECK (location_status <> 'other' OR location_note IS NOT NULL),
    CHECK (location_status NOT IN ('located', 'approximate_intersection') OR location_id IS NOT NULL)
);
CREATE INDEX samples_location_id_idx ON samples (location_id);

-- One standard analyte name, such as Naphthalene.
CREATE TABLE analytes (
    id            integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    standard_name text NOT NULL UNIQUE,
    cas_number    text UNIQUE
);

-- One name a report prints for an analyte, such as TPH-g, mapped to its standard name.
CREATE TABLE analyte_aliases (
    id         integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    analyte_id integer NOT NULL REFERENCES analytes (id) ON DELETE RESTRICT,
    alias      text    NOT NULL UNIQUE
);
CREATE INDEX analyte_aliases_analyte_id_idx ON analyte_aliases (analyte_id);

-- One qualifier's meaning as printed on a report page, such as J on a lab report (R8).
CREATE TABLE qualifier_definitions (
    id      integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    page_id integer NOT NULL REFERENCES pages (id) ON DELETE RESTRICT,
    code    text    NOT NULL,
    meaning text    NOT NULL,
    UNIQUE (page_id, code)
);

-- One dated screening level for one analyte, with its basis and source page (R11).
CREATE TABLE screening_levels (
    id             integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    analyte_id     integer NOT NULL REFERENCES analytes (id) ON DELETE RESTRICT,
    page_id        integer NOT NULL REFERENCES pages (id) ON DELETE RESTRICT,
    value          numeric NOT NULL CHECK (value > 0),
    unit           text    NOT NULL,
    basis          text    NOT NULL CHECK (basis IN ('MCL', 'AL', 'EAL', 'ISP', 'DOH project screening level')),
    effective_from date    NOT NULL,
    effective_to   date,
    CHECK (effective_to IS NULL OR effective_to >= effective_from)
);
CREATE INDEX screening_levels_analyte_id_idx ON screening_levels (analyte_id);
CREATE INDEX screening_levels_page_id_idx ON screening_levels (page_id);

-- One preparation of a batch (Prepare or Re-run), with its status, approval and model usage.
CREATE TABLE runs (
    id                 integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    batch_id           integer     NOT NULL REFERENCES batches (id) ON DELETE RESTRICT,
    status             text        NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'timed_out', 'approved')),
    started_at         timestamptz NOT NULL DEFAULT now(),
    approved_by        integer REFERENCES users (id) ON DELETE RESTRICT,
    approved_at        timestamptz,
    model              text        NOT NULL,
    requests           integer     NOT NULL DEFAULT 0 CHECK (requests >= 0),
    input_tokens       integer     NOT NULL DEFAULT 0 CHECK (input_tokens >= 0),
    output_tokens      integer     NOT NULL DEFAULT 0 CHECK (output_tokens >= 0),
    cache_read_tokens  integer     NOT NULL DEFAULT 0 CHECK (cache_read_tokens >= 0),
    cache_write_tokens integer     NOT NULL DEFAULT 0 CHECK (cache_write_tokens >= 0),
    cost_usd           numeric CHECK (cost_usd >= 0),
    logfire_trace_id   text,
    CHECK ((status = 'approved') = (approved_by IS NOT NULL AND approved_at IS NOT NULL))
);
CREATE INDEX runs_batch_id_idx ON runs (batch_id);
CREATE INDEX runs_approved_by_idx ON runs (approved_by);

-- One value read from a results page: one sample, analyte and method in one run (R5, R6, R9).
CREATE TABLE results (
    id                  integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id              integer NOT NULL REFERENCES runs (id) ON DELETE CASCADE,
    sample_id           integer NOT NULL REFERENCES samples (id) ON DELETE RESTRICT,
    analyte_id          integer NOT NULL REFERENCES analytes (id) ON DELETE RESTRICT,
    page_id             integer NOT NULL REFERENCES pages (id) ON DELETE RESTRICT,
    analyte_printed     text    NOT NULL,
    method_printed      text    NOT NULL,
    method_used         text,
    value               numeric,
    unit                text    NOT NULL,
    mdl                 numeric CHECK (mdl >= 0),
    mrl                 numeric CHECK (mrl >= 0),
    lab_qualifier       text,
    validator_qualifier text,
    final_qualifier     text,
    UNIQUE (run_id, sample_id, analyte_id, method_printed)
);
CREATE INDEX results_sample_id_idx ON results (sample_id);
CREATE INDEX results_analyte_id_idx ON results (analyte_id);
CREATE INDEX results_page_id_idx ON results (page_id);

-- One step of a run: one tool call, in order, with the page it read (written by a hook).
CREATE TABLE run_steps (
    id          integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id      integer NOT NULL REFERENCES runs (id) ON DELETE CASCADE,
    step_number integer NOT NULL CHECK (step_number >= 1),
    tool_name   text    NOT NULL,
    page_id     integer REFERENCES pages (id) ON DELETE RESTRICT,
    summary     text    NOT NULL,
    UNIQUE (run_id, step_number)
);
CREATE INDEX run_steps_page_id_idx ON run_steps (page_id);

-- One statement the agent read on a report page, with that page as its evidence.
CREATE TABLE facts (
    id                integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id            integer NOT NULL REFERENCES runs (id) ON DELETE CASCADE,
    page_id           integer NOT NULL REFERENCES pages (id) ON DELETE RESTRICT,
    sample_id         integer REFERENCES samples (id) ON DELETE RESTRICT,
    kind              text    NOT NULL CHECK (kind IN (
                          'sample_type', 'qualifier', 'method_used', 'limit_note',
                          'above_screening', 'coverage', 'recommendation')),
    analyte_printed   text,
    method_printed    text,
    value_printed     text,
    qualifier_printed text,
    reason            text    NOT NULL
);
CREATE INDEX facts_run_id_idx ON facts (run_id);
CREATE INDEX facts_page_id_idx ON facts (page_id);
CREATE INDEX facts_sample_id_idx ON facts (sample_id);

-- One thing a reviewer must decide about a run, shown beside its source page or pages.
CREATE TABLE review_items (
    id            integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id        integer NOT NULL REFERENCES runs (id) ON DELETE CASCADE,
    kind          text    NOT NULL CHECK (kind IN ('fact', 'disagreement', 'copies_differ', 'transcription_check')),
    fact_id       integer REFERENCES facts (id) ON DELETE CASCADE,
    result_id     integer REFERENCES results (id) ON DELETE CASCADE,
    page_id       integer NOT NULL REFERENCES pages (id) ON DELETE RESTRICT,
    other_page_id integer REFERENCES pages (id) ON DELETE RESTRICT,
    description   text    NOT NULL,
    CHECK (kind <> 'fact' OR fact_id IS NOT NULL),
    CHECK (kind NOT IN ('disagreement', 'copies_differ') OR other_page_id IS NOT NULL)
);
CREATE INDEX review_items_run_id_idx ON review_items (run_id);
CREATE INDEX review_items_fact_id_idx ON review_items (fact_id);
CREATE INDEX review_items_result_id_idx ON review_items (result_id);
CREATE INDEX review_items_page_id_idx ON review_items (page_id);
CREATE INDEX review_items_other_page_id_idx ON review_items (other_page_id);

-- A reviewer's answer to one review item: confirm, correct or can't tell.
CREATE TABLE decisions (
    id              integer     GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    review_item_id  integer     NOT NULL UNIQUE REFERENCES review_items (id) ON DELETE CASCADE,
    decided_by      integer     NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
    choice          text        NOT NULL CHECK (choice IN ('confirm', 'correct', 'cant_tell')),
    corrected_value text,
    note            text,
    decided_at      timestamptz NOT NULL DEFAULT now(),
    CHECK (choice <> 'correct' OR (corrected_value IS NOT NULL AND note IS NOT NULL))
);
CREATE INDEX decisions_decided_by_idx ON decisions (decided_by);

-- migrate:down
