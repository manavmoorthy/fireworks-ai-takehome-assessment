# Extraction Lambda

Lambda function to extract structured data (name, date of birth, ID number, address) from classified documents using Fireworks AI.

## Overview

This Lambda is invoked by Step Functions after successful classification (PASSPORT or DRIVER_LICENSE). It:
1. Extracts 4 fields from the document using Fireworks AI vision model (**1 optimized API call** with structured JSON schema)
2. Saves all extraction results to the `extractions` table in RDS
3. Updates document status to `COMPLETED` (all 4 fields found) or `PARTIAL` (some missing)
4. Sends completion/partial log to SQS queue (`fireworks-ai-kyc-eslogs`)

**Performance**: Single optimized API call with clean JSON schema:
- Simplified schema: Direct field values (no nested objects)
- Clear structure: `name`, `date_of_birth`, `id_number`, `address` + `extraction_notes`
- Efficient: One API call extracts all fields in 10-20 seconds
- Reliable: JSON Schema ensures proper structure and null handling
- Typical total time: 10-20 seconds including DB operations

## Trigger

Called by Step Functions state machine when `doc_type` is `PASSPORT` or `DRIVER_LICENSE`.

## Input Format

```json
{
  "document_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "success",
  "doc_type": "PASSPORT",
  "reason": "Document shows MRZ at bottom, passport booklet format",
  "presigned_url": "https://s3.amazonaws.com/...",
  "s3_bucket_raw": "fireworks-ai-kyc-poc-raw",
  "s3_bucket_results": "fireworks-ai-kyc-poc-results"
}
```

## Output Format

### Success (All 4 fields found)

```json
{
  "document_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "completed",
  "extracted_fields": ["name", "date_of_birth", "id_number", "address"],
  "missing_fields": [],
  "extraction_summary": "name: found - Full name visible in top section; date_of_birth: found - DOB field shows birth date; id_number: found - Passport number at top right; address: found - Address in lower section",
  "sqs_logged": true,
  "db_updated": true,
  "presigned_url": "https://s3.amazonaws.com/...",
  "s3_bucket_raw": "...",
  "s3_bucket_results": "..."
}
```

### Partial (Some fields missing)

```json
{
  "document_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "partial",
  "extracted_fields": ["name", "id_number"],
  "missing_fields": ["date_of_birth", "address"],
  "extraction_summary": "name: found - ...; date_of_birth: missing - Not visible in image; id_number: found - ...; address: missing - No address field present",
  "sqs_logged": true,
  "db_updated": true,
  "presigned_url": "https://s3.amazonaws.com/...",
  "s3_bucket_raw": "...",
  "s3_bucket_results": "..."
}
```

## Extracted Fields

| Field | Description | Required |
|-------|-------------|----------|
| `name` | Full name as shown on document | Yes |
| `date_of_birth` | Date of birth in any format | Yes |
| `id_number` | Passport/license number | Yes |
| `address` | Full address if present | Yes |

Each field includes:
- `value`: Extracted string or `null` if not found
- `reason`: Explanation of extraction or why not found (max 500 chars)

## Database Operations

### Extractions Table

Creates 4 records in `extractions` table (one per field):

```sql
INSERT INTO extractions (extraction_id, document_id, key, value, extracted_at)
VALUES (uuid, document_id, 'name', 'John Doe', NOW());
-- Repeat for date_of_birth, id_number, address
```

If a field is not found, `value` is stored as `NULL`.

### Documents Table

Updates `documents` table:
- All 4 fields found → `status` = `COMPLETED`, `updated_at` = NOW()
- 1-3 fields missing → `status` = `PARTIAL`, `updated_at` = NOW()

## Status Enum Update Required

Before deploying, add `PARTIAL` to the database enum:

```sql
-- Connect to your PostgreSQL database
psql -h your-rds-host -U postgres -d kyc

-- Add PARTIAL status to enum
ALTER TYPE documentstatus ADD VALUE IF NOT EXISTS 'PARTIAL';

-- Verify
SELECT enum_range(NULL::documentstatus);
-- Should show: {PROCESSING,COMPLETED,PARTIAL,FAILED}
```

## SQS Message Format

### Completed (All fields found)

```json
{
  "document_id": "550e8400-e29b-41d4-a716-446655440000",
  "execution_arn": "arn:aws:states:us-east-1:123456789012:execution:KYCProcessing:exec-123",
  "status": "COMPLETED",
  "failure_type": null,
  "env": "production",
  "doctype_reason": "Document shows MRZ at bottom, passport booklet format",
  "extraction_reason": "name: found - Full name visible; date_of_birth: found - DOB field shows date; id_number: found - Passport number visible; address: found - Address in lower section",
  "fireworks_model": "accounts/fireworks/models/llama4-maverick-instruct-basic",
  "region": "us-east-1",
  "timestamp": "2025-12-20T10:30:00.123456"
}
```

### Partial (Some fields missing)

```json
{
  "document_id": "550e8400-e29b-41d4-a716-446655440000",
  "execution_arn": "arn:aws:states:us-east-1:123456789012:execution:KYCProcessing:exec-123",
  "status": "PARTIAL",
  "failure_type": "EXTRACTION_FAILURE",
  "env": "production",
  "doctype_reason": "Document shows driver license header and format",
  "extraction_reason": "name: found - Name visible; date_of_birth: missing - Not visible; id_number: found - License number visible; address: missing - No address field",
  "fireworks_model": "accounts/fireworks/models/llama4-maverick-instruct-basic",
  "region": "us-east-1",
  "timestamp": "2025-12-20T10:30:00.123456"
}
```

## Environment Variables

| Variable | Required | Description | Example |
|----------|----------|-------------|---------|
| `DATABASE_URL` | Yes | PostgreSQL connection string | `postgresql://user:pass@host:5432/db` |
| `FIREWORKS_API_KEY` | Yes | Fireworks AI API key | `fw_...` |
| `SQS_QUEUE_URL` | Yes | URL of the eslogs SQS queue | `https://sqs.us-east-1.amazonaws.com/123456789012/fireworks-ai-kyc-eslogs` |
| `FIREWORKS_MODEL` | No | Fireworks AI model (default: llama4-maverick) | `accounts/fireworks/models/llama4-maverick-instruct-basic` |
| `EXECUTION_ARN` | No | Step Functions execution ARN | `arn:aws:states:...` |
| `ENVIRONMENT` | No | Environment name (default: production) | `production`, `staging`, `dev` |
| `AWS_REGION` | No | AWS region (default: us-east-1) | `us-east-1` |

## IAM Permissions Required

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "sqs:SendMessage"
      ],
      "Resource": "arn:aws:sqs:REGION:ACCOUNT:fireworks-ai-kyc-eslogs"
    },
    {
      "Effect": "Allow",
      "Action": [
        "ec2:CreateNetworkInterface",
        "ec2:DescribeNetworkInterfaces",
        "ec2:DeleteNetworkInterface"
      ],
      "Resource": "*"
    }
  ]
}
```

## Build and Deploy

### Build Docker Image

```bash
# Make script executable
chmod +x build_and_push.sh

# Build and push (auto-detects AWS account)
./build_and_push.sh

# Or specify account and region
./build_and_push.sh 123456789012 us-east-1
```

### Create Lambda Function

```bash
export AWS_ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
export AWS_REGION=us-east-1
export IMAGE_URI="${AWS_ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com/kyc-extraction:latest"
export ROLE_ARN="arn:aws:iam::${AWS_ACCOUNT_ID}:role/lambda-execution-role"
export VPC_SUBNET_IDS="subnet-xxx,subnet-yyy"
export VPC_SECURITY_GROUP_IDS="sg-xxx"

aws lambda create-function \
  --function-name ExtractionFunction \
  --package-type Image \
  --code ImageUri=${IMAGE_URI} \
  --role ${ROLE_ARN} \
  --timeout 60 \
  --memory-size 512 \
  --vpc-config SubnetIds=${VPC_SUBNET_IDS},SecurityGroupIds=${VPC_SECURITY_GROUP_IDS} \
  --environment Variables="{
    DATABASE_URL=postgresql://user:pass@host:5432/dbname,
    FIREWORKS_API_KEY=fw_your_api_key,
    SQS_QUEUE_URL=https://sqs.us-east-1.amazonaws.com/${AWS_ACCOUNT_ID}/fireworks-ai-kyc-eslogs,
    EXECUTION_ARN=arn:aws:states:us-east-1:${AWS_ACCOUNT_ID}:execution:KYCProcessing,
    ENVIRONMENT=production,
    FIREWORKS_MODEL=accounts/fireworks/models/llama4-maverick-instruct-basic,
    AWS_REGION=us-east-1
  }"
```

### Update Existing Function

```bash
# Rebuild and push
./build_and_push.sh

# Update Lambda
aws lambda update-function-code \
  --function-name ExtractionFunction \
  --image-uri ${IMAGE_URI}
```

## Step Functions Integration

Update your state machine to call extraction after successful classification:

```json
{
  "ClassificationSuccess": {
    "Type": "Task",
    "Resource": "arn:aws:states:::lambda:invoke",
    "Parameters": {
      "FunctionName": "arn:aws:lambda:REGION:ACCOUNT:function:ExtractionFunction",
      "Payload.$": "$"
    },
    "ResultSelector": {
      "document_id.$": "$.Payload.document_id",
      "status.$": "$.Payload.status",
      "extracted_fields.$": "$.Payload.extracted_fields",
      "missing_fields.$": "$.Payload.missing_fields",
      "extraction_summary.$": "$.Payload.extraction_summary",
      "sqs_logged.$": "$.Payload.sqs_logged",
      "db_updated.$": "$.Payload.db_updated"
    },
    "Retry": [
      {
        "ErrorEquals": [
          "Lambda.ServiceException",
          "Lambda.AWSLambdaException",
          "Lambda.SdkClientException",
          "Lambda.TooManyRequestsException"
        ],
        "IntervalSeconds": 2,
        "MaxAttempts": 3,
        "BackoffRate": 2
      }
    ],
    "End": true
  }
}
```

## Testing

### Local Testing with Docker

```bash
# Run container locally
docker run -p 9000:8080 \
  -e DATABASE_URL="postgresql://..." \
  -e FIREWORKS_API_KEY="fw_..." \
  -e SQS_QUEUE_URL="https://sqs.us-east-1.amazonaws.com/123456789012/fireworks-ai-kyc-eslogs" \
  -e EXECUTION_ARN="arn:aws:states:us-east-1:123456789012:execution:test" \
  -e ENVIRONMENT="dev" \
  -e FIREWORKS_MODEL="accounts/fireworks/models/llama4-maverick-instruct-basic" \
  -e AWS_REGION="us-east-1" \
  kyc-extraction:latest

# In another terminal, invoke with test event
curl -XPOST "http://localhost:9000/2015-03-31/functions/function/invocations" \
  -d '{
    "document_id": "test-123",
    "status": "success",
    "doc_type": "PASSPORT",
    "reason": "Passport format detected",
    "presigned_url": "https://example.com/test-passport.jpg"
  }'
```

### Test Lambda Function

```bash
aws lambda invoke \
  --function-name ExtractionFunction \
  --payload '{
    "document_id": "test-123",
    "status": "success",
    "doc_type": "PASSPORT",
    "reason": "Passport format detected",
    "presigned_url": "https://example.com/test-passport.jpg",
    "s3_bucket_raw": "fireworks-ai-kyc-poc-raw",
    "s3_bucket_results": "fireworks-ai-kyc-poc-results"
  }' \
  response.json

cat response.json
```

## Monitoring

### CloudWatch Logs

```bash
# Tail logs
aws logs tail /aws/lambda/ExtractionFunction --follow

# Search for partial extractions
aws logs filter-log-events \
  --log-group-name /aws/lambda/ExtractionFunction \
  --filter-pattern "Partial extraction"
```

### Verify Extractions in Database

```sql
-- Check recent extractions for a document
SELECT key, value, extracted_at
FROM extractions
WHERE document_id = '550e8400-e29b-41d4-a716-446655440000'
ORDER BY extracted_at DESC;

-- Check documents with partial status
SELECT document_id, status, doc_type, updated_at
FROM documents
WHERE status = 'PARTIAL'
ORDER BY updated_at DESC
LIMIT 10;

-- Check completed documents
SELECT document_id, status, doc_type, updated_at
FROM documents
WHERE status = 'COMPLETED'
ORDER BY updated_at DESC
LIMIT 10;
```

### Verify SQS Messages

```bash
# Check messages in eslogs queue
aws sqs receive-message \
  --queue-url https://sqs.us-east-1.amazonaws.com/ACCOUNT/fireworks-ai-kyc-eslogs \
  --max-number-of-messages 10 \
  --attribute-names All

# Filter completed vs partial
aws sqs receive-message \
  --queue-url https://sqs.us-east-1.amazonaws.com/ACCOUNT/fireworks-ai-kyc-eslogs \
  --max-number-of-messages 10 | jq '.Messages[].Body | fromjson | select(.status == "COMPLETED")'
```

## Error Handling

The Lambda handles errors gracefully:

- **Missing Fields in Input**: Returns error status with details
- **Fireworks AI Error**: Logged and returned as error status
- **Database Save Failure**: Returns error with `db_updated: false`
- **SQS Failure**: Logs error, continues with processing, returns `sqs_logged: false`
- **Partial Extraction**: Not an error - status set to PARTIAL, logged to SQS with failure_type

## Troubleshooting

### Issue: "Cannot connect to database"

Ensure Lambda is in the same VPC as RDS:

```bash
aws lambda get-function-configuration \
  --function-name ExtractionFunction \
  --query 'VpcConfig'
```

### Issue: "Invalid enum value 'PARTIAL'"

The PARTIAL status hasn't been added to the database enum:

```sql
ALTER TYPE documentstatus ADD VALUE IF NOT EXISTS 'PARTIAL';
```

### Issue: "Fireworks AI timeout"

Increase Lambda timeout (currently 60 seconds):

```bash
aws lambda update-function-configuration \
  --function-name ExtractionFunction \
  --timeout 90
```

### Issue: "Extraction always returns null values"

Check Fireworks AI model and API key:

```bash
aws lambda get-function-configuration \
  --function-name ExtractionFunction \
  --query 'Environment.Variables'
```

## Performance Optimization

- **Memory**: 512 MB is recommended for vision model processing
- **Timeout**: 60 seconds should be sufficient; increase if needed
- **Database Connection Pooling**: SQLAlchemy pool is configured with `pool_pre_ping=True`
- **Parallel Processing**: Use Step Functions Map state for batch processing

## Cleanup

```bash
# Delete Lambda function
aws lambda delete-function --function-name ExtractionFunction

# Delete ECR repository
aws ecr delete-repository \
  --repository-name kyc-extraction \
  --force
```
