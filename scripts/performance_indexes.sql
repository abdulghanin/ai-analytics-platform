-- Performance indexes for existing AI Analytics Platform databases.
-- Run against PostgreSQL after deploying the high-throughput ingestion changes.

CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_data_rows_document_row
    ON data_rows (document_id, row_index);

CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_data_rows_document_sheet
    ON data_rows (document_id, sheet_name);

CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_document_chunks_document_index
    ON document_chunks (document_id, chunk_index);

CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_documents_owner_status_created
    ON documents (owner_id, status, created_at DESC);

CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_conversations_user_created
    ON conversations (user_id, created_at DESC);
