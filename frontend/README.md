# KYC Document Processing Frontend

Simple vanilla HTML/CSS/JavaScript frontend for the KYC document processing system.

## Features

- **Document List Page**: View all documents with pagination, search, and status filtering
- **Document Detail Page**: View individual document details with extractions and preview
- **Upload**: Upload new documents via modal
- **Export**: Export all documents to CSV
- **Delete**: Delete documents

## Setup

1. Update the API URL in `app.js`:
   ```javascript
   const API_BASE_URL = 'https://your-api-gateway-url.execute-api.us-east-1.amazonaws.com/prod';
   ```

2. Serve the frontend:

   **Option 1: Python HTTP Server**
   ```bash
   cd frontend
   python3 -m http.server 8000
   ```
   Then open http://localhost:8000

   **Option 2: Node.js HTTP Server**
   ```bash
   cd frontend
   npx http-server -p 8000
   ```
   Then open http://localhost:8000

   **Option 3: VS Code Live Server**
   - Install "Live Server" extension in VS Code
   - Right-click `index.html` and select "Open with Live Server"

## CORS Configuration

Your API Gateway needs to have CORS enabled. Make sure your FastAPI backend includes CORS middleware:

```python
from fastapi.middleware.cors import CORSMiddleware

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # In production, specify your frontend domain
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

## File Structure

```
frontend/
├── index.html      # Main HTML structure
├── styles.css      # Styling
├── app.js          # JavaScript logic and API calls
└── README.md       # This file
```

## API Endpoints Used

- `GET /docs?page=1&limit=20` - List documents with pagination
- `GET /docs/{doc_id}` - Get document details
- `POST /docs` - Upload document (multipart/form-data)
- `DELETE /docs/{doc_id}` - Delete document
- `GET /export` - Export to CSV

## Pages

### Document List Page
- Displays all documents in a table
- Search by document ID or type
- Filter by status (PROCESSING, COMPLETED, PARTIAL, FAILED)
- Pagination controls
- Upload and Export buttons in header

### Document Detail Page
- Shows document metadata (ID, status, type, timestamps)
- Displays extracted data in a table (name, date_of_birth, id_number, address)
- Shows document preview image (if available)
- Back button to return to list
- Delete button to remove document

### Upload Modal
- File input with image preview
- Upload button triggers multipart form upload to backend
- Closes on successful upload and refreshes document list
