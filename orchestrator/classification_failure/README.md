# Classification Failure Lambda

Lambda function to handle documents that are classified as UNIDENTIFIED by the classification step.

## Overview

This Lambda is invoked by Step Functions when `doc_type` is `UNIDENTIFIED`. It:
1. Sends a failure log message to SQS queue (`fireworks-ai-kyc-eslogs`)
2. Updates the document status to `FAILED` in the RDS database

## Trigger

Called by Step Functions state machine when classification returns `doc_type: "UNIDENTIFIED"`.

## Input Format

```json
{
  "document_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "success",
  "doc_type": "UNIDENTIFIED",
  "reason": "Document does not match passport or driver license patterns",
  "presigned_url": "https://s3.amazonaws.com/...",
  "s3_bucket_raw": "fireworks-ai-kyc-poc-raw",
  "s3_bucket_results": "fireworks-ai-kyc-poc-results"
}
```

## Output Format

```json
{
  "document_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "failed",
  "failure_type": "CLASSIFICATION_FAILURE",
  "sqs_logged": true,
  "db_updated": true,
  "presigned_url": "https://s3.amazonaws.com/...",
  "s3_bucket_raw": "fireworks-ai-kyc-poc-raw",
  "s3_bucket_results": "fireworks-ai-kyc-poc-results"
}
```

## SQS Message Format

Message sent to `fireworks-ai-kyc-eslogs` queue:

```json
{
  "document_id": "550e8400-e29b-41d4-a716-446655440000",
  "execution_arn": "arn:aws:states:us-east-1:123456789012:execution:KYCProcessing:exec-123",
  "status": "FAILURE",
  "failure_type": "CLASSIFICATION_FAILURE",
  "env": "production",
  "doctype_reason": "Document does not match passport or driver license patterns",
  "extraction_reason": "",
  "fireworks_model": "accounts/fireworks/models/llama4-maverick-instruct-basic",
  "region": "us-east-1",
  "timestamp": "2025-12-20T10:30:00.123456"
}
```

## Environment Variables

| Variable | Required | Description | Example |
|----------|----------|-------------|---------|
| `DATABASE_URL` | Yes | PostgreSQL connection string | `postgresql://user:pass@host:5432/db` |
| `SQS_QUEUE_URL` | Yes | URL of the eslogs SQS queue | `https://sqs.us-east-1.amazonaws.com/123456789012/fireworks-ai-kyc-eslogs` |
| `EXECUTION_ARN` | No | Step Functions execution ARN | `arn:aws:states:...` |
| `ENVIRONMENT` | No | Environment name (default: production) | `production`, `staging`, `dev` |
| `FIREWORKS_MODEL` | No | Fireworks AI model used | `accounts/fireworks/models/llama4-maverick-instruct-basic` |
| `AWS_REGION` | No | AWS region (default: us-east-1) | `us-east-1` |

## Database Operations

Updates the `documents` table:
- Sets `status` = `FAILED`
- Sets `updated_at` = current UTC timestamp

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
export IMAGE_URI="${AWS_ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com/kyc-classification-failure:latest"
export ROLE_ARN="arn:aws:iam::${AWS_ACCOUNT_ID}:role/lambda-execution-role"
export VPC_SUBNET_IDS="subnet-xxx,subnet-yyy"
export VPC_SECURITY_GROUP_IDS="sg-xxx"

aws lambda create-function \
  --function-name ClassificationFailureFunction \
  --package-type Image \
  --code ImageUri=${IMAGE_URI} \
  --role ${ROLE_ARN} \
  --timeout 30 \
  --memory-size 256 \
  --vpc-config SubnetIds=${VPC_SUBNET_IDS},SecurityGroupIds=${VPC_SECURITY_GROUP_IDS} \
  --environment Variables="{
    DATABASE_URL=postgresql://user:pass@host:5432/dbname,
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
  --function-name ClassificationFailureFunction \
  --image-uri ${IMAGE_URI}
```

## Step Functions Integration

In your state machine, add a Choice state after classification:

```json
{
  "CheckClassificationResult": {
    "Type": "Choice",
    "Choices": [
      {
        "Variable": "$.doc_type",
        "StringEquals": "UNIDENTIFIED",
        "Next": "HandleClassificationFailure"
      },
      {
        "Or": [
          {
            "Variable": "$.doc_type",
            "StringEquals": "PASSPORT"
          },
          {
            "Variable": "$.doc_type",
            "StringEquals": "DRIVER_LICENSE"
          }
        ],
        "Next": "ExtractDocumentData"
      }
    ],
    "Default": "HandleClassificationFailure"
  },
  "HandleClassificationFailure": {
    "Type": "Task",
    "Resource": "arn:aws:states:::lambda:invoke",
    "Parameters": {
      "FunctionName": "arn:aws:lambda:REGION:ACCOUNT:function:ClassificationFailureFunction",
      "Payload.$": "$"
    },
    "ResultSelector": {
      "document_id.$": "$.Payload.document_id",
      "status.$": "$.Payload.status",
      "failure_type.$": "$.Payload.failure_type",
      "sqs_logged.$": "$.Payload.sqs_logged",
      "db_updated.$": "$.Payload.db_updated"
    },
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
  -e SQS_QUEUE_URL="https://sqs.us-east-1.amazonaws.com/123456789012/fireworks-ai-kyc-eslogs" \
  -e EXECUTION_ARN="arn:aws:states:us-east-1:123456789012:execution:test" \
  -e ENVIRONMENT="dev" \
  -e FIREWORKS_MODEL="accounts/fireworks/models/llama4-maverick-instruct-basic" \
  -e AWS_REGION="us-east-1" \
  kyc-classification-failure:latest

# In another terminal, invoke with test event
curl -XPOST "http://localhost:9000/2015-03-31/functions/function/invocations" \
  -d '{
    "document_id": "test-123",
    "status": "success",
    "doc_type": "UNIDENTIFIED",
    "reason": "Test unidentified document",
    "presigned_url": "https://example.com/test.jpg"
  }'
```

### Test Lambda Function

```bash
aws lambda invoke \
  --function-name ClassificationFailureFunction \
  --payload '{
    "document_id": "test-123",
    "status": "success",
    "doc_type": "UNIDENTIFIED",
    "reason": "Document does not match known patterns",
    "presigned_url": "https://example.com/test.jpg",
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
aws logs tail /aws/lambda/ClassificationFailureFunction --follow

# Search for errors
aws logs filter-log-events \
  --log-group-name /aws/lambda/ClassificationFailureFunction \
  --filter-pattern "ERROR"
```

### Verify SQS Messages

```bash
# Check messages in eslogs queue
aws sqs receive-message \
  --queue-url https://sqs.us-east-1.amazonaws.com/ACCOUNT/fireworks-ai-kyc-eslogs \
  --max-number-of-messages 10
```

### Verify Database Updates

```sql
-- Check failed documents
SELECT document_id, status, doc_type, updated_at
FROM documents
WHERE status = 'FAILED'
ORDER BY updated_at DESC
LIMIT 10;
```

## Error Handling

The Lambda handles errors gracefully:

- **Missing Fields**: Returns error status with details
- **SQS Failure**: Logs error, continues to update database
- **Database Failure**: Logs error, returns partial success status
- **Both Failures**: Returns error status with both failures logged

Return format includes `sqs_logged` and `db_updated` boolean flags to track partial failures.

## Troubleshooting

### Issue: "Cannot connect to database"

Ensure Lambda is in the same VPC as RDS and security groups allow connection.

```bash
aws lambda get-function-configuration \
  --function-name ClassificationFailureFunction \
  --query 'VpcConfig'
```

### Issue: "Access Denied to SQS"

Verify Lambda execution role has `sqs:SendMessage` permission:

```bash
aws iam get-role-policy \
  --role-name lambda-execution-role \
  --policy-name sqs-send-policy
```

### Issue: "Messages not appearing in SQS"

Check queue URL is correct:

```bash
aws sqs list-queues | grep eslogs
```

## Cleanup

```bash
# Delete Lambda function
aws lambda delete-function --function-name ClassificationFailureFunction

# Delete ECR repository
aws ecr delete-repository \
  --repository-name kyc-classification-failure \
  --force
```
