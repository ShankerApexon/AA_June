import json
import os
import sys
from datetime import datetime
from typing import Any, Dict, List

_backend_dir = os.path.dirname(os.path.abspath(__file__))
_project_root = os.path.dirname(_backend_dir)
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)
if _backend_dir not in sys.path:
    sys.path.insert(0, _backend_dir)

from config.aws_settings import (
    get_aws_bedrock_config,
    get_aws_opensearch_config,
    load_aws_settings,
)
from connectors.aws_bedrock_embedding import get_aws_bedrock_embedding
from connectors.aws_opensearch_vector import get_aws_opensearch_vector
from logger import putlog
from utils.aws_vector_utils import get_aws_vector_utils

log = putlog(__file__)


class JSONToAWSUploader:

    def __init__(self):
        self.settings = load_aws_settings()
        self.bedrock_config = get_aws_bedrock_config()
        self.opensearch_config = get_aws_opensearch_config()
        self.embedding_service = None
        self.vector_service = None
        self.vector_utils = get_aws_vector_utils()
        self._initialize_services()
        log.info("AWS JSON Uploader initialized")

    def _initialize_services(self):
        try:
            region = self.bedrock_config.get("Region", "ap-southeast-1")
            model_id = self.bedrock_config.get("ModelId", "amazon.titan-embed-text-v1")
            self.embedding_service = get_aws_bedrock_embedding(
                region_name=region, model_id=model_id
            )
            opensearch_endpoint = self.opensearch_config.get("Endpoint", "")
            index_name = self.opensearch_config.get("IndexName", "test-cases-vector")
            if opensearch_endpoint:
                self.vector_service = get_aws_opensearch_vector(
                    opensearch_endpoint=opensearch_endpoint,
                    region_name=region,
                    index_name=index_name,
                )
            else:
                log.warning("OpenSearch endpoint not configured")
            log.info("AWS services initialized successfully")
        except Exception as e:
            log.error(f"Error initializing AWS services: {e}")
            raise

    def load_json_file(self, file_path: str) -> Dict[str, Any]:
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            log.info(f"Loaded JSON file: {file_path}")
            return data
        except Exception as e:
            log.error(f"Error loading JSON file {file_path}: {e}")
            raise

    def generate_embeddings_for_test_cases(
        self, test_cases: List[Dict[str, Any]]
    ) -> List[List[float]]:
        try:
            embeddings = []
            for i, test_case in enumerate(test_cases):
                test_steps = test_case.get("test_steps", {})
                if isinstance(test_steps, dict):
                    test_steps_text = " ".join(test_steps.get("plain_english", []))
                else:
                    test_steps_text = (
                        " ".join(test_steps)
                        if isinstance(test_steps, list)
                        else str(test_steps)
                    )
                combined_content = f"{test_case.get('test_case_title', '')} {test_case.get('test_case_description', '')} {test_steps_text} {test_case.get('expected_result', '')}"
                embedding = self.embedding_service.generate_embedding(combined_content)
                if embedding:
                    embeddings.append(embedding)
                    log.debug(
                        f"Generated embedding for test case {i + 1}/{len(test_cases)}"
                    )
                else:
                    log.warning(f"Failed to generate embedding for test case {i + 1}")
                    embeddings.append([])
            log.info(
                f"Generated {len(embeddings)} embeddings for {len(test_cases)} test cases"
            )
            return embeddings
        except Exception as e:
            log.error(f"Error generating embeddings: {e}")
            return []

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
            test_cases = user_story.get("test_cases", [])
            if test_cases:
                embeddings = self.generate_embeddings_for_test_cases(test_cases)
            else:
                embeddings = []
            for i, test_case in enumerate(test_cases):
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
                doc["content"] = combined_content
                searchable_content = (
                    f"{user_story_title} {user_story_description} {combined_content}"
                )
                doc["searchable_content"] = searchable_content
                if i < len(embeddings) and embeddings[i]:
                    doc["content_vector"] = embeddings[i]
                    log.debug(f"Added embedding for test case: {doc['test_case_id']}")
                else:
                    log.warning(
                        f"No embedding available for test case: {doc['test_case_id']}"
                    )
                documents.append(doc)
        return documents

    def upload_documents_to_aws(
        self, documents: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        try:
            if not self.vector_service:
                return {
                    "success": False,
                    "error": "OpenSearch service not initialized",
                    "total_documents": len(documents),
                    "uploaded": 0,
                    "failed": len(documents),
                }
            vector_dimensions = self.opensearch_config.get("VectorDimensions", 1024)
            similarity_metric = self.opensearch_config.get("SimilarityMetric", "cosine")
            if not self.vector_service.create_vector_index(
                vector_dimensions=vector_dimensions, similarity_metric=similarity_metric
            ):
                log.error("Failed to create vector index")
                return {
                    "success": False,
                    "error": "Failed to create vector index",
                    "total_documents": len(documents),
                    "uploaded": 0,
                    "failed": len(documents),
                }
            batch_size = self.opensearch_config.get("BatchSize", 100)
            result = self.vector_service.index_documents_batch(documents, batch_size)
            log.info(
                f"AWS upload completed: {result['indexed']} indexed, {result['failed']} failed"
            )
            return result
        except Exception as e:
            log.error(f"Error uploading documents to AWS: {e}")
            return {
                "success": False,
                "error": str(e),
                "total_documents": len(documents),
                "uploaded": 0,
                "failed": len(documents),
            }

    def process_json_file(
        self, file_path: str, generate_embeddings: bool = True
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
            log.info(f"Uploading {len(documents)} documents to AWS OpenSearch")
            result = self.upload_documents_to_aws(documents)
            result["file_path"] = file_path
            result["file_size"] = os.path.getsize(file_path)
            result["embeddings_generated"] = (
                generate_embeddings and self.embedding_service is not None
            )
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


def main():
    settings = load_aws_settings()
    bedrock_config = get_aws_bedrock_config()
    opensearch_config = get_aws_opensearch_config()
    print("=" * 80)
    print("JSON TO AWS OPENSEARCH UPLOADER WITH EMBEDDINGS")
    print("=" * 80)
    print(f"AWS Region: {bedrock_config.get('Region', 'ap-southeast-1')}")
    print(
        f"Bedrock Model: {bedrock_config.get('ModelId', 'amazon.titan-embed-text-v1')}"
    )
    print(f"OpenSearch Endpoint: {opensearch_config.get('Endpoint', 'Not configured')}")
    print(
        f"OpenSearch Index: {opensearch_config.get('IndexName', 'test-cases-vector')}"
    )
    test_file = "templates/final_output.json"
    import sys

    if len(sys.argv) > 1:
        test_file = sys.argv[1]
        print(f"Using custom file: {test_file}")
    else:
        print(f"Using default file: {test_file}")
        print("To use a custom file, run: python json_to_aws_uploader.py <file_path>")
    try:
        uploader = JSONToAWSUploader()
        print(f"\nProcessing file: {test_file}")
        result = uploader.process_json_file(
            file_path=test_file, generate_embeddings=True
        )
        print("\n" + "=" * 50)
        print("AWS UPLOAD RESULTS")
        print("=" * 50)
        if result["success"]:
            print("SUCCESS: Upload completed!")
            print(f"   Total documents: {result['total_documents']}")
            print(f"   Uploaded: {result['uploaded']}")
            print(f"   Failed: {result['failed']}")
            print(
                f"   Embeddings: {('Yes' if result['embeddings_generated'] else 'No')}"
            )
            if result.get("failed_documents"):
                print("\nFailed documents:")
                for doc in result["failed_documents"]:
                    print(f"   - {doc['id']}: {doc['error']}")
        else:
            print(f"FAILED: {result.get('error', 'Unknown error')}")
        print(f"\nProcessing time: {result['processing_timestamp']}")
    except Exception as e:
        print(f"Error initializing AWS uploader: {e}")
        print("Please check your AWS configuration and credentials.")


if __name__ == "__main__":
    main()
