# AssureAlpha Internal Chatbot System

This module provides an end-to-end RAG-based chatbot that answers questions about the `AssureAlpha_Agentic` project's backend logic, codebase structure, and UI navigation.

## 1. Architecture

The system consists of:
- **FastAPI Router**: `backend/chatbot/routes.py` (Endpoints: `/api/chatbot/ask`, `/api/chatbot/scan`)
- **Service Layer**: `backend/chatbot/service.py` (RAG logic, Scope Filter)
- **Embedding Engine**: `backend/chatbot/embeddings.py` (Code scanning, Vector generation)
- **UI Mapper**: `backend/chatbot/ui_mapper.py` (Navigation paths source of truth)
- **Vector Store**: Local JSON-based storage in `backend/vector_storage/chatbot_index.json`

## 2. Integration Instructions

### Backend
The chatbot has been automatically integrated into `backend/app_react.py`.
- It uses the existing OpenAI/Azure configuration from `config/app.setting.json`.
- To start the backend: `python backend/app_react.py --reload`

### Frontend
A React component has been created at `react_frontend/src/components/ChatbotWidget.jsx`.
To use it:
1. Import it in your `App.jsx` or main layout:
   ```jsx
   import ChatbotWidget from './components/ChatbotWidget';
   
   function App() {
     return (
       <div className="App">
         {/* ... other components ... */}
         <ChatbotWidget />
       </div>
     );
   }
   ```

## 3. Usage

### Initial Setup
Before the chatbot can answer questions, it needs to scan the codebase.
1. Start the backend.
2. Trigger a scan via API (or let it run automatically if configured):
   ```bash
   curl -X POST http://localhost:9000/api/chatbot/scan
   ```
   *Note: This will scan `backend/` and `react_frontend/` and generate embeddings.*

### Example Valid Queries (Project-Specific)
- "How does the `script_generation_service` work?"
- "Where can I change the default index configuration?"
- "Explain the `AuthSystem` class in `auth_system.py`."
- "What is the navigation path to the Jira integration settings?"
- "Show me the `lifespan` handler in `app_react.py`."

### Example Rejected Queries (Non-Project)
- "What is the capital of France?"
- "Write a poem about cats."
- "How do I bake a cake?"
- "Who won the World Cup?"

## 4. Configuration
- **Model**: Uses `gpt-4` (or configured engine) for generation.
- **Embeddings**: Uses `text-embedding-ada-002` (or configured model).
- **Filter**: A strict system prompt ensures only project-related questions are answered.

## 5. UI Navigation Mapping
The file `backend/chatbot/ui_mapper.py` contains the mapping for UI screens.
Example format:
```python
UI_NAVIGATION_MAP = {
    "change_default_index": {
        "path": ["Settings", "UI Options", "Index Configuration"],
        "description": "Screen to update the default index.",
        "url": "/settings/index"
    }
}
```
Update this file to add more screens.
