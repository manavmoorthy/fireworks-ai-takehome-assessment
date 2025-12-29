"""
Lambda function for document data extraction using Fireworks AI.

Triggered by: Step Functions state machine after successful classification
Input: Step Functions payload with document_id, presigned_url, doc_type
Output: Extracts structured data, updates database, sends completion logs to SQS
"""

import json
import logging
import os
from datetime import datetime
from enum import Enum
from typing import Optional, Any, Dict
from uuid import uuid4

import boto3
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, Column, String, Text, DateTime, Enum as SQLEnum
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from fireworks.client import Fireworks

# Configure logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Environment variables
DATABASE_URL = os.environ['DATABASE_URL']
FIREWORKS_API_KEY = os.environ['FIREWORKS_API_KEY']
FIREWORKS_MODEL = os.environ.get('FIREWORKS_MODEL', 'accounts/fireworks/models/llama4-maverick-instruct-basic')
EXECUTION_ARN = os.environ.get('EXECUTION_ARN', 'unknown')
ENVIRONMENT = os.environ.get('ENVIRONMENT', 'production')
AWS_REGION = os.environ.get('AWS_REGION', 'us-east-1')
SQS_QUEUE_URL = os.environ['SQS_QUEUE_URL']  # fireworks-ai-kyc-eslogs

# Database setup
Base = declarative_base()
engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Fireworks client with timeout
client = Fireworks(api_key=FIREWORKS_API_KEY, timeout=45.0)  # 45 second timeout

# AWS clients
sqs_client = boto3.client('sqs')


# Enums matching backend
class DocumentStatus(str, Enum):
    """Document processing status enum."""
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"


# Pydantic models for extraction
class DocumentExtraction(BaseModel):
    """Complete document extraction result with all fields in one structured output."""
    name: Optional[str] = Field(None, description="Full name as shown on document, null if not found")
    date_of_birth: Optional[str] = Field(None, description="Date of birth in any format, null if not found")
    id_number: Optional[str] = Field(None, description="Document/ID number (passport number, license number, etc.), null if not found")
    address: Optional[str] = Field(None, description="Full address if present, null if not found")
    extraction_notes: str = Field(..., max_length=1000, description="Brief notes about extraction: what was found, what was missing, and why")


# SQLAlchemy models
class Document(Base):
    """Documents table model."""
    __tablename__ = "documents"

    document_id = Column(UUID(as_uuid=True), primary_key=True)
    created_at = Column(DateTime(timezone=True))
    updated_at = Column(DateTime(timezone=True))
    status = Column(SQLEnum(DocumentStatus))
    doc_type = Column(String)
    s3_document_uri = Column(String)
    s3_results_uri = Column(String, nullable=True)


class Extraction(Base):
    """Extractions table model."""
    __tablename__ = "extractions"

    extraction_id = Column(UUID(as_uuid=True), primary_key=True)
    document_id = Column(UUID(as_uuid=True))
    key = Column(String, nullable=False)
    value = Column(Text, nullable=True)
    extracted_at = Column(DateTime(timezone=True))


# JSON schema for Fireworks AI
JSON_SCHEMA_WRAPPER = {
    "name": "DocumentExtraction",
    "schema": DocumentExtraction.model_json_schema()
}


def extract_document_data(image_url: str, doc_type: str) -> DocumentExtraction:
    """
    Extract structured data from document using Fireworks AI vision model.
    Single optimized API call with structured JSON schema output.

    Args:
        image_url: Presigned URL to the document image
        doc_type: Document type (PASSPORT or DRIVER_LICENSE)

    Returns:
        DocumentExtraction with all extracted fields
    """
    import time
    start_time = time.time()

    logger.info(f"Extracting all fields from {doc_type} document: {image_url[:50]}...")

    system_prompt = f"""You are a document data extraction specialist. Extract ALL available information from this {doc_type} document in a single pass.

Extract these fields (set to null if not visible):
1. name - Full name exactly as shown
2. date_of_birth - Date of birth in any format
3. id_number - Passport/license number
4. address - Full address if present

In extraction_notes, briefly summarize:
- Which fields were found and where (e.g., "Name in top section, DOB below photo")
- Which fields are missing and why (e.g., "No address field visible")

IMPORTANT:
- Extract values EXACTLY as shown on the document
- Do NOT include sensitive data in extraction_notes
- Set missing fields to null (not empty string)
- Be concise in extraction_notes (max 1000 chars)

Return ONLY valid JSON matching the schema."""

    try:
        logger.info("Calling Fireworks AI API for extraction...")

        resp = client.chat.completions.create(
            model=FIREWORKS_MODEL,
            temperature=0,
            response_format={
                "type": "json_schema",
                "json_schema": JSON_SCHEMA_WRAPPER,
            },
            messages=[
                {
                    "role": "system",
                    "content": system_prompt,
                },
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "Extract all available information from this document."},
                        {"type": "image_url", "image_url": {"url": image_url}},
                    ],
                },
            ],
        )

        elapsed = time.time() - start_time
        logger.info(f"Fireworks AI extraction completed in {elapsed:.2f}s")

        data = json.loads(resp.choices[0].message.content)
        extraction = DocumentExtraction.model_validate(data)

        logger.info(f"Extraction result: name={'present' if extraction.name else 'missing'}, "
                   f"dob={'present' if extraction.date_of_birth else 'missing'}, "
                   f"id={'present' if extraction.id_number else 'missing'}, "
                   f"address={'present' if extraction.address else 'missing'}")

        return extraction

    except Exception as e:
        elapsed = time.time() - start_time
        logger.error(f"Fireworks AI extraction failed after {elapsed:.2f}s: {str(e)}", exc_info=True)
        raise


def save_extractions_to_db(document_id: str, extraction: DocumentExtraction) -> int:
    """
    Save extracted fields to extractions table.

    Args:
        document_id: UUID of the document
        extraction: DocumentExtraction with all fields

    Returns:
        Number of extractions saved (0-4)
    """
    db = SessionLocal()
    saved_count = 0

    try:
        extraction_data = {
            "name": extraction.name,
            "date_of_birth": extraction.date_of_birth,
            "id_number": extraction.id_number,
            "address": extraction.address
        }

        for key, value in extraction_data.items():
            # Save extraction record (value will be None if not found)
            extraction_record = Extraction(
                extraction_id=uuid4(),
                document_id=document_id,
                key=key,
                value=value,  # Direct value, not field.value
                extracted_at=datetime.utcnow()
            )
            db.add(extraction_record)
            saved_count += 1

        db.commit()
        logger.info(f"Saved {saved_count} extraction records for document {document_id}")
        return saved_count

    except Exception as e:
        db.rollback()
        logger.error(f"Failed to save extractions for document {document_id}: {str(e)}", exc_info=True)
        return 0

    finally:
        db.close()


def update_document_status(document_id: str, status: DocumentStatus) -> bool:
    """
    Update document status and updated_at in database.

    Args:
        document_id: UUID of the document
        status: New status (COMPLETED or PARTIAL)

    Returns:
        True if successful, False otherwise
    """
    db = SessionLocal()
    try:
        document = db.query(Document).filter(Document.document_id == document_id).first()

        if not document:
            logger.error(f"Document {document_id} not found in database")
            return False

        # Update status and updated_at
        document.status = status.value
        document.updated_at = datetime.utcnow()
        db.commit()

        logger.info(f"Updated document {document_id} status to {status.value}")
        return True

    except Exception as e:
        db.rollback()
        logger.error(f"Failed to update document {document_id} status: {str(e)}", exc_info=True)
        return False

    finally:
        db.close()


def send_completion_log_to_sqs(
    document_id: str,
    execution_arn: str,
    status: str,
    failure_type: Optional[str],
    doctype_reason: str,
    extraction_reason: str
) -> bool:
    """
    Send completion/partial log message to SQS queue (fireworks-ai-kyc-eslogs).

    Args:
        document_id: UUID of the document
        execution_arn: Step Functions execution ARN
        status: "COMPLETED" or "PARTIAL"
        failure_type: "EXTRACTION_FAILURE" or None
        doctype_reason: Reason from classification step
        extraction_reason: Summary of extraction results

    Returns:
        True if successful, False otherwise
    """
    try:
        message_body = {
            "document_id": document_id,
            "execution_arn": execution_arn,
            "status": status,
            "failure_type": failure_type,
            "env": ENVIRONMENT,
            "doctype_reason": doctype_reason,
            "extraction_reason": extraction_reason,
            "fireworks_model": FIREWORKS_MODEL,
            "region": AWS_REGION,
            "timestamp": datetime.utcnow().isoformat()
        }

        response = sqs_client.send_message(
            QueueUrl=SQS_QUEUE_URL,
            MessageBody=json.dumps(message_body)
        )

        logger.info(
            f"Sent {status} log to SQS for document {document_id}. "
            f"Message ID: {response['MessageId']}"
        )
        return True

    except Exception as e:
        logger.error(
            f"Failed to send log to SQS for document {document_id}: {str(e)}",
            exc_info=True
        )
        return False


def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """
    Lambda handler triggered by Step Functions for data extraction.

    Event structure (from Step Functions input):
    {
        "document_id": "uuid-string",
        "status": "success",
        "doc_type": "PASSPORT" | "DRIVER_LICENSE",
        "reason": "classification reason",
        "presigned_url": "https://...",
        "s3_bucket_raw": "...",
        "s3_bucket_results": "..."
    }

    Returns:
    {
        "document_id": "uuid-string",
        "status": "completed" | "partial",
        "extracted_fields": ["name", "date_of_birth", ...],
        "missing_fields": [...],
        "extraction_summary": "...",
        "sqs_logged": true/false,
        "db_updated": true/false
    }
    """
    logger.info(f"Received extraction event: {json.dumps(event)}")

    try:
        # Extract required fields
        document_id = event['document_id']
        presigned_url = event['presigned_url']
        doc_type = event['doc_type']
        doctype_reason = event.get('reason', 'No classification reason provided')

        # Get execution ARN
        execution_arn = EXECUTION_ARN
        if hasattr(context, 'invoked_function_arn'):
            execution_arn = getattr(context, 'execution_arn', EXECUTION_ARN)

        logger.info(f"Extracting data from {doc_type} document {document_id}")

        # 1. Extract data using Fireworks AI
        extraction = extract_document_data(presigned_url, doc_type)

        # 2. Save extractions to database
        saved_count = save_extractions_to_db(document_id, extraction)

        if saved_count == 0:
            logger.error(f"Failed to save any extractions for document {document_id}")
            return {
                'document_id': document_id,
                'status': 'error',
                'error': 'Failed to save extractions to database',
                'sqs_logged': False,
                'db_updated': False
            }

        # 3. Check if all fields are present
        extracted_fields = []
        missing_fields = []

        for field_name in ['name', 'date_of_birth', 'id_number', 'address']:
            field_value = getattr(extraction, field_name)
            if field_value is not None:
                extracted_fields.append(field_name)
            else:
                missing_fields.append(field_name)

        # 4. Determine status and use extraction_notes as the reason
        all_fields_present = len(missing_fields) == 0
        extraction_reason = extraction.extraction_notes

        if all_fields_present:
            final_status = DocumentStatus.COMPLETED
            status_str = "completed"
            sqs_status = "COMPLETED"
            failure_type = None
            logger.info(f"All fields extracted for document {document_id}")
        else:
            final_status = DocumentStatus.PARTIAL
            status_str = "partial"
            sqs_status = "PARTIAL"
            failure_type = "EXTRACTION_FAILURE"
            logger.warning(
                f"Partial extraction for document {document_id}. "
                f"Missing: {', '.join(missing_fields)}"
            )

        # 5. Update document status
        db_success = update_document_status(document_id, final_status)

        # 6. Send log to SQS
        sqs_success = send_completion_log_to_sqs(
            document_id=document_id,
            execution_arn=execution_arn,
            status=sqs_status,
            failure_type=failure_type,
            doctype_reason=doctype_reason,
            extraction_reason=extraction_reason
        )

        if db_success and sqs_success:
            logger.info(f"Successfully processed extraction for document {document_id}")
            return {
                'document_id': document_id,
                'status': status_str,
                'extracted_fields': extracted_fields,
                'missing_fields': missing_fields,
                'extraction_summary': extraction_reason,
                'sqs_logged': True,
                'db_updated': True,
                'presigned_url': presigned_url,
                's3_bucket_raw': event.get('s3_bucket_raw'),
                's3_bucket_results': event.get('s3_bucket_results')
            }
        else:
            logger.error(
                f"Partial failure in extraction processing for document {document_id}. "
                f"SQS: {sqs_success}, DB: {db_success}"
            )
            return {
                'document_id': document_id,
                'status': status_str,
                'extracted_fields': extracted_fields,
                'missing_fields': missing_fields,
                'extraction_summary': extraction_reason,
                'sqs_logged': sqs_success,
                'db_updated': db_success,
                'error': 'Partial failure in logging/database update',
                'presigned_url': presigned_url,
                's3_bucket_raw': event.get('s3_bucket_raw'),
                's3_bucket_results': event.get('s3_bucket_results')
            }

    except KeyError as e:
        logger.error(f"Missing required field in event: {str(e)}", exc_info=True)
        return {
            'document_id': event.get('document_id', 'unknown'),
            'status': 'error',
            'error': f'Missing required field: {str(e)}',
            'sqs_logged': False,
            'db_updated': False
        }

    except Exception as e:
        logger.error(f"Error processing extraction: {str(e)}", exc_info=True)
        return {
            'document_id': event.get('document_id', 'unknown'),
            'status': 'error',
            'error': str(e),
            'sqs_logged': False,
            'db_updated': False
        }
