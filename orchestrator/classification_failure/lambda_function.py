"""
Lambda function to handle classification failures (UNIDENTIFIED documents).

Triggered by: Step Functions state machine when doc_type is UNIDENTIFIED
Input: Step Functions payload with document_id, doc_type, reason, etc.
Output: Logs failure to SQS and updates document status to FAILED
"""

import json
import logging
import os
from datetime import datetime
from enum import Enum
from typing import Any, Dict

import boto3
from sqlalchemy import create_engine, Column, String, DateTime, Enum as SQLEnum
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker

# Configure logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Environment variables
DATABASE_URL = os.environ['DATABASE_URL']
EXECUTION_ARN = os.environ.get('EXECUTION_ARN', 'unknown')
ENVIRONMENT = os.environ.get('ENVIRONMENT', 'production')
FIREWORKS_MODEL = os.environ.get('FIREWORKS_MODEL', 'accounts/fireworks/models/llama4-maverick-instruct-basic')
AWS_REGION = os.environ.get('AWS_REGION', 'us-east-1')
SQS_QUEUE_URL = os.environ['SQS_QUEUE_URL']  # fireworks-ai-kyc-eslogs

# Database setup
Base = declarative_base()
engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# AWS clients
sqs_client = boto3.client('sqs')


# Enums matching backend
class DocumentStatus(str, Enum):
    """Document processing status enum."""
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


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


def send_failure_log_to_sqs(
    document_id: str,
    execution_arn: str,
    doctype_reason: str
) -> bool:
    """
    Send failure log message to SQS queue (fireworks-ai-kyc-eslogs).

    Args:
        document_id: UUID of the document
        execution_arn: Step Functions execution ARN
        doctype_reason: Reason from classification step

    Returns:
        True if successful, False otherwise
    """
    try:
        message_body = {
            "document_id": document_id,
            "execution_arn": execution_arn,
            "status": "FAILURE",
            "failure_type": "CLASSIFICATION_FAILURE",
            "env": ENVIRONMENT,
            "doctype_reason": doctype_reason,
            "extraction_reason": "",  # Empty for classification failures
            "fireworks_model": FIREWORKS_MODEL,
            "region": AWS_REGION,
            "timestamp": datetime.utcnow().isoformat()
        }

        response = sqs_client.send_message(
            QueueUrl=SQS_QUEUE_URL,
            MessageBody=json.dumps(message_body)
        )

        logger.info(
            f"Sent failure log to SQS for document {document_id}. "
            f"Message ID: {response['MessageId']}"
        )
        return True

    except Exception as e:
        logger.error(
            f"Failed to send failure log to SQS for document {document_id}: {str(e)}",
            exc_info=True
        )
        return False


def update_document_status_failed(document_id: str) -> bool:
    """
    Update document status to FAILED and set updated_at in database.

    Args:
        document_id: UUID of the document

    Returns:
        True if successful, False otherwise
    """
    db = SessionLocal()
    try:
        document = db.query(Document).filter(Document.document_id == document_id).first()

        if not document:
            logger.error(f"Document {document_id} not found in database")
            return False

        # Update status to FAILED and updated_at
        document.status = DocumentStatus.FAILED.value
        document.updated_at = datetime.utcnow()
        db.commit()

        logger.info(f"Updated document {document_id} status to FAILED")
        return True

    except Exception as e:
        db.rollback()
        logger.error(
            f"Failed to update document {document_id} status: {str(e)}",
            exc_info=True
        )
        return False

    finally:
        db.close()


def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """
    Lambda handler triggered by Step Functions when classification fails.

    Event structure (from Step Functions input):
    {
        "document_id": "uuid-string",
        "status": "success",
        "doc_type": "UNIDENTIFIED",
        "reason": "classification reason from Fireworks AI",
        "presigned_url": "https://...",
        "s3_bucket_raw": "...",
        "s3_bucket_results": "..."
    }

    Returns:
    {
        "document_id": "uuid-string",
        "status": "failed",
        "failure_type": "CLASSIFICATION_FAILURE",
        "sqs_logged": true/false,
        "db_updated": true/false
    }
    """
    logger.info(f"Received classification failure event: {json.dumps(event)}")

    try:
        # Extract required fields
        document_id = event['document_id']
        doctype_reason = event.get('reason', 'No reason provided')

        # Get execution ARN from context if available, otherwise use env var
        execution_arn = EXECUTION_ARN
        if hasattr(context, 'invoked_function_arn'):
            # Try to extract from context, but fall back to env var
            execution_arn = getattr(context, 'execution_arn', EXECUTION_ARN)

        logger.info(
            f"Processing classification failure for document {document_id}. "
            f"Reason: {doctype_reason}"
        )

        # 1. Send failure log to SQS
        sqs_success = send_failure_log_to_sqs(
            document_id=document_id,
            execution_arn=execution_arn,
            doctype_reason=doctype_reason
        )

        # 2. Update document status to FAILED
        db_success = update_document_status_failed(document_id)

        if sqs_success and db_success:
            logger.info(
                f"Successfully handled classification failure for document {document_id}"
            )
            return {
                'document_id': document_id,
                'status': 'failed',
                'failure_type': 'CLASSIFICATION_FAILURE',
                'sqs_logged': True,
                'db_updated': True,
                'presigned_url': event.get('presigned_url'),
                's3_bucket_raw': event.get('s3_bucket_raw'),
                's3_bucket_results': event.get('s3_bucket_results')
            }
        else:
            logger.error(
                f"Partial failure handling classification failure for document {document_id}. "
                f"SQS: {sqs_success}, DB: {db_success}"
            )
            return {
                'document_id': document_id,
                'status': 'failed',
                'failure_type': 'CLASSIFICATION_FAILURE',
                'sqs_logged': sqs_success,
                'db_updated': db_success,
                'error': 'Partial failure in handling classification failure',
                'presigned_url': event.get('presigned_url'),
                's3_bucket_raw': event.get('s3_bucket_raw'),
                's3_bucket_results': event.get('s3_bucket_results')
            }

    except KeyError as e:
        logger.error(f"Missing required field in event: {str(e)}", exc_info=True)
        return {
            'document_id': event.get('document_id', 'unknown'),
            'status': 'error',
            'failure_type': 'CLASSIFICATION_FAILURE',
            'error': f'Missing required field: {str(e)}',
            'sqs_logged': False,
            'db_updated': False
        }

    except Exception as e:
        logger.error(f"Error handling classification failure: {str(e)}", exc_info=True)
        return {
            'document_id': event.get('document_id', 'unknown'),
            'status': 'error',
            'failure_type': 'CLASSIFICATION_FAILURE',
            'error': str(e),
            'sqs_logged': False,
            'db_updated': False
        }
