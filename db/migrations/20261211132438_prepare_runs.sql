-- migrate:up
-- What preparing a batch stores beyond the first schema.

-- A sample's type stays empty until a page states it (D-108): 220113-I1-JT01 is listed by its
-- lab report, but no report says whether it is a normal sample or a blank.
ALTER TABLE samples ALTER COLUMN sample_type DROP NOT NULL;

-- R9 keeps the value exactly as the lab printed it beside the stored value: a non-detect is stored
-- with no value, and its printed text (the limit it was reported at) stays here.
ALTER TABLE results ADD COLUMN value_printed text;

-- Why a fact failed the checks made before it is saved (D-094): its evidence page wasn't read in the
-- run, it points outside the batch, or a printed value isn't on the page. Empty when it passed.
-- A fact with a note becomes a flagged review item.
ALTER TABLE facts ADD COLUMN check_note text;

-- migrate:down
