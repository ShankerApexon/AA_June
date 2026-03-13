import os
import sys
import time
from typing import Any, Dict, List, Optional

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from logger import putlog

log = putlog(__name__)


class UnifiedVectorService:
    
    def __init__(self):
        self.config = self._load_config()
        self._azure_indexes = set()
        self._aws_indexes = set()
        self._last_refresh = 0
        self._cache_ttl = 300
        self._refresh_index_registry()
    
    def _load_config(self) -> Dict[str, Any]:
        from api.app_utils import _get_azure_search_config
        asc = _get_azure_search_config()
        cfg = {
            "AzureCognitiveSearch": {
                "SearchServiceName": asc["service_name"],
                "SearchAdminKey": asc["admin_key"],
                "IndexName": asc["index_name"],
            },
            "AWS": {
                "AccessKey": os.getenv("AWS_ACCESS_KEY"),
                "SecretKey": os.getenv("AWS_SECRET_KEY"),
                "Region": os.getenv("AWS_REGION", "ap-south-1"),
                "OpenSearchEndpoint": os.getenv("AWS_OPENSEARCH_ENDPOINT"),
                "OpenSearchIndex": os.getenv("AWS_OPENSEARCH_INDEX", "assurealpha-index"),
            },
            "AWSOpenSearch": {
                "Endpoint": os.getenv("AWS_OPENSEARCH_ENDPOINT"),
                "IndexName": os.getenv("AWS_OPENSEARCH_INDEX", "assurealpha-index"),
                "MasterUser": os.getenv("AWS_OPENSEARCH_MASTER_USER", "admin"),
                "MasterPassword": os.getenv("AWS_OPENSEARCH_MASTER_PASSWORD"),
                "UseFGAC": os.getenv("AWS_OPENSEARCH_USE_FGAC", "true").lower() == "true",
            },
        }
        return cfg
    
    def _refresh_index_registry(self):
        self._azure_indexes = set()
        self._aws_indexes = set()
        
        azure_config = self.config.get("AzureCognitiveSearch", {})
        default_azure_index = azure_config.get("IndexName", "")
        if default_azure_index:
            self._azure_indexes.add(default_azure_index)
        
        aws_config = self.config.get("AWS", {})
        opensearch_config = self.config.get("AWSOpenSearch", {})
        
        default_aws_index = opensearch_config.get("IndexName") or aws_config.get("OpenSearchIndex", "")
        if default_aws_index:
            self._aws_indexes.add(default_aws_index)
        
        self._fetch_live_azure_indexes()
        self._fetch_live_aws_indexes()
        
        self._last_refresh = time.time()
        log.info(f"Index registry refreshed - Azure: {len(self._azure_indexes)}, AWS: {len(self._aws_indexes)}")
    
    def _fetch_live_azure_indexes(self):
        try:
            from azure.core.credentials import AzureKeyCredential
            from azure.search.documents.indexes import SearchIndexClient
            
            azure_config = self.config.get("AzureCognitiveSearch", {})
            service_name = azure_config.get("SearchServiceName", "")
            api_key = azure_config.get("SearchAdminKey", "")
            
            if service_name and api_key:
                endpoint = f"https://{service_name}.search.windows.net"
                credential = AzureKeyCredential(api_key)
                client = SearchIndexClient(endpoint=endpoint, credential=credential)
                
                for index in client.list_indexes():
                    self._azure_indexes.add(index.name)
                    
                log.info(f"Fetched {len(self._azure_indexes)} Azure indexes")
        except Exception as e:
            log.warning(f"Could not fetch Azure indexes: {e}")
    
    def _fetch_live_aws_indexes(self):
        try:
            from connectors.aws_opensearch_vector import get_aws_opensearch_vector
            
            aws_config = self.config.get("AWS", {})
            opensearch_config = self.config.get("AWSOpenSearch", {})
            
            endpoint = opensearch_config.get("Endpoint") or aws_config.get("OpenSearchEndpoint")
            region = aws_config.get("Region", "ap-south-1")
            default_idx = opensearch_config.get("IndexName") or aws_config.get("OpenSearchIndex", "test-cases-vector1")
            
            if endpoint:
                vector_service = get_aws_opensearch_vector(
                    opensearch_endpoint=endpoint,
                    region_name=region,
                    index_name=default_idx
                )
                
                if vector_service.client:
                    indices_response = vector_service.client.cat.indices(format="json")
                    for idx in indices_response:
                        idx_name = idx.get("index", "")
                        if idx_name and not idx_name.startswith('.'):
                            self._aws_indexes.add(idx_name)
                            
                log.info(f"Fetched {len(self._aws_indexes)} AWS OpenSearch indexes")
        except Exception as e:
            log.warning(f"Could not fetch AWS OpenSearch indexes: {e}")
    
    def detect_provider(self, index_name: str) -> str:
        if index_name in self._azure_indexes:
            log.info(f"Index '{index_name}' detected as Azure Cognitive Search index")
            return "azure"
        
        if index_name in self._aws_indexes:
            log.info(f"Index '{index_name}' detected as AWS OpenSearch index")
            return "aws"
        
        if time.time() - self._last_refresh > self._cache_ttl:
            log.info("Index cache expired, refreshing...")
            self._refresh_index_registry()
            if index_name in self._azure_indexes:
                return "azure"
            if index_name in self._aws_indexes:
                return "aws"
        
        aws_patterns = ["assurealpha-", "opensearch-", "aws-", "bedrock-"]
        for pattern in aws_patterns:
            if index_name.lower().startswith(pattern):
                log.info(f"Index '{index_name}' matches AWS naming pattern")
                return "aws"
        
        azure_patterns = ["tcop", "azure-", "cognitive-", "test_", "react_"]
        for pattern in azure_patterns:
            if index_name.lower().startswith(pattern):
                log.info(f"Index '{index_name}' matches Azure naming pattern")
                return "azure"
        
        log.warning(f"Could not detect provider for index '{index_name}', defaulting to azure")
        return "azure"
    
    def get_all_indexes(self, force_refresh: bool = False) -> List[Dict[str, str]]:
        if force_refresh or time.time() - self._last_refresh > self._cache_ttl:
            self._refresh_index_registry()
        
        indexes = []
        for idx in self._azure_indexes:
            indexes.append({"name": idx, "type": "azure"})
        
        for idx in self._aws_indexes:
            indexes.append({"name": idx, "type": "aws"})
        
        return indexes
    
    def save_to_index(
        self,
        test_cases_data: List[Dict] | Dict,
        index_name: str,
        context_content: str = "",
        metadata: Optional[Dict] = None,
        user_story_id: Optional[str] = None
    ) -> Dict[str, Any]:
        provider = self.detect_provider(index_name)
        
        log.info(f"Saving to index '{index_name}' using provider: {provider}")
        
        if provider == "aws":
            return self._save_to_aws(
                test_cases_data, 
                index_name, 
                context_content, 
                metadata, 
                user_story_id
            )
        else:
            return self._save_to_azure(
                test_cases_data, 
                index_name, 
                context_content, 
                metadata, 
                user_story_id
            )
    
    def _save_to_aws(
        self,
        test_cases_data: List[Dict] | Dict,
        index_name: str,
        context_content: str = "",
        metadata: Optional[Dict] = None,
        user_story_id: Optional[str] = None
    ) -> Dict[str, Any]:
        try:
            from api.aws_vector_utils import create_vector_aws_bedrock_with_index
            
            if not user_story_id and metadata:
                user_story_id = metadata.get("user_story_id") or metadata.get("story_key", "unknown")
            if not user_story_id:
                user_story_id = "unknown"
            
            formatted_data = {
                "user_stories": [
                    {
                        "user_story_id": user_story_id,
                        "title": metadata.get("user_story_title", "") if metadata else "",
                        "description": metadata.get("user_story_description", "") if metadata else "",
                        "test_cases": (
                            test_cases_data
                            if isinstance(test_cases_data, list)
                            else [test_cases_data]
                        ),
                    }
                ]
            }
            
            success = create_vector_aws_bedrock_with_index(
                user_story_id=user_story_id,
                context_content=context_content,
                test_cases_data=formatted_data,
                index_name=index_name
            )
            
            if success:
                return {
                    "success": True,
                    "message": f"Successfully saved to AWS OpenSearch index '{index_name}'",
                    "provider": "aws",
                    "index_name": index_name
                }
            else:
                return {
                    "success": False,
                    "message": f"Failed to save to AWS OpenSearch index '{index_name}'",
                    "provider": "aws",
                    "index_name": index_name
                }
                
        except ImportError:
            log.warning("create_vector_aws_bedrock_with_index not available, using legacy function")
            return self._save_to_aws_legacy(
                test_cases_data, index_name, context_content, metadata, user_story_id
            )
        except Exception as e:
            log.error(f"Error saving to AWS: {str(e)}")
            return {
                "success": False,
                "message": f"Error saving to AWS: {str(e)}",
                "provider": "aws",
                "index_name": index_name
            }
    
    def _save_to_aws_legacy(
        self,
        test_cases_data: List[Dict] | Dict,
        index_name: str,
        context_content: str = "",
        metadata: Optional[Dict] = None,
        user_story_id: Optional[str] = None
    ) -> Dict[str, Any]:
        try:
            from api.aws_vector_utils import create_vector_aws_bedrock
            
            if not user_story_id and metadata:
                user_story_id = metadata.get("user_story_id") or metadata.get("story_key", "unknown")
            if not user_story_id:
                user_story_id = "unknown"
            
            formatted_data = {
                "user_stories": [
                    {
                        "user_story_id": user_story_id,
                        "title": metadata.get("user_story_title", "") if metadata else "",
                        "description": metadata.get("user_story_description", "") if metadata else "",
                        "test_cases": (
                            test_cases_data
                            if isinstance(test_cases_data, list)
                            else [test_cases_data]
                        ),
                    }
                ]
            }
            
            success = create_vector_aws_bedrock(
                user_story_id, context_content, formatted_data
            )
            
            if success:
                return {
                    "success": True,
                    "message": f"Successfully saved to AWS OpenSearch (default index)",
                    "provider": "aws",
                    "index_name": index_name
                }
            else:
                return {
                    "success": False,
                    "message": f"Failed to save to AWS OpenSearch",
                    "provider": "aws",
                    "index_name": index_name
                }
        except Exception as e:
            log.error(f"Error in AWS legacy save: {str(e)}")
            return {
                "success": False,
                "message": f"Error saving to AWS: {str(e)}",
                "provider": "aws",
                "index_name": index_name
            }
    
    def _save_to_azure(
        self,
        test_cases_data: List[Dict] | Dict,
        index_name: str,
        context_content: str = "",
        metadata: Optional[Dict] = None,
        user_story_id: Optional[str] = None
    ) -> Dict[str, Any]:
        try:
            from api.app_utils import create_vector_azure_ada_from_data
            
            success = create_vector_azure_ada_from_data(
                test_cases_data=test_cases_data,
                context_content=context_content,
                metadata=metadata,
                index_name=index_name
            )
            
            if success:
                return {
                    "success": True,
                    "message": f"Successfully saved to Azure Cognitive Search index '{index_name}'",
                    "provider": "azure",
                    "index_name": index_name
                }
            else:
                return {
                    "success": False,
                    "message": f"Failed to save to Azure Cognitive Search index '{index_name}'",
                    "provider": "azure",
                    "index_name": index_name
                }
        except Exception as e:
            log.error(f"Error saving to Azure: {str(e)}")
            return {
                "success": False,
                "message": f"Error saving to Azure: {str(e)}",
                "provider": "azure",
                "index_name": index_name
            }
    
    def search_index(
        self,
        query: str,
        index_name: str,
        limit: int = 100
    ) -> Dict[str, Any]:
        provider = self.detect_provider(index_name)
        
        log.info(f"Searching index '{index_name}' using provider: {provider}")
        
        if provider == "aws":
            return self._search_aws(query, index_name, limit)
        else:
            return self._search_azure(query, index_name, limit)
    
    def _search_aws(self, query: str, index_name: str, limit: int) -> Dict[str, Any]:
        try:
            from api.aws_vector_utils import search_aws_vectors
            
            results = search_aws_vectors(query, limit)
            return {
                "success": True,
                "results": results,
                "provider": "aws",
                "index_name": index_name
            }
        except Exception as e:
            log.error(f"Error searching AWS: {str(e)}")
            return {
                "success": False,
                "results": [],
                "error": str(e),
                "provider": "aws",
                "index_name": index_name
            }
    
    def _search_azure(self, query: str, index_name: str, limit: int) -> Dict[str, Any]:
        try:
            from azure.core.credentials import AzureKeyCredential
            from azure.search.documents import SearchClient
            
            azure_config = self.config.get("AzureCognitiveSearch", {})
            service_name = azure_config.get("SearchServiceName", "")
            api_key = azure_config.get("SearchAdminKey", "")
            
            if not service_name or not api_key:
                return {
                    "success": False,
                    "results": [],
                    "error": "Azure Search configuration not found",
                    "provider": "azure",
                    "index_name": index_name
                }
            
            endpoint = f"https://{service_name}.search.windows.net"
            credential = AzureKeyCredential(api_key)
            search_client = SearchClient(
                endpoint=endpoint,
                index_name=index_name,
                credential=credential
            )
            
            search_results = search_client.search(
                search_text=query,
                select=["*"],
                top=limit
            )
            
            results = [dict(doc) for doc in search_results]
            
            return {
                "success": True,
                "results": results,
                "provider": "azure",
                "index_name": index_name
            }
        except Exception as e:
            log.error(f"Error searching Azure: {str(e)}")
            return {
                "success": False,
                "results": [],
                "error": str(e),
                "provider": "azure",
                "index_name": index_name
            }


_unified_service = None

def get_unified_vector_service() -> UnifiedVectorService:
    global _unified_service
    if _unified_service is None:
        _unified_service = UnifiedVectorService()
    return _unified_service


def save_to_index_unified(
    test_cases_data: List[Dict] | Dict,
    index_name: str,
    context_content: str = "",
    metadata: Optional[Dict] = None,
    user_story_id: Optional[str] = None
) -> Dict[str, Any]:
    service = get_unified_vector_service()
    return service.save_to_index(
        test_cases_data=test_cases_data,
        index_name=index_name,
        context_content=context_content,
        metadata=metadata,
        user_story_id=user_story_id
    )


def search_index_unified(
    query: str,
    index_name: str,
    limit: int = 100
) -> Dict[str, Any]:
    service = get_unified_vector_service()
    return service.search_index(query=query, index_name=index_name, limit=limit)
