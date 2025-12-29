# KYC Document Processing FastAPI Backend with RDS PostgreSQL

Production-ready KYC document verification API built with FastAPI, PostgreSQL (RDS), and AWS services.

## Architecture

- **FastAPI**: Modern, type-safe API framework
- **PostgreSQL (RDS)**: Relational database for documents and extractions
- **S3**: Document storage (raw) and results (exports)
- **Step Functions**: Asynchronous document processing workflow
- **Lambda**: Serverless compute
- **API Gateway**: HTTP API endpoint

## Database Schema

### Tables

**documents**
- `document_id` (UUID, PK)
- `created_at` (TIMESTAMP)
- `updated_at` (TIMESTAMP)
- `status` (ENUM: PROCESSING, COMPLETED, FAILED)
- `doc_type` (ENUM: PASSPORT, DRIVER_LICENSE, UNIDENTIFIED)
- `s3_document_uri` (VARCHAR)
- `s3_results_uri` (VARCHAR, nullable)

**extractions**
- `extraction_id` (UUID, PK)
- `document_id` (UUID, FK → documents.document_id)
- `key` (VARCHAR) - Entity name (e.g., "name", "dob")
- `value` (TEXT, nullable) - Extracted value
- `extracted_at` (TIMESTAMP)

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/` | Root endpoint |
| GET | `/health` | Health check with DB connectivity |
| POST | `/docs` | Upload document, trigger Step Functions |
| GET | `/docs?limit=20&offset=0` | List documents (limit/offset pagination) |
| GET | `/docs/{doc_id}` | Get document details with extractions |
| DELETE | `/docs/{doc_id}` | Delete document and extractions |
| GET | `/docs/export` | Generate CSV and upload to S3 |

## Quick Start

### Local Development

1. **Start PostgreSQL:**
```bash
# Using Docker
docker run --name postgres \
  -e POSTGRES_PASSWORD=password \
  -e POSTGRES_DB=fireworks-ai-poc \
  -p 5432:5432 \
  -d postgres:15

# Or use local PostgreSQL installation
```

2. **Install dependencies:**
```bash
cd backend_fastapi
pip install -r requirements.txt
```

3. **Configure environment:**
```bash
cp .env.example .env
# Edit .env with your database URL and AWS credentials
```

4. **Initialize database:**
```bash
python init_db.py
```

5. **Run locally:**
```bash
python run_local.py
```

6. **Access API:**
- API: http://localhost:8000
- Interactive docs: http://localhost:8000/docs

### Deploy to AWS

1. **Prerequisites:**
   - AWS CLI configured
   - AWS SAM CLI installed
   - S3 buckets created:
     - `fireworks-ai-kyc-poc-raw`
     - `fireworks-ai-kyc-poc-results`

2. **Build:**
```bash
sam build
```

3. **Deploy:**
```bash
sam deploy --guided --parameter-overrides \
  DatabaseUsername=postgres \
  DatabasePassword=YOUR_SECURE_PASSWORD \
  DatabaseName=fireworks-ai-poc \
  StepFunctionArn=arn:aws:states:REGION:ACCOUNT:stateMachine:NAME
```

4. **Run migrations on RDS:**
```bash
# Connect to RDS via bastion host or VPN
python init_db.py
```

5. **Get API URL:**
```bash
aws cloudformation describe-stacks \
  --stack-name kyc-fastapi-app \
  --query 'Stacks[0].Outputs[?OutputKey==`ApiUrl`].OutputValue' \
  --output text
```

## Features

### Upload Document (POST /docs)
- Validates and uploads document to S3 raw bucket
- Creates database entry with PROCESSING status
- Generates presigned URL for Step Functions
- Triggers Step Functions workflow
- Returns document_id and presigned URL

### List Documents (GET /docs)
- Limit/offset pagination
- Ordered by created_at descending
- Returns total count

### Get Document (GET /docs/{doc_id})
- Fetches document metadata
- Fetches all extractions as list of key-value pairs
- Generates presigned URLs for document and results

### Delete Document (DELETE /docs/{doc_id})
- Deletes from database (cascades to extractions)
- Deletes from S3 (document and results)
- Returns count of deleted extractions

### Export Documents (GET /docs/export)
- Generates CSV with all documents and extractions
- Uploads CSV to S3 results bucket
- Returns presigned URL for download
- URL expires after 1 hour

## Step Functions Integration

The upload endpoint triggers a Step Functions workflow:

```json
{
  "document_id": "uuid",
  "presigned_url": "https://...",
  "s3_bucket_raw": "fireworks-ai-kyc-poc-raw",
  "s3_bucket_results": "fireworks-ai-kyc-poc-results"
}
```

**Placeholder:** Set `STEP_FUNCTION_ARN` in `.env` or as parameter

Example Step Functions workflow:
1. Download document using presigned URL
2. Classify document (PASSPORT/DRIVER_LICENSE/UNIDENTIFIED)
3. Extract data using ML model
4. Store extractions in database
5. Upload results JSON to S3
6. Update document status

## Database Migrations

Using Alembic for schema migrations:

```bash
# Create migration
alembic revision --autogenerate -m "Add new field"

# Apply migrations
alembic upgrade head

# Rollback
alembic downgrade -1
```

## Development

### Project Structure

```
backend_fastapi/
├── app/
│   ├── main.py              # FastAPI app and routes
│   ├── config.py            # Settings
│   ├── database.py          # DB connection
│   ├── db_models.py         # SQLAlchemy models
│   ├── schemas.py           # Pydantic models
│   └── services/
│       ├── s3_service.py
│       └── step_functions_service.py
├── alembic/                 # Database migrations
├── lambda_handler.py        # AWS Lambda entry point
├── run_local.py            # Local dev server
├── init_db.py              # DB initialization
├── template.yaml           # SAM template
└── requirements.txt        # Dependencies
```

### Environment Variables

```env
AWS_REGION=us-east-1
S3_BUCKET_RAW=fireworks-ai-kyc-poc-raw
S3_BUCKET_RESULTS=fireworks-ai-kyc-poc-results
DATABASE_URL=postgresql://user:pass@host:5432/dbname
STEP_FUNCTION_ARN=arn:aws:states:...
ENVIRONMENT=development
```

## Security

- RDS in private subnet
- Lambda in VPC with security groups
- S3 server-side encryption
- Presigned URLs with 1-hour expiration
- No hardcoded credentials
- CORS configured
- SQL injection protection via SQLAlchemy

## Monitoring

- CloudWatch Logs for Lambda
- RDS Performance Insights
- API Gateway metrics
- Health check endpoint for uptime monitoring

## Advantages of RDS over DynamoDB

| Feature | RDS PostgreSQL | DynamoDB |
|---------|---------------|----------|
| Joins | ✅ Native support | ❌ Application-level |
| Complex queries | ✅ SQL power | ⚠️ Limited |
| Consistency | ✅ ACID transactions | ⚠️ Eventually consistent |
| Cost | ✅ Predictable | ⚠️ Variable |
| Migrations | ✅ Schema evolution | ⚠️ Schema-less |
| Relational data | ✅ Excellent | ❌ Not designed for |

## Cost Estimate

For 10,000 documents/month:

- **RDS db.t3.micro**: ~$15/month
- **Lambda**: ~$0.20
- **API Gateway**: ~$0.01
- **S3**: ~$0.30
- **Step Functions**: ~$2.50

**Total: ~$18/month**

## Testing

```bash
# Run local tests
pytest tests/

# Test with curl
curl http://localhost:8000/health
curl http://localhost:8000/docs

# Interactive testing
open http://localhost:8000/docs
```

## Next Steps

1. Implement Step Functions workflow
2. Add authentication (OAuth2/JWT)
3. Set up monitoring and alarms
4. Configure auto-scaling for RDS
5. Add rate limiting
6. Implement retry logic
7. Add comprehensive tests

## Support

- FastAPI docs: https://fastapi.tiangolo.com
- SQLAlchemy docs: https://docs.sqlalchemy.org
- Alembic docs: https://alembic.sqlalchemy.org
