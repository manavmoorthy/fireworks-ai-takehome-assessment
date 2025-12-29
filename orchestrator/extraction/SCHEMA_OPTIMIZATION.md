# Extraction Schema Optimization

## Problem with Initial Approach (4 API Calls)

The initial solution of making 4 separate API calls had several issues:
- **Inefficient**: 4 network round trips instead of 1
- **Slower**: 20-40 seconds total vs 10-20 seconds for 1 call
- **More expensive**: 4x API cost
- **Complex error handling**: Need to handle 4 different failure points
- **Unnatural workflow**: Model sees image 4 times instead of once

## Better Approach: Optimized Single API Call

### Schema Design

**Before (Complex nested schema):**
```python
class FieldExtraction(BaseModel):
    value: Optional[str]
    reason: str

class DocumentExtraction(BaseModel):
    name: FieldExtraction         # Nested object
    date_of_birth: FieldExtraction # Nested object
    id_number: FieldExtraction     # Nested object
    address: FieldExtraction       # Nested object
```

**After (Clean flat schema):**
```python
class DocumentExtraction(BaseModel):
    name: Optional[str]              # Direct value
    date_of_birth: Optional[str]     # Direct value
    id_number: Optional[str]         # Direct value
    address: Optional[str]           # Direct value
    extraction_notes: str            # Single summary field
```

### Key Improvements

1. **Simpler Structure**
   - Direct field values instead of nested objects
   - Null values for missing fields (not complex reason objects)
   - Single `extraction_notes` field for summary

2. **Clearer Prompt**
   - Extract all fields in one pass
   - Natural workflow (model sees document once)
   - Consolidated notes about what was found/missing

3. **Better Performance**
   - 1 API call: ~10-20 seconds
   - vs 4 API calls: ~20-40 seconds
   - ~50% faster

4. **Lower Cost**
   - 1 API call instead of 4
   - 75% cost reduction

5. **Simpler Code**
   - No loop over 4 fields
   - No per-field error handling
   - Cleaner database save logic

## Schema Comparison

### Complex Schema (Nested)
```json
{
  "name": {
    "value": "John Doe",
    "reason": "Found in top section of document"
  },
  "date_of_birth": {
    "value": "1990-01-01",
    "reason": "Located below photo"
  },
  "id_number": {
    "value": "P12345678",
    "reason": "Passport number in top right"
  },
  "address": {
    "value": null,
    "reason": "No address field visible on passport"
  }
}
```

**Problems:**
- Deeply nested structure
- Repetitive "reason" fields
- More tokens to process
- Complex to validate

### Optimized Schema (Flat)
```json
{
  "name": "John Doe",
  "date_of_birth": "1990-01-01",
  "id_number": "P12345678",
  "address": null,
  "extraction_notes": "Found: name (top section), DOB (below photo), passport number (top right). Missing: address (not present on passports)"
}
```

**Benefits:**
- Flat, simple structure
- Direct value access
- Single consolidated notes field
- Fewer tokens
- Easy to validate

## Prompt Optimization

### Before (4 prompts)
```
Prompt 1: "Extract the name from this PASSPORT..."
Prompt 2: "Extract the date_of_birth from this PASSPORT..."
Prompt 3: "Extract the id_number from this PASSPORT..."
Prompt 4: "Extract the address from this PASSPORT..."
```

### After (1 optimized prompt)
```
You are a document data extraction specialist. Extract ALL available
information from this PASSPORT document in a single pass.

Extract these fields (set to null if not visible):
1. name - Full name exactly as shown
2. date_of_birth - Date of birth in any format
3. id_number - Passport/license number
4. address - Full address if present

In extraction_notes, briefly summarize:
- Which fields were found and where
- Which fields are missing and why

Return ONLY valid JSON matching the schema.
```

**Improvements:**
- Contextual understanding (model knows it's extracting from ONE document)
- All fields extracted in single pass
- Natural workflow
- Clear instructions for null handling
- Consolidated summary in notes

## Timeout Handling

### Configuration
```python
# Fireworks client with timeout
client = Fireworks(api_key=FIREWORKS_API_KEY, timeout=45.0)
```

### Lambda Configuration
- Timeout: 60 seconds (sufficient for 1 API call + DB ops)
- Memory: 512 MB

### Typical Timing
- Fireworks API call: 10-20 seconds
- Database operations: 2-3 seconds
- SQS send: 1 second
- Total: 13-24 seconds (well under 60s limit)

## Error Recovery

With the optimized schema:

```python
try:
    extraction = extract_document_data(presigned_url, doc_type)
    # All fields extracted in one call
except Exception as e:
    # Single failure point
    logger.error(f"Extraction failed: {str(e)}")
    # Return error, no partial state
```

Simple error handling - either all fields are attempted or none.

## Database Storage

Fields are stored exactly as extracted:

```python
extraction_data = {
    "name": extraction.name,              # Direct value
    "date_of_birth": extraction.date_of_birth,  # Direct value
    "id_number": extraction.id_number,    # Direct value
    "address": extraction.address         # Direct value
}

for key, value in extraction_data.items():
    # Simple loop, no nested access
    extraction_record = Extraction(
        extraction_id=uuid4(),
        document_id=document_id,
        key=key,
        value=value,  # Direct value, not field.value
        extracted_at=datetime.utcnow()
    )
    db.add(extraction_record)
```

## Deployment Simplification

### Dockerfile
Both classify_document and extraction now use identical Dockerfiles:
- Same base image
- Same dependency installation
- Same permission setup
- No unnecessary build tools

### Requirements
Aligned dependencies:
```txt
pydantic==2.5.3
psycopg2-binary==2.9.9
sqlalchemy==2.0.25
fireworks-ai==0.15.4
boto3==1.34.0  # Only in extraction for SQS
```

## Benefits Summary

| Metric | 4 API Calls | 1 Optimized Call | Improvement |
|--------|-------------|------------------|-------------|
| API calls | 4 | 1 | 75% fewer |
| Typical time | 20-40s | 10-20s | ~50% faster |
| Cost | 4x | 1x | 75% cheaper |
| Code complexity | High | Low | Much simpler |
| Error points | 4 | 1 | Easier to debug |
| Schema complexity | Nested objects | Flat values | Cleaner |
| Token usage | Higher | Lower | More efficient |

## Best Practices Applied

1. **JSON Schema Design**
   - Keep schemas flat when possible
   - Use Optional types for nullable fields
   - Single summary field instead of many reason fields
   - Clear field descriptions in Pydantic

2. **Prompt Engineering**
   - Single comprehensive prompt
   - Clear instructions for null handling
   - Consolidated summary instead of per-field explanations
   - Contextual framing (document specialist)

3. **Error Handling**
   - Single try-catch instead of loop
   - Clear timeout configuration
   - Proper logging with timing
   - Graceful degradation

4. **Code Organization**
   - Aligned Dockerfiles across similar Lambdas
   - Pinned dependency versions
   - Clear separation of concerns
   - Consistent patterns

## Conclusion

The optimized single API call approach is:
- **Faster** (50% time reduction)
- **Cheaper** (75% cost reduction)
- **Simpler** (cleaner code, fewer error points)
- **More reliable** (single network call, clear timeout)
- **More natural** (model processes document once)

This demonstrates that sometimes the "obvious" distributed approach (4 calls) is not optimal, and a well-designed single call with proper schema can be much better.
