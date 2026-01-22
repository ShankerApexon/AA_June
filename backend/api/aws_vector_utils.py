import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Dict, List, Optional

from connectors.aws_bedrock_embedding import get_aws_bedrock_embedding
from connectors.aws_opensearch_vector import get_aws_opensearch_vector
from logger import putlog

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
log = putlog(__name__)


def create_vector_aws_bedrock(
    user_story_id: str,
    context_content: Optional[str] = None,
    test_cases_data: Optional[Dict] = None,
) -> bool:
    try:
        log.info(f"Creating AWS vector embeddings for user story ID: {user_story_id}")
        config_paths = [
            os.path.join(
                os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                "config",
                "app.setting.json",
            ),
            "config/app.setting.json",
            "../config/app.setting.json",
            "../../config/app.setting.json",
        ]
        config = None
        for path in config_paths:
            if os.path.exists(path):
                log.info(f"Loading AWS configuration from: {path}")
                with open(path, "r") as f:
                    config = json.load(f)
                break
        if not config:
            log.error("Could not find configuration file")
            return False
        aws_config = config.get("AWS", {})
        bedrock_config = config.get("AWSBedrock", {})
        opensearch_config = config.get("AWSOpenSearch", {})
        region_name = aws_config.get("Region", "ap-south-1")
        model_id = bedrock_config.get("ModelId", "amazon.titan-embed-text-v2:0")
        opensearch_endpoint = opensearch_config.get("Endpoint")
        index_name = opensearch_config.get("IndexName", "test-cases-vector1")
        log.info(f"Initializing AWS Bedrock embedding service with model: {model_id}")
        embedding_service = get_aws_bedrock_embedding(
            region_name=region_name, model_id=model_id
        )
        possible_paths = [
            f"jsonfiles/user_stories_jsons/{user_story_id}_user_story.json",
            f"./jsonfiles/user_stories_jsons/{user_story_id}_user_story.json",
            f"../jsonfiles/user_stories_jsons/{user_story_id}_user_story.json",
            f"../../jsonfiles/user_stories_jsons/{user_story_id}_user_story.json",
            f"backend/jsonfiles/user_stories_jsons/{user_story_id}_user_story.json",
        ]
        user_story_path = None
        for path in possible_paths:
            if os.path.exists(path):
                user_story_path = path
                log.info(f"Found user story file at: {path}")
                break
        if test_cases_data:
            log.info(f"Using provided test cases data for user story: {user_story_id}")
            user_story_data = test_cases_data
        elif not user_story_path:
            log.error(f"User story file not found for ID: {user_story_id}")
            user_story_data = {
                "user_stories": [
                    {
                        "user_story_id": user_story_id,
                        "title": f"User Story {user_story_id}",
                        "description": "Generated from context content",
                        "test_cases": [],
                    }
                ]
            }
        else:
            try:
                with open(user_story_path, "r", encoding="utf-8") as f:
                    user_story_data = json.load(f)
                log.info(f"Successfully loaded user story data from: {user_story_path}")
            except Exception as e:
                log.error(f"Error loading JSON file: {str(e)}")
                user_story_data = {
                    "user_stories": [
                        {
                            "user_story_id": user_story_id,
                            "title": f"User Story {user_story_id}",
                            "description": "Generated from context content",
                            "test_cases": [],
                        }
                    ]
                }
        if context_content:
            log.info("Adding context content to user story data")
            user_story_data["context_content"] = context_content
        all_documents = []

        def generate_embedding_for_test_case(
            test_case, user_story_id, user_story_title, user_story, doc_index
        ):
            try:
                title = (
                    test_case.get("title", "")
                    or test_case.get("test_case_title", "")
                    or test_case.get("test_case_name", "")
                    or ""
                )
                description = (
                    test_case.get("description", "")
                    or test_case.get("test_case_description", "")
                    or test_case.get("test_case_summary", "")
                    or ""
                )
                combined_content = f"{title} {description}".strip()
                if not combined_content:
                    log.warning(
                        f"Skipping test case with no content: {test_case.get('test_case_id', 'unknown')}"
                    )
                    return None
                embedding = embedding_service.generate_embedding(combined_content)
                if embedding is None:
                    log.warning(
                        f"Failed to generate embedding for test case: {test_case.get('test_case_id', 'unknown')}"
                    )
                    return None
                doc = {
                    "id": f"{user_story_id}_{test_case.get('test_case_id', f'tc_{doc_index}')}",
                    "user_story_id": user_story_id,
                    "user_story_title": user_story_title,
                    "user_story_description": user_story.get("description", ""),
                    "test_case_id": test_case.get("test_case_id", ""),
                    "test_case_title": title,
                    "test_case_description": description,
                    "content": combined_content,
                    "content_vector": embedding,
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                    "indexed_at": datetime.now(timezone.utc).isoformat(),
                }
                return doc
            except Exception as e:
                log.error(f"Error generating embedding for test case: {str(e)}")
                return None

        doc_index = 0
        for user_story in user_story_data.get("user_stories", []):
            user_story_id = user_story.get("user_story_id", "")
            user_story_title = user_story.get("title", "")
            test_cases = user_story.get("test_cases", [])
            if test_cases:
                log.info(
                    f"Processing {len(test_cases)} test cases for user story: {user_story_id}"
                )
                max_workers = 10
                with ThreadPoolExecutor(max_workers=max_workers) as executor:
                    futures = []
                    for test_case in test_cases:
                        future = executor.submit(
                            generate_embedding_for_test_case,
                            test_case,
                            user_story_id,
                            user_story_title,
                            user_story,
                            doc_index,
                        )
                        futures.append((future, doc_index))
                        doc_index += 1
                    for future, idx in futures:
                        try:
                            doc = future.result()
                            if doc:
                                all_documents.append(doc)
                        except Exception as e:
                            log.error(f"Error processing test case: {str(e)}")
                            continue
        if not all_documents:
            log.warning("No documents to upload")
            return False
        log.info(f"Generated {len(all_documents)} documents with embeddings")
        success = False
        if opensearch_endpoint:
            try:
                log.info(f"Attempting to upload to OpenSearch: {opensearch_endpoint}")
                vector_service = get_aws_opensearch_vector(
                    opensearch_endpoint=opensearch_endpoint,
                    region_name=region_name,
                    index_name=index_name,
                )
                vector_service.create_vector_index(
                    vector_dimensions=1024, similarity_metric="cosine"
                )
                result = vector_service.index_documents_batch(all_documents)
                if result:
                    log.info(
                        f"Successfully uploaded {len(all_documents)} documents to OpenSearch"
                    )
                    success = True
                else:
                    log.warning(
                        "OpenSearch upload failed, falling back to local storage"
                    )
            except Exception as e:
                log.warning(
                    f"OpenSearch upload failed: {str(e)}, falling back to local storage"
                )
        if not success:
            try:
                log.info("Uploading to local storage as fallback")
                success = save_to_local_storage(all_documents)
                if success:
                    log.info(
                        f"Successfully saved {len(all_documents)} documents to local storage"
                    )
                else:
                    log.error("Failed to save to local storage")
            except Exception as e:
                log.error(f"Error saving to local storage: {str(e)}")
                return False
        return success
    except Exception as e:
        import traceback

        log.error(f"Error creating AWS vector for {user_story_id}: {str(e)}")
        log.error(traceback.format_exc())
        return False


def create_vector_aws_bedrock_with_index(
    user_story_id: str,
    context_content: Optional[str] = None,
    test_cases_data: Optional[Dict] = None,
    index_name: Optional[str] = None,
) -> bool:
    try:
        log.info(f"Creating AWS vector embeddings for user story ID: {user_story_id} with index: {index_name}")
        
        config_paths = [
            os.path.join(
                os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                "config",
                "app.setting.json",
            ),
            "config/app.setting.json",
            "../config/app.setting.json",
            "../../config/app.setting.json",
        ]
        config = None
        for path in config_paths:
            if os.path.exists(path):
                log.info(f"Loading AWS configuration from: {path}")
                with open(path, "r") as f:
                    config = json.load(f)
                break
                
        if not config:
            log.error("Could not find configuration file")
            return False
            
        aws_config = config.get("AWS", {})
        bedrock_config = config.get("AWSBedrock", {})
        opensearch_config = config.get("AWSOpenSearch", {})
        
        region_name = aws_config.get("Region", "ap-south-1")
        model_id = bedrock_config.get("ModelId", "amazon.titan-embed-text-v2:0")
        opensearch_endpoint = opensearch_config.get("Endpoint")
        
        # Use provided index_name or fall back to config
        target_index = index_name or opensearch_config.get("IndexName", "test-cases-vector1")
        log.info(f"Target index: {target_index}")
        
        log.info(f"Initializing AWS Bedrock embedding service with model: {model_id}")
        embedding_service = get_aws_bedrock_embedding(
            region_name=region_name, model_id=model_id
        )
        
        # Use provided data or load from file
        if test_cases_data:
            log.info(f"Using provided test cases data for user story: {user_story_id}")
            user_story_data = test_cases_data
        else:
            possible_paths = [
                f"jsonfiles/user_stories_jsons/{user_story_id}_user_story.json",
                f"./jsonfiles/user_stories_jsons/{user_story_id}_user_story.json",
                f"../jsonfiles/user_stories_jsons/{user_story_id}_user_story.json",
                f"../../jsonfiles/user_stories_jsons/{user_story_id}_user_story.json",
                f"backend/jsonfiles/user_stories_jsons/{user_story_id}_user_story.json",
            ]
            user_story_path = None
            for path in possible_paths:
                if os.path.exists(path):
                    user_story_path = path
                    log.info(f"Found user story file at: {path}")
                    break
                    
            if not user_story_path:
                log.error(f"User story file not found for ID: {user_story_id}")
                user_story_data = {
                    "user_stories": [
                        {
                            "user_story_id": user_story_id,
                            "title": f"User Story {user_story_id}",
                            "description": "Generated from context content",
                            "test_cases": [],
                        }
                    ]
                }
            else:
                try:
                    with open(user_story_path, "r", encoding="utf-8") as f:
                        user_story_data = json.load(f)
                    log.info(f"Successfully loaded user story data from: {user_story_path}")
                except Exception as e:
                    log.error(f"Error loading JSON file: {str(e)}")
                    user_story_data = {
                        "user_stories": [
                            {
                                "user_story_id": user_story_id,
                                "title": f"User Story {user_story_id}",
                                "description": "Generated from context content",
                                "test_cases": [],
                            }
                        ]
                    }
        
        if context_content:
            log.info("Adding context content to user story data")
            user_story_data["context_content"] = context_content
            
        all_documents = []
        
        def generate_embedding_for_test_case(
            test_case, user_story_id, user_story_title, user_story, doc_index
        ):
            try:
                title = (
                    test_case.get("title", "")
                    or test_case.get("test_case_title", "")
                    or test_case.get("test_case_name", "")
                    or ""
                )
                description = (
                    test_case.get("description", "")
                    or test_case.get("test_case_description", "")
                    or test_case.get("test_case_summary", "")
                    or ""
                )
                combined_content = f"{title} {description}".strip()
                
                if not combined_content:
                    log.warning(
                        f"Skipping test case with no content: {test_case.get('test_case_id', 'unknown')}"
                    )
                    return None
                    
                embedding = embedding_service.generate_embedding(combined_content)
                if embedding is None:
                    log.warning(
                        f"Failed to generate embedding for test case: {test_case.get('test_case_id', 'unknown')}"
                    )
                    return None
                    
                doc = {
                    "id": f"{user_story_id}_{test_case.get('test_case_id', f'tc_{doc_index}')}",
                    "user_story_id": user_story_id,
                    "user_story_title": user_story_title,
                    "user_story_description": user_story.get("description", ""),
                    "test_case_id": test_case.get("test_case_id", ""),
                    "test_case_title": title,
                    "test_case_description": description,
                    "content": combined_content,
                    "content_vector": embedding,
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                    "indexed_at": datetime.now(timezone.utc).isoformat(),
                }
                return doc
            except Exception as e:
                log.error(f"Error generating embedding for test case: {str(e)}")
                return None
        
        doc_index = 0
        for user_story in user_story_data.get("user_stories", []):
            story_id = user_story.get("user_story_id", user_story_id)
            user_story_title = user_story.get("title", "")
            test_cases = user_story.get("test_cases", [])
            
            if test_cases:
                log.info(
                    f"Processing {len(test_cases)} test cases for user story: {story_id}"
                )
                max_workers = 10
                with ThreadPoolExecutor(max_workers=max_workers) as executor:
                    futures = []
                    for test_case in test_cases:
                        future = executor.submit(
                            generate_embedding_for_test_case,
                            test_case,
                            story_id,
                            user_story_title,
                            user_story,
                            doc_index,
                        )
                        futures.append((future, doc_index))
                        doc_index += 1
                    for future, idx in futures:
                        try:
                            doc = future.result()
                            if doc:
                                all_documents.append(doc)
                        except Exception as e:
                            log.error(f"Error processing test case: {str(e)}")
                            continue
                            
        if not all_documents:
            log.warning("No documents to upload")
            return False
            
        log.info(f"Generated {len(all_documents)} documents with embeddings")
        
        success = False
        if opensearch_endpoint:
            try:
                log.info(f"Attempting to upload to OpenSearch: {opensearch_endpoint}, index: {target_index}")
                vector_service = get_aws_opensearch_vector(
                    opensearch_endpoint=opensearch_endpoint,
                    region_name=region_name,
                    index_name=target_index,  # Use the target index
                )
                vector_service.create_vector_index(
                    vector_dimensions=1024, similarity_metric="cosine"
                )
                result = vector_service.index_documents_batch(all_documents)
                if result:
                    log.info(
                        f"Successfully uploaded {len(all_documents)} documents to OpenSearch index '{target_index}'"
                    )
                    success = True
                else:
                    log.warning(
                        "OpenSearch upload failed, falling back to local storage"
                    )
            except Exception as e:
                log.warning(
                    f"OpenSearch upload failed: {str(e)}, falling back to local storage"
                )
                
        if not success:
            try:
                log.info("Uploading to local storage as fallback")
                success = save_to_local_storage(all_documents)
                if success:
                    log.info(
                        f"Successfully saved {len(all_documents)} documents to local storage"
                    )
                else:
                    log.error("Failed to save to local storage")
            except Exception as e:
                log.error(f"Error saving to local storage: {str(e)}")
                return False
                
        return success
    except Exception as e:
        import traceback
        log.error(f"Error creating AWS vector for {user_story_id}: {str(e)}")
        log.error(traceback.format_exc())
        return False


def save_to_local_storage(documents: List[Dict]) -> bool:
    try:
        storage_dir = "backend/vector_storage"
        os.makedirs(storage_dir, exist_ok=True)
        index_file = os.path.join(storage_dir, "vector_index.json")
        if os.path.exists(index_file):
            with open(index_file, "r", encoding="utf-8") as f:
                index_data = json.load(f)
        else:
            index_data = {
                "created_at": datetime.now(timezone.utc).isoformat(),
                "total_documents": 0,
                "vector_dimensions": 1024,
                "documents": [],
            }
        for doc in documents:
            if "indexed_at" not in doc:
                doc["indexed_at"] = datetime.now(timezone.utc).isoformat()
            if "user_story_id" not in doc:
                log.warning(
                    f"Document missing user_story_id: {doc.get('id', 'unknown')}"
                )
            index_data["documents"].append(doc)
        index_data["total_documents"] = len(index_data["documents"])
        index_data["updated_at"] = datetime.now(timezone.utc).isoformat()
        with open(index_file, "w", encoding="utf-8") as f:
            json.dump(index_data, f, indent=2)
        log.info(f"Saved {len(documents)} documents to local storage")
        return True
    except Exception as e:
        log.error(f"Error saving to local storage: {str(e)}")
        return False


def search_aws_vectors(query: str, limit: int = 10) -> List[Dict]:
    try:
        log.info(f"Searching AWS vectors for query: {query}")
        config_paths = [
            os.path.join(
                os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                "config",
                "app.setting.json",
            ),
            "config/app.setting.json",
            "../config/app.setting.json",
            "../../config/app.setting.json",
        ]
        config = None
        for path in config_paths:
            if os.path.exists(path):
                with open(path, "r") as f:
                    config = json.load(f)
                break
        if not config:
            log.error("Could not find configuration file")
            return []
        aws_config = config.get("AWS", {})
        bedrock_config = config.get("AWSBedrock", {})
        opensearch_config = config.get("AWSOpenSearch", {})
        region_name = aws_config.get("Region", "ap-south-1")
        model_id = bedrock_config.get("ModelId", "amazon.titan-embed-text-v2:0")
        opensearch_endpoint = opensearch_config.get("Endpoint")
        index_name = opensearch_config.get("IndexName", "test-cases-vector1")
        embedding_service = get_aws_bedrock_embedding(
            region_name=region_name, model_id=model_id
        )
        query_embedding = embedding_service.generate_embedding(query)
        if opensearch_endpoint:
            try:
                vector_service = get_aws_opensearch_vector(
                    opensearch_endpoint=opensearch_endpoint,
                    region_name=region_name,
                    index_name=index_name,
                )
                results = vector_service.search_similar_documents(
                    query_vector=query_embedding, limit=limit
                )
                if results:
                    log.info(f"Found {len(results)} results from OpenSearch")
                    return results
            except Exception as e:
                log.warning(
                    f"OpenSearch search failed: {str(e)}, falling back to local storage"
                )
        return search_local_storage(query_embedding, limit)
    except Exception as e:
        log.error(f"Error searching AWS vectors: {str(e)}")
        return []


def search_local_storage(query_embedding: List[float], limit: int = 10) -> List[Dict]:
    try:
        storage_dir = "backend/vector_storage"
        index_file = os.path.join(storage_dir, "vector_index.json")
        if not os.path.exists(index_file):
            log.warning("Local storage index not found")
            return []
        with open(index_file, "r", encoding="utf-8") as f:
            index_data = json.load(f)
        documents = index_data.get("documents", [])
        if not documents:
            log.warning("No documents in local storage")
            return []
        similarities = []
        for doc in documents:
            if "content_vector" in doc:
                similarity = calculate_cosine_similarity(
                    query_embedding, doc["content_vector"]
                )
                similarities.append((doc, similarity))
        similarities.sort(key=lambda x: x[1], reverse=True)
        results = []
        for doc, similarity in similarities[:limit]:
            result_doc = doc.copy()
            result_doc["similarity_score"] = similarity
            results.append(result_doc)
        log.info(f"Found {len(results)} results from local storage")
        return results
    except Exception as e:
        log.error(f"Error searching local storage: {str(e)}")
        return []


def calculate_cosine_similarity(vec1: List[float], vec2: List[float]) -> float:
    try:
        import numpy as np

        a = np.array(vec1)
        b = np.array(vec2)
        dot_product = np.dot(a, b)
        norm_a = np.linalg.norm(a)
        norm_b = np.linalg.norm(b)
        if norm_a == 0 or norm_b == 0:
            return 0.0
        similarity = dot_product / (norm_a * norm_b)
        return float(similarity)
    except Exception as e:
        log.error(f"Error calculating cosine similarity: {str(e)}")
        return 0.0
