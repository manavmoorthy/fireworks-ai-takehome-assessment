"""FastAPI application for KYC document processing with RDS."""

import base64
import csv
import io
import logging
from datetime import datetime
from typing import Optional
from uuid import UUID
import sys

from fastapi import FastAPI, HTTPException, Query, Depends
from fastapi.middleware.cors import CORSMiddleware
from mangum import Mangum
from sqlalchemy.orm import Session
from sqlalchemy import func, desc


from app.config import settings
from app.database import get_db
from app.db_models import Document, Extraction, DocumentStatus
from app.schemas import (
    DocumentUploadRequest,
    DocumentUploadResponse,
    DocumentListResponse,
    DocumentDetailResponse,
    DocumentDeleteResponse,
    DocumentSummary,
    ExtractionData,
    ExportResponse,
)
from app.services.s3_service import S3Service
from app.services.sqs_service import SQSService

# Configure logging
logging.basicConfig(
    level=logging.INFO, 
    stream=sys.stdout, 
    force=True, 
    format="%(asctime)s %(levelname)s %(name)s - %(message)s"
)
logger = logging.getLogger(__name__)

# Initialize FastAPI app
app = FastAPI(
    title=settings.api_title,
    version=settings.api_version,
    description=settings.api_description,
    docs_url="/apidocs",
    redoc_url="/redoc",
)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize services
s3_service = S3Service()
sqs_service = SQSService()


@app.get("/health")
async def health_check(db: Session = Depends(get_db)):
    """Health check endpoint with database connectivity check."""
    try:
        # Check database connection
        db.execute(func.count(Document.document_id))
        return {"status": "healthy", "database": "connected"}
    except Exception as e:
        logger.error(f"Health check failed: {str(e)}")
        return {"status": "unhealthy", "database": "disconnected"}


@app.post(
    "/docs",
    response_model=DocumentUploadResponse,
    status_code=201,
    summary="Upload Document",
    description="Upload a new document for KYC processing"
)
async def upload_document(
    request: DocumentUploadRequest,
    db: Session = Depends(get_db)
):
    """
    Upload a document and send processing job to SQS.

    Steps:
    1. Decode and validate file
    2. Upload to S3 raw bucket
    3. Create database entry with PROCESSING status
    4. Generate presigned URL
    5. Send job to SQS queue
    """
    try:
        # Decode base64 file content
        try:
            file_content = base64.b64decode(request.file)
        except Exception as e:
            logger.error(f"Failed to decode base64 file: {str(e)}")
            raise HTTPException(status_code=400, detail="Invalid file encoding")

        # Validate file size
        max_size = settings.max_file_size_mb * 1024 * 1024
        if len(file_content) > max_size:
            raise HTTPException(
                status_code=400,
                detail=f"File size exceeds maximum limit of {settings.max_file_size_mb}MB"
            )

        # Create document record
        document = Document(
            status=DocumentStatus.PROCESSING,
            s3_document_uri=""  # Will update after S3 upload
        )
        db.add(document)
        db.flush()  # Get document_id without committing

        document_id = str(document.document_id)

        # Upload to S3
        s3_uri = s3_service.upload_document(document_id, file_content, request.content_type)
        if not s3_uri:
            db.rollback()
            logger.error(f"Failed to upload document {document_id} to S3")
            raise HTTPException(status_code=500, detail="Failed to upload document")

        # Update document with S3 URI
        document.s3_document_uri = s3_uri
        db.commit()
        db.refresh(document)

        # Generate presigned URL for processing
        presigned_url = s3_service.generate_presigned_url(s3_uri)
        if not presigned_url:
            logger.warning(f"Failed to generate presigned URL for {document_id}")
            presigned_url = ""

        # Send processing job to SQS queue
        sqs_sent = sqs_service.send_processing_job(document.document_id, presigned_url)
        if not sqs_sent:
            logger.warning(f"SQS job not sent for {document_id}")

        logger.info(f"Document {document_id} uploaded successfully")

        return DocumentUploadResponse(
            document_id=document.document_id,
            status=document.status.value,
            message="Document uploaded successfully and processing has been initiated",
            presigned_url=presigned_url
        )

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Unexpected error in upload handler: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail="Internal server error")


@app.get(
    "/docs",
    response_model=DocumentListResponse,
    summary="List Documents",
    description="Get paginated list of documents with limit/offset"
)
async def list_documents(
    limit: int = Query(default=20, ge=1, le=100, description="Number of documents to return"),
    offset: int = Query(default=0, ge=0, description="Number of documents to skip"),
    db: Session = Depends(get_db)
):
    """
    Retrieve a paginated list of documents using limit/offset pagination.
    """
    try:
        # Get total count
        total = db.query(func.count(Document.document_id)).scalar()

        # Get paginated documents ordered by created_at descending
        documents = db.query(Document)\
            .order_by(desc(Document.created_at))\
            .limit(limit)\
            .offset(offset)\
            .all()

        # Convert to Pydantic models
        document_summaries = [
            DocumentSummary(
                document_id=doc.document_id,
                status=doc.status.value,
                doc_type=doc.doc_type.value if doc.doc_type else None,
                created_at=doc.created_at,
                updated_at=doc.updated_at
            )
            for doc in documents
        ]

        logger.info(f"Retrieved {len(documents)} documents (offset={offset}, limit={limit})")

        return DocumentListResponse(
            documents=document_summaries,
            total=total,
            limit=limit,
            offset=offset
        )

    except Exception as e:
        logger.error(f"Unexpected error in list handler: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail="Internal server error")


@app.get(
    "/export",
    response_model=ExportResponse,
    summary="Export Documents to CSV",
    description="Generate CSV export of all processed documents with predictions and metadata"
)
async def export_documents(db: Session = Depends(get_db)):
    """
    Export all processed documents to CSV format with extractions as separate columns.
    Returns a presigned URL for downloading the CSV.

    CSV includes:
    - Document metadata (id, status, doc_type, timestamps)
    - Extracted fields as separate columns (name, date_of_birth, id_number, address)
    """
    try:
        # Query all documents with extractions
        documents = db.query(Document).order_by(desc(Document.created_at)).all()

        if not documents:
            raise HTTPException(status_code=404, detail="No documents found to export")

        # Create CSV in memory with extraction fields as separate columns
        output = io.StringIO()
        fieldnames = [
            'document_id',
            'status',
            'doc_type',
            'created_at',
            'updated_at',
            # Extracted fields as separate columns
            'name',
            'date_of_birth',
            'id_number',
            'address'
        ]

        writer = csv.DictWriter(output, fieldnames=fieldnames)
        writer.writeheader()

        # Write each document as a row
        for doc in documents:
            # Create extractions dict from the extraction records
            extractions_dict = {ext.key: ext.value for ext in doc.extractions}

            row = {
                'document_id': str(doc.document_id),
                'status': doc.status.value,
                'doc_type': doc.doc_type.value if doc.doc_type else '',
                'created_at': doc.created_at.isoformat(),
                'updated_at': doc.updated_at.isoformat(),
                # Extract individual fields (empty string if not found)
                'name': extractions_dict.get('name', ''),
                'date_of_birth': extractions_dict.get('date_of_birth', ''),
                'id_number': extractions_dict.get('id_number', ''),
                'address': extractions_dict.get('address', '')
            }

            writer.writerow(row)

        csv_content = output.getvalue()

        # Generate filename with timestamp
        timestamp = datetime.utcnow().strftime('%Y%m%d_%H%M%S')
        filename = f"kyc_export_{timestamp}.csv"

        # Upload to S3 results bucket
        s3_uri = s3_service.upload_csv_export(csv_content, filename)
        if not s3_uri:
            raise HTTPException(status_code=500, detail="Failed to upload CSV export")

        # Generate presigned URL (1 hour expiration for downloads)
        export_url = s3_service.generate_presigned_url(s3_uri, expiration=3600)
        if not export_url:
            raise HTTPException(status_code=500, detail="Failed to generate download URL")

        logger.info(f"Exported {len(documents)} documents to {filename}")

        return ExportResponse(
            message=f"CSV export generated successfully with {len(documents)} documents",
            export_url=export_url,
            expires_in=3600  # 1 hour for download
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Unexpected error in export handler: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail="Internal server error")


@app.get(
    "/docs/{doc_id}",
    response_model=DocumentDetailResponse,
    summary="Get Document Details",
    description="Get detailed information about a specific document with extractions"
)
async def get_document(
    doc_id: UUID,
    db: Session = Depends(get_db)
):
    """
    Retrieve detailed information about a specific document including all extractions.
    """
    try:
        # Query document with extractions
        document = db.query(Document).filter(Document.document_id == doc_id).first()

        if not document:
            raise HTTPException(status_code=404, detail="Document not found")

        # Generate presigned URLs
        document_url = s3_service.generate_presigned_url(document.s3_document_uri) or ""

        results_url = None
        if document.s3_results_uri:
            results_url = s3_service.generate_presigned_url(document.s3_results_uri)

        # Convert extractions to Pydantic models
        extraction_list = [
            ExtractionData(
                extraction_id=ext.extraction_id,
                key=ext.key,
                value=ext.value,
                extracted_at=ext.extracted_at
            )
            for ext in document.extractions
        ]

        logger.info(f"Retrieved document {doc_id} with {len(extraction_list)} extractions")

        return DocumentDetailResponse(
            document_id=document.document_id,
            status=document.status.value,
            doc_type=document.doc_type.value if document.doc_type else None,
            created_at=document.created_at,
            updated_at=document.updated_at,
            s3_document_uri=document.s3_document_uri,
            s3_results_uri=document.s3_results_uri,
            document_url=document_url,
            results_url=results_url,
            extractions=extraction_list
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Unexpected error in get document handler: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail="Internal server error")


@app.delete(
    "/docs/{doc_id}",
    response_model=DocumentDeleteResponse,
    summary="Delete Document",
    description="Delete a document and all associated extractions"
)
async def delete_document(
    doc_id: UUID,
    db: Session = Depends(get_db)
):
    """
    Delete a document and all associated extractions from the database.
    Also attempts to delete from S3.
    """
    try:
        # Query document
        document = db.query(Document).filter(Document.document_id == doc_id).first()

        if not document:
            raise HTTPException(status_code=404, detail="Document not found")

        # Count extractions before deletion
        extraction_count = len(document.extractions)

        # Delete from S3 (best effort)
        if document.s3_document_uri:
            s3_service.delete_document(document.s3_document_uri)

        if document.s3_results_uri:
            s3_service.delete_document(document.s3_results_uri)

        # Delete from database (cascade will delete extractions)
        db.delete(document)
        db.commit()

        logger.info(f"Document {doc_id} deleted with {extraction_count} extractions")

        return DocumentDeleteResponse(
            document_id=doc_id,
            message="Document deleted successfully",
            deleted_extractions=extraction_count
        )

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Unexpected error in delete handler: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail="Internal server error")


handler = Mangum(app, lifespan="off")
