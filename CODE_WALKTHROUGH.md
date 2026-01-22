# AssureAlpha Agentic - Code Walkthrough for New Joiners

## Table of Contents
1. [Project Overview](#project-overview)
2. [Architecture Overview](#architecture-overview)
3. [Prerequisites & Setup](#prerequisites--setup)
4. [Project Structure](#project-structure)
5. [Running the Application](#running-the-application)
6. [Key Components Deep Dive](#key-components-deep-dive)
7. [Frontend Pages & Features](#frontend-pages--features)
8. [Development Workflow](#development-workflow)
9. [Configuration Management](#configuration-management)
10. [API Endpoints](#api-endpoints)
11. [Testing & Debugging](#testing--debugging)
12. [Common Tasks](#common-tasks)
13. [Troubleshooting](#troubleshooting)

---

## Project Overview

**AssureAlpha Agentic** is an AI-powered test automation platform that helps teams:
- Generate test cases from requirements (text paste or document upload)
- Import requirements from Jira
- Amplify existing test cases
- Perform coverage and duplication analysis
- Generate automation scripts for multiple frameworks (Playwright, Selenium, Cypress, Appium)
- Migrate test cases between frameworks
- Export/Import test cases
- Generate synthetic test data
- Integrate with Jira for test case synchronization
- Configure AI models and module-specific settings

### Tech Stack

**Frontend:**
- React.js with Vite
- TailwindCSS for styling
- React Router for navigation
- Lucide React for icons
- Axios for API calls

**Backend:**
- FastAPI (Python)
- Uvicorn server
- OpenAI / Azure OpenAI / AWS Bedrock / GCP Vertex AI for LLM integration
- JSON file-based storage
- Vector databases (Azure Cognitive Search, AWS OpenSearch, GCP Vector Search)
- LangGraph for multi-agent workflows

**Automation Frameworks Supported:**
- Playwright (TypeScript)
- Selenium TestNG (Java)
- Appium (Java)
- Cypress (JavaScript)

**Additional Services:**
- Parivartak (Azure OpenAI integration) - Optional
- MCP (Model Context Protocol) servers for test execution

---

## Architecture Overview

The application follows a **microservices-like architecture** with the following components:

```
┌─────────────────┐
│   React Frontend│  (Port 3000)
│   (Vite + React)│
└────────┬────────┘
         │ HTTP/REST
         │
┌────────▼────────┐
│  FastAPI Backend│  (Port 9000)
│   (Python)      │
└────────┬────────┘
         │
    ┌────┴────┬──────────────┬──────────────┬─────────────┐
    │         │              │              │             │
┌───▼───┐ ┌──▼───┐    ┌─────▼─────┐  ┌────▼────┐  ┌─────▼────┐
│ Azure │ │ AWS  │    │    GCP    │  │ Parivart│  │   MCP    │
│OpenAI │ │Bedrock│   │ Vertex AI │  │  Client │  │ Servers  │
└───────┘ └──────┘    └───────────┘  └─────────┘  └──────────┘
```

### Cloud Provider Support

The application supports multiple cloud providers:
- **Azure**: Azure OpenAI + Azure Cognitive Search
- **AWS**: Amazon Bedrock (Claude models) + Amazon OpenSearch Service
- **GCP**: Vertex AI (Gemini) + Vector Search API

Configuration is managed through:
- `config/app.setting.json` - Azure/OpenAI settings
- `config/aws_app.setting.json` - AWS settings
- UI-based configuration via ModelConfiguration page

---

## Prerequisites & Setup

### Required Software

1. **Python 3.8+**
   ```bash
   python3 --version
   ```

2. **Node.js 16+ and npm**
   ```bash
   node --version
   npm --version
   ```

3. **Git**
   ```bash
   git --version
   ```

### Initial Setup Steps

1. **Clone the Repository**
   ```bash
   git clone <repository-url>
   cd AssureAlpha-Agentic
   ```

2. **Create Python Virtual Environment**
   ```bash
   python3 -m venv venv
   
   # On macOS/Linux:
   source venv/bin/activate
   
   # On Windows:
   venv\Scripts\activate
   ```

3. **Install Backend Dependencies**
   ```bash
   pip install -r requirements.txt
   ```

4. **Install Frontend Dependencies**
   ```bash
   cd react_frontend
   npm install
   cd ..
   ```

5. **Install Parivartak Dependencies** (Optional - for Parivartak integration)
   ```bash
   cd Parivartak/parivartak-azure-open-ai-server
   npm install
   cd ../parivartak-azure-open-ai-client
   npm install
   cd ../..
   ```

6. **Configure Application Settings**
   - Copy `config/app.setting.json` and configure your LLM provider credentials
   - See `LLM_CONFIGURATION.md` for detailed configuration instructions
   - Or use the Model Configuration UI after starting the application

---

## Project Structure

```
AssureAlpha-Agentic/
├── backend/                    # Backend Python application
│   ├── api/                    # API route handlers
│   │   ├── react_routes.py     # Main React-compatible API endpoints
│   │   ├── enhanced_jira_routes.py
│   │   ├── script_generation_routes.py
│   │   ├── workflow_routes.py
│   │   ├── system_settings_routes.py
│   │   └── jira_config_routes.py
│   ├── services/               # Business logic services
│   │   ├── script_generation_service.py
│   │   ├── langgraph_agents/   # LangGraph-based agent workflows
│   │   │   ├── agent1_ui_reader.py
│   │   │   ├── agent2_test_case_reader.py
│   │   │   ├── agent3_locator_scraper.py
│   │   │   ├── agent4_test_executor.py
│   │   │   └── agent5_result_downloader.py
│   │   ├── test_executor/      # Test execution services
│   │   │   ├── playwright_executor.py
│   │   │   ├── cypress_executor.py
│   │   │   └── maven_executor.py
│   │   ├── web_scraper/        # Web scraping utilities
│   │   └── mcp/                # MCP framework integration
│   ├── chatbot/                # Internal RAG chatbot system
│   │   ├── routes.py
│   │   ├── service.py
│   │   └── embeddings.py
│   ├── connectors/             # Cloud provider connectors
│   │   ├── azure_vector.py
│   │   ├── aws_bedrock_embedding.py
│   │   └── aws_opensearch_vector.py
│   ├── models/                 # Data models
│   ├── utilities/              # Utility functions
│   ├── utils/                  # Additional utilities
│   │   ├── jira_config_manager.py
│   │   ├── dependency_checker.py
│   │   └── aws_vector_utils.py
│   ├── config/                 # Backend configuration
│   ├── deduplication_engine.py
│   ├── auth_system.py          # Authentication system
│   └── app_react.py            # Main FastAPI application entry point
│
├── react_frontend/             # React frontend application
│   ├── src/
│   │   ├── components/         # React components
│   │   │   ├── pages/          # Page components
│   │   │   │   ├── ModelConfiguration.jsx
│   │   │   │   ├── PasteRequirements.jsx
│   │   │   │   ├── UploadRequirements.jsx
│   │   │   │   ├── ImportFromJira.jsx
│   │   │   │   ├── AuthorScripts.jsx
│   │   │   │   ├── CoverageAnalysis.jsx
│   │   │   │   ├── DuplicationAnalysis.jsx
│   │   │   │   ├── MigrationToPlaywright.jsx
│   │   │   │   ├── TestDataGenerator.jsx
│   │   │   │   └── ... (more pages)
│   │   │   ├── Header.jsx
│   │   │   ├── Sidebar.jsx
│   │   │   ├── MainContent.jsx
│   │   │   ├── TestCaseTable.jsx
│   │   │   ├── ChatbotWidget.jsx
│   │   │   └── Toast.jsx
│   │   ├── services/           # API service layer
│   │   │   └── api.js
│   │   ├── App.jsx             # Main app component
│   │   └── main.jsx            # Entry point
│   ├── public/                 # Static assets
│   └── package.json
│
├── config/                     # Global configuration
│   ├── config_file.py          # Configuration constants
│   ├── app.setting.json        # Azure/OpenAI settings
│   └── aws_app.setting.json    # AWS settings
│
├── aws/                        # AWS-specific utilities
│   ├── connectors/             # AWS service connectors
│   ├── utils/                  # AWS utilities
│   └── config/                 # AWS configuration
│
├── Parivartak/                 # Parivartak integration (optional)
│   ├── parivartak-azure-open-ai-server/
│   └── parivartak-azure-open-ai-client/
│
├── terraform/                  # Infrastructure as Code
│
├── start_servers.py            # Unified server startup script
├── start-all.sh                # Shell script to start all services
├── stop-all.sh                 # Shell script to stop all services
├── requirements.txt            # Python dependencies
└── README.md                   # Project documentation
```

### Key Directories Explained

**`backend/api/`**: Contains all API route handlers
- `react_routes.py`: Main API endpoints for React frontend
- `enhanced_jira_routes.py`: Enhanced Jira integration endpoints
- `script_generation_routes.py`: Test script generation endpoints
- `workflow_routes.py`: Workflow management endpoints
- `system_settings_routes.py`: System and model configuration endpoints
- `jira_config_routes.py`: Jira configuration management

**`backend/services/`**: Business logic layer
- `script_generation_service.py`: Core test script generation logic
- `langgraph_agents/`: Multi-agent workflows using LangGraph
  - Agent 1: UI Reader - Reads and understands UI elements
  - Agent 2: Test Case Reader - Processes test case requirements
  - Agent 3: Locator Scraper - Extracts element locators
  - Agent 4: Test Executor - Executes test cases
  - Agent 5: Result Downloader - Downloads test results
- `test_executor/`: Test execution engines for different frameworks
- `mcp/`: Model Context Protocol servers for test execution

**`backend/connectors/`**: Cloud provider integrations
- Handles connections to Azure, AWS, GCP services
- Vector database operations
- LLM API calls

**`react_frontend/src/components/pages/`**: React page components
- `ModelConfiguration.jsx`: AI model and module configuration UI
- `PasteRequirements.jsx`: Generate test cases from pasted text
- `UploadRequirements.jsx`: Generate test cases from uploaded documents
- `ImportFromJira.jsx`: Import requirements from Jira
- `AuthorScripts.jsx`: Generate automation scripts
- `CoverageAnalysis.jsx`: Test coverage analysis
- `DuplicationAnalysis.jsx`: Duplicate test detection
- `MigrationToPlaywright.jsx`: Migrate tests to Playwright
- `TestDataGenerator.jsx`: Generate synthetic test data
- And more...

**`react_frontend/src/services/api.js`**: API service layer
- Centralized API calls
- Request/response handling
- Error management

---

## Running the Application

### Option 1: Using the Unified Startup Script (Recommended)

The easiest way to start all services:

```bash
python start_servers.py
```

This script will:
- Start the FastAPI backend on port 9000
- Start the React frontend on port 3000
- Auto-start Parivartak services (if available)
- Watch for file changes and auto-reload
- Open the browser automatically when both servers are ready

**With debug logging:**
```bash
python start_servers.py --debug
```

### Option 2: Manual Startup (Separate Terminals)

**Terminal 1 - Backend:**
```bash
cd backend
python app_react.py
# Or with auto-reload:
python app_react.py --reload
```

**Terminal 2 - Frontend:**
```bash
cd react_frontend
npm run dev
```

**Terminal 3 - Parivartak Server (Optional):**
```bash
cd Parivartak/parivartak-azure-open-ai-server
npm start
```

**Terminal 4 - Parivartak Client (Optional):**
```bash
cd Parivartak/parivartak-azure-open-ai-client
PORT=3005 BROWSER=none npm start
```

### Option 3: Using Shell Scripts

**Start all services:**
```bash
./start-all.sh
```

**Stop all services:**
```bash
./stop-all.sh
```

### Accessing the Application

After starting the services:
- **Frontend**: http://localhost:3000
- **Backend API**: http://localhost:9000
- **API Documentation**: http://localhost:9000/docs (Swagger UI)
- **Alternative API Docs**: http://localhost:9000/redoc

---

## Key Components Deep Dive

### 1. Backend Entry Point: `backend/app_react.py`

This is the main FastAPI application that:
- Sets up CORS middleware
- Registers all API routers
- Serves static React build files (in production)
- Proxies requests to Parivartak services
- Manages application lifecycle
- Auto-starts Parivartak services (optional)

**Key Features:**
- Session management
- Logging initialization
- Static file serving
- API route aggregation
- Parivartak proxy endpoints (`/parivartak/*` and `/parivartak-api/*`)

### 2. API Routes: `backend/api/react_routes.py`

Main API endpoints for the React frontend:
- `/api/login` - User authentication
- `/api/logout` - User logout
- `/api/check-auth` - Check authentication status
- `/api/generate-from-paste` - Generate test cases from pasted text
- `/api/generate-from-upload` - Generate test cases from uploaded documents
- `/api/generate-from-jira` - Import and generate from Jira
- `/api/amplify-tests` - Test case amplification
- `/api/coverage-analysis` - Coverage analysis
- `/api/duplication-analysis` - Duplication detection
- `/api/domains` - Get available domains
- `/api/admin-users` - Admin user management
- `/api/jira-instances` - Jira instance management

### 3. System Settings Routes: `backend/api/system_settings_routes.py`

Configuration management endpoints:
- `/api/system-settings` - Get/update system settings
- `/api/system-settings/model-config` - Model configuration
- `/api/system-settings/module/{module}` - Module-specific settings
- `/api/system-settings/available-models` - List available models
- `/api/system-settings/storage-provider` - Storage provider settings
- `/api/system-settings/test` - Test model connection
- `/api/system-settings/export` - Export configuration
- `/api/system-settings/import` - Import configuration

### 4. Script Generation Service: `backend/services/script_generation_service.py`

Core service that generates automation scripts:
- Supports multiple frameworks (Playwright, Selenium, Cypress, Appium)
- Uses LLM to convert test cases to executable scripts
- Handles framework-specific syntax and patterns
- Integrates with test executors

### 5. LangGraph Agents: `backend/services/langgraph_agents/`

Multi-agent workflow system:
- **Agent 1 (UI Reader)**: Reads and understands UI elements from screenshots or HTML
- **Agent 2 (Test Case Reader)**: Processes test case requirements and extracts key information
- **Agent 3 (Locator Scraper)**: Extracts element locators from web pages
- **Agent 4 (Test Executor)**: Executes test cases using appropriate framework
- **Agent 5 (Result Downloader)**: Downloads and processes test execution results

**Workflow**: `langgraph_workflow.py` orchestrates the agents

### 6. Vector Database Integration

The application uses vector databases for semantic search:
- **Azure**: Azure Cognitive Search
- **AWS**: Amazon OpenSearch Service
- **GCP**: Vector Search API

Configuration is in:
- `backend/connectors/` - Provider-specific connectors
- `VECTOR_DB_INDEX_STRUCTURE.md` - Index schema documentation
- `backend/utils/aws_vector_utils.py` - AWS vector utilities

### 7. Deduplication Engine: `backend/deduplication_engine.py`

Detects duplicate test cases:
- Uses semantic similarity
- Compares test case content
- Provides similarity scores
- Helps maintain test suite quality

### 8. Frontend: React Application

**Main Components:**
- `App.jsx` - Root component with routing
- `Header.jsx` - Application header with Apexon branding
- `Sidebar.jsx` - Navigation sidebar
- `MainContent.jsx` - Main content area with routing
- `ChatbotWidget.jsx` - Internal chatbot component for codebase questions

**Key Features:**
- Form-based test case generation
- File upload handling
- Jira integration UI
- Test case management
- Settings and configuration UI
- Real-time progress tracking

---

## Frontend Pages & Features

### 1. Model Configuration (`ModelConfiguration.jsx`)

**Purpose**: Configure AI models and module-specific settings

**Features:**
- **Default Configuration Tab**: Set default model type (OpenAI/Azure/AWS/GCP), primary model, temperature, max tokens
- **Module Configuration Tab**: Configure models per module (test generation, script authoring, etc.)
- **Available Models Tab**: View and test available models from each provider
- **Storage Provider Tab**: Configure vector database storage provider
- **Export/Import**: Export configuration as JSON or import from file
- **Reset All**: Reset all settings to defaults
- **Test Connection**: Test model connectivity and configuration

**Key Functions:**
- `loadAllData()` - Loads all configuration data
- `loadDefaultConfig()` - Loads default model configuration
- `loadModules()` - Loads available modules
- `loadAvailableModels()` - Loads models from all providers
- `handleSave()` - Saves configuration changes
- `handleTest()` - Tests model connection

### 2. Paste Requirements (`PasteRequirements.jsx`)

**Purpose**: Generate test cases from pasted text

**Features:**
- Text area for pasting requirements
- Domain selection
- Generate button with progress tracking
- Display generated test cases
- Export functionality

### 3. Upload Requirements (`UploadRequirements.jsx`)

**Purpose**: Generate test cases from uploaded documents

**Features:**
- File upload (PDF, DOCX, TXT)
- Document parsing
- Domain selection
- Generate test cases
- Progress tracking

### 4. Import from Jira (`ImportFromJira.jsx`)

**Purpose**: Import requirements from Jira and generate test cases

**Features:**
- Jira instance selection
- Project and issue selection
- Import and generate test cases
- Sync with Jira

### 5. Author Scripts (`AuthorScripts.jsx`)

**Purpose**: Generate automation scripts from test cases

**Features:**
- Test case selection
- Framework selection (Playwright, Selenium, Cypress, Appium)
- Script generation
- Download generated scripts

### 6. Coverage Analysis (`CoverageAnalysis.jsx`)

**Purpose**: Analyze test coverage

**Features:**
- Coverage metrics
- Visual coverage reports
- Gap analysis

### 7. Duplication Analysis (`DuplicationAnalysis.jsx`)

**Purpose**: Find duplicate test cases

**Features:**
- Similarity detection
- Duplicate groups
- Similarity scores
- Merge suggestions

### 8. Migration to Playwright (`MigrationToPlaywright.jsx`)

**Purpose**: Migrate existing test cases to Playwright

**Features:**
- Source framework selection
- Test case selection
- Migration with locator conversion
- Generated Playwright scripts

### 9. Test Data Generator (`TestDataGenerator.jsx`)

**Purpose**: Generate synthetic test data

**Features:**
- Data type selection
- Custom data generation rules
- Export generated data

### 10. Other Pages

- **Domain Management**: Manage test domains
- **Admin Management**: User administration
- **Jira Configuration**: Configure Jira instances
- **General Settings**: General application settings
- **Export/Import Test Cases**: Export and import test case data

---

## Development Workflow

### 1. Making Backend Changes

1. **Edit Python files** in `backend/`
2. **If using auto-reload**: Changes are automatically detected and the server restarts
3. **If not using auto-reload**: Restart the backend server manually
4. **Check logs** in `logs/` directory for errors

### 2. Making Frontend Changes

1. **Edit React components** in `react_frontend/src/`
2. **Vite hot-reload**: Changes are automatically reflected in the browser
3. **Check browser console** for any errors
4. **Test functionality** in the browser

### 3. Adding New API Endpoints

1. **Create route handler** in `backend/api/` or add to existing router:
   ```python
   from fastapi import APIRouter
   router = APIRouter()
   
   @router.post("/api/your-endpoint")
   async def your_handler():
       # Your logic here
       return {"status": "success"}
   ```

2. **Register router** in `backend/app_react.py`:
   ```python
   from api.your_new_routes import router as your_router
   app.include_router(your_router)
   ```

3. **Test endpoint** using Swagger UI at http://localhost:9000/docs

### 4. Adding New Frontend Pages

1. **Create page component** in `react_frontend/src/components/pages/`
2. **Add route** in `MainContent.jsx` or `App.jsx`:
   ```jsx
   import YourNewPage from './components/pages/YourNewPage'
   
   <Route path="/your-page" element={<YourNewPage />} />
   ```

3. **Add navigation link** in `Sidebar.jsx` if needed

### 5. Adding New Frontend Components

1. **Create component** in `react_frontend/src/components/`
2. **Import and use** in `App.jsx` or parent component:
   ```jsx
   import YourComponent from './components/YourComponent'
   
   <YourComponent />
   ```

### 6. Testing Changes

- **Backend**: Use Swagger UI for API testing
- **Frontend**: Test in browser, check console for errors
- **Integration**: Test full flow from frontend to backend
- **Logs**: Check `logs/` directory for backend logs

---

## Configuration Management

### Configuration Files

1. **`config/config_file.py`**: Python constants
   - Port numbers (APP_PORT=9000, FRONTEND_PORT=3000)
   - URLs (BACKEND_URL, FRONTEND_URL)
   - File paths
   - Parivartak ports

2. **`config/app.setting.json`**: Azure/OpenAI settings
   ```json
   {
     "openai_api_key": "...",
     "azure_openai_endpoint": "...",
     "azure_openai_api_key": "...",
     "model": "gpt-4",
     "embedding_model": "text-embedding-ada-002",
     "azure_search_endpoint": "...",
     "azure_search_key": "..."
   }
   ```

3. **`config/aws_app.setting.json`**: AWS settings
   ```json
   {
     "aws_region": "ap-south-1",
     "bedrock_model_id": "anthropic.claude-v2",
     "opensearch_endpoint": "...",
     "aws_access_key_id": "...",
     "aws_secret_access_key": "..."
   }
   ```

### Environment Variables

The application can also use environment variables:
- `OPENAI_API_KEY`
- `AZURE_OPENAI_ENDPOINT`
- `AZURE_OPENAI_API_KEY`
- `AWS_REGION`
- `AWS_ACCESS_KEY_ID`
- `AWS_SECRET_ACCESS_KEY`

### UI-Based Configuration

The **Model Configuration** page (`/model-configuration`) provides a UI for:
- Setting default model type and parameters
- Configuring module-specific models
- Testing model connections
- Exporting/importing configuration
- Managing storage providers

### Switching Cloud Providers

1. **Update configuration file** (`app.setting.json` or `aws_app.setting.json`)
2. **Or use UI**: Navigate to Model Configuration page
3. **Restart backend server** (if using config files)
4. **Verify connection** in the UI settings

---

## API Endpoints

### Authentication
- `POST /api/login` - Login with credentials
- `POST /api/logout` - Logout current user
- `GET /api/check-auth` - Check authentication status

### Test Case Generation
- `POST /api/generate-from-paste` - Generate from text
- `POST /api/generate-from-upload` - Generate from file upload
- `POST /api/generate-from-jira` - Import from Jira

### Test Management
- `POST /api/amplify-tests` - Amplify existing tests
- `POST /api/coverage-analysis` - Analyze coverage
- `POST /api/duplication-analysis` - Find duplicates

### Script Generation
- `POST /api/generate-script` - Generate automation script
- `GET /api/frameworks` - List supported frameworks

### System Settings
- `GET /api/system-settings` - Get system settings
- `PUT /api/system-settings` - Update system settings
- `GET /api/system-settings/model-config` - Get model configuration
- `PUT /api/system-settings/model-config` - Update model configuration
- `GET /api/system-settings/module/{module}` - Get module configuration
- `PUT /api/system-settings/module/{module}` - Update module configuration
- `GET /api/system-settings/available-models` - List available models
- `POST /api/system-settings/test` - Test model connection
- `GET /api/system-settings/export` - Export configuration
- `POST /api/system-settings/import` - Import configuration

### Jira Integration
- `GET /api/jira-instances` - List Jira instances
- `POST /api/jira-instances` - Add Jira instance
- `GET /api/jira-projects` - List Jira projects
- `GET /api/jira-issues` - List Jira issues

### Domain Management
- `GET /api/domains` - List domains
- `POST /api/domains` - Create domain
- `PUT /api/domains/{id}` - Update domain
- `DELETE /api/domains/{id}` - Delete domain

### Admin
- `GET /api/admin-users` - List admin users
- `POST /api/admin-users` - Create admin user
- `PUT /api/admin-users/{id}` - Update admin user
- `DELETE /api/admin-users/{id}` - Delete admin user

### Chatbot
- `POST /api/chatbot/ask` - Ask question about codebase
- `POST /api/chatbot/scan` - Scan codebase for embeddings

**Full API Documentation**: Visit http://localhost:9000/docs when the backend is running

---

## Testing & Debugging

### Backend Debugging

1. **Check logs**: Logs are stored in `logs/` directory
   ```bash
   tail -f logs/session_*.log
   ```

2. **Use Swagger UI**: http://localhost:9000/docs
   - Test endpoints interactively
   - See request/response schemas
   - Try out different parameters

3. **Python Debugger**: Add breakpoints
   ```python
   import pdb; pdb.set_trace()
   ```

4. **Check system status**: Use Model Configuration page to test connections

### Frontend Debugging

1. **Browser DevTools**: Open browser console (F12)
   - Console tab for errors and logs
   - Network tab for API calls
   - React DevTools for component inspection

2. **React DevTools**: Install React DevTools browser extension
   - Inspect component hierarchy
   - View component state and props
   - Debug React hooks

3. **Network Tab**: Check API calls and responses
   - Verify request payloads
   - Check response status codes
   - Inspect error messages

### Common Issues

**Port Already in Use:**
```bash
# Find process using port
lsof -i :9000  # Backend
lsof -i :3000  # Frontend

# Kill process
kill -9 <PID>
```

**Module Not Found:**
```bash
# Reinstall dependencies
pip install -r requirements.txt  # Backend
cd react_frontend && npm install  # Frontend
```

**CORS Errors:**
- Check `backend/app_react.py` CORS configuration
- Ensure frontend URL is in allowed origins
- Verify backend is running

**API Calls Failing:**
- Check backend is running: http://localhost:9000/api/
- Check CORS settings
- Check network tab for error messages
- Check backend logs for error traces

**LLM Integration Issues:**
- Check API keys in `config/app.setting.json` or UI
- Check endpoint URLs
- Check quota/limits
- Use Model Configuration page to test connection
- Check logs for specific error messages

**Vector Database Issues:**
- Check connection: Verify endpoint and credentials
- Check index: Ensure index exists and is configured correctly
- Check documentation: See `VECTOR_DB_INDEX_STRUCTURE.md`
- Verify storage provider settings in Model Configuration

---

## Common Tasks

### 1. Adding a New Test Framework

1. **Create executor** in `backend/services/test_executor/`
   ```python
   class YourFrameworkExecutor(BaseExecutor):
       def execute(self, test_case):
           # Implementation
   ```

2. **Update factory** in `executor_factory.py`
   ```python
   def create_executor(framework):
       if framework == "your_framework":
           return YourFrameworkExecutor()
   ```

3. **Add generation logic** in `script_generation_service.py`
4. **Update frontend** to include new framework option in AuthorScripts page

### 2. Adding a New Cloud Provider

1. **Create connector** in `backend/connectors/`
   ```python
   class YourProviderConnector:
       def get_llm_client(self):
           # Implementation
   ```

2. **Add configuration** in `config/` or use UI
3. **Update service** to use new connector
4. **Update UI** for provider selection in Model Configuration

### 3. Adding a New API Endpoint

1. **Add route** in appropriate router file (`backend/api/`)
   ```python
   @router.post("/api/your-endpoint")
   async def your_handler(request: YourRequest):
       # Implementation
       return {"result": "success"}
   ```

2. **Register router** in `app_react.py`
3. **Test** using Swagger UI
4. **Update frontend** to call new endpoint (add to `api.js`)

### 4. Adding a New Frontend Page

1. **Create component** in `react_frontend/src/components/pages/`
2. **Add route** in `MainContent.jsx`:
   ```jsx
   <Route path="/your-page" element={<YourPage />} />
   ```
3. **Add navigation** in `Sidebar.jsx`:
   ```jsx
   <NavLink to="/your-page">Your Page</NavLink>
   ```

### 5. Modifying UI Components

1. **Locate component** in `react_frontend/src/components/`
2. **Make changes**
3. **Check browser** for hot-reload updates
4. **Test functionality**

### 6. Updating Dependencies

**Backend:**
```bash
pip install <package>
pip freeze > requirements.txt
```

**Frontend:**
```bash
cd react_frontend
npm install <package>
# package.json is automatically updated
```

### 7. Configuring Model Settings

1. **Start the application**
2. **Navigate to Model Configuration** page (`/model-configuration`)
3. **Select provider** (OpenAI/Azure/AWS/GCP)
4. **Configure settings**:
   - Default model
   - Temperature
   - Max tokens
   - Module-specific models
5. **Test connection** using the Test button
6. **Save** configuration

### 8. Setting Up Jira Integration

1. **Navigate to Jira Configuration** page
2. **Add Jira instance**:
   - Jira URL
   - Username/Email
   - API Token
3. **Test connection**
4. **Save** configuration
5. **Use Import from Jira** page to import requirements

---

## Troubleshooting

### Backend Won't Start

1. **Check Python version**: `python3 --version` (should be 3.8+)
2. **Check virtual environment**: Ensure it's activated
3. **Check dependencies**: `pip install -r requirements.txt`
4. **Check port**: Ensure port 9000 is not in use
5. **Check logs**: Look in `logs/` directory for error messages
6. **Check configuration**: Verify `config/app.setting.json` exists

### Frontend Won't Start

1. **Check Node version**: `node --version` (should be 16+)
2. **Check dependencies**: `cd react_frontend && npm install`
3. **Check port**: Ensure port 3000 is not in use
4. **Clear cache**: `rm -rf node_modules/.vite`
5. **Check console**: Look for error messages

### API Calls Failing

1. **Check backend is running**: http://localhost:9000/api/
2. **Check CORS settings**: Ensure frontend URL is allowed
3. **Check network tab**: Look for error messages
4. **Check backend logs**: Look for error traces
5. **Verify authentication**: Check if login is required

### LLM Integration Issues

1. **Check API keys**: Verify in `config/app.setting.json` or UI
2. **Check endpoint URLs**: Ensure they're correct
3. **Check quota/limits**: Verify API usage limits
4. **Use test connection**: Use Model Configuration page to test
5. **Check logs**: Look for specific error messages
6. **Verify provider**: Ensure correct provider is selected

### Vector Database Issues

1. **Check connection**: Verify endpoint and credentials
2. **Check index**: Ensure index exists and is configured correctly
3. **Check documentation**: See `VECTOR_DB_INDEX_STRUCTURE.md`
4. **Verify storage provider**: Check Model Configuration page
5. **Check region**: Ensure correct region is configured

### Parivartak Issues

1. **Check if Parivartak is running**: Verify ports 3005 and 5005
2. **Check logs**: Look in `logs/parivartak_*.log`
3. **Verify installation**: Ensure npm packages are installed
4. **Check proxy**: Verify proxy endpoints in `app_react.py`

### Authentication Issues

1. **Check auth system**: Verify `backend/auth_system.py`
2. **Check credentials**: Ensure correct username/password
3. **Check session**: Verify session management
4. **Clear browser cache**: Try clearing cookies

---

## Additional Resources

### Documentation Files

- `LLM_CONFIGURATION.md` - LLM provider configuration guide
- `AWS_ARCHITECTURE.md` - AWS deployment architecture
- `AZURE_ARCHITECTURE.md` - Azure deployment architecture
- `GCP_ARCHITECTURE.md` - GCP deployment architecture
- `VECTOR_DB_INDEX_STRUCTURE.md` - Vector database schema documentation
- `START_ALL_SERVICES.md` - Service startup guide
- `DEPLOY_CLOUD_RUN.md` - Cloud deployment guide
- `TERRAFORM_DEPLOYMENT_GUIDE.md` - Infrastructure deployment

### Architecture Diagrams

- `AWS_ARCHITECTURE.html` - Interactive AWS architecture
- `AZURE_ARCHITECTURE.html` - Interactive Azure architecture
- `GCP_ARCHITECTURE.html` - Interactive GCP architecture

### Getting Help

1. **Check existing documentation** in the repository
2. **Review code comments** in source files
3. **Check logs** for error messages (`logs/` directory)
4. **Use Swagger UI** to understand API structure (http://localhost:9000/docs)
5. **Use Model Configuration** page to test connections
6. **Ask team members** for guidance

---

## Quick Reference

### Important URLs (Local Development)
- Frontend: http://localhost:3000
- Backend API: http://localhost:9000
- API Docs: http://localhost:9000/docs
- Backend Health: http://localhost:9000/api/
- Model Configuration: http://localhost:3000/model-configuration

### Important Commands
```bash
# Start all services
python start_servers.py

# Start backend only
cd backend && python app_react.py

# Start frontend only
cd react_frontend && npm run dev

# Install backend dependencies
pip install -r requirements.txt

# Install frontend dependencies
cd react_frontend && npm install

# Check running processes
lsof -i :9000  # Backend
lsof -i :3000  # Frontend
lsof -i :3005  # Parivartak Client
lsof -i :5005  # Parivartak Server

# Stop all services
./stop-all.sh
```

### Important Files
- `backend/app_react.py` - Backend entry point
- `backend/api/react_routes.py` - Main API routes
- `backend/api/system_settings_routes.py` - Configuration API
- `react_frontend/src/App.jsx` - Frontend entry point
- `react_frontend/src/components/pages/ModelConfiguration.jsx` - Model config UI
- `config/config_file.py` - Configuration constants
- `config/app.setting.json` - LLM configuration
- `start_servers.py` - Unified startup script

### Key Directories
- `backend/api/` - API route handlers
- `backend/services/` - Business logic
- `react_frontend/src/components/pages/` - Page components
- `config/` - Configuration files
- `logs/` - Application logs

---

## Next Steps

1. **Set up your development environment** following the Prerequisites section
2. **Start the application** using the unified startup script
3. **Explore the UI** at http://localhost:3000
4. **Configure models** using the Model Configuration page
5. **Review API documentation** at http://localhost:9000/docs
6. **Read the code** starting with:
   - `backend/app_react.py` - Backend entry point
   - `react_frontend/src/App.jsx` - Frontend entry point
   - `react_frontend/src/components/pages/ModelConfiguration.jsx` - Configuration UI
7. **Make a small change** to get familiar with the codebase
8. **Test your changes** using Swagger UI and browser
9. **Ask questions** to your team members

Welcome to AssureAlpha Agentic! 🚀
