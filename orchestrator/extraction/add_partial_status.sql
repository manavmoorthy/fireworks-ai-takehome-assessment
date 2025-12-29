-- Migration: Add PARTIAL status to documentstatus enum
-- Run this before deploying the extraction Lambda

-- Connect to your PostgreSQL database first:
-- psql -h your-rds-host -U postgres -d kyc_database

-- Add PARTIAL status to the enum
ALTER TYPE documentstatus ADD VALUE IF NOT EXISTS 'PARTIAL';

-- Verify the change
SELECT enum_range(NULL::documentstatus);

-- Expected output: {PROCESSING,COMPLETED,PARTIAL,FAILED}

-- Check current status values
SELECT DISTINCT status FROM documents;

-- Optional: Check if any documents would benefit from PARTIAL status
-- (Documents with some but not all extractions)
SELECT
    d.document_id,
    d.status,
    COUNT(e.extraction_id) as extraction_count
FROM documents d
LEFT JOIN extractions e ON d.document_id = e.document_id
WHERE d.status = 'COMPLETED'
GROUP BY d.document_id, d.status
HAVING COUNT(e.extraction_id) < 4 AND COUNT(e.extraction_id) > 0;
