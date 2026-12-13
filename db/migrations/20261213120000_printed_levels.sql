-- migrate:up
-- A screening level printed for an analyte on a report page, kept as printed with its page and no dates (R11: "every
-- level printed for it in the source documents, kept as printed with its page"), such as the DOH project screening
-- levels DOC-0005 prints beside each analyte (D-140, D-142). The dated table stays screening_levels.
-- analyte_printed is the name on the page; analyte_id is the analyte it was matched to, by exact name or an alias the
-- reviewer approved (D-109, D-143).
CREATE TABLE printed_levels (
    id              integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    analyte_id      integer NOT NULL REFERENCES analytes (id) ON DELETE RESTRICT,
    page_id         integer NOT NULL REFERENCES pages (id) ON DELETE RESTRICT,
    analyte_printed text    NOT NULL,
    value           numeric NOT NULL CHECK (value > 0),
    unit            text    NOT NULL,
    basis           text    NOT NULL CHECK (basis IN ('MCL', 'AL', 'EAL', 'ISP', 'DOH project screening level')),
    UNIQUE (analyte_id, page_id, basis)
);
CREATE INDEX printed_levels_page_id_idx ON printed_levels (page_id);

-- The app reads the levels; only the owner role loads them (scripts/load_printed_levels.py).
GRANT SELECT ON printed_levels TO results_app;

-- migrate:down
