-- =========================================================================== --
-- AegisReview — migration 20261225140246: index-name alignment
--
-- Repair migration found by schema-parity checking: six indexes were created
-- with shortened names (and ticket_messages lacked its created_at index)
-- compared to the SQLAlchemy model-generated names. All affected tables are
-- empty, so the rename is instantaneous and safe.
-- =========================================================================== --

DROP INDEX IF EXISTS public.ix_finding_verifications_review;
CREATE INDEX IF NOT EXISTS ix_finding_verifications_review_request_id
    ON public.finding_verifications (review_request_id);

DROP INDEX IF EXISTS public.ix_finding_verifications_finding;
CREATE INDEX IF NOT EXISTS ix_finding_verifications_finding_id
    ON public.finding_verifications (finding_id);

DROP INDEX IF EXISTS public.ix_project_messages_project;
CREATE INDEX IF NOT EXISTS ix_project_messages_project_id
    ON public.project_messages (project_id);

DROP INDEX IF EXISTS public.ix_review_messages_review;
CREATE INDEX IF NOT EXISTS ix_review_messages_review_request_id
    ON public.review_messages (review_request_id);

DROP INDEX IF EXISTS public.ix_review_requests_assigned_dev;
CREATE INDEX IF NOT EXISTS ix_review_requests_assigned_developer_id
    ON public.review_requests (assigned_developer_id);

DROP INDEX IF EXISTS public.ix_support_tickets_assigned_to;
CREATE INDEX IF NOT EXISTS ix_support_tickets_assigned_to_id
    ON public.support_tickets (assigned_to_id);

DROP INDEX IF EXISTS public.ix_ticket_messages_ticket;
CREATE INDEX IF NOT EXISTS ix_ticket_messages_ticket_id
    ON public.ticket_messages (ticket_id);

DROP INDEX IF EXISTS public.ix_ticket_messages_author;
CREATE INDEX IF NOT EXISTS ix_ticket_messages_author_id
    ON public.ticket_messages (author_id);

CREATE INDEX IF NOT EXISTS ix_ticket_messages_created_at
    ON public.ticket_messages (created_at);
