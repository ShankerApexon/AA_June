import json
import os
import sys
from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple

from logger import putlog

sys.path.append(
    os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
        "backend",
    )
)
log = putlog(__file__)


class AWSVectorUtils:

    def __init__(self):
        self.log = log

    def convert_azure_to_aws_format(
        self, azure_document: Dict[str, Any]
    ) -> Dict[str, Any]:
        try:
            aws_document = {
                "id": azure_document.get("id", ""),
                "content": azure_document.get("content", ""),
                "content_vector": azure_document.get("contentVector", []),
                "user_story_id": azure_document.get("user_story_id", ""),
                "user_story_title": azure_document.get("user_story_title", ""),
                "user_story_description": azure_document.get(
                    "user_story_description", ""
                ),
                "test_case_id": azure_document.get("test_case_id", ""),
                "test_case_title": azure_document.get("test_case_title", ""),
                "test_case_description": azure_document.get(
                    "test_case_description", ""
                ),
                "test_steps_text": azure_document.get("test_steps_text", ""),
                "expected_result": azure_document.get("expected_result", ""),
                "preconditions_text": azure_document.get("preconditions_text", ""),
                "test_priority": azure_document.get("test_priority", ""),
                "test_tag": azure_document.get("test_tag", ""),
                "test_type": azure_document.get("test_type", ""),
                "sub_type": azure_document.get("sub_type", ""),
                "status": azure_document.get("status", "Pending"),
                "created_date": azure_document.get(
                    "createdDate", datetime.now(timezone.utc).isoformat()
                ),
                "updated_date": azure_document.get(
                    "updatedDate", datetime.now(timezone.utc).isoformat()
                ),
                "searchable_content": azure_document.get("context", ""),
            }
            aws_document = {k: v for (k, v) in aws_document.items() if v is not None}
            log.debug(
                f"Converted Azure document {azure_document.get('id', 'unknown')} to AWS format"
            )
            return aws_document
        except Exception as e:
            log.error(f"Error converting Azure document to AWS format: {e}")
            return {}

    def prepare_document_for_aws(
        self,
        test_case_data: Dict[str, Any],
        embedding_vector: List[float],
        user_story_info: Dict[str, Any] = None,
    ) -> Dict[str, Any]:
        try:
            test_steps = test_case_data.get("test_steps", {})
            if isinstance(test_steps, dict):
                test_steps_text = " ".join(test_steps.get("plain_english", []))
            else:
                test_steps_text = (
                    " ".join(test_steps)
                    if isinstance(test_steps, list)
                    else str(test_steps)
                )
            combined_content = f"{test_case_data.get('test_case_title', '')} {test_case_data.get('test_case_description', '')} {test_steps_text} {test_case_data.get('expected_result', '')}"
            document = {
                "id": test_case_data.get("test_case_id", ""),
                "content": combined_content,
                "content_vector": embedding_vector,
                "user_story_id": (
                    user_story_info.get("user_story_id", "") if user_story_info else ""
                ),
                "user_story_title": (
                    user_story_info.get("title", "") if user_story_info else ""
                ),
                "user_story_description": (
                    user_story_info.get("description", "") if user_story_info else ""
                ),
                "test_case_id": test_case_data.get("test_case_id", ""),
                "test_case_title": test_case_data.get("test_case_title", ""),
                "test_case_description": test_case_data.get(
                    "test_case_description", ""
                ),
                "test_steps_text": test_steps_text,
                "expected_result": test_case_data.get("expected_result", ""),
                "preconditions_text": " ".join(test_case_data.get("preconditions", [])),
                "test_priority": test_case_data.get("test_priority", ""),
                "test_tag": test_case_data.get("test_tag", ""),
                "test_type": test_case_data.get("test_type", ""),
                "sub_type": test_case_data.get("sub_type", ""),
                "status": test_case_data.get("status", "Pending"),
                "created_date": datetime.now(timezone.utc).isoformat(),
                "updated_date": datetime.now(timezone.utc).isoformat(),
                "searchable_content": (
                    f"{user_story_info.get('title', '')} {user_story_info.get('description', '')} {combined_content}"
                    if user_story_info
                    else combined_content
                ),
            }
            document = {k: v for (k, v) in document.items() if v is not None}
            log.debug(
                f"Prepared document for AWS indexing: {document.get('id', 'unknown')}"
            )
            return document
        except Exception as e:
            log.error(f"Error preparing document for AWS: {e}")
            return {}

    def batch_prepare_documents(
        self,
        test_cases_data: List[Dict[str, Any]],
        embedding_vectors: List[List[float]],
        user_stories_info: List[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        try:
            documents = []
            for i, test_case in enumerate(test_cases_data):
                user_story_info = (
                    user_stories_info[i]
                    if user_stories_info and i < len(user_stories_info)
                    else None
                )
                embedding_vector = (
                    embedding_vectors[i] if i < len(embedding_vectors) else []
                )
                document = self.prepare_document_for_aws(
                    test_case_data=test_case,
                    embedding_vector=embedding_vector,
                    user_story_info=user_story_info,
                )
                if document:
                    documents.append(document)
            log.info(f"Prepared {len(documents)} documents for AWS indexing")
            return documents
        except Exception as e:
            log.error(f"Error batch preparing documents: {e}")
            return []

    def validate_embedding_vector(
        self, vector: List[float], expected_dimensions: int = 1024
    ) -> bool:
        try:
            if not vector or not isinstance(vector, list):
                log.error("Invalid vector: not a list")
                return False
            if len(vector) != expected_dimensions:
                log.error(
                    f"Invalid vector dimensions: {len(vector)}, expected {expected_dimensions}"
                )
                return False
            if not all((isinstance(x, (int, float)) for x in vector)):
                log.error("Invalid vector: contains non-numeric values")
                return False
            log.debug(f"Vector validation passed: {len(vector)} dimensions")
            return True
        except Exception as e:
            log.error(f"Error validating vector: {e}")
            return False

    def calculate_similarity_score(
        self, vector1: List[float], vector2: List[float]
    ) -> float:
        try:
            import numpy as np

            v1 = np.array(vector1)
            v2 = np.array(vector2)
            dot_product = np.dot(v1, v2)
            norm1 = np.linalg.norm(v1)
            norm2 = np.linalg.norm(v2)
            if norm1 == 0 or norm2 == 0:
                return 0.0
            similarity = dot_product / (norm1 * norm2)
            return float(similarity)
        except Exception as e:
            log.error(f"Error calculating similarity: {e}")
            return 0.0

    def find_duplicate_candidates(
        self, documents: List[Dict[str, Any]], similarity_threshold: float = 0.8
    ) -> List[Tuple[int, int, float]]:
        try:
            duplicate_candidates = []
            for i in range(len(documents)):
                for j in range(i + 1, len(documents)):
                    doc1 = documents[i]
                    doc2 = documents[j]
                    if "content_vector" in doc1 and "content_vector" in doc2:
                        similarity = self.calculate_similarity_score(
                            doc1["content_vector"], doc2["content_vector"]
                        )
                        if similarity >= similarity_threshold:
                            duplicate_candidates.append((i, j, similarity))
                            log.debug(
                                f"Found duplicate candidate: {doc1.get('id', i)} and {doc2.get('id', j)} (similarity: {similarity:.3f})"
                            )
            log.info(f"Found {len(duplicate_candidates)} duplicate candidates")
            return duplicate_candidates
        except Exception as e:
            log.error(f"Error finding duplicate candidates: {e}")
            return []

    def export_azure_data(
        self, azure_documents: List[Dict[str, Any]], output_file: str
    ) -> bool:
        try:
            export_data = {
                "export_timestamp": datetime.now(timezone.utc).isoformat(),
                "source": "azure_cognitive_search",
                "total_documents": len(azure_documents),
                "documents": azure_documents,
            }
            with open(output_file, "w", encoding="utf-8") as f:
                json.dump(export_data, f, indent=2, ensure_ascii=False)
            log.info(
                f"Exported {len(azure_documents)} Azure documents to {output_file}"
            )
            return True
        except Exception as e:
            log.error(f"Error exporting Azure data: {e}")
            return False

    def import_azure_data(self, input_file: str) -> List[Dict[str, Any]]:
        try:
            with open(input_file, "r", encoding="utf-8") as f:
                import_data = json.load(f)
            documents = import_data.get("documents", [])
            log.info(f"Imported {len(documents)} Azure documents from {input_file}")
            return documents
        except Exception as e:
            log.error(f"Error importing Azure data: {e}")
            return []


def get_aws_vector_utils():
    return AWSVectorUtils()


if __name__ == "__main__":
    print("🧪 Testing AWS Vector Utilities")
    print("=" * 50)
    utils = get_aws_vector_utils()
    test_vector = [0.1, 0.2, 0.3] * 341
    test_vector.append(0.4)
    if utils.validate_embedding_vector(test_vector, 1024):
        print("✅ Vector validation test passed")
    else:
        print("❌ Vector validation test failed")
    vector1 = [1.0, 0.0, 0.0]
    vector2 = [0.0, 1.0, 0.0]
    similarity = utils.calculate_similarity_score(vector1, vector2)
    print(f"✅ Similarity calculation test: {similarity:.3f}")
    test_case = {
        "test_case_id": "TC-001",
        "test_case_title": "Test Login",
        "test_case_description": "Test user login functionality",
        "test_steps": ["Step 1", "Step 2"],
        "expected_result": "User should be logged in",
    }
    test_embedding = [0.1] * 1024
    document = utils.prepare_document_for_aws(test_case, test_embedding)
    if document and "id" in document:
        print("✅ Document preparation test passed")
    else:
        print("❌ Document preparation test failed")
    print("🎉 AWS Vector Utilities testing completed!")


def convert_azure_to_aws_format(azure_document: Dict) -> Dict:
    try:
        aws_document = {
            "id": azure_document.get("id", ""),
            "user_story_id": azure_document.get("user_story_id", ""),
            "user_story_title": azure_document.get("user_story_title", ""),
            "test_case_id": azure_document.get("test_case_id", ""),
            "test_case_title": azure_document.get("test_case_title", ""),
            "test_case_description": azure_document.get("test_case_description", ""),
            "content_vector": azure_document.get("content_vector", []),
            "created_at": azure_document.get(
                "created_at", datetime.now(timezone.utc).isoformat()
            ),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        return aws_document
    except Exception as e:
        log.error(f"Error converting Azure to AWS format: {str(e)}")
        return azure_document


def validate_vector_dimensions(
    vector: List[float], expected_dimensions: int = 1024
) -> bool:
    try:
        if not isinstance(vector, list):
            return False
        if len(vector) != expected_dimensions:
            return False
        for element in vector:
            if not isinstance(element, (int, float)):
                return False
        return True
    except Exception as e:
        log.error(f"Error validating vector dimensions: {str(e)}")
        return False
