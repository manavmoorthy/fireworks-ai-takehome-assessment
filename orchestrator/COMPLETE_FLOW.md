# Complete KYC Document Processing Flow

This document describes the end-to-end flow of the KYC document processing system.

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────────────┐
│                          Upload API (FastAPI)                            │
│  POST /docs - Upload document, store in S3, create DB record            │
└────────────────────────────┬────────────────────────────────────────────┘
                             │
                             │ Sends message with:
                             │ - document_id
                             │ - presigned_url
                             │ - s3_bucket_raw
                             │ - s3_bucket_results
                             ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                    SQS Queue: fireworks-ai-kyc-jobs                      │
└────────────────────────────┬────────────────────────────────────────────┘
                             │
                             │ Triggers
                             ▼
┌─────────────────────────────────────────────────────────────────────────┐
│              Lambda: invoke_orchestration                                │
│  - Receives SQS message                                                  │
│  - Starts Step Functions execution with message body                     │
└────────────────────────────┬────────────────────────────────────────────┘
                             │
                             │ Starts execution
                             ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                    Step Functions State Machine                          │
│                      KYCProcessingStateMachine                           │
└─────────────────────────────────────────────────────────────────────────┘
                             │
                             ▼
        ┌────────────────────────────────────────────┐
        │   Step 1: ClassifyDocument (Lambda)        │
        │   - Uses Fireworks AI vision model          │
        │   - Classifies as PASSPORT/DRIVER_LICENSE/  │
        │     UNIDENTIFIED                            │
        │   - Updates RDS: doc_type, updated_at       │
        └────────────┬───────────────────────────────┘
                     │
                     ▼
        ┌────────────────────────────────────────────┐
        │   Choice: CheckClassificationStatus        │
        │   status == "success"?                      │
        └────────┬───────────────────┬────────────────┘
                 │                   │
          Yes    │                   │ No
                 ▼                   ▼
    ┌────────────────────┐    ┌─────────────────┐
    │ CheckDocumentType  │    │ Classification  │
    │ doc_type == ?      │    │ Failed (End)    │
    └──┬──────────────┬──┘    └─────────────────┘
       │              │
       │ PASSPORT/    │ UNIDENTIFIED
       │ DRIVER_      │
       │ LICENSE      │
       ▼              ▼
  ┌─────────┐   ┌──────────────────────────────┐
  │Extract  │   │HandleClassificationFailure   │
  │Document │   │(Lambda)                      │
  │Data     │   │- Send to SQS eslogs:         │
  │         │   │  * status: FAILURE           │
  │         │   │  * failure_type:             │
  │         │   │    CLASSIFICATION_FAILURE    │
  │         │   │- Update RDS:                 │
  │         │   │  * status: FAILED            │
  │         │   │  * updated_at: NOW()         │
  │         │   └──────────────┬───────────────┘
  │         │                  │
  │         │                  ▼
  │         │            End (Failed)
  │         │
  ▼         │
┌───────────────────────────────────────────────┐
│  Step 2: ExtractDocumentData (Lambda)         │
│  - Uses Fireworks AI vision model             │
│  - Extracts 4 fields:                         │
│    1. name                                    │
│    2. date_of_birth                           │
│    3. id_number                               │
│    4. address                                 │
│  - Each field has value + reason              │
│  - Saves to RDS extractions table (4 records) │
└───────────────────┬───────────────────────────┘
                    │
                    ▼
     ┌──────────────────────────────────┐
     │ All 4 fields found?              │
     └──────┬───────────────────┬───────┘
            │                   │
         Yes│                   │No (1-3 fields)
            │                   │
            ▼                   ▼
  ┌──────────────────┐  ┌──────────────────┐
  │ Update RDS:      │  │ Update RDS:      │
  │ - status:        │  │ - status:        │
  │   COMPLETED      │  │   PARTIAL        │
  │ - updated_at:    │  │ - updated_at:    │
  │   NOW()          │  │   NOW()          │
  └────────┬─────────┘  └────────┬─────────┘
           │                     │
           ▼                     ▼
  ┌──────────────────┐  ┌──────────────────┐
  │ Send to SQS      │  │ Send to SQS      │
  │ eslogs:          │  │ eslogs:          │
  │ - status:        │  │ - status:        │
  │   COMPLETED      │  │   PARTIAL        │
  │ - failure_type:  │  │ - failure_type:  │
  │   null           │  │   EXTRACTION_    │
  │ - doctype_reason │  │   FAILURE        │
  │ - extraction_    │  │ - doctype_reason │
  │   reason         │  │ - extraction_    │
  │                  │  │   reason         │
  └────────┬─────────┘  └────────┬─────────┘
           │                     │
           └──────────┬──────────┘
                      │
                      ▼
           ┌────────────────────┐
           │ ProcessingComplete │
           │ (End - Success)    │
           └────────────────────┘
```

## Database States

### Documents Table Status Flow

```
Upload API creates record
         │
         ▼
    status: PROCESSING
         │
         ├──> Classification succeeds
         │    │
         │    ├──> PASSPORT/DRIVER_LICENSE
         │    │    │
         │    │    ├──> Extraction: All 4 fields found
         │    │    │    │
         │    │    │    └──> status: COMPLETED
         │    │    │
         │    │    └──> Extraction: 1-3 fields found
         │    │         │
         │    │         └──> status: PARTIAL
         │    │
         │    └──> UNIDENTIFIED
         │         │
         │         └──> status: FAILED
         │
         └──> Classification fails (error)
              │
              └──> status: FAILED
```

## SQS Queues

### 1. fireworks-ai-kyc-jobs (Input Queue)

**Purpose**: Trigger document processing workflow

**Message Format**:
```json
{
  "document_id": "uuid",
  "presigned_url": "https://...",
  "s3_bucket_raw": "fireworks-ai-kyc-poc-raw",
  "s3_bucket_results": "fireworks-ai-kyc-poc-results"
}
```

**Consumer**: `invoke_orchestration` Lambda

### 2. fireworks-ai-kyc-eslogs (Event/Status Logs Queue)

**Purpose**: Collect processing completion/failure events

**Message Formats**:

#### Classification Failure (UNIDENTIFIED)
```json
{
  "document_id": "uuid",
  "execution_arn": "arn:aws:states:...",
  "status": "FAILURE",
  "failure_type": "CLASSIFICATION_FAILURE",
  "env": "production",
  "doctype_reason": "Document does not match known patterns",
  "extraction_reason": "",
  "fireworks_model": "accounts/fireworks/models/llama4-maverick-instruct-basic",
  "region": "us-east-1",
  "timestamp": "2025-12-20T10:30:00.123456"
}
```

#### Extraction Partial (1-3 fields found)
```json
{
  "document_id": "uuid",
  "execution_arn": "arn:aws:states:...",
  "status": "PARTIAL",
  "failure_type": "EXTRACTION_FAILURE",
  "env": "production",
  "doctype_reason": "Passport format detected",
  "extraction_reason": "name: found - ...; date_of_birth: missing - ...; id_number: found - ...; address: missing - ...",
  "fireworks_model": "accounts/fireworks/models/llama4-maverick-instruct-basic",
  "region": "us-east-1",
  "timestamp": "2025-12-20T10:30:00.123456"
}
```

#### Extraction Complete (All 4 fields found)
```json
{
  "document_id": "uuid",
  "execution_arn": "arn:aws:states:...",
  "status": "COMPLETED",
  "failure_type": null,
  "env": "production",
  "doctype_reason": "Passport format detected",
  "extraction_reason": "name: found - ...; date_of_birth: found - ...; id_number: found - ...; address: found - ...",
  "fireworks_model": "accounts/fireworks/models/llama4-maverick-instruct-basic",
  "region": "us-east-1",
  "timestamp": "2025-12-20T10:30:00.123456"
}
```

**Consumer**: Analytics/monitoring system (to be implemented)

## Lambda Functions

### 1. invoke_orchestration
- **Trigger**: SQS queue (`fireworks-ai-kyc-jobs`)
- **Purpose**: Start Step Functions execution
- **Input**: SQS message with document details
- **Output**: Step Functions execution ARN

### 2. classify_document
- **Trigger**: Step Functions (first step)
- **Purpose**: Classify document type
- **Input**: Document ID + presigned URL
- **Output**: Classification result (PASSPORT/DRIVER_LICENSE/UNIDENTIFIED)
- **Side Effects**: Updates `documents.doc_type` and `updated_at`

### 3. classification_failure
- **Trigger**: Step Functions (when doc_type = UNIDENTIFIED)
- **Purpose**: Handle unidentifiable documents
- **Input**: Classification result
- **Output**: Failure log confirmation
- **Side Effects**:
  - Updates `documents.status` = FAILED
  - Sends failure log to eslogs SQS

### 4. extraction
- **Trigger**: Step Functions (after successful classification)
- **Purpose**: Extract structured data from document
- **Input**: Classification result + document details
- **Output**: Extraction results (complete/partial)
- **Side Effects**:
  - Creates 4 records in `extractions` table
  - Updates `documents.status` = COMPLETED or PARTIAL
  - Sends completion/partial log to eslogs SQS

## Database Schema

### documents Table

| Column | Type | Description |
|--------|------|-------------|
| document_id | UUID | Primary key |
| created_at | TIMESTAMP | Creation time |
| updated_at | TIMESTAMP | Last update time |
| status | ENUM | PROCESSING → COMPLETED/PARTIAL/FAILED |
| doc_type | ENUM | PASSPORT/DRIVER_LICENSE/UNIDENTIFIED/null |
| s3_document_uri | VARCHAR | S3 URI of uploaded document |
| s3_results_uri | VARCHAR | S3 URI of results (if any) |

### extractions Table

| Column | Type | Description |
|--------|------|-------------|
| extraction_id | UUID | Primary key |
| document_id | UUID | Foreign key to documents |
| key | VARCHAR | Field name (name/date_of_birth/id_number/address) |
| value | TEXT | Extracted value or NULL |
| extracted_at | TIMESTAMP | Extraction time |

## Environment Variables by Lambda

### classify_document
- `DATABASE_URL` - PostgreSQL connection
- `FIREWORKS_API_KEY` - Fireworks AI key
- `FIREWORKS_MODEL` - Model name (optional)

### classification_failure
- `DATABASE_URL` - PostgreSQL connection
- `SQS_QUEUE_URL` - eslogs queue URL
- `EXECUTION_ARN` - Step Functions ARN (optional)
- `ENVIRONMENT` - Environment name (optional)
- `FIREWORKS_MODEL` - Model name (optional)
- `AWS_REGION` - AWS region (optional)

### extraction
- `DATABASE_URL` - PostgreSQL connection
- `FIREWORKS_API_KEY` - Fireworks AI key
- `SQS_QUEUE_URL` - eslogs queue URL
- `FIREWORKS_MODEL` - Model name (optional)
- `EXECUTION_ARN` - Step Functions ARN (optional)
- `ENVIRONMENT` - Environment name (optional)
- `AWS_REGION` - AWS region (optional)

### invoke_orchestration
- `STATE_MACHINE_ARN` - Step Functions ARN

## Deployment Checklist

1. **Database Setup**
   ```sql
   -- Add PARTIAL status to enum
   ALTER TYPE documentstatus ADD VALUE IF NOT EXISTS 'PARTIAL';
   ```

2. **Build and Deploy Docker Images**
   ```bash
   cd orchestrator/classify_document && ./build_and_push.sh
   cd orchestrator/classification_failure && ./build_and_push.sh
   cd orchestrator/extraction && ./build_and_push.sh
   ```

3. **Create Lambda Functions**
   - ClassifyDocumentFunction (512 MB, 60s timeout, VPC)
   - ClassificationFailureFunction (256 MB, 30s timeout, VPC)
   - ExtractionFunction (512 MB, 60s timeout, VPC)
   - InvokeOrchestrationFunction (256 MB, 30s timeout, no VPC)

4. **Create Step Functions State Machine**
   - Use `step_functions_example.json`
   - Update Lambda ARNs
   - Update account ID

5. **Configure SQS Queues**
   - fireworks-ai-kyc-jobs → triggers invoke_orchestration
   - fireworks-ai-kyc-eslogs → receives completion/failure logs

6. **Deploy FastAPI Backend**
   ```bash
   cd backend_fastapi
   sam build
   sam deploy
   ```

## Monitoring

### CloudWatch Logs
- `/aws/lambda/ClassifyDocumentFunction`
- `/aws/lambda/ClassificationFailureFunction`
- `/aws/lambda/ExtractionFunction`
- `/aws/lambda/InvokeOrchestrationFunction`

### Step Functions Console
- View execution history
- Check success/failure rates
- Analyze execution times

### Database Queries

```sql
-- Check processing status distribution
SELECT status, COUNT(*) FROM documents GROUP BY status;

-- Check extraction completion rate
SELECT
  COUNT(DISTINCT CASE WHEN status = 'COMPLETED' THEN document_id END) as completed,
  COUNT(DISTINCT CASE WHEN status = 'PARTIAL' THEN document_id END) as partial,
  COUNT(DISTINCT CASE WHEN status = 'FAILED' THEN document_id END) as failed
FROM documents;

-- Find documents with incomplete extractions
SELECT d.document_id, d.status, COUNT(e.extraction_id) as field_count
FROM documents d
LEFT JOIN extractions e ON d.document_id = e.document_id
WHERE d.status IN ('COMPLETED', 'PARTIAL')
GROUP BY d.document_id, d.status
HAVING COUNT(e.extraction_id) < 4;
```

## Error Recovery

### Retry Logic
- Lambda retries: Automatic via Step Functions (3 attempts with exponential backoff)
- SQS retries: Configured on queue (visibility timeout + DLQ after 3 failures)

### Manual Reprocessing

```bash
# Reprocess a failed document
aws sqs send-message \
  --queue-url https://sqs.us-east-1.amazonaws.com/ACCOUNT/fireworks-ai-kyc-jobs \
  --message-body '{
    "document_id": "failed-doc-id",
    "presigned_url": "regenerated-presigned-url",
    "s3_bucket_raw": "fireworks-ai-kyc-poc-raw",
    "s3_bucket_results": "fireworks-ai-kyc-poc-results"
  }'
```

## Cost Estimation

Per document processing (assuming COMPLETED flow):
- Lambda invocations: 3 (invoke_orchestration + classify + extract)
- Step Functions state transitions: ~8
- SQS messages: 2 (1 input, 1 output log)
- Fireworks AI calls: 2 (1 classification, 1 extraction)
- RDS operations: ~6 queries (reads + writes)

Estimated cost per 1000 documents: $2-5 (varies by region and usage)
