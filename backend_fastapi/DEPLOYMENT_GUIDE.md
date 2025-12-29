# Deployment Guide: FastAPI with RDS to AWS Lambda + API Gateway

Complete step-by-step guide to deploy the FastAPI application to AWS.

## Overview

This deployment creates:
1. RDS PostgreSQL database in private subnet
2. Lambda function running FastAPI (via Mangum)
3. HTTP API Gateway exposing the Lambda
4. VPC with security groups
5. S3 buckets for storage

---

## Prerequisites

✅ AWS CLI installed and configured
✅ AWS SAM CLI installed
✅ Python 3.11 installed
✅ PostgreSQL client (for testing)
✅ Valid AWS credentials with admin access

---

## Step 1: Create S3 Buckets

```bash
# Create raw bucket for document uploads
aws s3 mb s3://fireworks-ai-kyc-poc-raw --region us-east-1

# Create results bucket for exports
aws s3 mb s3://fireworks-ai-kyc-poc-results --region us-east-1

# Verify creation
aws s3 ls | grep fireworks-ai-kyc-poc
```

---

## Step 2: Build the Application

```bash
cd backend_fastapi

# Install dependencies locally (for testing)
pip install -r requirements.txt

# Build with SAM
sam build
```

**What happens:**
- SAM packages the FastAPI app
- Dependencies are bundled
- Lambda deployment package is created in `.aws-sam/build/`

---

## Step 3: Deploy Infrastructure

### Option A: Guided Deployment (Recommended for first time)

```bash
sam deploy --guided
```

**Prompts:**
- Stack Name: `kyc-fastapi-app`
- AWS Region: `us-east-1`
- Parameter DatabaseUsername: `postgres`
- Parameter DatabasePassword: `<secure-password>` (save this!)
- Parameter DatabaseName: `fireworks-ai-poc`
- Parameter StepFunctionArn: `` (leave empty for now)
- Confirm changes before deploy: `Y`
- Allow SAM CLI IAM role creation: `Y`
- FastAPIFunction may not have authorization: `Y`
- Save arguments to samconfig.toml: `Y`

### Option B: Non-Interactive Deployment

```bash
sam deploy \
  --stack-name kyc-fastapi-app \
  --region us-east-1 \
  --parameter-overrides \
    DatabaseUsername=postgres \
    DatabasePassword=YourSecurePassword123! \
    DatabaseName=fireworks-ai-poc \
    StepFunctionArn="" \
  --capabilities CAPABILITY_IAM \
  --no-confirm-changeset
```

**Deployment takes ~10-15 minutes** (RDS creation is slow)

---

## Step 4: Get Infrastructure Details

```bash
# Get all outputs
aws cloudformation describe-stacks \
  --stack-name kyc-fastapi-app \
  --query 'Stacks[0].Outputs' \
  --output table

# Get API URL
export API_URL=$(aws cloudformation describe-stacks \
  --stack-name kyc-fastapi-app \
  --query 'Stacks[0].Outputs[?OutputKey==`ApiUrl`].OutputValue' \
  --output text)

echo "API URL: $API_URL"

# Get Database Endpoint
export DB_ENDPOINT=$(aws cloudformation describe-stacks \
  --stack-name kyc-fastapi-app \
  --query 'Stacks[0].Outputs[?OutputKey==`DatabaseEndpoint`].OutputValue' \
  --output text)

echo "Database: $DB_ENDPOINT"
```

---

## Step 5: Initialize the Database

The database is in a private subnet, so you need to connect through Lambda or a bastion host.

### Option A: Using Lambda (Recommended)

Create a one-time Lambda function to initialize the DB:

```bash
# Update init_db.py to use environment variable
# Already configured in the template

# Invoke the FastAPI Lambda with a custom event
# Or SSH tunnel through bastion host
```

### Option B: Using Bastion Host

1. Launch EC2 instance in same VPC
2. Connect via SSH
3. Install PostgreSQL client
4. Run migrations

```bash
# On bastion host
pip install -r requirements.txt
export DATABASE_URL="postgresql://postgres:PASSWORD@$DB_ENDPOINT:5432/fireworks-ai-poc"
python init_db.py
```

### Option C: Update Lambda to Auto-Initialize

Add to `lambda_handler.py`:

```python
import os
if os.environ.get('INIT_DB') == 'true':
    from app.database import Base, engine
    Base.metadata.create_all(bind=engine)
```

Deploy, then invoke:

```bash
aws lambda invoke \
  --function-name <FastAPIFunctionName> \
  --payload '{}' \
  --environment-variables INIT_DB=true \
  response.json
```

---

## Step 6: Test the Deployment

### Health Check

```bash
curl $API_URL/health
```

Expected:
```json
{
  "status": "healthy",
  "database": "connected"
}
```

### Interactive Documentation

```bash
# Open in browser
echo "$API_URL/docs"
```

### Upload Test Document

```bash
# Create test image (1x1 pixel PNG)
BASE64_IMG="iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="

# Upload document
curl -X POST "$API_URL/docs" \
  -H "Content-Type: application/json" \
  -d "{
    \"file\": \"$BASE64_IMG\",
    \"content_type\": \"image/png\"
  }"
```

Expected response:
```json
{
  "document_id": "uuid-here",
  "status": "PROCESSING",
  "message": "Document uploaded successfully and processing has been initiated",
  "presigned_url": "https://s3.amazonaws.com/..."
}
```

### List Documents

```bash
curl "$API_URL/docs?limit=10&offset=0"
```

### Get Document Details

```bash
DOC_ID="<document-id-from-upload>"
curl "$API_URL/docs/$DOC_ID"
```

---

## Step 7: Configure Step Functions (Optional)

If you want automated processing:

1. Create Step Functions state machine
2. Get ARN of state machine
3. Update stack:

```bash
sam deploy \
  --parameter-overrides \
    StepFunctionArn=arn:aws:states:us-east-1:ACCOUNT:stateMachine:NAME
```

---

## How API Gateway Exposes FastAPI

### Architecture Flow

```
User Request
    ↓
API Gateway (HTTP API)
    ↓
Lambda (FastAPI via Mangum)
    ↓
RDS PostgreSQL (private subnet)
```

### Mangum Adapter

The `lambda_handler.py` uses Mangum to adapt FastAPI to Lambda:

```python
from mangum import Mangum
from app.main import app

handler = Mangum(app, lifespan="off")
```

**What Mangum does:**
1. Receives API Gateway event
2. Converts to ASGI format (FastAPI understands)
3. Routes to appropriate FastAPI endpoint
4. Converts FastAPI response back to API Gateway format

### API Gateway Configuration

In `template.yaml`:

```yaml
KYCApi:
  Type: AWS::Serverless::HttpApi
  Properties:
    StageName: prod
    CorsConfiguration: ...

FastAPIFunction:
  Type: AWS::Serverless::Function
  Properties:
    Handler: lambda_handler.handler
    Events:
      ApiEvent:
        Type: HttpApi
        Properties:
          ApiId: !Ref KYCApi
          Path: /{proxy+}    # Catch all routes
          Method: ANY         # All HTTP methods
      RootEvent:
        Type: HttpApi
        Properties:
          ApiId: !Ref KYCApi
          Path: /            # Root path
          Method: ANY
```

**Key points:**
- `/{proxy+}` - Catches all routes and forwards to Lambda
- `Method: ANY` - Supports GET, POST, DELETE, etc.
- FastAPI handles routing internally

---

## Monitoring

### CloudWatch Logs

```bash
# Real-time logs
sam logs -n FastAPIFunction --tail

# Logs from last 10 minutes
sam logs -n FastAPIFunction --start-time '10min ago'
```

### CloudWatch Metrics

Available metrics:
- Lambda invocations
- Duration
- Errors
- Concurrent executions

### RDS Monitoring

```bash
# Get RDS metrics
aws cloudwatch get-metric-statistics \
  --namespace AWS/RDS \
  --metric-name CPUUtilization \
  --dimensions Name=DBInstanceIdentifier,Value=kyc-postgres-db \
  --start-time 2024-01-01T00:00:00Z \
  --end-time 2024-01-02T00:00:00Z \
  --period 3600 \
  --statistics Average
```

---

## Updating the Application

After making code changes:

```bash
# Build
sam build

# Deploy (uses saved config from first deployment)
sam deploy
```

Specific function update:

```bash
# Update Lambda code only (faster)
zip -r function.zip app/ lambda_handler.py

aws lambda update-function-code \
  --function-name <FastAPIFunctionName> \
  --zip-file fileb://function.zip
```

---

## Troubleshooting

### Issue: RDS connection timeout

**Solution:** Lambda needs to be in VPC with route to RDS
```bash
# Check VPC configuration
aws lambda get-function-configuration \
  --function-name FastAPIFunction \
  --query 'VpcConfig'
```

### Issue: Database not initialized

**Solution:** Run init_db.py via bastion host or Lambda

### Issue: Cold start latency

**Solution:** Enable provisioned concurrency
```yaml
# In template.yaml
FastAPIFunction:
  Properties:
    ProvisionedConcurrencyConfig:
      ProvisionedConcurrentExecutions: 1
```

### Issue: CORS errors

**Solution:** Verify CORS in both API Gateway and FastAPI

---

## Security Hardening

### 1. Enable API Gateway Authorization

```yaml
KYCApi:
  Type: AWS::Serverless::HttpApi
  Properties:
    Auth:
      Authorizers:
        LambdaAuthorizer:
          FunctionArn: !GetAtt AuthorizerFunction.Arn
          Identity:
            Headers:
              - Authorization
```

### 2. Restrict S3 Bucket Access

```bash
# Add bucket policy allowing only Lambda role
aws s3api put-bucket-policy \
  --bucket fireworks-ai-kyc-poc-raw \
  --policy file://bucket-policy.json
```

### 3. Enable RDS Encryption

```yaml
PostgreSQLDatabase:
  Type: AWS::RDS::DBInstance
  Properties:
    StorageEncrypted: true
    KmsKeyId: !Ref KMSKey
```

### 4. Secrets Manager for DB Password

```yaml
DBSecret:
  Type: AWS::SecretsManager::Secret
  Properties:
    GenerateSecretString:
      SecretStringTemplate: '{"username": "postgres"}'
      GenerateStringKey: "password"
```

---

## Cleanup

To remove all resources:

```bash
# Delete stack
sam delete

# Delete S3 buckets (after emptying)
aws s3 rb s3://fireworks-ai-kyc-poc-raw --force
aws s3 rb s3://fireworks-ai-kyc-poc-results --force
```

---

## Cost Optimization

### 1. Use Aurora Serverless

Replace RDS with Aurora Serverless for variable workloads:

```yaml
AuroraCluster:
  Type: AWS::RDS::DBCluster
  Properties:
    Engine: aurora-postgresql
    EngineMode: serverless
    ScalingConfiguration:
      MinCapacity: 2
      MaxCapacity: 4
```

### 2. Reserved Capacity for RDS

For predictable workloads, purchase reserved instances.

### 3. Lambda Memory Optimization

Test different memory sizes:
```bash
aws lambda update-function-configuration \
  --function-name FastAPIFunction \
  --memory-size 512
```

---

## Next Steps

1. ✅ Database initialized
2. ✅ API tested
3. ⏳ Implement Step Functions workflow
4. ⏳ Add authentication
5. ⏳ Set up CI/CD pipeline
6. ⏳ Configure custom domain
7. ⏳ Add monitoring alerts

---

## Summary

Your FastAPI application is now:
- Running on AWS Lambda
- Exposed via HTTP API Gateway
- Connected to RDS PostgreSQL
- Integrated with S3 for storage
- Ready for Step Functions processing

**API URL:** Available in CloudFormation outputs
**Database:** Private, accessed only by Lambda
**Storage:** S3 buckets for documents and results

For local development, use `python run_local.py` with local PostgreSQL.
