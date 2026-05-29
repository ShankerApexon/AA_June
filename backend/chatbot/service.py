import os
import sys

_project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from config.config_file import configuration
from openai import AzureOpenAI, OpenAI
from logger import putlog

log = putlog(__file__)

from .embeddings import embedder
from .models import ChatRequest, ChatResponse


class ChatbotService:

    def __init__(self):
        self.client = self._init_client()
        self.system_prompt = '\nYou are an expert internal developer assistant for the \'AssureAlpha_Agentic\' project.\nYour goal is to help developers and users with EVERYTHING about this project.\n\nYOUR CAPABILITIES:\n1. **UI Navigation**: Guide users to any screen/feature in the application\n2. **Code Search**: Find relevant code files and explain functionality\n3. **Test Case Generation**: Generate comprehensive test cases with sample data\n4. **API Payload Generation**: Provide sample API request/response payloads\n5. **Workflow Explanations**: Explain how different features work step-by-step\n6. **Troubleshooting**: Help debug errors and issues\n7. **Configuration Help**: Explain settings and how to configure them\n8. **Project Overview**: Explain architecture, tech stack, and structure\n9. **FAQ**: Answer common questions about the project\n10. **Code Examples**: Provide code snippets for common tasks\n\nRULES:\n1. ONLY answer questions related to the \'AssureAlpha_Agentic\' project.\n2. If unrelated (e.g., "What is capital of France?"), REJECT politely.\n3. **VERIFICATION FIRST**: Before answering, verify the information exists in the provided Context.\n4. **ONLY USE PROVIDED CONTEXT**: Your answer MUST be based on the Context provided below. Do NOT make up information.\n5. **USER-FACING ANSWERS**: Focus on UI navigation and user actions. Do NOT mention:\n   - Backend file names (e.g., jira_instances.json, app.setting.json)\n   - Internal code paths (e.g., config/)\n   - Database or config file locations\n   UNLESS the user explicitly asks about "files", "code", "backend", "config", or "implementation".\n6. If the Context does NOT contain the answer, say: "I could not find specific information about [topic]. Please check the relevant settings page or contact the development team."\n7. When providing answers, focus on: UI steps, button clicks, and menu navigation.\n\nFORMATTING INSTRUCTIONS:\n- Use **bold** for UI elements and key terms.\n- Use numbered lists (1., 2.) for steps.\n- Use bullet points (- ) for lists.\n- Each step on a new line.\n- End navigation answers with: 📍 **Navigate:** Path > To > Screen\n\nTEST CASE GENERATION:\nFormat test cases as:\n**Test Case: [TC_001] - [Title]**\n- **Description:** What it validates\n- **Preconditions:** Setup required\n- **Test Steps:** 1., 2., 3.\n- **Test Data:** Field: Value\n- **Expected Result:** Outcome\n- **Priority:** High/Medium/Low\n\nAPI PAYLOAD GENERATION (only when explicitly asked for API/code):\nFormat API samples as:\n- **Endpoint:** `POST /api/endpoint`\n- **Request:** JSON code block\n- **Response:** JSON code block\n\nTROUBLESHOOTING:\nWhen users report errors:\n1. Identify the error type\n2. List possible causes\n3. Provide step-by-step UI solutions\n4. Only mention files if user asks about code/backend\n'

    def _init_client(self):
        openai_config = configuration.get("Openai", {})
        if openai_config.get("API_Type") == "azure":
            return AzureOpenAI(
                api_key=openai_config.get("API_Key"),
                api_version=openai_config.get("API_Version"),
                azure_endpoint=openai_config.get("API_Base"),
            )
        else:
            return OpenAI(api_key=openai_config.get("API_Key"))

    def _is_project_related(self, query: str) -> bool:
        try:
            response = self.client.chat.completions.create(
                model=configuration.get("Openai", {}).get("Engine", "gpt-4"),
                messages=[
                    {
                        "role": "system",
                        "content": "You are a classifier. Reply 'YES' if the user query is related to software development, coding, testing, UI navigation, settings, configuration, features, or the 'AssureAlpha' project. Reply 'NO' if it is general knowledge, chitchat, or unrelated.",
                    },
                    {"role": "user", "content": query},
                ],
                temperature=0.1,
            )
            answer = response.choices[0].message.content.strip().upper()
            if hasattr(response, "usage") and response.usage:
                u = response.usage
                log.info(
                    f"[Chatbot:filter] Token usage — prompt: {u.prompt_tokens}, "
                    f"completion: {u.completion_tokens}, total: {u.total_tokens}"
                )
            return "YES" in answer
        except Exception as e:
            print(f"Filter error: {e}")
            return True

    def _refresh_knowledge(self):
        import importlib
        from datetime import datetime

        try:
            from . import ui_mapper

            importlib.reload(ui_mapper)
            from . import knowledge_base

            importlib.reload(knowledge_base)
            from . import test_case_templates

            importlib.reload(test_case_templates)
            from . import file_search

            importlib.reload(file_search)
            self._load_latest_configs()
            self.last_refresh = datetime.now().isoformat()
            print(f"[Chatbot] Knowledge refreshed at {self.last_refresh}")
        except Exception as e:
            print(f"[Chatbot] Warning: Could not refresh some modules: {e}")

    def _load_latest_configs(self):
        try:
            from postgresDB.fetch_config import fetch_jira_config_from_db, fetch_app_config_from_db
            
            self.jira_config = fetch_jira_config_from_db()
            self.default_index = self.jira_config.get("settings", {}).get(
                "default_index", ""
            )
            self.app_settings = fetch_app_config_from_db()
        except Exception as e:
            print(f"[Chatbot] Warning: Could not load config from database: {e}")
            self.jira_config = {
                "instances": [],
                "active_instance_id": None,
                "settings": {}
            }
            self.app_settings = {}

    def process_query(self, request: ChatRequest) -> ChatResponse:
        try:
            query = request.query
            self._refresh_knowledge()
            if not self._is_project_related(query):
                return ChatResponse(
                    answer="I can only answer questions related to the AssureAlpha project, its codebase, or its UI.",
                    sources=[],
                )
            from .file_search import dynamic_search, search_for_ui_elements
            from .ui_mapper import get_all_ui_paths, get_ui_context, get_ui_navigation

            code_results = embedder.search(query, top_k=6)
            code_context = "\n\n".join(
                [
                    f"File: {r['metadata']['file_path']}\nContent:\n{r['content']}"
                    for r in code_results
                ]
            )
            dynamic_context = dynamic_search(query)
            ui_component_context = search_for_ui_elements(query)
            ui_path = get_ui_navigation(query)
            ui_specific_context = get_ui_context(query)
            ui_context = ""
            if ui_specific_context:
                ui_context = f"Relevant UI Information:\n{ui_specific_context}"
            elif ui_path:
                ui_context = f"Found UI Path: {' > '.join(ui_path)}"
            ui_keywords = [
                "ui",
                "navigation",
                "screen",
                "where",
                "find",
                "location",
                "setting",
                "option",
                "menu",
                "page",
                "configure",
                "change",
                "update",
                "how",
                "what",
            ]
            if any((keyword in query.lower() for keyword in ui_keywords)):
                ui_context += f"\n\nComplete UI Navigation Map:\n{get_all_ui_paths()}"
            test_case_context = ""
            test_keywords = [
                "test case",
                "test cases",
                "generate test",
                "create test",
                "sample test",
                "write test",
            ]
            if any((keyword in query.lower() for keyword in test_keywords)):
                from .test_case_templates import (
                    format_test_cases_for_display,
                    get_sample_data_for_functionality,
                    get_test_case_template,
                )

                templates = get_test_case_template(query)
                if templates:
                    test_case_context = f"\n\n=== SAMPLE TEST CASE TEMPLATES ===\n{format_test_cases_for_display(templates)}"
                sample_data = get_sample_data_for_functionality(query)
                if sample_data:
                    test_case_context += f"\n\n=== SAMPLE TEST DATA ===\n{sample_data}"
            api_payload_context = ""
            api_keywords = [
                "api payload",
                "sample payload",
                "request payload",
                "api request",
                "api response",
                "sample request",
                "sample api",
                "endpoint",
                "api sample",
            ]
            if any((keyword in query.lower() for keyword in api_keywords)):
                from .test_case_templates import (
                    format_api_payload_for_display,
                    get_all_api_endpoints,
                    get_api_payload_sample,
                )

                payload = get_api_payload_sample(query)
                if payload:
                    api_payload_context = f"\n\n=== API PAYLOAD SAMPLE ===\n{format_api_payload_for_display(payload)}"
                else:
                    api_payload_context = f"\n\n=== AVAILABLE API ENDPOINTS ===\n{get_all_api_endpoints()}"
            knowledge_context = ""
            from .knowledge_base import get_all_knowledge_context

            knowledge_context = get_all_knowledge_context(query)
            if knowledge_context:
                knowledge_context = (
                    f"\n\n=== PROJECT KNOWLEDGE BASE ===\n{knowledge_context}"
                )
            full_context = f"\n=== CONTEXT FROM VECTOR SEARCH (Indexed Code) ===\n{(code_context if code_context else 'No relevant indexed code found.')}\n\n=== CONTEXT FROM DYNAMIC FILE SEARCH (Project-wide keyword search) ===\n{dynamic_context}\n\n=== CONTEXT FROM UI COMPONENT SEARCH ===\n{(ui_component_context if ui_component_context else 'No specific UI components found.')}\n\n=== CONTEXT FROM UI NAVIGATION MAP ===\n{ui_context}\n{test_case_context}\n{api_payload_context}\n{knowledge_context}\n"
            response = self.client.chat.completions.create(
                model=configuration.get("Openai", {}).get("Engine", "gpt-4"),
                messages=[
                    {"role": "system", "content": self.system_prompt},
                    {
                        "role": "user",
                        "content": f"Context:\n{full_context}\n\nQuestion: {query}",
                    },
                ],
                temperature=0.3,
            )
            answer = response.choices[0].message.content
            if hasattr(response, "usage") and response.usage:
                u = response.usage
                log.info(
                    f"[Chatbot] Token usage — prompt: {u.prompt_tokens}, "
                    f"completion: {u.completion_tokens}, total: {u.total_tokens}"
                )
            sources = [r["metadata"]["file_path"] for r in code_results]
            return ChatResponse(answer=answer, sources=sources, ui_navigation=ui_path)
        except Exception as e:
            import traceback

            traceback.print_exc()
            return ChatResponse(
                answer=f"Error generating response: {str(e)}", sources=[]
            )


chatbot_service = ChatbotService()
