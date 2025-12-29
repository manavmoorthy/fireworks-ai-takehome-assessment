"""S3 service for document and results storage."""

import boto3
import logging
from typing import Optional
from botocore.exceptions import ClientError
from app.config import settings

logger = logging.getLogger(__name__)

s3_client = boto3.client('s3', region_name=settings.aws_region)


class S3Service:
    """Service for S3 operations."""

    @staticmethod
    def upload_document(document_id: str, file_content: bytes, content_type: str) -> Optional[str]:
        """
        Upload a document to S3 raw bucket with proper file extension.

        Returns:
            S3 URI of the uploaded document or None if upload failed
        """
        try:
            # Map content type to file extension
            extension_map = {
                'image/jpeg': '.jpg',
                'image/jpg': '.jpg',
                'image/png': '.png',
                'application/pdf': '.pdf'
            }
            extension = extension_map.get(content_type, '')

            s3_key = f"documents/{document_id}{extension}"

            s3_client.put_object(
                Bucket=settings.s3_bucket_raw,
                Key=s3_key,
                Body=file_content,
                ContentType=content_type,
                ServerSideEncryption='AES256'
            )

            s3_uri = f"s3://{settings.s3_bucket_raw}/{s3_key}"
            logger.info(f"Document uploaded successfully: {s3_uri}")
            return s3_uri

        except ClientError as e:
            logger.error(f"Failed to upload document {document_id}: {str(e)}")
            return None

    @staticmethod
    def generate_presigned_url(
        s3_uri: str,
        expiration: int = None,
        bucket_override: Optional[str] = None
    ) -> Optional[str]:
        """
        Generate a time-limited presigned URL for accessing a document.

        Args:
            s3_uri: S3 URI (s3://bucket/key)
            expiration: URL expiration time in seconds
            bucket_override: Override bucket from URI
        """
        if expiration is None:
            expiration = settings.presigned_url_expiration

        try:
            if not s3_uri.startswith('s3://'):
                logger.error(f"Invalid S3 URI format: {s3_uri}")
                return None

            parts = s3_uri.replace('s3://', '').split('/', 1)
            if len(parts) != 2:
                logger.error(f"Invalid S3 URI structure: {s3_uri}")
                return None

            bucket, key = parts
            if bucket_override:
                bucket = bucket_override

            url = s3_client.generate_presigned_url(
                'get_object',
                Params={'Bucket': bucket, 'Key': key},
                ExpiresIn=expiration
            )

            return url

        except ClientError as e:
            logger.error(f"Failed to generate presigned URL for {s3_uri}: {str(e)}")
            return None

    @staticmethod
    def upload_csv_export(csv_content: str, filename: str) -> Optional[str]:
        """
        Upload CSV export to results bucket.

        Args:
            csv_content: CSV content as string
            filename: Filename for the CSV

        Returns:
            S3 URI of uploaded CSV or None if upload failed
        """
        try:
            s3_key = f"exports/{filename}"

            s3_client.put_object(
                Bucket=settings.s3_bucket_results,
                Key=s3_key,
                Body=csv_content.encode('utf-8'),
                ContentType='text/csv',
                ServerSideEncryption='AES256'
            )

            s3_uri = f"s3://{settings.s3_bucket_results}/{s3_key}"
            logger.info(f"CSV export uploaded successfully: {s3_uri}")
            return s3_uri

        except ClientError as e:
            logger.error(f"Failed to upload CSV export {filename}: {str(e)}")
            return None

    @staticmethod
    def delete_document(s3_uri: str) -> bool:
        """Delete a document from S3."""
        try:
            if not s3_uri.startswith('s3://'):
                logger.error(f"Invalid S3 URI format: {s3_uri}")
                return False

            parts = s3_uri.replace('s3://', '').split('/', 1)
            if len(parts) != 2:
                logger.error(f"Invalid S3 URI structure: {s3_uri}")
                return False

            bucket, key = parts

            s3_client.delete_object(Bucket=bucket, Key=key)
            logger.info(f"Document deleted successfully: {s3_uri}")
            return True

        except ClientError as e:
            logger.error(f"Failed to delete document {s3_uri}: {str(e)}")
            return False
