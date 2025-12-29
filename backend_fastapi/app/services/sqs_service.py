"""AWS SQS service for job queue management."""

import boto3
import json
import logging
from typing import Optional
from botocore.exceptions import ClientError
from app.config import settings

logger = logging.getLogger(__name__)

sqs_client = boto3.client('sqs', region_name=settings.aws_region)


class SQSService:
    """Service for AWS SQS operations."""

    @staticmethod
    def send_processing_job(document_id: str, presigned_url: str) -> bool:
        """
        Send document processing job to SQS queue.

        Args:
            document_id: UUID of the document
            presigned_url: Presigned URL for accessing the document

        Returns:
            True if message sent successfully, False otherwise
        """
        if not settings.sqs_queue_url:
            logger.warning("SQS queue URL not configured, skipping job submission")
            return False

        try:
            message_body = {
                "document_id": str(document_id),
                "presigned_url": presigned_url,
                "s3_bucket_raw": settings.s3_bucket_raw,
                "s3_bucket_results": settings.s3_bucket_results
            }

            response = sqs_client.send_message(
                QueueUrl=settings.sqs_queue_url,
                MessageBody=json.dumps(message_body)
            )

            logger.info(
                f"Processing job sent to SQS for document {document_id}: "
                f"MessageId={response['MessageId']}"
            )
            return True

        except ClientError as e:
            logger.error(
                f"Failed to send SQS message for {document_id}: {str(e)}"
            )
            return False
