"""Application configuration using Pydantic Settings."""

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings with environment variable support."""

    # AWS Configuration
    aws_region: str = "us-east-1"
    s3_bucket_raw: str = "fireworks-ai-kyc-poc-raw"
    s3_bucket_results: str = "fireworks-ai-kyc-poc-results"
    sqs_queue_url: str = "https://sqs.us-east-1.amazonaws.com/251928525257/fireworks-ai-kyc-jobs"

    # Database Configuration
    database_url: str = "postgresql://postgres:fireworks-ai-1402@fireworks-ai-kyc-poc.c23ikkockl9l.us-east-1.rds.amazonaws.com:5432/kyc"

    # Application Configuration
    environment: str = "development"
    api_title: str = "KYC Document Processing API"
    api_version: str = "1.0.0"
    api_description: str = "API for KYC document upload, processing, and management with RDS"

    # Document Configuration
    max_file_size_mb: int = 10
    allowed_content_types: list[str] = [
        "image/jpeg",
        "image/jpg",
        "image/png"
    ]

    # Pagination
    default_page_size: int = 20
    max_page_size: int = 100

    # S3 Presigned URL
    presigned_url_expiration: int = 300  # 5 min

    class Config:
        env_file = ".env"
        case_sensitive = False


# Global settings instance
settings = Settings()
