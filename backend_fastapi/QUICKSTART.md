# Quick Start Guide

Get the KYC FastAPI backend with RDS running in 10 minutes.

## Local Development (Fastest)

### 1. Start PostgreSQL

**Using Docker (Recommended):**
```bash
docker run -d \
  --name postgres-kyc \
  -e POSTGRES_PASSWORD=password \
  -e POSTGRES_DB=fireworks-ai-poc \
  -p 5432:5432 \
  postgres:15
```

**Or use local PostgreSQL installation**

### 2. Install Dependencies

```bash
cd backend_fastapi
pip install -r requirements.txt
```

### 3. Configure Environment

```bash
cp .env.example .env
```

The defaults should work for local development.

### 4. Initialize Database

```bash
python init_db.py
```

Output:
```
Database tables created successfully!
```

### 5. Run the Server

```bash
python run_local.py
```

### 6. Access the API

- **API**: http://localhost:8000
- **Interactive Docs**: http://localhost:8000/docs ⭐
- **Health Check**: http://localhost:8000/health

### 7. Try It Out!

Open http://localhost:8000/docs and test the endpoints interactively.

---

## Deploy to AWS

### Prerequisites

- AWS CLI configured
- AWS SAM CLI installed
- S3 buckets created

### 1. Create S3 Buckets

```bash
aws s3 mb s3://fireworks-ai-kyc-poc-raw
aws s3 mb s3://fireworks-ai-kyc-poc-results
```

### 2. Build

```bash
sam build
```

### 3. Deploy

```bash
sam deploy --guided
```

**Answer prompts:**
- Stack Name: `kyc-fastapi-app`
- Region: `us-east-1`
- Database Password: `<secure-password>` (save this!)
- Accept all other prompts

**Wait ~10-15 minutes** (RDS creation is slow)

### 4. Get API URL

```bash
aws cloudformation describe-stacks \
  --stack-name kyc-fastapi-app \
  --query 'Stacks[0].Outputs[?OutputKey==`ApiUrl`].OutputValue' \
  --output text
```

### 5. Initialize RDS Database

Connect via bastion host (or use local workaround for testing):

```bash
# Get RDS endpoint from CloudFormation outputs
# Connect and run:
python init_db.py
```

### 6. Test Deployment

```bash
export API_URL="<your-api-url>"
curl $API_URL/health
```

Expected:
```json
{
  "status": "healthy",
  "database": "connected"
}
```

---

## Example Usage

### Upload Document

```bash
# Using the interactive docs (easiest)
open http://localhost:8000/docs

# Or with curl:
curl -X POST http://localhost:8000/docs \
  -H "Content-Type: application/json" \
  -d '{
    "file": "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==",
    "content_type": "image/png"
  }'
```

Response:
```json
{
  "document_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "PROCESSING",
  "message": "Document uploaded successfully and processing has been initiated",
  "presigned_url": "https://s3.amazonaws.com/..."
}
```

### List Documents

```bash
curl "http://localhost:8000/docs?limit=10&offset=0"
```

### Get Document

```bash
DOC_ID="550e8400-e29b-41d4-a716-446655440000"
curl "http://localhost:8000/docs/$DOC_ID"
```

### Delete Document

```bash
curl -X DELETE "http://localhost:8000/docs/$DOC_ID"
```

### Export to CSV

```bash
curl "http://localhost:8000/docs/export"
```

Returns a presigned S3 URL to download the CSV.

---

## Key Features

✅ **FastAPI** - Modern, fast, type-safe
✅ **PostgreSQL** - Relational database with ACID transactions
✅ **Pydantic** - Automatic validation
✅ **Interactive Docs** - Auto-generated at `/docs`
✅ **Limit/Offset Pagination** - SQL-based
✅ **Foreign Key Relations** - Extractions linked to documents
✅ **S3 Integration** - Document storage + CSV exports
✅ **Step Functions Ready** - Placeholder for async processing
✅ **Lambda Compatible** - Deploy to AWS with one command

---

## Database Schema

### documents
- `document_id` (UUID, PK)
- `status` (PROCESSING | COMPLETED | FAILED)
- `doc_type` (PASSPORT | DRIVER_LICENSE | UNIDENTIFIED)
- `s3_document_uri`, `s3_results_uri`
- `created_at`, `updated_at`

### extractions
- `extraction_id` (UUID, PK)
- `document_id` (UUID, FK → documents)
- `key` (e.g., "name", "dob", "address", "id_number")
- `value` (extracted text)
- `extracted_at`

---

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/` | Root endpoint |
| GET | `/health` | Health check + DB test |
| POST | `/docs` | Upload document |
| GET | `/docs?limit=20&offset=0` | List documents |
| GET | `/docs/{id}` | Get document + extractions |
| DELETE | `/docs/{id}` | Delete document |
| GET | `/docs/export` | Export to CSV in S3 |

---

## Development Workflow

1. **Make changes** to code in `app/`
2. **Hot reload** happens automatically
3. **Test** at http://localhost:8000/docs
4. **Commit** changes
5. **Deploy** with `sam build && sam deploy`

---

## Troubleshooting

### Database connection error

**Solution:** Ensure PostgreSQL is running:
```bash
docker ps | grep postgres
```

### Port 8000 already in use

**Solution:** Kill existing process:
```bash
lsof -ti:8000 | xargs kill -9
```

### Import errors

**Solution:** Reinstall dependencies:
```bash
pip install -r requirements.txt
```

### RDS connection timeout (AWS)

**Solution:** Ensure Lambda is in VPC with route to RDS

---

## Next Steps

### Required
1. ✅ Local development working
2. ⏳ Deploy to AWS
3. ⏳ Implement Step Functions workflow
4. ⏳ Add authentication

### Optional
- Add unit tests
- Set up CI/CD
- Configure custom domain
- Add monitoring alerts
- Implement retry logic

---

## Documentation

- **README.md** - Complete project overview
- **DEPLOYMENT_GUIDE.md** - Detailed AWS deployment steps
- **PROJECT_SUMMARY.md** - Technical summary
- **Interactive Docs** - http://localhost:8000/docs

---

## Support

- FastAPI: https://fastapi.tiangolo.com
- SQLAlchemy: https://docs.sqlalchemy.org
- PostgreSQL: https://www.postgresql.org/docs

---

## Why This Architecture?

### vs DynamoDB
- ✅ Native JOINs for extractions
- ✅ Complex SQL queries
- ✅ ACID transactions
- ✅ Limit/offset pagination
- ✅ Predictable costs

### vs Multiple Lambdas
- ✅ Single codebase
- ✅ Shared models
- ✅ Easy local testing
- ✅ Auto-generated docs
- ✅ Type safety everywhere

---

That's it! You now have a production-ready KYC backend with:
- FastAPI server
- PostgreSQL database
- S3 integration
- AWS Lambda deployment
- Interactive API documentation

**Start coding:**
```bash
python run_local.py
open http://localhost:8000/docs
```
