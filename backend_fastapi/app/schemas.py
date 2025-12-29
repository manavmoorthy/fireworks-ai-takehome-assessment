"""Pydantic schemas for request/response validation."""

from pydantic import BaseModel, Field, field_validator
from typing import Optional
from datetime import datetime
from uuid import UUID


# Request Models
class DocumentUploadRequest(BaseModel):
    """Request model for document upload."""
    file: str = Field(..., description="Base64 encoded file content")
    content_type: str = Field(
        ...,
        description="MIME type of the file",
        pattern="^(image/jpeg|image/jpg|image/png|application/pdf)$"
    )

    @field_validator('file')
    @classmethod
    def validate_file_not_empty(cls, v: str) -> str:
        if not v or len(v) == 0:
            raise ValueError("File content cannot be empty")
        return v

    class Config:
        json_schema_extra = {
            "example": {
                "file": "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAY...",
                "content_type": "image/png"
            }
        }


# Response Models
class ExtractionData(BaseModel):
    """Extraction data model."""
    extraction_id: UUID
    key: str
    value: Optional[str]
    extracted_at: datetime

    class Config:
        from_attributes = True
        json_schema_extra = {
            "example": {
                "extraction_id": "550e8400-e29b-41d4-a716-446655440000",
                "key": "name",
                "value": "John Doe",
                "extracted_at": "2024-01-15T10:30:45.000Z"
            }
        }


class DocumentUploadResponse(BaseModel):
    """Response model for document upload."""
    document_id: UUID
    status: str
    message: str
    presigned_url: str

    class Config:
        json_schema_extra = {
            "example": {
                "document_id": "550e8400-e29b-41d4-a716-446655440000",
                "status": "PROCESSING",
                "message": "Document uploaded successfully and processing has been initiated",
                "presigned_url": "https://s3.amazonaws.com/presigned-url..."
            }
        }


class DocumentSummary(BaseModel):
    """Summary model for document listing."""
    document_id: UUID
    status: str  # PROCESSING, COMPLETED, PARTIAL, FAILED
    doc_type: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True
        json_schema_extra = {
            "example": {
                "document_id": "550e8400-e29b-41d4-a716-446655440000",
                "status": "COMPLETED",
                "doc_type": "PASSPORT",
                "created_at": "2024-01-15T10:30:00.000Z",
                "updated_at": "2024-01-15T10:30:45.000Z"
            }
        }


class DocumentListResponse(BaseModel):
    """Response model for document listing."""
    documents: list[DocumentSummary]
    total: int
    limit: int
    offset: int

    class Config:
        json_schema_extra = {
            "example": {
                "documents": [],
                "total": 100,
                "limit": 20,
                "offset": 0
            }
        }


class DocumentDetailResponse(BaseModel):
    """Response model for document details."""
    document_id: UUID
    status: str  # PROCESSING, COMPLETED, PARTIAL, FAILED
    doc_type: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    s3_document_uri: str
    s3_results_uri: Optional[str] = None
    document_url: str
    results_url: Optional[str] = None
    extractions: list[ExtractionData]

    class Config:
        from_attributes = True
        json_schema_extra = {
            "example": {
                "document_id": "550e8400-e29b-41d4-a716-446655440000",
                "status": "COMPLETED",
                "doc_type": "PASSPORT",
                "created_at": "2024-01-15T10:30:00.000Z",
                "updated_at": "2024-01-15T10:30:45.000Z",
                "s3_document_uri": "s3://bucket/documents/doc-id",
                "s3_results_uri": "s3://bucket/results/doc-id.json",
                "document_url": "https://s3.amazonaws.com/presigned-url...",
                "results_url": "https://s3.amazonaws.com/presigned-url...",
                "extractions": [
                    {
                        "extraction_id": "...",
                        "key": "name",
                        "value": "John Doe",
                        "extracted_at": "2024-01-15T10:30:45.000Z"
                    }
                ]
            }
        }


class DocumentDeleteResponse(BaseModel):
    """Response model for document deletion."""
    document_id: UUID
    message: str
    deleted_extractions: int

    class Config:
        json_schema_extra = {
            "example": {
                "document_id": "550e8400-e29b-41d4-a716-446655440000",
                "message": "Document deleted successfully",
                "deleted_extractions": 4
            }
        }


class ExportResponse(BaseModel):
    """Response model for CSV export."""
    message: str
    export_url: str
    expires_in: int

    class Config:
        json_schema_extra = {
            "example": {
                "message": "CSV export generated successfully",
                "export_url": "https://s3.amazonaws.com/presigned-url...",
                "expires_in": 3600
            }
        }
