# Invoke Orchestration Lambda

Lambda function that invokes a Step Functions state machine when triggered by SQS messages.

## Overview

This Lambda acts as a bridge between SQS and Step Functions:
1. Receives messages from SQS queue (`fireworks-ai-kyc-jobs`)
2. Parses the message body
3. Invokes Step Functions state machine with the message content as input
4. Logs execution details

## Architecture

```
SQS Queue → InvokeOrchestrationFunction → Step Functions State Machine
```

## Message Format

The Lambda expects SQS messages with a JSON body containing:

```json
{
  "document_id": "uuid-here",
  "presigned_url": "https://s3.amazonaws.com/...",
  "s3_bucket_raw": "fireworks-ai-kyc-poc-raw",
  "s3_bucket_results": "fireworks-ai-kyc-poc-results"
}
```

The entire message body is passed as input to the Step Functions state machine.

## Environment Variables

| Variable | Required | Description |
|----------|----------|-------------|
| `STATE_MACHINE_ARN` | Yes | ARN of the Step Functions state machine to invoke |

## IAM Permissions

The Lambda requires:
- `states:StartExecution` on the target state machine
- `sqs:ReceiveMessage`, `sqs:DeleteMessage`, `sqs:GetQueueAttributes` on the SQS queue
- CloudWatch Logs permissions (automatic with AWS SAM)

## Deployment

### Using SAM

```bash
# Build
sam build

# Deploy with guided prompts
sam deploy --guided

# Or deploy with parameters
sam deploy \
  --parameter-overrides \
    StateMachineArn=arn:aws:states:us-east-1:123456789012:stateMachine:KYCProcessingStateMachine \
    SQSQueueArn=arn:aws:sqs:us-east-1:123456789012:fireworks-ai-kyc-jobs
```

### Manual Deployment

```bash
# Package dependencies
pip install -r requirements.txt -t package/
cp lambda_function.py package/

# Create deployment package
cd package
zip -r ../invoke-orchestration.zip .
cd ..

# Deploy
aws lambda create-function \
  --function-name InvokeOrchestrationFunction \
  --runtime python3.11 \
  --handler lambda_function.lambda_handler \
  --zip-file fileb://invoke-orchestration.zip \
  --role arn:aws:iam::ACCOUNT_ID:role/lambda-execution-role \
  --timeout 30 \
  --memory-size 256 \
  --environment Variables="{STATE_MACHINE_ARN=arn:aws:states:REGION:ACCOUNT:stateMachine:NAME}"

# Add SQS trigger
aws lambda create-event-source-mapping \
  --function-name InvokeOrchestrationFunction \
  --event-source-arn arn:aws:sqs:REGION:ACCOUNT:fireworks-ai-kyc-jobs \
  --batch-size 10
```

## Testing

### Test with SQS Message

```bash
# Send test message to SQS
aws sqs send-message \
  --queue-url https://sqs.us-east-1.amazonaws.com/ACCOUNT/fireworks-ai-kyc-jobs \
  --message-body '{
    "document_id": "test-123",
    "presigned_url": "https://example.com/test.jpg",
    "s3_bucket_raw": "fireworks-ai-kyc-poc-raw",
    "s3_bucket_results": "fireworks-ai-kyc-poc-results"
  }'

# Check Lambda logs
aws logs tail /aws/lambda/InvokeOrchestrationFunction --follow
```

### Test Directly

```bash
# Invoke Lambda with test event
aws lambda invoke \
  --function-name InvokeOrchestrationFunction \
  --payload '{
    "Records": [{
      "messageId": "test-msg-123",
      "body": "{\"document_id\": \"test-123\", \"presigned_url\": \"https://example.com/test.jpg\"}"
    }]
  }' \
  response.json

# View response
cat response.json
```

## Monitoring

### CloudWatch Logs

```bash
# Tail logs
aws logs tail /aws/lambda/InvokeOrchestrationFunction --follow

# Search for errors
aws logs filter-log-events \
  --log-group-name /aws/lambda/InvokeOrchestrationFunction \
  --filter-pattern "ERROR"
```

### Step Functions Executions

```bash
# List recent executions
aws stepfunctions list-executions \
  --state-machine-arn arn:aws:states:REGION:ACCOUNT:stateMachine:NAME \
  --max-results 10

# Get execution details
aws stepfunctions describe-execution \
  --execution-arn arn:aws:states:REGION:ACCOUNT:execution:NAME:EXECUTION_ID
```

## Error Handling

The Lambda handles errors as follows:

1. **JSON Parse Error**: Logs error and marks message as failed (message deleted from SQS)
2. **Step Functions Error**: Logs error and marks message as failed (message deleted from SQS)
3. **Missing Environment Variable**: Raises exception (message remains in SQS for retry)

Failed messages can be configured to go to a Dead Letter Queue (DLQ):

```bash
# Create DLQ
aws sqs create-queue --queue-name fireworks-ai-kyc-jobs-dlq

# Configure redrive policy on main queue
aws sqs set-queue-attributes \
  --queue-url https://sqs.us-east-1.amazonaws.com/ACCOUNT/fireworks-ai-kyc-jobs \
  --attributes '{
    "RedrivePolicy": "{\"deadLetterTargetArn\":\"arn:aws:sqs:us-east-1:ACCOUNT:fireworks-ai-kyc-jobs-dlq\",\"maxReceiveCount\":\"3\"}"
  }'
```

## Execution Names

The Lambda uses `document_id` from the message as the Step Functions execution name. If not present, it falls back to the SQS `messageId`. Execution names are sanitized to replace underscores with hyphens (Step Functions requirement).

## Response Format

```json
{
  "statusCode": 200,
  "body": {
    "processed": 1,
    "results": [
      {
        "message_id": "abc-123",
        "status": "success",
        "execution_arn": "arn:aws:states:...",
        "start_date": "2025-12-20T10:30:00.000Z"
      }
    ]
  }
}
```

## Cost Optimization

- **Batch Size**: Set to 10 messages per invocation to reduce Lambda invocations
- **Memory**: 256 MB is sufficient for this simple orchestration
- **Timeout**: 30 seconds allows for Step Functions API calls with retries
- **Log Retention**: 7 days (configurable in template.yaml)

## Cleanup

```bash
# Delete Lambda function
aws lambda delete-function --function-name InvokeOrchestrationFunction

# Delete CloudWatch log group
aws logs delete-log-group --log-group-name /aws/lambda/InvokeOrchestrationFunction
```

## Integration with Backend

The backend FastAPI application sends messages to the SQS queue with this format:

```python
# In backend_fastapi/app/services/sqs_service.py
message_body = {
    "document_id": str(document_id),
    "presigned_url": presigned_url,
    "s3_bucket_raw": settings.s3_bucket_raw,
    "s3_bucket_results": settings.s3_bucket_results
}
```

This Lambda receives those messages and starts the Step Functions workflow, which can then orchestrate multiple processing steps (classification, extraction, etc.).
