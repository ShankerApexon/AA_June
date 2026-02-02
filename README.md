<p align="center">
  <img src="https://img.shields.io/badge/Python-3.13-blue?logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/FastAPI-0.128+-009688?logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/React-18.2+-61DAFB?logo=react&logoColor=white" alt="React">
  <img src="https://img.shields.io/badge/Node.js-16+-339933?logo=node.js&logoColor=white" alt="Node.js">
  <img src="https://img.shields.io/badge/Azure-Deployed-0078D4?logo=microsoft-azure&logoColor=white" alt="Azure">
</p>

# 🚀 AssureAlpha Agentic

**AI-Powered Test Automation Platform** — Transform your requirements into comprehensive test cases and automation scripts with the power of AI.

---

## 📋 Table of Contents

- [Overview](#-overview)
- [Key Features](#-key-features)
- [Architecture](#-architecture)
- [Tech Stack](#-tech-stack)
- [Prerequisites](#-prerequisites)
- [Installation](#-installation)
- [Running the Application](#-running-the-application)
- [Configuration](#-configuration)
- [Project Structure](#-project-structure)
- [API Documentation](#-api-documentation)
- [Deployment](#-deployment)
- [Documentation](#-documentation)
- [Contributing](#-contributing)
- [License](#-license)

---

## 🎯 Overview

**AssureAlpha Agentic** is an enterprise-grade AI-powered platform that revolutionizes the way teams approach test automation. Leveraging advanced LLM capabilities from multiple cloud providers (AWS Bedrock, Azure OpenAI, GCP Vertex AI), the platform automates the entire testing lifecycle from requirements to execution-ready scripts.

---

## ✨ Key Features

### 📝 Test Case Generation
- **Paste Requirements** — Generate test cases from pasted text requirements
- **Upload Documents** — Extract and generate test cases from PDF, DOCX, and TXT files
- **Jira Integration** — Import user stories directly from Jira and generate test cases

### 🔬 Test Analysis
- **Coverage Analysis** — Identify gaps in test coverage
- **Duplication Detection** — Find and eliminate duplicate test cases using semantic similarity
- **Test Amplification** — Expand existing test cases with AI-generated variations

### 🤖 Automation Script Generation
- **Playwright** (TypeScript) — Modern end-to-end testing
- **Selenium TestNG** (Java) — Enterprise-grade web automation
- **Cypress** (JavaScript) — Fast, reliable front-end testing
- **Appium** (Java) — Mobile application testing

### 🔄 Migration & Integration
- **Framework Migration** — Migrate test cases between automation frameworks
- **Jira Sync** — Bi-directional synchronization with Jira
- **QMetry Export** — Export test cases to QMetry

### 🛠 Additional Features
- **Synthetic Test Data Generator** — Generate realistic test data
- **Multi-Agent Workflows** — LangGraph-based intelligent agents
- **Vector Search** — Semantic search across test artifacts
- **Built-in Chatbot** — Ask questions about your codebase

---

## 🏗 Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                        AssureAlpha Agentic                          │
├─────────────────────────────────────────────────────────────────────┤
│                                                                     │
│   ┌─────────────────┐          ┌─────────────────┐                 │
│   │  React Frontend │  ◄────►  │ FastAPI Backend │                 │
│   │   (Port 3000)   │  HTTP    │   (Port 9000)   │                 │
│   └─────────────────┘          └────────┬────────┘                 │
│                                         │                          │
│                    ┌────────────────────┼────────────────────┐     │
│                    │                    │                    │     │
│              ┌─────▼─────┐       ┌──────▼──────┐      ┌─────▼────┐│
│              │   Azure   │       │    AWS      │      │   GCP    ││
│              │  OpenAI   │       │  Bedrock    │      │ Vertex AI││
│              └─────┬─────┘       └──────┬──────┘      └─────┬────┘│
│                    │                    │                   │     │
│              ┌─────▼─────┐       ┌──────▼──────┐      ┌─────▼────┐│
│              │  Azure    │       │   Amazon    │      │  Vector  ││
│              │ Cognitive │       │ OpenSearch  │      │  Search  ││
│              │  Search   │       │             │      │   API    ││
│              └───────────┘       └─────────────┘      └──────────┘│
│                                                                     │
├─────────────────────────────────────────────────────────────────────┤
│                    ┌─────────────────────┐                         │
│                    │     Parivartak      │                         │
│                    │ (Optional Service)  │                         │
│                    └─────────────────────┘                         │
└─────────────────────────────────────────────────────────────────────┘
```

---

## 🛠 Tech Stack

### Frontend
| Technology | Purpose |
|------------|---------|
| React 18 | UI Framework |
| Vite | Build Tool & Dev Server |
| TailwindCSS | Styling |
| React Router | Navigation |
| Axios | HTTP Client |
| Lucide React | Icons |

### Backend
| Technology | Purpose |
|------------|---------|
| FastAPI | REST API Framework |
| Python 3.13 | Backend Runtime |
| Uvicorn | ASGI Server |
| LangGraph | Multi-Agent Workflows |
| Pydantic | Data Validation |

### AI & Cloud Services
| Provider | Services Used |
|----------|--------------|
| **AWS** | Bedrock (Claude), OpenSearch |
| **Azure** | OpenAI, Cognitive Search |
| **GCP** | Vertex AI (Gemini), Vector Search |

### Supported Frameworks
| Framework | Language | Use Case |
|-----------|----------|----------|
| Playwright | TypeScript | E2E Testing |
| Selenium TestNG | Java | Web Automation |
| Cypress | JavaScript | Frontend Testing |
| Appium | Java | Mobile Testing |

---

## 📋 Prerequisites

Before you begin, ensure you have the following installed:

| Requirement | Version | Check Command |
|-------------|---------|---------------|
| Python | 3.13 | `python --version` |
| Node.js | 16+ | `node --version` |
| npm | 8+ | `npm --version` |
| Git | Latest | `git --version` |

---

## 🚀 Installation

### 1. Clone the Repository

```bash
git clone <repository-url>
cd AssureAlpha-Agentic
```

### 2. Set Up Python Virtual Environment

```bash
# Create virtual environment
python -m venv venv

# Activate (Windows)
venv\Scripts\activate

# Activate (macOS/Linux)
source venv/bin/activate
```

### 3. Install Backend Dependencies

For Python 3.13, use the upgraded requirements:

```bash
pip install -r requirements_upgrade.txt
```

For older Python versions, use:

```bash
pip install -r requirements.txt
```

### 4. Install Frontend Dependencies

```bash
cd react_frontend
npm install
cd ..
```

### 5. Install Parivartak Dependencies (Optional)

```bash
cd Parivartak/parivartak-azure-open-ai-server
npm install
cd ../parivartak-azure-open-ai-client
npm install
cd ../..
```

---

## ▶️ Running the Application

### Option 1: Unified Startup Script (Recommended)

```bash
python start_servers.py
```

With debug logging:
```bash
python start_servers.py --debug
```

This will:
- ✅ Start FastAPI backend on port **9000**
- ✅ Start React frontend on port **3000**
- ✅ Auto-start Parivartak services (if available)
- ✅ Watch for file changes and auto-reload
- ✅ Open browser automatically when ready

### Option 2: Manual Startup

**Terminal 1 - Backend:**
```bash
cd backend
python app_react.py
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

### Access Points

| Service | URL |
|---------|-----|
| Frontend | http://localhost:3000 |
| Backend API | http://localhost:9000 |
| Swagger Docs | http://localhost:9000/docs |
| ReDoc | http://localhost:9000/redoc |

---

## ⚙️ Configuration

### Configuration Files

| File | Purpose |
|------|---------|
| `config/app.setting.json` | Azure/OpenAI settings |
| `config/aws_app.setting.json` | AWS Bedrock settings |
| `config/config_file.py` | Python constants (ports, URLs) |
| `.env` | Environment variables |

### Azure/OpenAI Configuration

```json
{
  "openai_api_key": "your-key",
  "azure_openai_endpoint": "https://your-endpoint.openai.azure.com/",
  "azure_openai_api_key": "your-azure-key",
  "model": "gpt-4",
  "embedding_model": "text-embedding-ada-002",
  "azure_search_endpoint": "https://your-search.search.windows.net",
  "azure_search_key": "your-search-key"
}
```

### AWS Configuration

```json
{
  "aws_region": "ap-south-1",
  "bedrock_model_id": "anthropic.claude-3-sonnet-20240229-v1:0",
  "opensearch_endpoint": "your-opensearch-endpoint",
  "aws_access_key_id": "your-access-key",
  "aws_secret_access_key": "your-secret-key"
}
```

### UI-Based Configuration

Navigate to **Model Configuration** page (`/model-configuration`) for:
- Default model settings
- Module-specific configurations
- Test model connectivity
- Export/Import settings

---

## 📁 Project Structure

```
AssureAlpha-Agentic/
├── 📂 backend/                    # FastAPI Backend
│   ├── 📂 api/                    # API Route Handlers
│   │   ├── react_routes.py        # Main API endpoints
│   │   ├── script_generation_routes.py
│   │   ├── system_settings_routes.py
│   │   └── jira_config_routes.py
│   ├── 📂 services/               # Business Logic
│   │   ├── script_generation_service.py
│   │   ├── 📂 langgraph_agents/   # Multi-Agent Workflows
│   │   └── 📂 test_executor/      # Test Execution
│   ├── 📂 connectors/             # Cloud Provider Connectors
│   ├── 📂 chatbot/                # RAG Chatbot System
│   └── app_react.py               # Main Application Entry
│
├── 📂 react_frontend/             # React Frontend
│   ├── 📂 src/
│   │   ├── 📂 components/
│   │   │   ├── 📂 pages/          # Page Components
│   │   │   ├── Header.jsx
│   │   │   ├── Sidebar.jsx
│   │   │   └── MainContent.jsx
│   │   ├── 📂 services/           # API Services
│   │   ├── App.jsx
│   │   └── main.jsx
│   └── package.json
│
├── 📂 config/                     # Configuration Files
│   ├── config_file.py
│   ├── app.setting.json
│   └── aws_app.setting.json
│
├── 📂 Parivartak/                 # Parivartak Service (Optional)
│   ├── parivartak-azure-open-ai-server/
│   └── parivartak-azure-open-ai-client/
│
├── 📂 docs/                       # Documentation
│   ├── AWS_EC2_DEPLOYMENT_GUIDE.docx
│   ├── AZURE_DEPLOYMENT_GUIDE.docx
│   └── INSTALLATION_GUIDE.docx
│
├── 📂 .github/workflows/          # CI/CD Pipelines
│   └── deploy_fullstack.yml
│
├── start_servers.py               # Unified Startup Script
├── requirements_upgrade.txt       # Python 3.13 Dependencies
├── ARCHITECTURE.md                # Architecture Diagram
└── CODE_WALKTHROUGH.md            # Detailed Code Guide
```

---

## 📚 API Documentation

### Core Endpoints

#### Authentication
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/login` | User login |
| POST | `/api/logout` | User logout |
| GET | `/api/check-auth` | Check auth status |

#### Test Case Generation
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/generate-from-paste` | Generate from text |
| POST | `/api/generate-from-upload` | Generate from file |
| POST | `/api/generate-from-jira` | Import from Jira |

#### Analysis
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/coverage-analysis` | Coverage analysis |
| POST | `/api/duplication-analysis` | Find duplicates |
| POST | `/api/amplify-tests` | Amplify test cases |

#### Script Generation
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/generate-script` | Generate automation script |
| GET | `/api/frameworks` | List supported frameworks |

#### System Settings
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/system-settings` | Get settings |
| PUT | `/api/system-settings` | Update settings |
| POST | `/api/system-settings/test` | Test model connection |

📖 **Full API docs available at:** http://localhost:9000/docs

---

## 🚢 Deployment

### Azure Deployment

The application includes a GitHub Actions workflow for automated deployment to Azure App Service.

```yaml
# .github/workflows/deploy_fullstack.yml
on:
  push:
    branches: [main]
```

**Deployment Steps:**
1. Push to `main` branch triggers build
2. Frontend and backend are built
3. Deployed to Azure Web App
4. Configure startup command: `react_startup.sh`

**Reference:** See `docs/AZURE_DEPLOYMENT_GUIDE.docx` for detailed instructions.

### AWS EC2 Deployment

For AWS deployment, use the provided deployment script:

```bash
./deploy_aws_ec2.sh
```

**Reference:** See `docs/AWS_EC2_DEPLOYMENT_GUIDE.docx` for detailed instructions.

---

## 📖 Documentation

| Document | Description |
|----------|-------------|
| [ARCHITECTURE.md](ARCHITECTURE.md) | System architecture diagram |
| [CODE_WALKTHROUGH.md](CODE_WALKTHROUGH.md) | Detailed code walkthrough for developers |
| [docs/INSTALLATION_GUIDE.docx](docs/INSTALLATION_GUIDE.docx) | Step-by-step installation guide |
| [docs/AZURE_DEPLOYMENT_GUIDE.docx](docs/AZURE_DEPLOYMENT_GUIDE.docx) | Azure deployment instructions |
| [docs/AWS_EC2_DEPLOYMENT_GUIDE.docx](docs/AWS_EC2_DEPLOYMENT_GUIDE.docx) | AWS EC2 deployment guide |

---

## 🤝 Contributing

We welcome contributions! Please follow these steps:

1. **Fork** the repository
2. **Create** a feature branch (`git checkout -b feature/amazing-feature`)
3. **Commit** your changes (`git commit -m 'Add amazing feature'`)
4. **Push** to the branch (`git push origin feature/amazing-feature`)
5. **Open** a Pull Request

### Development Guidelines

- Follow PEP 8 for Python code
- Use ESLint for JavaScript/React code
- Write meaningful commit messages
- Include tests for new features
- Update documentation as needed

---

## 📄 License

This project is proprietary software. All rights reserved.

---

<p align="center">
  <b>Built with ❤️ by the Apexon Team</b>
</p>
