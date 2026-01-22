import json
import os
import sys
from datetime import datetime, timezone
from typing import Any, Dict, List

from aws.config.aws_settings import load_aws_settings
from aws.connectors.aws_bedrock_embedding import get_aws_bedrock_embedding
from aws.utils.aws_vector_utils import get_aws_vector_utils

sys.path.append(os.path.join(os.path.dirname(os.path.dirname(__file__)), "backend"))


class BedrockOnlyUploader:

    def __init__(self):
        self.settings = load_aws_settings()
        self.bedrock_config = self.settings.get("AWSBedrock", {})
        self.vector_utils = get_aws_vector_utils()
        region = self.bedrock_config.get("Region", "ap-south-1")
        model_id = self.bedrock_config.get("ModelId", "amazon.titan-embed-text-v2:0")
        self.embedding_service = get_aws_bedrock_embedding(
            region_name=region, model_id=model_id
        )
        self.storage_path = "backend/vector_storage"
        self.index_file = os.path.join(self.storage_path, "vector_index.json")
        print("Bedrock-only uploader initialized")
        print(f"   Model: {model_id}")
        print(f"   Storage: {self.storage_path}")

    def load_json_file(self, file_path: str) -> Dict[str, Any]:
        with open(file_path, "r", encoding="utf-8") as f:
            return json.load(f)

    def generate_embeddings_for_test_cases(
        self, test_cases: List[Dict[str, Any]]
    ) -> List[List[float]]:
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
                print(f"Generated embedding {i + 1}/{len(test_cases)}")
            else:
                print(f"Failed to generate embedding {i + 1}")
                embeddings.append([])
        return embeddings

    def save_to_local_storage(self, documents: List[Dict[str, Any]]) -> bool:
        try:
            if os.path.exists(self.index_file):
                with open(self.index_file, "r") as f:
                    index_data = json.load(f)
            else:
                index_data = {
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "documents": [],
                    "total_documents": 0,
                    "vector_dimensions": 1024,
                }
            for doc in documents:
                doc["indexed_at"] = datetime.now(timezone.utc).isoformat()
                index_data["documents"].append(doc)
            index_data["total_documents"] = len(index_data["documents"])
            index_data["updated_at"] = datetime.now(timezone.utc).isoformat()
            with open(self.index_file, "w") as f:
                json.dump(index_data, f, indent=2)
            print(f"Saved {len(documents)} documents to local storage")
            return True
        except Exception as e:
            print(f"Error saving to local storage: {e}")
            return False

    def process_json_file(self, file_path: str) -> Dict[str, Any]:
        try:
            print(f"Processing: {file_path}")
            json_data = self.load_json_file(file_path)
            all_documents = []
            for user_story in json_data.get("user_stories", []):
                test_cases = user_story.get("test_cases", [])
                if test_cases:
                    embeddings = self.generate_embeddings_for_test_cases(test_cases)
                    for i, test_case in enumerate(test_cases):
                        doc = {
                            "id": f"{user_story.get('user_story_id', 'unknown')}_{test_case.get('test_case_id', f'tc_{i}')}",
                            "user_story_id": user_story.get("user_story_id", ""),
                            "user_story_title": user_story.get("title", ""),
                            "test_case_id": test_case.get("test_case_id", ""),
                            "test_case_title": test_case.get("test_case_title", ""),
                            "test_case_description": test_case.get(
                                "test_case_description", ""
                            ),
                            "content_vector": (
                                embeddings[i] if i < len(embeddings) else []
                            ),
                            "created_at": datetime.now(timezone.utc).isoformat(),
                        }
                        all_documents.append(doc)
            success = self.save_to_local_storage(all_documents)
            return {
                "success": success,
                "total_documents": len(all_documents),
                "embeddings_generated": True,
                "storage_type": "local",
                "storage_path": self.storage_path,
            }
        except Exception as e:
            print(f"Error processing file: {e}")
            return {"success": False, "error": str(e)}


def main():
    print("Bedrock-Only JSON Uploader")
    print("=" * 50)
    uploader = BedrockOnlyUploader()
    test_file = "templates/final_output.json"
    if len(sys.argv) > 1:
        test_file = sys.argv[1]
    print(f"Processing file: {test_file}")
    result = uploader.process_json_file(test_file)
    print("\n" + "=" * 50)
    print("RESULTS")
    print("=" * 50)
    if result["success"]:
        print("SUCCESS: Processing completed!")
        print(f"   Documents: {result['total_documents']}")
        print(f"   Embeddings: {('Yes' if result['embeddings_generated'] else 'No')}")
        print(f"   Storage: {result['storage_type']}")
        print(f"   Path: {result['storage_path']}")
    else:
        print(f"FAILED: {result.get('error', 'Unknown error')}")


if __name__ == "__main__":
    main()
