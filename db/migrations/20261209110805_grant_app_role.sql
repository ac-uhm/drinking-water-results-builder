-- migrate:up
-- The role the deployed app logs in as. It can read every table, add the rows that one
-- batch preparation and its review create, and change a run's status, approval and
-- usage. It owns nothing, so it cannot create, change or drop a table, and it can
-- delete nothing. Reports, pages, samples and locations are loaded by the owner role.
-- The password is set by scripts/set_app_role_password.py, never in this file.
-- A later migration that adds a table grants this role what it needs on it.
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'results_app') THEN
        CREATE ROLE results_app NOLOGIN;
    END IF;
END
$$;

GRANT SELECT ON
    users, documents, pages, passages, batches, batch_documents, locations, samples,
    analytes, analyte_aliases, qualifier_definitions, screening_levels,
    runs, results, run_steps, facts, review_items, decisions
TO results_app;

GRANT INSERT ON runs, results, run_steps, facts, review_items, decisions TO results_app;

GRANT UPDATE (
    status, approved_by, approved_at,
    requests, input_tokens, output_tokens, cache_read_tokens, cache_write_tokens,
    cost_usd, logfire_trace_id
) ON runs TO results_app;

-- migrate:down
