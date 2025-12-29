"""SQLAlchemy database models."""

from sqlalchemy import Column, String, DateTime, Enum, ForeignKey, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
import uuid
import enum

from app.database import Base


class DocumentStatus(str, enum.Enum):
    """Document processing status enum."""
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"


class DocumentType(str, enum.Enum):
    """Document type enum."""
    PASSPORT = "PASSPORT"
    DRIVER_LICENSE = "DRIVER_LICENSE"
    UNIDENTIFIED = "UNIDENTIFIED"


class Document(Base):
    """Documents table model."""
    __tablename__ = "documents"

    document_id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        index=True
    )
    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True
    )
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False
    )
    status = Column(
        Enum(DocumentStatus),
        nullable=False,
        default=DocumentStatus.PROCESSING,
        index=True
    )
    doc_type = Column(
        Enum(DocumentType),
        nullable=True,
        index=True
    )
    s3_document_uri = Column(String, nullable=False)
    s3_results_uri = Column(String, nullable=True)

    # Relationship to extractions
    extractions = relationship(
        "Extraction",
        back_populates="document",
        cascade="all, delete-orphan"
    )

    def __repr__(self):
        return f"<Document(id={self.document_id}, status={self.status})>"


class Extraction(Base):
    """Extractions table model."""
    __tablename__ = "extractions"

    extraction_id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        index=True
    )
    document_id = Column(
        UUID(as_uuid=True),
        ForeignKey("documents.document_id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    key = Column(String, nullable=False, index=True)
    value = Column(Text, nullable=True)
    extracted_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )

    # Relationship to document
    document = relationship("Document", back_populates="extractions")

    def __repr__(self):
        return f"<Extraction(id={self.extraction_id}, key={self.key})>"
