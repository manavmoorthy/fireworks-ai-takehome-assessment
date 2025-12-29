"""
Lambda function for document classification using Fireworks AI.

Triggered by: Step Functions state machine
Input: Step Functions payload with document_id and presigned_url
Output: Updates documents table with doc_type and returns classification result
"""

import json
import logging
import os
from enum import Enum
from typing import Optional
import sys

from pydantic import BaseModel, Field
from sqlalchemy import create_engine, Column, String, DateTime, Enum as SQLEnum
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from fireworks.client import Fireworks

# Configure logging
logging.basicConfig(
    level=logging.INFO, 
    stream=sys.stdout, 
    force=True, 
    format="%(asctime)s %(levelname)s %(name)s - %(message)s"
)
logger = logging.getLogger(__name__)

# Environment variables
DATABASE_URL = os.environ['DATABASE_URL']
FIREWORKS_API_KEY = os.environ['FIREWORKS_API_KEY']
FIREWORKS_MODEL = os.environ.get('FIREWORKS_MODEL', 'accounts/fireworks/models/llama4-maverick-instruct-basic')

# Database setup
Base = declarative_base()
engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Fireworks client
client = Fireworks(api_key=FIREWORKS_API_KEY)


# Enums matching backend
class DocumentClass(str, Enum):
    """Document classification enum - matches backend exactly."""
    PASSPORT = "PASSPORT"
    DRIVER_LICENSE = "DRIVER_LICENSE"
    UNIDENTIFIED = "UNIDENTIFIED"


class DocumentStatus(str, Enum):
    """Document processing status enum."""
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


# Pydantic models
class DocClassification(BaseModel):
    """Pydantic model for document classification response."""
    doc_class: DocumentClass
    reason: str = Field(
        ...,
        description=(
            "Human-readable explanation describing why the document was "
            "classified into the given document class. This should summarize "
            "the key visual, textual, or structural signals that informed the "
            "classification decision."
        )
    )


# SQLAlchemy model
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


# JSON schema for Fireworks AI
JSON_SCHEMA_WRAPPER = {
    "name": "DocClassification",
    "schema": DocClassification.model_json_schema()
}


def classify_document_image_url(image_url: str) -> DocClassification:
    """
    Classify document using Fireworks AI vision model.

    Args:
        image_url: Presigned URL to the document image

    Returns:
        DocClassification with doc_class and reason
    """
    logger.info(f"Classifying document from URL: {image_url[:50]}...")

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
                "content": (
                    "You are a document classifier. Classify the document image into one of these categories:\n"
                    "- PASSPORT: Government-issued passport document (look for passport booklet, MRZ at bottom, country name)\n"
                    "- DRIVER_LICENSE: Driver's license or ID card (look for 'Driver License' text, state/country seal)\n"
                    "- UNIDENTIFIED: Any other document type\n\n"
                    "Provide a reason mentioning visual cues but do not include sensitive personal numbers or PII."
                ),
            },
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "Classify this document into PASSPORT, DRIVER_LICENSE, or UNIDENTIFIED."},
                    {"type": "image_url", "image_url": {"url": image_url}},
                ],
            },
        ],
    )

    data = json.loads(resp.choices[0].message.content)
    return DocClassification.model_validate(data)


def update_document_type(document_id: str, doc_type: DocumentClass) -> bool:
    """
    Update document type and updated_at in database.

    Args:
        document_id: UUID of the document
        doc_type: Classified document type

    Returns:
        True if successful, False otherwise
    """
    db = SessionLocal()
    try:
        from datetime import datetime

        document = db.query(Document).filter(Document.document_id == document_id).first()

        if not document:
            logger.error(f"Document {document_id} not found in database")
            return False

        # Update both doc_type and updated_at
        document.doc_type = doc_type.value
        document.updated_at = datetime.utcnow()
        db.commit()

        logger.info(f"Updated document {document_id} with type: {doc_type.value}")
        return True

    except Exception as e:
        db.rollback()
        logger.error(f"Failed to update document {document_id}: {str(e)}", exc_info=True)
        return False

    finally:
        db.close()


def lambda_handler(event, context):
    """
    Lambda handler triggered by Step Functions.

    Event structure (from Step Functions input):
    {
        "document_id": "uuid-string",
        "presigned_url": "https://s3.amazonaws.com/...",
        "s3_bucket_raw": "fireworks-ai-kyc-poc-raw",
        "s3_bucket_results": "fireworks-ai-kyc-poc-results"
    }

    Returns:
    {
        "document_id": "uuid-string",
        "status": "success" | "failed",
        "doc_type": "PASSPORT" | "DRIVER_LICENSE" | "UNIDENTIFIED",
        "reason": "classification reason",
        "presigned_url": "https://...",
        "s3_bucket_raw": "...",
        "s3_bucket_results": "..."
    }
    """
    logger.info(f"Received Step Functions event: {json.dumps(event)}")

    try:
        # Extract document_id and presigned_url from event
        document_id = event['document_id']
        presigned_url = event['presigned_url']

        logger.info(f"Processing document {document_id}")

        # Classify document
        classification = classify_document_image_url(presigned_url)
        logger.info(
            f"Classification for {document_id}: {classification.doc_class.value} "
            f"(reason: {classification.reason})"
        )

        # Update database
        success = update_document_type(document_id, classification.doc_class)

        if success:
            logger.info(f"Successfully processed document {document_id}")

            # Return result with all input fields plus classification
            return {
                'document_id': document_id,
                'status': 'success',
                'doc_type': classification.doc_class.value,
                'reason': classification.reason,
                'presigned_url': presigned_url,
                's3_bucket_raw': event.get('s3_bucket_raw'),
                's3_bucket_results': event.get('s3_bucket_results')
            }
        else:
            logger.error(f"Failed to update database for document {document_id}")
            return {
                'document_id': document_id,
                'status': 'failed',
                'error': 'Failed to update database',
                'presigned_url': presigned_url,
                's3_bucket_raw': event.get('s3_bucket_raw'),
                's3_bucket_results': event.get('s3_bucket_results')
            }

    except KeyError as e:
        logger.error(f"Missing required field in event: {str(e)}", exc_info=True)
        return {
            'document_id': event.get('document_id', 'unknown'),
            'status': 'error',
            'error': f'Missing required field: {str(e)}'
        }

    except Exception as e:
        logger.error(f"Error processing document: {str(e)}", exc_info=True)
        return {
            'document_id': event.get('document_id', 'unknown'),
            'status': 'error',
            'error': str(e)
        }
