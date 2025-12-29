# KYC Document Processing Orchestrator

Lambda functions for orchestrating KYC document processing workflows.

## Architecture

```
Upload API → SQS Queue → Classification Lambda → Extraction Lambda
                                 ↓                       ↓
                           Update RDS                Update RDS
```

## Components

### 1. classify_document/
Lambda function for document classification using Fireworks AI.

**Trigger:** SQS queue `fireworks-ai-kyc-jobs`
**Input:** document_id, presigned_url
**Output:** Updates documents.doc_type (PASSPORT, DRIVER_LICENSE, UNIDENTIFIED)

See [classify_document/README.md](classify_document/README.md) for details.

### 2. extract_document/ (TODO)
Lambda function for extracting structured data from classified documents.

**Trigger:** SQS queue or classification completion
**Input:** document_id, presigned_url, doc_type
**Output:** Updates extractions table with key-value pairs

## Workflow

1. **Upload** (FastAPI)
   - User uploads document
   - Document stored in S3
   - Record created in `documents` table (status=PROCESSING)
   - Message sent to SQS queue

2. **Classification** (Lambda)
   - Triggered by SQS message
   - Classifies document using Fireworks AI
   - Updates `documents.doc_type`

3. **Extraction** (Future Lambda)
   - Triggered after successful classification
   - Extracts fields (name, dob, address, id_number)
   - Stores in `extractions` table
   - Updates `documents.status` = COMPLETED

## Deployment

Each Lambda function has its own SAM template.

```bash
# Deploy classification Lambda
cd classify_document
sam build
sam deploy --guided

# Deploy extraction Lambda (future)
cd extract_document
sam build
sam deploy --guided
```