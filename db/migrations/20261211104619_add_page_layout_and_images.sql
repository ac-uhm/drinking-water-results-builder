-- migrate:up
-- What the document loader (scripts/load_documents.py) stores beyond page text: each
-- document's catalog details, each page's size and word positions, and page images for the
-- pages the app shows. Existing rows (the seed's) keep their ids; the loader fills the new
-- columns in place, so they allow no value until then.

-- The archive catalog's details for each document (registry/documents.csv).
ALTER TABLE documents
    ADD COLUMN catalog_group  text,  -- for example navy_lab_collection
    ADD COLUMN doc_type       text,  -- for example data_validation_report
    ADD COLUMN stage          text CHECK (stage IN ('stage_2', 'stage_4')),
    -- As the catalog lists it: a day, or only a month when that is all the listing gives.
    ADD COLUMN date_as_listed text CHECK (date_as_listed ~ '^[0-9]{4}-[0-9]{2}(-[0-9]{2})?$'),
    ADD COLUMN sha256         text CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    -- A byte-identical copy of another document: it keeps its own row, and its pages are not loaded.
    ADD COLUMN duplicate_of   integer REFERENCES documents (id) ON DELETE RESTRICT,
    ADD COLUMN page_count     integer CHECK (page_count >= 0),
    ADD CONSTRAINT documents_not_a_copy_of_itself_check CHECK (duplicate_of <> id);
CREATE INDEX documents_duplicate_of_idx ON documents (duplicate_of);

-- Page size in PDF points and the position of every word, so the app can draw a numbered box
-- around a value on the page image and readers can find table columns. words is a JSON array
-- of [x0, y0, x1, y1, text, block, line], one per word, in reading order. A page with no text
-- layer (a scanned image) has has_text false and an empty word list.
ALTER TABLE pages
    ADD COLUMN width    real CHECK (width > 0),
    ADD COLUMN height   real CHECK (height > 0),
    ADD COLUMN has_text boolean,
    ADD COLUMN words    jsonb CHECK (jsonb_typeof(words) = 'array'),
    ADD CONSTRAINT pages_size_together_check CHECK ((width IS NULL) = (height IS NULL));

-- An image of a page: the full page for the document view, or a small thumbnail for a
-- document stack. Only the pages the app shows have one (D-087 to D-089).
CREATE TABLE page_images (
    page_id    integer NOT NULL REFERENCES pages (id) ON DELETE CASCADE,
    kind       text    NOT NULL CHECK (kind IN ('page', 'thumbnail')),
    media_type text    NOT NULL CHECK (media_type = 'image/jpeg'),
    width      integer NOT NULL CHECK (width > 0),
    height     integer NOT NULL CHECK (height > 0),
    data       bytea   NOT NULL,
    PRIMARY KEY (page_id, kind)
);

-- The page that places a sample at its location, such as DOC-0005 p. 1 (D-047). A located
-- sample always cites one; samples placed some other way may not.
ALTER TABLE samples
    ADD COLUMN location_page_id integer REFERENCES pages (id) ON DELETE RESTRICT,
    ADD CONSTRAINT samples_located_cites_a_page_check
        CHECK (location_status <> 'located' OR location_page_id IS NOT NULL);
CREATE INDEX samples_location_page_id_idx ON samples (location_page_id);

-- A batch's lab name comes only from a page that can be cited; until then it is empty and the
-- app shows "Lab not yet confirmed" (D-086).
ALTER TABLE batches ALTER COLUMN lab DROP NOT NULL;

-- The app reads page images; only the owner role loads them.
GRANT SELECT ON page_images TO results_app;

-- migrate:down
