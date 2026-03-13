import json
import logging
import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import openai
from azure.core.credentials import AzureKeyCredential
from azure.search.documents import SearchClient

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)


class JSONToAzureUploader:

    def __init__(
        self,
        search_endpoint: str,
        search_key: str,
        openai_api_key: Optional[str] = None,
        openai_api_base: Optional[str] = None,
        openai_api_version: Optional[str] = None,
    ):
        self.search_endpoint = search_endpoint
        self.search_key = search_key
        self.credential = AzureKeyCredential(search_key)
        if openai_api_key and openai_api_base:
            try:
                self.openai_client = openai.AzureOpenAI(
                    api_key=openai_api_key,
                    api_version=openai_api_version or "2023-07-01-preview",
                    azure_endpoint=openai_api_base,
                )
                self.openai_enabled = True
            except AttributeError:
                log.warning(
                    "AzureOpenAI not available, using legacy OpenAI configuration"
                )
                openai.api_type = "azure"
                openai.api_key = openai_api_key
                openai.api_base = openai_api_base
                openai.api_version = openai_api_version or "2023-07-01-preview"
                self.openai_client = None
                self.openai_enabled = True
        elif openai_api_key:
            try:
                self.openai_client = openai.OpenAI(api_key=openai_api_key)
                self.openai_enabled = True
            except AttributeError:
                log.warning(
                    "OpenAI client not available, using legacy OpenAI configuration"
                )
                openai.api_key = openai_api_key
                self.openai_client = None
                self.openai_enabled = True
        elif os.getenv("OPENAI_API_KEY"):
            try:
                self.openai_client = openai.OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
                self.openai_enabled = True
            except AttributeError:
                log.warning(
                    "OpenAI client not available, using legacy OpenAI configuration"
                )
                openai.api_key = os.getenv("OPENAI_API_KEY")
                self.openai_client = None
                self.openai_enabled = True
        else:
            self.openai_enabled = False
            self.openai_client = None
            log.warning(
                "OpenAI API key not provided. Embeddings will not be generated."
            )
        log.info(f"JSON Uploader initialized. OpenAI embeddings: {self.openai_enabled}")

    def load_json_file(self, file_path: str) -> Dict[str, Any]:
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            log.info(f"Loaded JSON file: {file_path}")
            return data
        except Exception as e:
            log.error(f"Error loading JSON file {file_path}: {e}")
            raise

    def generate_embedding(self, text: str) -> Optional[List[float]]:
        if not self.openai_enabled:
            logging.warning(
                "OpenAI API key not configured, skipping embedding generation"
            )
            return None
        try:
            if len(text) > 8000:
                text = text[:8000]
            if self.openai_client is not None:
                response = self.openai_client.embeddings.create(
                    input=text, model="text-embedding-ada-002"
                )
                embedding = response.data[0].embedding
            else:
                response = openai.Embedding.create(
                    input=text, model="text-embedding-ada-002"
                )
                embedding = response["data"][0]["embedding"]
            return embedding
        except Exception as e:
            logging.error(f"Error generating embedding: {e}")
            return None

    def flatten_test_cases_with_embeddings(
        self, user_stories_data: Dict[str, Any]
    ) -> List[Dict[str, Any]]:
        documents = []
        for user_story in user_stories_data.get("user_stories", []):
            user_story_id = user_story.get("user_story_id")
            user_story_title = user_story.get("title", "")
            user_story_description = user_story.get("description", "")
            if user_story_id and (
                user_story_id.startswith("QTM-TC-") or user_story_id.startswith("TC-")
            ):
                log.warning(
                    f"User story ID '{user_story_id}' appears to be a test case ID format. This may cause issues."
                )
                for test_case in user_story.get("test_cases", []):
                    if test_case.get("user_story_id") and (
                        not test_case.get("user_story_id").startswith("QTM-TC-")
                    ):
                        user_story_id = test_case.get("user_story_id")
                        log.info(
                            f"Using proper user story ID from test case: {user_story_id}"
                        )
                        break
            for test_case in user_story.get("test_cases", []):
                doc = {
                    "id": f"{user_story_id}_{test_case.get('test_case_id', f'tc_{len(documents)}')}",
                    "user_story_id": user_story_id,
                    "user_story_title": user_story_title,
                    "user_story_description": user_story_description,
                    "test_case_id": test_case.get("test_case_id"),
                    "test_case_title": test_case.get("test_case_title", ""),
                    "test_case_description": test_case.get("test_case_description", ""),
                    "test_priority": test_case.get("test_priority", ""),
                    "test_tag": test_case.get("test_tag", ""),
                    "test_type": test_case.get("test_type", ""),
                    "sub_type": test_case.get("sub_type", ""),
                    "expected_result": test_case.get("expected_result", ""),
                    "status": test_case.get("status", "Pending"),
                    "test_objective": test_case.get(
                        "Testcase TC_Objective(Plain Text)", ""
                    ),
                    "automation_hints": test_case.get("automation_hints", []),
                    "test_data": test_case.get("test_data", {}),
                    "created_date": test_case.get("created_date", ""),
                    "created_date": datetime.now().isoformat(),
                    "upload_timestamp": datetime.now().isoformat(),
                }
                test_steps = test_case.get("test_steps", {})
                if isinstance(test_steps, dict):
                    plain_english_steps = test_steps.get("plain_english", [])
                    bdd_steps = test_steps.get("bdd", [])
                    if isinstance(plain_english_steps, list):
                        doc["test_steps_text"] = " ".join(plain_english_steps)
                    else:
                        doc["test_steps_text"] = str(plain_english_steps)
                    if isinstance(bdd_steps, list):
                        doc["bdd_steps_text"] = " ".join(bdd_steps)
                    else:
                        doc["bdd_steps_text"] = str(bdd_steps)
                elif isinstance(test_steps, list):
                    doc["test_steps_text"] = " ".join(test_steps)
                else:
                    doc["test_steps_text"] = str(test_steps)
                preconditions = test_case.get("preconditions", [])
                if isinstance(preconditions, list):
                    doc["preconditions_text"] = " ".join(preconditions)
                else:
                    doc["preconditions_text"] = str(preconditions)
                test_objective = doc.get("test_objective", "")
                automation_hints = doc.get("automation_hints", [])
                if isinstance(automation_hints, list):
                    automation_hints_text = " ".join(automation_hints)
                else:
                    automation_hints_text = str(automation_hints)
                combined_content = f"{doc['test_case_title']} {doc['test_case_description']} {doc['test_steps_text']} {doc['expected_result']} {doc['preconditions_text']} {test_objective} {automation_hints_text}"
                doc["test_case_content"] = combined_content
                searchable_content = (
                    f"{user_story_title} {user_story_description} {combined_content}"
                )
                doc["searchable_content"] = searchable_content
                if self.openai_enabled:
                    embedding = self.generate_embedding(combined_content)
                    if embedding:
                        doc["content_vector"] = embedding
                        log.debug(
                            f"Added embedding for test case: {doc['test_case_id']}"
                        )
                documents.append(doc)
        return documents

    def upload_documents_to_index(
        self, documents: List[Dict[str, Any]], index_name: str
    ) -> Dict[str, Any]:
        try:
            schema = get_index_schema(self.search_endpoint, self.search_key, index_name)
            if schema:
                log.info(f"Found index schema with {schema['field_count']} fields")
                log.info(f"Available fields: {list(schema['fields'].keys())}")
            else:
                log.warning(
                    "Could not get index schema, proceeding with original documents"
                )
                schema = None
            search_client = SearchClient(
                endpoint=self.search_endpoint,
                index_name=index_name,
                credential=self.credential,
            )
            if schema:
                adapted_documents = []
                for doc in documents:
                    adapted_doc = adapt_document_to_schema(doc, schema)
                    if adapted_doc:
                        adapted_documents.append(adapted_doc)
                    else:
                        log.warning(
                            f"Could not adapt document {doc.get('id', 'unknown')} to schema"
                        )
                documents = adapted_documents
                log.info(
                    f"Adapted {len(adapted_documents)} documents to match index schema"
                )
            batch_size = 50
            total_uploaded = 0
            total_failed = 0
            failed_docs = []
            for i in range(0, len(documents), batch_size):
                batch = documents[i : i + batch_size]
                result = search_client.upload_documents(batch)
                batch_uploaded = 0
                for doc_result in result:
                    if doc_result.succeeded:
                        batch_uploaded += 1
                    else:
                        total_failed += 1
                        failed_docs.append(
                            {"id": doc_result.key, "error": doc_result.status_code}
                        )
                        log.error(
                            f"Failed to upload document: {doc_result.key} - {doc_result.status_code}"
                        )
                total_uploaded += batch_uploaded
                log.info(
                    f"Uploaded batch {i // batch_size + 1}: {batch_uploaded}/{len(batch)} documents"
                )
            return {
                "success": True,
                "total_documents": len(documents),
                "uploaded": total_uploaded,
                "failed": total_failed,
                "failed_documents": failed_docs,
                "index_name": index_name,
                "schema_adapted": schema is not None,
            }
        except Exception as e:
            log.error(f"Error uploading documents: {e}")
            return {
                "success": False,
                "error": str(e),
                "total_documents": len(documents),
                "uploaded": 0,
                "failed": len(documents),
            }

    def process_json_file(
        self, file_path: str, index_name: str, generate_embeddings: bool = True
    ) -> Dict[str, Any]:
        try:
            log.info(f"Processing JSON file: {file_path}")
            json_data = self.load_json_file(file_path)
            log.info("Flattening test cases...")
            documents = self.flatten_test_cases_with_embeddings(json_data)
            if not generate_embeddings:
                for doc in documents:
                    if "content_vector" in doc:
                        del doc["content_vector"]
                log.info("Embeddings disabled by user request")
            log.info(f"Uploading {len(documents)} documents to index: {index_name}")
            result = self.upload_documents_to_index(documents, index_name)
            result["file_path"] = file_path
            result["file_size"] = os.path.getsize(file_path)
            result["embeddings_generated"] = generate_embeddings and self.openai_enabled
            result["processing_timestamp"] = datetime.now().isoformat()
            return result
        except Exception as e:
            log.error(f"Error processing file {file_path}: {e}")
            return {
                "success": False,
                "error": str(e),
                "file_path": file_path,
                "processing_timestamp": datetime.now().isoformat(),
            }


def get_azure_search_config():
    endpoint = os.getenv("AZURE_SEARCH_ENDPOINT", "").rstrip("/")
    admin_key = os.getenv("AZURE_SEARCH_ADMIN_KEY", "")
    index_name = os.getenv("AZURE_SEARCH_INDEX", "test_jira")
    service_name = ""
    if endpoint and ".search.windows.net" in endpoint:
        try:
            from urllib.parse import urlparse
            host = urlparse(endpoint).netloc
            service_name = host.split(".search.windows.net")[0] if host else ""
        except Exception:
            service_name = os.getenv("AZURE_SEARCH_SERVICE", "")
    else:
        service_name = os.getenv("AZURE_SEARCH_SERVICE", "")
    search_endpoint = f"https://{service_name}.search.windows.net" if service_name else endpoint
    if not admin_key and not service_name:
        return None
    return {
        "search_endpoint": search_endpoint,
        "search_key": admin_key,
        "default_index_name": index_name,
        "search_service_name": service_name,
    }


def get_openai_config() -> Dict[str, str]:
    api_key = os.getenv("AZURE_OPENAI_API_KEY") or os.getenv("OPENAI_API_KEY")
    api_base = (os.getenv("AZURE_OPENAI_API_BASE") or os.getenv("AZURE_OPENAI_ENDPOINT") or "").rstrip("/")
    return {
        "api_key": api_key or "",
        "api_base": api_base,
        "api_version": os.getenv("AZURE_OPENAI_API_VERSION", "2023-07-01-preview"),
        "api_type": os.getenv("OPENAI_API_TYPE", "azure"),
    }


def get_index_schema(
    search_endpoint: str, search_key: str, index_name: str
) -> Dict[str, Any]:
    try:
        from azure.core.credentials import AzureKeyCredential
        from azure.search.documents.indexes import SearchIndexClient

        index_client = SearchIndexClient(
            endpoint=search_endpoint, credential=AzureKeyCredential(search_key)
        )
        index = index_client.get_index(index_name)
        fields_info = {}
        for field in index.fields:
            fields_info[field.name] = {
                "type": str(field.type),
                "searchable": getattr(field, "searchable", False),
                "filterable": getattr(field, "filterable", False),
                "sortable": getattr(field, "sortable", False),
                "facetable": getattr(field, "facetable", False),
            }
        return {
            "index_name": index_name,
            "fields": fields_info,
            "field_count": len(fields_info),
        }
    except Exception as e:
        log.error(f"Error getting index schema: {e}")
        return None


def format_date_for_azure(date_value: Any) -> str:
    try:
        if isinstance(date_value, str):
            parsed_date = datetime.fromisoformat(date_value.replace("Z", "+00:00"))
        elif isinstance(date_value, datetime):
            parsed_date = date_value
        else:
            parsed_date = datetime.now(timezone.utc)
        if parsed_date.tzinfo is None:
            parsed_date = parsed_date.replace(tzinfo=timezone.utc)
        return parsed_date.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    except Exception:
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def adapt_document_to_schema(
    document: Dict[str, Any], schema: Dict[str, Any]
) -> Dict[str, Any]:
    available_fields = schema.get("fields", {}).keys()
    adapted_doc = {}
    field_mapping = {
        "id": "id",
        "test_case_content": "content",
        "content_vector": "content_vector",
        "created_date": "createdDate",
        "upload_timestamp": "updatedDate",
        "searchable_content": "context",
    }
    for our_field, schema_field in field_mapping.items():
        if schema_field in available_fields and our_field in document:
            if schema_field in ["createdDate", "updatedDate"]:
                adapted_doc[schema_field] = format_date_for_azure(document[our_field])
            else:
                adapted_doc[schema_field] = document[our_field]
    if "content" in available_fields:
        content_parts = []
        if "test_case_title" in document:
            content_parts.append(f"Title: {document['test_case_title']}")
        if "test_case_description" in document:
            content_parts.append(f"Description: {document['test_case_description']}")
        if "test_steps_text" in document:
            content_parts.append(f"Steps: {document['test_steps_text']}")
        if "expected_result" in document:
            content_parts.append(f"Expected: {document['expected_result']}")
        if content_parts:
            adapted_doc["content"] = " | ".join(content_parts)
    if "context" in available_fields:
        context_parts = []
        if "user_story_title" in document:
            context_parts.append(f"User Story: {document['user_story_title']}")
        if "user_story_description" in document:
            context_parts.append(
                f"Story Description: {document['user_story_description']}"
            )
        if "test_case_id" in document:
            context_parts.append(f"Test Case ID: {document['test_case_id']}")
        if context_parts:
            adapted_doc["context"] = " | ".join(context_parts)
    if "id" not in adapted_doc and "test_case_id" in document:
        adapted_doc["id"] = document["test_case_id"]
    current_time = datetime.now(timezone.utc)
    formatted_time = current_time.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    if "createdDate" not in adapted_doc:
        adapted_doc["createdDate"] = formatted_time
    if "updatedDate" not in adapted_doc:
        adapted_doc["updatedDate"] = formatted_time
    return adapted_doc


def main():
    azure_config = get_azure_search_config()
    if not azure_config:
        print("Failed to load Azure Search configuration")
        return
    openai_config = get_openai_config()
    if not openai_config:
        print("Failed to load OpenAI configuration")
        return
    AZURE_SEARCH_ENDPOINT = azure_config["search_endpoint"]
    AZURE_SEARCH_KEY = azure_config["search_key"]
    DEFAULT_INDEX_NAME = azure_config["default_index_name"]
    OPENAI_API_KEY = openai_config["api_key"]
    OPENAI_API_BASE = openai_config["api_base"]
    OPENAI_API_VERSION = openai_config["api_version"]
    test_file = "templates/final_output.json"
    print("=" * 80)
    print("JSON TO AZURE UPLOADER WITH EMBEDDINGS")
    print("=" * 80)
    print(f"Azure Search Service: {azure_config['search_service_name']}")
    print(f"Azure Search Endpoint: {AZURE_SEARCH_ENDPOINT}")
    print(f"Default Index Name: {DEFAULT_INDEX_NAME}")
    print(f"OpenAI API Key: {('Configured' if OPENAI_API_KEY else 'Not configured')}")
    import sys

    custom_index_name = DEFAULT_INDEX_NAME
    if len(sys.argv) > 1:
        custom_index_name = sys.argv[1]
        print(f"Using custom index name: {custom_index_name}")
    else:
        print(f"Using default index name: {DEFAULT_INDEX_NAME}")
        print(
            "To use a custom index name, run: python json_to_azure_uploader.py <index_name>"
        )
    uploader = JSONToAzureUploader(
        search_endpoint=AZURE_SEARCH_ENDPOINT,
        search_key=AZURE_SEARCH_KEY,
        openai_api_key=OPENAI_API_KEY,
        openai_api_base=OPENAI_API_BASE,
        openai_api_version=OPENAI_API_VERSION,
    )
    print(f"\nProcessing file: {test_file}")
    result = uploader.process_json_file(
        file_path=test_file, index_name=custom_index_name, generate_embeddings=True
    )
    print("\n" + "=" * 50)
    print("UPLOAD RESULTS")
    print("=" * 50)
    if result["success"]:
        print("SUCCESS: Upload completed!")
        print(f"   Total documents: {result['total_documents']}")
        print(f"   Uploaded: {result['uploaded']}")
        print(f"   Failed: {result['failed']}")
        print(f"   Index: {result['index_name']}")
        print(f"   Embeddings: {('Yes' if result['embeddings_generated'] else 'No')}")
        if result["failed_documents"]:
            print("\nFailed documents:")
            for doc in result["failed_documents"]:
                print(f"   - {doc['id']}: {doc['error']}")
    else:
        print(f"FAILED: {result.get('error', 'Unknown error')}")
    print(f"\nProcessing time: {result['processing_timestamp']}")


if __name__ == "__main__":
    main()
