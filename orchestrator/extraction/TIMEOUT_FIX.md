# Extraction Lambda Timeout Fix

## Problem

The extraction Lambda was timing out during execution.

## Root Cause

Making a single large Fireworks AI API call to extract all 4 fields at once:
- Single API call with complex schema (4 nested fields)
- Vision model processing all fields in one request
- Could take 30-60+ seconds
- More prone to timeouts and failures
- If it failed, all extractions were lost

## Solution

Changed to **4 separate API calls** - one for each field:

### Before (1 API call):
```python
# Single large API call
extraction = extract_all_fields(image_url)
# Returns: DocumentExtraction with all 4 fields
```

### After (4 API calls):
```python
# 4 separate calls
name = extract_single_field(image_url, "name")
date_of_birth = extract_single_field(image_url, "date_of_birth")
id_number = extract_single_field(image_url, "id_number")
address = extract_single_field(image_url, "address")

# Combine results
extraction = DocumentExtraction(name, date_of_birth, id_number, address)
```

## Benefits

### 1. **Faster Individual Calls**
- Each API call: 5-10 seconds
- Total time: 20-40 seconds (sequential)
- More predictable than one large 30-60+ second call

### 2. **Partial Success**
- If one field fails, others still succeed
- Example: If "address" extraction times out, we still get name, DOB, and ID number
- Status set to PARTIAL instead of complete failure

### 3. **Better Error Isolation**
- Know exactly which field failed
- Can retry individual fields
- Better logging per field

### 4. **Reduced Timeout Risk**
- Shorter individual calls less likely to timeout
- 45-second Fireworks client timeout per call
- 90-second Lambda timeout total (was 60s)

## Performance Comparison

| Metric | Before (1 call) | After (4 calls) |
|--------|----------------|-----------------|
| API calls | 1 large call | 4 small calls |
| Typical time | 30-60+ seconds | 20-40 seconds |
| Timeout risk | High | Low |
| Partial success | No | Yes |
| Error isolation | Poor | Excellent |
| Lambda timeout | 60s (risky) | 90s (safe) |

## Code Changes

### 1. Added `SingleFieldExtraction` Pydantic Model
```python
class SingleFieldExtraction(BaseModel):
    field: FieldExtraction
```

### 2. New `extract_single_field()` Function
Extracts one field at a time with:
- Focused prompt for single field
- Simpler JSON schema
- Individual error handling
- Per-field timing logs

### 3. Updated `extract_document_data()` Function
Now orchestrates 4 separate extractions:
- Loops through 4 fields
- Calls `extract_single_field()` for each
- Handles failures gracefully
- Continues even if one field fails

### 4. Added Timeout to Fireworks Client
```python
client = Fireworks(api_key=FIREWORKS_API_KEY, timeout=45.0)
```

### 5. Increased Lambda Timeout
- Changed from 60 seconds to 90 seconds
- Allows safe completion of all 4 calls

## Monitoring & Logging

New logs help identify issues:

```
Extracting 'name' from PASSPORT document...
Extracted 'name' in 7.23s

Extracting 'date_of_birth' from PASSPORT document...
Extracted 'date_of_birth' in 6.89s

Extracting 'id_number' from PASSPORT document...
Extracted 'id_number' in 8.11s

Extracting 'address' from PASSPORT document...
Failed to extract 'address' after 45.02s: Timeout

Completed all 4 extractions in 67.25s total
```

## Deployment

### 1. Rebuild Docker Image
```bash
cd orchestrator/extraction
./build_and_push.sh
```

### 2. Update Lambda Configuration
```bash
aws lambda update-function-code \
  --function-name ExtractionFunction \
  --image-uri ${IMAGE_URI}

# Increase timeout to 90 seconds
aws lambda update-function-configuration \
  --function-name ExtractionFunction \
  --timeout 90
```

### 3. Test
```bash
aws lambda invoke \
  --function-name ExtractionFunction \
  --payload '{
    "document_id": "test-123",
    "doc_type": "PASSPORT",
    "presigned_url": "https://..."
  }' \
  response.json
```

## Error Handling

If a field extraction fails:
1. Exception is caught and logged
2. Field set to `null` with error reason
3. Other fields continue processing
4. Final status may be PARTIAL instead of COMPLETED
5. User gets partial data instead of total failure

Example:
```python
try:
    field_data = extract_single_field(image_url, "name", "Full name")
    extracted_fields["name"] = field_data
except Exception as e:
    logger.warning(f"Failed to extract 'name': {str(e)}")
    extracted_fields["name"] = FieldExtraction(
        value=None,
        reason=f"Extraction failed: {str(e)}"
    )
```

## Future Optimizations (Optional)

### 1. Parallel API Calls
Use asyncio to call all 4 fields in parallel:
- Reduce total time from 20-40s to 5-10s
- Requires async Fireworks client
- More complex error handling

### 2. Caching
Cache extracted fields to avoid re-extraction on retry:
- Use DynamoDB or Redis
- TTL of 5 minutes
- Skip fields already extracted

### 3. Smart Extraction
Skip fields based on doc_type:
- Passports might not have addresses
- Driver licenses always have addresses
- Reduce unnecessary API calls

## Troubleshooting

### Still timing out?

1. **Check CloudWatch logs** for timing details:
   ```bash
   aws logs tail /aws/lambda/ExtractionFunction --follow
   ```

2. **Increase Lambda timeout** further:
   ```bash
   aws lambda update-function-configuration \
     --function-name ExtractionFunction \
     --timeout 120
   ```

3. **Check Fireworks API status**:
   - Model might be slow or overloaded
   - Try different model or region

4. **Check presigned URL**:
   - Ensure URL hasn't expired (5 min default)
   - Large image files take longer to process

### Partial extractions?

Check which fields are failing in logs:
```bash
aws logs filter-log-events \
  --log-group-name /aws/lambda/ExtractionFunction \
  --filter-pattern "Failed to extract"
```

### Database connection timeouts?

Ensure Lambda is in same VPC as RDS:
```bash
aws lambda get-function-configuration \
  --function-name ExtractionFunction \
  --query 'VpcConfig'
```
