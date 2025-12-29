# Docker Deployment Guide for Classification Lambda

This guide shows how to build, push to ECR, and deploy the Lambda function as a Docker container.

## Prerequisites

- Docker installed and running
- AWS CLI configured with appropriate credentials
- AWS account with ECR and Lambda permissions

## Quick Start

### Option 1: Using the Script (Recommended)

```bash
# Make script executable
chmod +x build_and_push.sh

# Build and push (automatically detects AWS account)
./build_and_push.sh

# Or specify account and region
./build_and_push.sh 123456789012 us-east-1
```

### Option 2: Manual Steps

#### 1. Get AWS Account ID

```bash
export AWS_ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
export AWS_REGION=us-east-1
export ECR_REPO=kyc-classify-document
```

#### 2. Create ECR Repository

```bash
aws ecr create-repository \
    --repository-name ${ECR_REPO} \
    --region ${AWS_REGION} \
    --image-scanning-configuration scanOnPush=true
```

#### 3. Authenticate Docker to ECR

```bash
aws ecr get-login-password --region ${AWS_REGION} | \
    docker login --username AWS --password-stdin \
    ${AWS_ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com
```

#### 4. Build Docker Image

```bash
docker build -t ${ECR_REPO}:latest .
```

#### 5. Tag Image

```bash
docker tag ${ECR_REPO}:latest \
    ${AWS_ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com/${ECR_REPO}:latest
```

#### 6. Push to ECR

```bash
docker push ${AWS_ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com/${ECR_REPO}:latest
```

## Creating the Lambda Function

### Prerequisites: IAM Role

Create an IAM role for Lambda with these policies:
- `AWSLambdaVPCAccessExecutionRole` (for VPC access)
- Custom policy for SQS, RDS access

```bash
# Create role (example)
aws iam create-role \
    --role-name lambda-classify-document-role \
    --assume-role-policy-document '{
        "Version": "2012-10-17",
        "Statement": [{
            "Effect": "Allow",
            "Principal": {"Service": "lambda.amazonaws.com"},
            "Action": "sts:AssumeRole"
        }]
    }'

# Attach VPC execution policy
aws iam attach-role-policy \
    --role-name lambda-classify-document-role \
    --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaVPCAccessExecutionRole
```

### Create Lambda Function

```bash
export IMAGE_URI="${AWS_ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com/${ECR_REPO}:latest"
export ROLE_ARN="arn:aws:iam::${AWS_ACCOUNT_ID}:role/lambda-classify-document-role"

# Get VPC details from your RDS setup
export VPC_SUBNET_IDS="subnet-xxx,subnet-yyy"  # Replace with your subnet IDs
export VPC_SECURITY_GROUP_IDS="sg-xxx"          # Replace with your security group

aws lambda create-function \
    --function-name ClassifyDocumentFunction \
    --package-type Image \
    --code ImageUri=${IMAGE_URI} \
    --role ${ROLE_ARN} \
    --timeout 60 \
    --memory-size 512 \
    --vpc-config SubnetIds=${VPC_SUBNET_IDS},SecurityGroupIds=${VPC_SECURITY_GROUP_IDS} \
    --environment Variables="{
        DATABASE_URL=postgresql://user:pass@host:5432/dbname,
        FIREWORKS_API_KEY=your-api-key,
        FIREWORKS_MODEL=accounts/fireworks/models/llama4-maverick-instruct-basic
    }"
```

## Add SQS Trigger

```bash
export SQS_QUEUE_ARN="arn:aws:sqs:us-east-1:${AWS_ACCOUNT_ID}:fireworks-ai-kyc-jobs"

aws lambda create-event-source-mapping \
    --function-name ClassifyDocumentFunction \
    --event-source-arn ${SQS_QUEUE_ARN} \
    --batch-size 10
```

## Update Lambda Function

When you make code changes:

```bash
# Rebuild and push
./build_and_push.sh

# Update Lambda to use new image
aws lambda update-function-code \
    --function-name ClassifyDocumentFunction \
    --image-uri ${IMAGE_URI}
```

## Testing

### Test Locally with Docker

```bash
# Run container locally
docker run -p 9000:8080 \
    -e DATABASE_URL="postgresql://..." \
    -e FIREWORKS_API_KEY="..." \
    -e FIREWORKS_MODEL="accounts/fireworks/models/llama4-maverick-instruct-basic" \
    ${ECR_REPO}:latest

# In another terminal, invoke with test event
curl -XPOST "http://localhost:9000/2015-03-31/functions/function/invocations" \
    -d '{
        "Records": [{
            "body": "{\"document_id\": \"test-123\", \"presigned_url\": \"https://...\"}"
        }]
    }'
```

### Test Lambda Function

```bash
# Invoke Lambda
aws lambda invoke \
    --function-name ClassifyDocumentFunction \
    --payload '{
        "Records": [{
            "body": "{\"document_id\": \"test-123\", \"presigned_url\": \"https://...\"}"
        }]
    }' \
    response.json

# View response
cat response.json
```

## Monitoring

```bash
# View logs
aws logs tail /aws/lambda/ClassifyDocumentFunction --follow

# Get function info
aws lambda get-function --function-name ClassifyDocumentFunction

# List recent invocations
aws lambda get-function \
    --function-name ClassifyDocumentFunction \
    --query 'Configuration.[FunctionArn,LastModified,State]'
```

## Troubleshooting

### Issue: "Cannot connect to database"

**Solution:** Ensure Lambda is in the same VPC as RDS and security groups allow connection.

```bash
# Check Lambda VPC config
aws lambda get-function-configuration \
    --function-name ClassifyDocumentFunction \
    --query 'VpcConfig'
```

### Issue: "Image not found"

**Solution:** Verify image URI and ensure it's pushed to ECR.

```bash
# List images in ECR
aws ecr list-images \
    --repository-name ${ECR_REPO} \
    --region ${AWS_REGION}
```

### Issue: "Out of memory"

**Solution:** Increase Lambda memory.

```bash
aws lambda update-function-configuration \
    --function-name ClassifyDocumentFunction \
    --memory-size 1024
```

## Cost Optimization

- **Use smaller base image**: The python:3.11 Lambda base is optimized
- **Multi-stage builds**: Not needed for this simple case
- **ECR lifecycle policies**: Auto-delete old images

```bash
# Set lifecycle policy to keep last 5 images
aws ecr put-lifecycle-policy \
    --repository-name ${ECR_REPO} \
    --lifecycle-policy-text '{
        "rules": [{
            "rulePriority": 1,
            "description": "Keep last 5 images",
            "selection": {
                "tagStatus": "any",
                "countType": "imageCountMoreThan",
                "countNumber": 5
            },
            "action": {"type": "expire"}
        }]
    }'
```

## Cleanup

```bash
# Delete Lambda function
aws lambda delete-function --function-name ClassifyDocumentFunction

# Delete ECR repository
aws ecr delete-repository \
    --repository-name ${ECR_REPO} \
    --force
```

## Next Steps

1. Set up CloudWatch alarms for errors
2. Configure DLQ for failed messages
3. Add X-Ray tracing
4. Set up CI/CD pipeline for automatic builds
