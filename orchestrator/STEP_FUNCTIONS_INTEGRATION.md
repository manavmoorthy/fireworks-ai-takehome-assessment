# Step Functions Integration Guide

This guide shows how to integrate the classification Lambda with AWS Step Functions.

## Overview

The workflow:
1. **invoke_orchestration** Lambda receives SQS message
2. Invokes Step Functions state machine with message body as input
3. Step Functions calls **classify_document** Lambda with entire state input as payload
4. Classification Lambda processes document and returns result
5. Step Functions can continue with next steps (e.g., extraction)

## Classification Lambda Changes

The `classify_document` Lambda has been modified to:
- Accept **direct input** from Step Functions (not SQS Records)
- Expect `document_id` and `presigned_url` at the top level of the event
- Return classification result with status and all input fields passed through

### Input Format

```json
{
  "document_id": "550e8400-e29b-41d4-a716-446655440000",
  "presigned_url": "https://s3.amazonaws.com/bucket/document.jpg?X-Amz-...",
  "s3_bucket_raw": "fireworks-ai-kyc-poc-raw",
  "s3_bucket_results": "fireworks-ai-kyc-poc-results"
}
```

### Output Format

```json
{
  "document_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "success",
  "doc_type": "PASSPORT",
  "reason": "Document shows MRZ at bottom, passport booklet format",
  "presigned_url": "https://s3.amazonaws.com/bucket/document.jpg?X-Amz-...",
  "s3_bucket_raw": "fireworks-ai-kyc-poc-raw",
  "s3_bucket_results": "fireworks-ai-kyc-poc-results"
}
```

## Step Functions Configuration

### Lambda Task with Full State Input

The key configuration is in the `Parameters` section of your Lambda task:

```json
{
  "Type": "Task",
  "Resource": "arn:aws:states:::lambda:invoke",
  "Parameters": {
    "FunctionName": "arn:aws:lambda:REGION:ACCOUNT:function:ClassifyDocumentFunction",
    "Payload.$": "$"
  }
}
```

**Important**: `"Payload.$": "$"` passes the **entire state input** to the Lambda.

### Complete State Machine Example

See `step_functions_example.json` for a complete example with:
- Lambda invocation with full state input
- Retry logic for transient failures
- Error handling with catch blocks
- Choice state to check success/failure
- ResultSelector to extract Lambda output

## Creating the State Machine

### Option 1: Using AWS Console

1. Go to Step Functions console
2. Click "Create state machine"
3. Choose "Write your workflow in code"
4. Paste the JSON from `step_functions_example.json`
5. Replace `ACCOUNT_ID` with your AWS account ID
6. Create execution role with Lambda invoke permissions

### Option 2: Using AWS CLI

```bash
# Create execution role first
aws iam create-role \
  --role-name StepFunctionsKYCExecutionRole \
  --assume-role-policy-document '{
    "Version": "2012-10-17",
    "Statement": [{
      "Effect": "Allow",
      "Principal": {"Service": "states.amazonaws.com"},
      "Action": "sts:AssumeRole"
    }]
  }'

# Attach Lambda invoke policy
aws iam attach-role-policy \
  --role-name StepFunctionsKYCExecutionRole \
  --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaRole

# Create state machine
export STATE_MACHINE_ARN=$(aws stepfunctions create-state-machine \
  --name KYCProcessingStateMachine \
  --definition file://step_functions_example.json \
  --role-arn arn:aws:iam::ACCOUNT_ID:role/StepFunctionsKYCExecutionRole \
  --query 'stateMachineArn' \
  --output text)

echo "State Machine ARN: $STATE_MACHINE_ARN"
```

## Updating invoke_orchestration Lambda

Update the `invoke_orchestration` Lambda environment variable with your state machine ARN:

```bash
aws lambda update-function-configuration \
  --function-name InvokeOrchestrationFunction \
  --environment Variables="{STATE_MACHINE_ARN=$STATE_MACHINE_ARN}"
```

## Testing End-to-End

### 1. Send message to SQS

```bash
aws sqs send-message \
  --queue-url https://sqs.us-east-1.amazonaws.com/ACCOUNT/fireworks-ai-kyc-jobs \
  --message-body '{
    "document_id": "test-123",
    "presigned_url": "https://example.com/test-passport.jpg",
    "s3_bucket_raw": "fireworks-ai-kyc-poc-raw",
    "s3_bucket_results": "fireworks-ai-kyc-poc-results"
  }'
```

### 2. Check invoke_orchestration logs

```bash
aws logs tail /aws/lambda/InvokeOrchestrationFunction --follow
```

You should see:
```
Started Step Functions execution: arn:aws:states:...
```

### 3. Check Step Functions execution

```bash
# List recent executions
aws stepfunctions list-executions \
  --state-machine-arn $STATE_MACHINE_ARN \
  --max-results 5

# Get execution details
aws stepfunctions describe-execution \
  --execution-arn arn:aws:states:REGION:ACCOUNT:execution:KYCProcessingStateMachine:test-123
```

### 4. Check classify_document logs

```bash
aws logs tail /aws/lambda/ClassifyDocumentFunction --follow
```

You should see:
```
Received Step Functions event: {"document_id": "test-123", ...}
Processing document test-123
Classification for test-123: PASSPORT (reason: ...)
Successfully processed document test-123
```

## Flow Diagram

```
┌─────────────────┐
│  Upload API     │
│  (FastAPI)      │
└────────┬────────┘
         │ sends message
         ▼
┌─────────────────┐
│   SQS Queue     │
│ kyc-jobs        │
└────────┬────────┘
         │ triggers
         ▼
┌─────────────────────────┐
│ invoke_orchestration    │
│ Lambda                  │
└────────┬────────────────┘
         │ starts execution
         ▼
┌─────────────────────────┐
│  Step Functions         │
│  State Machine          │
└────────┬────────────────┘
         │ invokes with Payload.$: $
         ▼
┌─────────────────────────┐
│  classify_document      │
│  Lambda                 │
│  - Fireworks AI         │
│  - Updates RDS          │
└────────┬────────────────┘
         │ returns result
         ▼
┌─────────────────────────┐
│  Next Step              │
│  (extraction, etc.)     │
└─────────────────────────┘
```

## Payload Transformation

### No Transformation (Pass Everything)

```json
"Parameters": {
  "FunctionName": "arn:aws:lambda:...",
  "Payload.$": "$"
}
```
This passes the entire state input unchanged.

### Selective Fields

If you only want specific fields:

```json
"Parameters": {
  "FunctionName": "arn:aws:lambda:...",
  "Payload": {
    "document_id.$": "$.document_id",
    "presigned_url.$": "$.presigned_url"
  }
}
```

### Adding Extra Fields

```json
"Parameters": {
  "FunctionName": "arn:aws:lambda:...",
  "Payload": {
    "document_id.$": "$.document_id",
    "presigned_url.$": "$.presigned_url",
    "execution_id.$": "$$.Execution.Name",
    "timestamp.$": "$$.State.EnteredTime"
  }
}
```

## ResultSelector Pattern

The `ResultSelector` extracts specific fields from Lambda output:

```json
"ResultSelector": {
  "document_id.$": "$.Payload.document_id",
  "status.$": "$.Payload.status",
  "doc_type.$": "$.Payload.doc_type"
}
```

Without `ResultSelector`, the next state receives:
```json
{
  "StatusCode": 200,
  "ExecutedVersion": "$LATEST",
  "Payload": {
    "document_id": "...",
    "status": "success",
    ...
  }
}
```

With `ResultSelector`, it receives just:
```json
{
  "document_id": "...",
  "status": "success",
  "doc_type": "PASSPORT"
}
```

## Error Handling

The state machine includes:

1. **Retry Logic**: Retries transient Lambda errors (service exceptions, throttling)
2. **Catch Block**: Catches all errors and routes to error handler
3. **Choice State**: Checks if classification succeeded and routes accordingly

## Monitoring

### CloudWatch Metrics

```bash
# Step Functions execution metrics
aws cloudwatch get-metric-statistics \
  --namespace AWS/States \
  --metric-name ExecutionsFailed \
  --dimensions Name=StateMachineArn,Value=$STATE_MACHINE_ARN \
  --start-time 2025-12-20T00:00:00Z \
  --end-time 2025-12-20T23:59:59Z \
  --period 3600 \
  --statistics Sum
```

### X-Ray Tracing

Enable X-Ray on the state machine for end-to-end tracing:

```bash
aws stepfunctions update-state-machine \
  --state-machine-arn $STATE_MACHINE_ARN \
  --tracing-configuration enabled=true
```

## Cost Optimization

- **State Transitions**: Minimize number of states (charged per transition)
- **Lambda Duration**: Classification Lambda optimized at 512 MB memory
- **Retry Logic**: Exponential backoff prevents excessive retries
- **Batch Processing**: Process multiple documents in parallel using Map state

## Next Steps

1. Add extraction Lambda as next step in state machine
2. Implement parallel processing with Map state
3. Add human-in-the-loop for low confidence classifications
4. Set up CloudWatch alarms for failed executions
