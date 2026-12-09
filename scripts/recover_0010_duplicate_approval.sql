-- Recovery for a database that cannot upgrade to 0010 because one judge approval was used by several judge runs.
-- Only the unpushed development builds from d1f5b4e up to dc453df could create that state.
-- This CHANGES evidence: later runs lose their link to the approval. Run it on a restored COPY, never on the
-- only copy of a database. The original link of every changed run is recorded first, outside the public schema.
BEGIN;
CREATE SCHEMA IF NOT EXISTS recovery;
CREATE TABLE recovery.unbound_0010 AS
    SELECT r.id AS judge_run_id, r.approval_id, r.created_at, now() AS unbound_at
      FROM judge_run r
     WHERE r.approval_id IS NOT NULL
       AND EXISTS (SELECT 1 FROM judge_run e
                    WHERE e.approval_id = r.approval_id AND (e.created_at, e.id) < (r.created_at, r.id));
UPDATE judge_run SET approval_id = NULL WHERE id IN (SELECT judge_run_id FROM recovery.unbound_0010);
COMMIT;
