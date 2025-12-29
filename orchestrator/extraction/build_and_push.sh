#!/bin/bash

# Build and push Docker image to ECR for extraction Lambda
# Usage: ./build_and_push.sh <aws-account-id> <region> [image-tag]

set -e

# Arguments
AWS_ACCOUNT_ID=${1:-$(aws sts get-caller-identity --query Account --output text)}
AWS_REGION=${2:-us-east-1}
IMAGE_TAG=${3:-latest}

# Configuration
ECR_REPOSITORY_NAME="kyc-extraction"
IMAGE_NAME="${AWS_ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com/${ECR_REPOSITORY_NAME}"

echo "=========================================="
echo "Building and Pushing Lambda Docker Image"
echo "=========================================="
echo "AWS Account: ${AWS_ACCOUNT_ID}"
echo "Region: ${AWS_REGION}"
echo "Repository: ${ECR_REPOSITORY_NAME}"
echo "Image: ${IMAGE_NAME}:${IMAGE_TAG}"
echo "=========================================="

# Step 1: Create ECR repository if it doesn't exist
echo ""
echo "[1/5] Creating ECR repository (if not exists)..."
aws ecr describe-repositories \
    --repository-names ${ECR_REPOSITORY_NAME} \
    --region ${AWS_REGION} 2>/dev/null || \
aws ecr create-repository \
    --repository-name ${ECR_REPOSITORY_NAME} \
    --region ${AWS_REGION} \
    --image-scanning-configuration scanOnPush=true

echo "✓ ECR repository ready"

# Step 2: Authenticate Docker to ECR
echo ""
echo "[2/5] Authenticating Docker to ECR..."
aws ecr get-login-password --region ${AWS_REGION} | \
    docker login --username AWS --password-stdin ${AWS_ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com

echo "✓ Docker authenticated"

# Step 3: Build Docker image
echo ""
echo "[3/5] Building Docker image..."
docker build -t ${ECR_REPOSITORY_NAME}:${IMAGE_TAG} .

echo "✓ Image built"

# Step 4: Tag image for ECR
echo ""
echo "[4/5] Tagging image for ECR..."
docker tag ${ECR_REPOSITORY_NAME}:${IMAGE_TAG} ${IMAGE_NAME}:${IMAGE_TAG}
docker tag ${ECR_REPOSITORY_NAME}:${IMAGE_TAG} ${IMAGE_NAME}:latest

echo "✓ Image tagged"

# Step 5: Push to ECR
echo ""
echo "[5/5] Pushing image to ECR..."
docker push ${IMAGE_NAME}:${IMAGE_TAG}
docker push ${IMAGE_NAME}:latest

echo "✓ Image pushed"

# Display image URI
echo ""
echo "=========================================="
echo "SUCCESS!"
echo "=========================================="
echo "Image URI: ${IMAGE_NAME}:${IMAGE_TAG}"
echo ""
echo "To create Lambda function, run:"
echo ""
echo "aws lambda create-function \\"
echo "  --function-name ExtractionFunction \\"
echo "  --package-type Image \\"
echo "  --code ImageUri=${IMAGE_NAME}:${IMAGE_TAG} \\"
echo "  --role arn:aws:iam::${AWS_ACCOUNT_ID}:role/lambda-execution-role \\"
echo "  --timeout 60 \\"
echo "  --memory-size 512 \\"
echo "  --environment Variables='{DATABASE_URL=postgresql://...,FIREWORKS_API_KEY=...,SQS_QUEUE_URL=https://sqs.${AWS_REGION}.amazonaws.com/${AWS_ACCOUNT_ID}/fireworks-ai-kyc-eslogs,EXECUTION_ARN=...,ENVIRONMENT=production,FIREWORKS_MODEL=accounts/fireworks/models/llama4-maverick-instruct-basic,AWS_REGION=${AWS_REGION}}'"
echo ""
echo "NOTE: Timeout set to 60s (1 optimized API call + DB operations)"
echo ""
echo "=========================================="
