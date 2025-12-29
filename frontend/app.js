// Configuration
const API_BASE_URL = 'https://wx2kmd9l45.execute-api.us-east-1.amazonaws.com';

// State
let currentPage = 1;
let currentDocumentId = null;
let allDocuments = [];

// DOM Elements
const listPage = document.getElementById('listPage');
const detailPage = document.getElementById('detailPage');
const uploadModal = document.getElementById('uploadModal');
const uploadBtn = document.getElementById('uploadBtn');
const exportBtn = document.getElementById('exportBtn');
const backBtn = document.getElementById('backBtn');
const refreshBtn = document.getElementById('refreshBtn');
const prevPageBtn = document.getElementById('prevPage');
const nextPageBtn = document.getElementById('nextPage');
const statusFilter = document.getElementById('statusFilter');
const documentsList = document.getElementById('documentsList');
const documentDetail = document.getElementById('documentDetail');
const uploadForm = document.getElementById('uploadForm');
const fileInput = document.getElementById('fileInput');
const filePreview = document.getElementById('filePreview');
const cancelUpload = document.getElementById('cancelUpload');
const pageInfo = document.getElementById('pageInfo');

// Initialize
document.addEventListener('DOMContentLoaded', () => {
    loadDocuments();
    setupEventListeners();
});

// Event Listeners
function setupEventListeners() {
    uploadBtn.addEventListener('click', () => openModal());
    exportBtn.addEventListener('click', () => exportDocuments());
    backBtn.addEventListener('click', () => showListPage());
    refreshBtn.addEventListener('click', () => loadDocuments());
    prevPageBtn.addEventListener('click', () => changePage(-1));
    nextPageBtn.addEventListener('click', () => changePage(1));

    statusFilter.addEventListener('change', filterDocuments);

    uploadForm.addEventListener('submit', handleUpload);
    cancelUpload.addEventListener('click', closeModal);

    fileInput.addEventListener('change', previewFile);

    document.querySelector('.close').addEventListener('click', closeModal);

    window.addEventListener('click', (e) => {
        if (e.target === uploadModal) closeModal();
    });
}

// API Functions
async function apiRequest(endpoint, options = {}) {
    try {
        const response = await fetch(`${API_BASE_URL}${endpoint}`, {
            ...options,
            headers: {
                'Content-Type': 'application/json',
                ...options.headers,
            },
        });

        if (!response.ok) {
            throw new Error(`HTTP error! status: ${response.status}`);
        }

        return await response.json();
    } catch (error) {
        console.error('API request failed:', error);
        throw error;
    }
}

async function loadDocuments() {
    try {
        documentsList.innerHTML = '<tr><td colspan="6" class="loading">Loading documents...</td></tr>';

        const params = new URLSearchParams({
            page: currentPage,
            limit: 20
        });

        const data = await apiRequest(`/docs?${params}`);
        allDocuments = data.documents || [];

        renderDocuments(allDocuments);
        updatePagination(data.pagination);
    } catch (error) {
        documentsList.innerHTML = `<tr><td colspan="6" class="error">Failed to load documents: ${error.message}</td></tr>`;
    }
}

async function loadDocumentDetail(docId) {
    try {
        documentDetail.innerHTML = '<div class="loading">Loading document details...</div>';

        const data = await apiRequest(`/docs/${docId}`);
        currentDocumentId = docId;

        renderDocumentDetail(data);
    } catch (error) {
        documentDetail.innerHTML = `<div class="error">Failed to load document: ${error.message}</div>`;
    }
}

async function handleUpload(e) {
    e.preventDefault();

    const file = fileInput.files[0];
    if (!file) {
        alert('Please select a file');
        return;
    }

    // Validate file type
    if (!file.type.startsWith('image/')) {
        alert('Please select an image file (JPEG, PNG)');
        return;
    }

    try {
        const uploadButton = uploadForm.querySelector('button[type="submit"]');
        uploadButton.disabled = true;
        uploadButton.textContent = 'Uploading...';

        // Convert file to base64
        const base64File = await fileToBase64(file);

        // Send as JSON with base64 encoded file
        const response = await fetch(`${API_BASE_URL}/docs`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
            },
            body: JSON.stringify({
                file: base64File,
                content_type: file.type
            }),
        });

        if (!response.ok) {
            const errorData = await response.json();
            throw new Error(errorData.detail || `Upload failed: ${response.status}`);
        }

        const data = await response.json();

        closeModal();
        showSuccess('Document uploaded successfully! Processing started.');
        loadDocuments();
    } catch (error) {
        alert(`Upload failed: ${error.message}`);
    } finally {
        const uploadButton = uploadForm.querySelector('button[type="submit"]');
        uploadButton.disabled = false;
        uploadButton.textContent = 'Upload';
    }
}

// Helper function to convert file to base64
function fileToBase64(file) {
    return new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => {
            // Remove the data:image/png;base64, prefix
            const base64 = reader.result.split(',')[1];
            resolve(base64);
        };
        reader.onerror = reject;
        reader.readAsDataURL(file);
    });
}

async function deleteDocument(docId, event) {
    if (event) {
        event.stopPropagation();
    }

    if (!confirm('Are you sure you want to delete this document?')) {
        return;
    }

    try {
        await apiRequest(`/docs/${docId}`, { method: 'DELETE' });

        showSuccess('Document deleted successfully!');
        loadDocuments();
    } catch (error) {
        alert(`Delete failed: ${error.message}`);
    }
}

async function exportDocuments() {
    try {
        exportBtn.disabled = true;
        exportBtn.textContent = 'Exporting...';

        const response = await fetch(`${API_BASE_URL}/export`, {
            method: 'GET',
            headers: {
                'Content-Type': 'application/json',
            },
        });

        if (!response.ok) {
            throw new Error(`Export failed: ${response.status}`);
        }

        const data = await response.json();

        if (data.export_url) {
            // Create a temporary link and click it to download
            const link = document.createElement('a');
            link.href = data.export_url;
            link.download = 'documents_export.csv';
            link.target = '_blank';
            document.body.appendChild(link);
            link.click();
            document.body.removeChild(link);

            showSuccess('Export ready! Download started.');
        } else {
            throw new Error('No download URL received');
        }
    } catch (error) {
        console.error('Export error:', error);
        alert(`Export failed: ${error.message}`);
    } finally {
        exportBtn.disabled = false;
        exportBtn.textContent = 'Export CSV';
    }
}

// Render Functions
function renderDocuments(documents) {
    if (!documents || documents.length === 0) {
        documentsList.innerHTML = '<tr><td colspan="6" class="loading">No documents found</td></tr>';
        return;
    }

    documentsList.innerHTML = documents.map(doc => `
        <tr>
            <td class="doc-id-cell">
                <a href="#" class="view-link" onclick="viewDocument('${doc.document_id}'); return false;">
                    ${doc.document_id}
                </a>
            </td>
            <td>${formatDocType(doc.doc_type)}</td>
            <td><span class="status-badge status-${doc.status.toLowerCase()}">${doc.status}</span></td>
            <td>${formatDate(doc.created_at)}</td>
            <td>${formatDate(doc.updated_at)}</td>
            <td>
                <div class="action-icons">
                    <button class="btn btn-small btn-primary" onclick="viewDocument('${doc.document_id}')">View</button>
                    <svg class="delete-icon" onclick="deleteDocument('${doc.document_id}', event)" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" title="Delete document">
                        <path d="M3 6h18M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2M10 11v6M14 11v6"/>
                    </svg>
                </div>
            </td>
        </tr>
    `).join('');
}

function renderDocumentDetail(doc) {
    const extractionsHtml = doc.extractions && doc.extractions.length > 0
        ? `
            <table class="extraction-table">
                <thead>
                    <tr>
                        <th>Field</th>
                        <th>Value</th>
                    </tr>
                </thead>
                <tbody>
                    ${doc.extractions.map(ext => `
                        <tr>
                            <td><strong>${formatFieldName(ext.key)}</strong></td>
                            <td>${ext.value || 'N/A'}</td>
                        </tr>
                    `).join('')}
                </tbody>
            </table>
        `
        : '<p style="color: #7f8c8d; text-align: center; padding: 20px;">No extractions available yet. Document may still be processing.</p>';

    const documentPreviewHtml = doc.document_url
        ? `
            <div class="document-preview">
                <h3>Document Image</h3>
                <img src="${doc.document_url}" alt="Document" onerror="this.parentElement.innerHTML='<p style=\'color: #7f8c8d; text-align: center; padding: 20px;\'>Preview not available</p>';">
            </div>
        `
        : `
            <div class="document-preview">
                <h3>Document Image</h3>
                <p style="color: #7f8c8d; text-align: center; padding: 40px;">Preview not available</p>
            </div>
        `;

    const extractionsContainerHtml = `
        <div class="extractions-container">
            <h3>Extracted Information</h3>
            ${extractionsHtml}
        </div>
    `;

    documentDetail.innerHTML = `
        <div class="detail-section">
            <h2>Document Information</h2>
            <div class="detail-grid">
                <div class="detail-item">
                    <label>Document ID</label>
                    <value>${doc.document_id}</value>
                </div>
                <div class="detail-item">
                    <label>Status</label>
                    <value><span class="status-badge status-${doc.status.toLowerCase()}">${doc.status}</span></value>
                </div>
                <div class="detail-item">
                    <label>Document Type</label>
                    <value>${formatDocType(doc.doc_type)}</value>
                </div>
                <div class="detail-item">
                    <label>Created At</label>
                    <value>${formatDate(doc.created_at)}</value>
                </div>
                <div class="detail-item">
                    <label>Updated At</label>
                    <value>${formatDate(doc.updated_at)}</value>
                </div>
            </div>
        </div>

        <div class="detail-section">
            <h2>Document Details</h2>
            <div class="preview-and-extractions">
                ${documentPreviewHtml}
                ${extractionsContainerHtml}
            </div>
        </div>
    `;
}

// Helper to format field names nicely
function formatFieldName(fieldName) {
    return fieldName
        .split('_')
        .map(word => word.charAt(0).toUpperCase() + word.slice(1))
        .join(' ');
}

// Helper to format document type for display
function formatDocType(docType) {
    if (!docType) return 'N/A';
    // Replace underscores with spaces for display
    return docType.replace(/_/g, ' ');
}

// Helper Functions
function formatDate(dateString) {
    if (!dateString) return 'N/A';
    const date = new Date(dateString);
    return date.toLocaleString();
}

function filterDocuments() {
    const statusValue = statusFilter.value;

    let filtered = allDocuments;

    if (statusValue) {
        filtered = filtered.filter(doc => doc.status === statusValue);
    }

    renderDocuments(filtered);
}

function updatePagination(pagination) {
    if (!pagination) return;

    pageInfo.textContent = `Page ${pagination.page} of ${pagination.total_pages}`;
    prevPageBtn.disabled = pagination.page === 1;
    nextPageBtn.disabled = pagination.page >= pagination.total_pages;
}

function changePage(delta) {
    currentPage += delta;
    loadDocuments();
}

function viewDocument(docId) {
    showDetailPage();
    loadDocumentDetail(docId);
}

function showListPage() {
    listPage.classList.add('active');
    detailPage.classList.remove('active');
    currentDocumentId = null;
}

function showDetailPage() {
    listPage.classList.remove('active');
    detailPage.classList.add('active');
}

function openModal() {
    uploadModal.classList.add('active');
    fileInput.value = '';
    filePreview.innerHTML = '';
}

function closeModal() {
    uploadModal.classList.remove('active');
}

function previewFile(e) {
    const file = e.target.files[0];
    if (!file) return;

    if (!file.type.startsWith('image/')) {
        alert('Please select an image file');
        fileInput.value = '';
        return;
    }

    const reader = new FileReader();
    reader.onload = (e) => {
        filePreview.innerHTML = `<img src="${e.target.result}" alt="Preview">`;
    };
    reader.readAsDataURL(file);
}

function showSuccess(message) {
    const successDiv = document.createElement('div');
    successDiv.className = 'success';
    successDiv.textContent = message;
    document.querySelector('.container').insertBefore(successDiv, document.querySelector('.container').firstChild);

    setTimeout(() => successDiv.remove(), 3000);
}
