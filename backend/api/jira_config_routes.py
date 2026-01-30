import os
import sys
from typing import Any, Dict

from api.app_utils import putlog
from fastapi import APIRouter, Body, HTTPException
from utils.cache import clear_pattern, get as cache_get, set as cache_set
from utils.jira_config_manager import JiraConfigManager

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
jira_config_router = APIRouter(
    prefix="/jira-config", tags=["Jira Configuration Management"]
)
config_manager = JiraConfigManager()
log = putlog("JiraConfigManagement")
_CACHE_PREFIX = "jira_config"


@jira_config_router.get("/instances")
def get_all_instances():
    key = f"{_CACHE_PREFIX}:instances"
    cached = cache_get(key)
    if cached is not None:
        return cached
    try:
        instances = config_manager.get_all_instances()
        result = {"instances": instances, "total_count": len(instances)}
        cache_set(key, result)
        return result
    except Exception as e:
        log.error(f"Failed to get instances: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to get instances: {str(e)}"
        )


@jira_config_router.get("/instances/{instance_id}")
def get_instance(instance_id: str):
    key = f"{_CACHE_PREFIX}:instance:{instance_id}"
    cached = cache_get(key)
    if cached is not None:
        return cached
    try:
        instance = config_manager.get_instance(instance_id)
        if not instance:
            raise HTTPException(status_code=404, detail="Instance not found")
        cache_set(key, instance)
        return instance
    except HTTPException:
        raise
    except Exception as e:
        log.error(f"Failed to get instance {instance_id}: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Failed to get instance: {str(e)}")


@jira_config_router.get("/active")
def get_active_instance():
    key = f"{_CACHE_PREFIX}:active"
    cached = cache_get(key)
    if cached is not None:
        return cached
    try:
        instance = config_manager.get_active_instance()
        if not instance:
            result = {"active_instance": None, "message": "No active instance configured"}
        else:
            result = {
                "active_instance": instance,
                "message": "Active instance retrieved successfully",
            }
        cache_set(key, result)
        return result
    except Exception as e:
        log.error(f"Failed to get active instance: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to get active instance: {str(e)}"
        )


@jira_config_router.post("/instances")
def create_instance(instance_data: Dict[str, Any] = Body(...)):
    try:
        config_data = instance_data.get("config", {})
        validation = config_manager.validate_instance_config(config_data)
        if not validation["valid"]:
            return {
                "success": False,
                "errors": validation["errors"],
                "warnings": validation["warnings"],
            }
        new_instance = config_manager.create_instance(instance_data)
        clear_pattern(_CACHE_PREFIX)
        return {
            "success": True,
            "instance": new_instance,
            "message": "Instance created successfully",
            "warnings": validation["warnings"],
        }
    except ValueError as e:
        return {"success": False, "error": str(e)}
    except Exception as e:
        log.error(f"Failed to create instance: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to create instance: {str(e)}"
        )


@jira_config_router.put("/instances/{instance_id}")
def update_instance(instance_id: str, instance_data: Dict[str, Any] = Body(...)):
    try:
        if "config" in instance_data:
            config_data = instance_data["config"]
            validation = config_manager.validate_instance_config(config_data)
            if not validation["valid"]:
                return {
                    "success": False,
                    "errors": validation["errors"],
                    "warnings": validation["warnings"],
                }
        updated_instance = config_manager.update_instance(instance_id, instance_data)
        if not updated_instance:
            raise HTTPException(status_code=404, detail="Instance not found")
        clear_pattern(_CACHE_PREFIX)
        return {
            "success": True,
            "instance": updated_instance,
            "message": "Instance updated successfully",
            "warnings": (
                validation.get("warnings", []) if "config" in instance_data else []
            ),
        }
    except HTTPException:
        raise
    except Exception as e:
        log.error(f"Failed to update instance {instance_id}: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to update instance: {str(e)}"
        )


@jira_config_router.delete("/instances/{instance_id}")
def delete_instance(instance_id: str):
    try:
        success = config_manager.delete_instance(instance_id)
        if not success:
            raise HTTPException(status_code=404, detail="Instance not found")
        clear_pattern(_CACHE_PREFIX)
        return {"success": True, "message": "Instance deleted successfully"}
    except HTTPException:
        raise
    except Exception as e:
        log.error(f"Failed to delete instance {instance_id}: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to delete instance: {str(e)}"
        )


@jira_config_router.post("/instances/{instance_id}/activate")
def activate_instance(instance_id: str):
    try:
        success = config_manager.set_active_instance(instance_id)
        if not success:
            raise HTTPException(status_code=404, detail="Instance not found")
        clear_pattern(_CACHE_PREFIX)
        return {
            "success": True,
            "message": f"Instance {instance_id} activated successfully",
        }
    except HTTPException:
        raise
    except Exception as e:
        log.error(f"Failed to activate instance {instance_id}: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to activate instance: {str(e)}"
        )


@jira_config_router.post("/instances/{instance_id}/test")
def test_instance_connection(instance_id: str):
    try:
        result = config_manager.test_connection(instance_id)
        return result
    except Exception as e:
        log.error(f"Failed to test connection for instance {instance_id}: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to test connection: {str(e)}"
        )


@jira_config_router.get("/settings")
def get_settings():
    key = f"{_CACHE_PREFIX}:settings"
    cached = cache_get(key)
    if cached is not None:
        return cached
    try:
        settings = config_manager.get_settings()
        cache_set(key, settings)
        return settings
    except Exception as e:
        log.error(f"Failed to get settings: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Failed to get settings: {str(e)}")


@jira_config_router.put("/settings")
def update_settings(settings: Dict[str, Any] = Body(...)):
    try:
        config_manager.update_settings(settings)
        clear_pattern(_CACHE_PREFIX)
        return {"success": True, "message": "Settings updated successfully"}
    except Exception as e:
        log.error(f"Failed to update settings: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to update settings: {str(e)}"
        )


@jira_config_router.post("/validate")
def validate_configuration(config_data: Dict[str, Any] = Body(...)):
    try:
        validation = config_manager.validate_instance_config(config_data)
        return validation
    except Exception as e:
        log.error(f"Failed to validate configuration: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to validate configuration: {str(e)}"
        )


@jira_config_router.get("/status")
def get_configuration_status():
    key = f"{_CACHE_PREFIX}:status"
    cached = cache_get(key)
    if cached is not None:
        return cached
    try:
        instances = config_manager.get_all_instances()
        active_instance = config_manager.get_active_instance()
        settings = config_manager.get_settings()
        result = {
            "total_instances": len(instances),
            "active_instance": active_instance,
            "has_active_instance": active_instance is not None,
            "settings": settings,
            "status": "healthy" if instances else "no_instances",
        }
        cache_set(key, result)
        return result
    except Exception as e:
        log.error(f"Failed to get configuration status: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to get configuration status: {str(e)}"
        )


@jira_config_router.get("/available-indexes")
def get_available_indexes():
    key = f"{_CACHE_PREFIX}:available_indexes"
    cached = cache_get(key)
    if cached is not None:
        return cached
    try:
        from api.app_utils import readJson
        from connectors.aws_opensearch_vector import get_aws_opensearch_vector

        configFile = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
            "config",
            "app.setting.json",
        )
        configuration = readJson(configFile)
        indexes = []
        try:
            aws_config = configuration.get("AWS", {})
            opensearch_config = configuration.get("AWSOpenSearch", {})
            if not opensearch_config:
                 opensearch_config = configuration.get("OpenSearch", {})
                 
            default_idx = opensearch_config.get("IndexName") or aws_config.get("OpenSearchIndex") or "assurealpha-index"
            endpoint = opensearch_config.get("Endpoint") or aws_config.get("OpenSearchEndpoint")
            region = aws_config.get("Region", "ap-south-1")
            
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
                            indexes.append(
                                {"name": idx_name, "type": "opensearch"}
                            )
                
                if default_idx and not any(i['name'] == default_idx and i['type'] == 'opensearch' for i in indexes):
                    indexes.append({"name": default_idx, "type": "opensearch"})
        except Exception as e:
            log.warning(f"Failed to get AWS OpenSearch indexes: {str(e)}")
            if 'default_idx' in locals() and default_idx:
                 indexes.append({"name": default_idx, "type": "opensearch"})

        try:
            from azure.core.credentials import AzureKeyCredential
            from azure.search.documents.indexes import SearchIndexClient

            azure_search_config = configuration.get("AzureCognitiveSearch", {})
            search_service = azure_search_config.get("SearchServiceName", "")
            api_key = azure_search_config.get("SearchAdminKey", "")
            
            if search_service and api_key:
                endpoint = f"https://{search_service}.search.windows.net"
                credential = AzureKeyCredential(api_key)
                index_client = SearchIndexClient(
                    endpoint=endpoint, credential=credential
                )
                for index in index_client.list_indexes():
                    if not any(i['name'] == index.name and i['type'] == 'azure' for i in indexes):
                        indexes.append({"name": index.name, "type": "azure"})
        except Exception as e:
            log.warning(f"Failed to get Azure Search indexes: {str(e)}")
        result = {"success": True, "indexes": indexes}
        cache_set(key, result)
        return result
    except Exception as e:
        log.error(f"Failed to get available indexes: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to get available indexes: {str(e)}"
        )


@jira_config_router.get("/default-index")
def get_default_index():
    key = f"{_CACHE_PREFIX}:default_index"
    cached = cache_get(key)
    if cached is not None:
        return cached
    try:
        settings = config_manager.get_settings()
        default_index = settings.get("default_index", None)
        result = {"success": True, "default_index": default_index}
        cache_set(key, result)
        return result
    except Exception as e:
        log.error(f"Failed to get default index: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to get default index: {str(e)}"
        )


@jira_config_router.put("/default-index")
def update_default_index(index_data: Dict[str, Any] = Body(...)):
    try:
        default_index = index_data.get("default_index")
        if not default_index:
            raise HTTPException(status_code=400, detail="default_index is required")
        settings = config_manager.get_settings()
        settings["default_index"] = default_index
        config_manager.update_settings(settings)
        clear_pattern(_CACHE_PREFIX)
        return {
            "success": True,
            "message": f"Default index set to '{default_index}' successfully",
            "default_index": default_index,
        }
    except HTTPException:
        raise
    except Exception as e:
        log.error(f"Failed to update default index: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to update default index: {str(e)}"
        )
