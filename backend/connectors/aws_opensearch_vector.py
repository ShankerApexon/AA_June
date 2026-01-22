import json
import os
import sys
from datetime import datetime, timezone
from typing import Any, Dict, List

import boto3
from aws_requests_auth.aws_auth import AWSRequestsAuth
from logger import putlog
from opensearchpy import OpenSearch, RequestsHttpConnection

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
log = putlog(__file__)


class AWSOpenSearchVector:

    def __init__(
        self,
        opensearch_endpoint: str,
        region_name: str = "ap-southeast-1",
        index_name: str = "test-cases-vector",
    ):
        self.opensearch_endpoint = opensearch_endpoint
        self.region_name = region_name
        self.index_name = index_name
        self.client = self._get_opensearch_client()
        log.info("AWS OpenSearch Vector initialized")
        log.info(f"Endpoint: {opensearch_endpoint}")
        log.info(f"Index: {index_name}")

    def _get_opensearch_client(self):
        try:
            config_path = os.path.join(
                os.path.dirname(
                    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
                ),
                "config",
                "app.setting.json",
            )
            
            config = {}
            opensearch_config = {}
            aws_config = {}
            
            if os.path.exists(config_path):
                with open(config_path, "r") as f:
                    config = json.load(f)
                opensearch_config = config.get("AWSOpenSearch", {})
                aws_config = config.get("AWS", {})
            
            use_fgac = opensearch_config.get("UseFGAC", False)
            master_user = opensearch_config.get("MasterUser")
            master_password = opensearch_config.get("MasterPassword")
            
            host = self.opensearch_endpoint.replace("https://", "").replace("http://", "")
            
            if use_fgac and master_user and master_password:
                log.info("Using Fine-grained Access Control (FGAC) with master user")
                http_auth = (master_user, master_password)
                
                client = OpenSearch(
                    hosts=[{"host": host, "port": 443}],
                    http_auth=http_auth,
                    use_ssl=True,
                    verify_certs=True,
                    connection_class=RequestsHttpConnection,
                    timeout=30,
                )
                log.info("OpenSearch client initialized with Basic Authentication (FGAC)")
                return client
            else:
                log.info("Using IAM-based authentication for OpenSearch")
                access_key = aws_config.get("AccessKey")
                secret_key = aws_config.get("SecretKey")
                
                if not access_key or not secret_key:
                    session = boto3.Session()
                    credentials = session.get_credentials()
                    access_key = credentials.access_key if credentials else None
                    secret_key = credentials.secret_key if credentials else None
                    token = credentials.token if credentials else None
                else:
                    token = None
                    log.info("Using AWS credentials from app.setting.json")
                
                awsauth = AWSRequestsAuth(
                    aws_access_key=access_key,
                    aws_secret_access_key=secret_key,
                    aws_token=token,
                    aws_host=host,
                    aws_region=self.region_name,
                    aws_service="es",
                )
                
                client = OpenSearch(
                    hosts=[{"host": host, "port": 443}],
                    http_auth=awsauth,
                    use_ssl=True,
                    verify_certs=True,
                    connection_class=RequestsHttpConnection,
                    timeout=30,
                )
                log.info("OpenSearch client initialized with AWS IAM authentication")
                return client
                
        except Exception as e:
            log.error(f"Error initializing OpenSearch client: {e}")
            raise

    def create_vector_index(
        self, vector_dimensions: int = 1024, similarity_metric: str = "cosine"
    ) -> bool:
        try:
            if self.client.indices.exists(index=self.index_name):
                log.info(f"Index {self.index_name} already exists")
                return True
            index_mapping = {
                "settings": {
                    "index": {
                        "knn": True,
                        "knn.algo_param.ef_search": 100,
                        "knn.algo_param.ef_construction": 128,
                        "knn.algo_param.m": 16,
                    }
                },
                "mappings": {
                    "properties": {
                        "id": {"type": "keyword"},
                        "content": {"type": "text", "analyzer": "standard"},
                        "content_vector": {
                            "type": "knn_vector",
                            "dimension": vector_dimensions,
                            "method": {
                                "name": "hnsw",
                                "space_type": similarity_metric,
                                "engine": "nmslib",
                                "parameters": {"ef_construction": 128, "m": 16},
                            },
                        },
                        "user_story_id": {"type": "keyword"},
                        "user_story_title": {"type": "text"},
                        "user_story_description": {"type": "text"},
                        "test_case_id": {"type": "keyword"},
                        "test_case_title": {"type": "text"},
                        "test_case_description": {"type": "text"},
                        "test_steps_text": {"type": "text"},
                        "expected_result": {"type": "text"},
                        "preconditions_text": {"type": "text"},
                        "test_priority": {"type": "keyword"},
                        "test_tag": {"type": "keyword"},
                        "test_type": {"type": "keyword"},
                        "sub_type": {"type": "keyword"},
                        "status": {"type": "keyword"},
                        "created_date": {"type": "date"},
                        "updated_date": {"type": "date"},
                        "searchable_content": {"type": "text"},
                    }
                },
            }
            response = self.client.indices.create(
                index=self.index_name, body=index_mapping
            )
            log.info(f"Vector index {self.index_name} created successfully")
            log.info(f"Vector dimensions: {vector_dimensions}")
            log.info(f"Similarity metric: {similarity_metric}")
            return True
        except Exception as e:
            log.error(f"Error creating vector index: {e}")
            return False

    def index_document(self, document: Dict[str, Any]) -> bool:
        try:
            if "id" not in document:
                log.error("Document missing required 'id' field")
                return False
            if "content_vector" not in document:
                log.error("Document missing required 'content_vector' field")
                return False
            if "created_date" not in document:
                document["created_date"] = datetime.now(timezone.utc).isoformat()
            if "updated_date" not in document:
                document["updated_date"] = datetime.now(timezone.utc).isoformat()
            response = self.client.index(
                index=self.index_name, id=document["id"], body=document
            )
            log.debug(f"Document {document['id']} indexed successfully")
            return True
        except Exception as e:
            log.error(f"Error indexing document {document.get('id', 'unknown')}: {e}")
            return False

    def index_documents_batch(
        self, documents: List[Dict[str, Any]], batch_size: int = 100
    ) -> Dict[str, Any]:
        try:
            total_indexed = 0
            total_failed = 0
            failed_docs = []
            for i in range(0, len(documents), batch_size):
                batch = documents[i : i + batch_size]
                log.info(
                    f"Indexing batch {i // batch_size + 1}: {len(batch)} documents"
                )
                bulk_body = []
                for doc in batch:
                    if "id" not in doc:
                        log.error(f"Document missing 'id' field: {doc}")
                        total_failed += 1
                        continue
                    if "created_date" not in doc:
                        doc["created_date"] = datetime.now(timezone.utc).isoformat()
                    if "updated_date" not in doc:
                        doc["updated_date"] = datetime.now(timezone.utc).isoformat()
                    bulk_body.append(
                        {"index": {"_index": self.index_name, "_id": doc["id"]}}
                    )
                    bulk_body.append(doc)
                if bulk_body:
                    response = self.client.bulk(body=bulk_body)
                    for item in response["items"]:
                        if "index" in item:
                            if item["index"]["status"] in [200, 201]:
                                total_indexed += 1
                            else:
                                total_failed += 1
                                failed_docs.append(
                                    {
                                        "id": item["index"]["_id"],
                                        "error": item["index"].get(
                                            "error", "Unknown error"
                                        ),
                                    }
                                )
                                log.error(
                                    f"Failed to index document {item['index']['_id']}: {item['index'].get('error', 'Unknown error')}"
                                )
            log.info(
                f"Batch indexing completed: {total_indexed} indexed, {total_failed} failed"
            )
            return {
                "success": True,
                "total_documents": len(documents),
                "indexed": total_indexed,
                "failed": total_failed,
                "failed_documents": failed_docs,
            }
        except Exception as e:
            log.error(f"Error in batch indexing: {e}")
            return {
                "success": False,
                "error": str(e),
                "total_documents": len(documents),
                "indexed": 0,
                "failed": len(documents),
            }

    def similarity_search(
        self,
        query_vector: List[float],
        top_k: int = 10,
        similarity_threshold: float = 0.7,
    ) -> List[Dict[str, Any]]:
        try:
            search_body = {
                "size": top_k,
                "query": {
                    "knn": {"content_vector": {"vector": query_vector, "k": top_k}}
                },
                "min_score": similarity_threshold,
            }
            response = self.client.search(index=self.index_name, body=search_body)
            results = []
            for hit in response["hits"]["hits"]:
                result = {
                    "id": hit["_id"],
                    "score": hit["_score"],
                    "source": hit["_source"],
                }
                results.append(result)
            log.info(f"Similarity search found {len(results)} results")
            return results
        except Exception as e:
            log.error(f"Error in similarity search: {e}")
            return []

    def find_duplicates(
        self, query_vector: List[float], similarity_threshold: float = 0.8
    ) -> List[Dict[str, Any]]:
        try:
            similar_docs = self.similarity_search(
                query_vector=query_vector,
                top_k=20,
                similarity_threshold=similarity_threshold,
            )
            duplicates = []
            for doc in similar_docs:
                if doc["score"] >= similarity_threshold:
                    duplicates.append(doc)
            log.info(f"Found {len(duplicates)} potential duplicates")
            return duplicates
        except Exception as e:
            log.error(f"Error finding duplicates: {e}")
            return []

    def get_document_count(self) -> int:
        try:
            response = self.client.count(index=self.index_name)
            return response["count"]
        except Exception as e:
            log.error(f"Error getting document count: {e}")
            return 0

    def delete_document(self, document_id: str) -> bool:
        try:
            response = self.client.delete(index=self.index_name, id=document_id)
            log.info(f"Document {document_id} deleted successfully")
            return True
        except Exception as e:
            log.error(f"Error deleting document {document_id}: {e}")
            return False

    def test_connection(self) -> bool:
        try:
            response = self.client.info()
            log.info(
                f"OpenSearch connection test successful. Version: {response['version']['number']}"
            )
            return True
        except Exception as e:
            log.error(f"OpenSearch connection test failed: {e}")
            return False


def get_aws_opensearch_vector(
    opensearch_endpoint: str,
    region_name: str = "ap-southeast-1",
    index_name: str = "test-cases-vector",
):
    return AWSOpenSearchVector(
        opensearch_endpoint=opensearch_endpoint,
        region_name=region_name,
        index_name=index_name,
    )


def test_aws_opensearch_vector(
    opensearch_endpoint: str,
    region_name: str = "ap-southeast-1",
    index_name: str = "test-cases-vector",
):
    try:
        vector_service = get_aws_opensearch_vector(
            opensearch_endpoint=opensearch_endpoint,
            region_name=region_name,
            index_name=index_name,
        )
        return vector_service.test_connection()
    except Exception as e:
        log.error(f"AWS OpenSearch vector test failed: {e}")
        return False


if __name__ == "__main__":
    print("🧪 Testing AWS OpenSearch Vector Service")
    print("=" * 50)
    opensearch_endpoint = "https://your-domain.ap-southeast-1.es.amazonaws.com"
    success = test_aws_opensearch_vector(opensearch_endpoint)
    if success:
        print("AWS OpenSearch Vector test successful!")
    else:
        print("AWS OpenSearch Vector test failed!")
        print("Please check your OpenSearch endpoint and AWS credentials.")
