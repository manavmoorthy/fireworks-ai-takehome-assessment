# Document Classification Lambda

Lambda function for classifying KYC documents using Fireworks AI vision models.

## Functionality

1. **Triggered by**: SQS queue `fireworks-ai-kyc-jobs`
2. **Input**: SQS message with `document_id` and `presigned_url`
3. **Process**:
   - Downloads document via presigned URL
   - Classifies using Fireworks AI vision model
   - Maps classification to enum (PASSPORT, DRIVER_LICENSE, UNIDENTIFIED)
   - Updates `documents` table with `doc_type`
4. **Output**: Classification result and database update status

## Classification Logic

Uses Fireworks AI with structured JSON output:
- **PASSPORT**: Document has MRZ (Machine Readable Zone), passport booklet format
- **DRIVER_LICENSE**: Document has "Driver License" header, state seal
- **UNIDENTIFIED**: Any other document type

## Environment Variables

- `DATABASE_URL`: PostgreSQL connection string
- `FIREWORKS_API_KEY`: Fireworks AI API key
- `FIREWORKS_MODEL`: Model name (default: llama4-maverick-instruct-basic)

## SQS Message Format

```json
{
  "document_id": "550e8400-e29b-41d4-a716-446655440000",
  "presigned_url": "https://s3.amazonaws.com/...",
  "s3_bucket_raw": "fireworks-ai-kyc-poc-raw",
  "s3_bucket_results": "fireworks-ai-kyc-poc-results"
}
```

## Database Schema

Updates the `documents` table:
```sql
UPDATE documents
SET doc_type = 'PASSPORT' | 'DRIVER_LICENSE' | 'UNIDENTIFIED'
WHERE document_id = ?
```

## Local Testing

```bash
# Install dependencies
pip install -r requirements.txt

# Set environment variables
export DATABASE_URL="postgresql://user:pass@host:5432/dbname"
export FIREWORKS_API_KEY="your-api-key"
export FIREWORKS_MODEL="accounts/fireworks/models/llama4-maverick-instruct-basic"

# Test with mock event
python -c "
import json
from lambda_function import lambda_handler

event = {
    'Records': [
        {
            'body': json.dumps({
                'document_id': 'test-uuid',
                'presigned_url': 'https://...'
            })
        }
    ]
}

result = lambda_handler(event, None)
print(json.dumps(result, indent=2))
"
```

## Deployment

```bash
# Build
sam build

# Deploy
sam deploy --guided \
  --parameter-overrides \
    DatabaseUrl="postgresql://..." \
    FireworksApiKey="your-key" \
    SQSQueueArn="arn:aws:sqs:us-east-1:ACCOUNT:fireworks-ai-kyc-jobs" \
    VpcId="vpc-xxx" \
    SubnetIds="subnet-1,subnet-2" \
    SecurityGroupId="sg-xxx"
```

## Monitoring

```bash
# View logs
aws logs tail /aws/lambda/ClassifyDocumentFunction --follow

# Check SQS queue
aws sqs get-queue-attributes \
  --queue-url https://sqs.us-east-1.amazonaws.com/ACCOUNT/fireworks-ai-kyc-jobs \
  --attribute-names ApproximateNumberOfMessages
```

## Error Handling

- **Document not found**: Logs error, returns failed status
- **Fireworks AI error**: Logs error, message returns to queue for retry
- **Database error**: Logs error, rolls back transaction
- **Invalid presigned URL**: Logs error, marks as failed

## Next Steps

After classification:
1. If PASSPORT or DRIVER_LICENSE → Trigger extraction Lambda
2. If UNIDENTIFIED → Mark document as FAILED
3. Log classification reason for audit trail
