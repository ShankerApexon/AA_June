import os
import sys
from typing import Any, Dict

from api.app_utils import putlog
from azure.core.credentials import AzureKeyCredential
from azure.search.documents.indexes import SearchIndexClient
from dotenv import load_dotenv
from fastapi import APIRouter, Body, HTTPException
from utils.cache import clear_pattern
from utils.cache import get as cache_get
from utils.cache import set as cache_set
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
        sanitized_instances = config_manager.get_sanitized_instances(instances)
        result = {"instances": sanitized_instances, "total_count": len(instances)}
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
        sanitized_instance = config_manager.get_sanitized_instance(instance)
        cache_set(key, sanitized_instance)
        return sanitized_instance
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
            result = {
                "active_instance": None,
                "message": "No active instance configured",
            }
        else:
            result = {
                "active_instance": config_manager.get_sanitized_instance(instance),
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
            "instance": config_manager.get_sanitized_instance(new_instance),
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
            "instance": config_manager.get_sanitized_instance(updated_instance),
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
        result = {
            "total_instances": len(instances),
            "active_instance": config_manager.get_sanitized_instance(active_instance),
            "has_active_instance": active_instance is not None,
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
def get_available_indexes(refresh: bool = False):
    key = f"{_CACHE_PREFIX}:available_indexes"
    cached = cache_get(key) if not refresh else None
    if cached is not None:
        return cached
    try:
        from connectors.aws_opensearch_vector import get_aws_opensearch_vector

        from postgresDB.fetch_config import fetch_app_config_from_db

        configuration = fetch_app_config_from_db()
        indexes = []

        try:
            from postgresDB.fetch_config import fetch_jira_config_from_db

            jira_config = fetch_jira_config_from_db()
            active_instance_id = jira_config.get("active_instance_id")
            if active_instance_id:
                instances = jira_config.get("instances", [])
                for instance in instances:
                    if instance.get("id") == active_instance_id or instance.get(
                        "is_active"
                    ):
                        instance_config = instance.get("config", {})
                        default_index = instance_config.get("default_index", "")
                        if default_index and not any(
                            i["name"] == default_index for i in indexes
                        ):
                            indexes.append({"name": default_index, "type": "jira"})
                        break
        except Exception as e:
            log.warning(f"Failed to get default index from Jira instance: {str(e)}")

        try:
            aws_config = configuration.get("AWS", {})
            opensearch_config = configuration.get("AWSOpenSearch", {})
            if not opensearch_config:
                opensearch_config = configuration.get("OpenSearch", {})

            default_idx = (
                opensearch_config.get("IndexName")
                or aws_config.get("OpenSearchIndex")
                or "assurealpha-index"
            )
            endpoint = opensearch_config.get("Endpoint") or aws_config.get(
                "OpenSearchEndpoint"
            )
            region = aws_config.get("Region", "ap-south-1")

            if endpoint:
                vector_service = get_aws_opensearch_vector(
                    opensearch_endpoint=endpoint,
                    region_name=region,
                    index_name=default_idx,
                )

                if vector_service.client:
                    indices_response = vector_service.client.cat.indices(format="json")
                    for idx in indices_response:
                        idx_name = idx.get("index", "")
                        if idx_name and not idx_name.startswith("."):
                            indexes.append({"name": idx_name, "type": "opensearch"})

                if default_idx and not any(
                    i["name"] == default_idx and i["type"] == "opensearch"
                    for i in indexes
                ):
                    indexes.append({"name": default_idx, "type": "opensearch"})
        except Exception as e:
            log.warning(f"Failed to get AWS OpenSearch indexes: {str(e)}")
            if "default_idx" in locals() and default_idx:
                indexes.append({"name": default_idx, "type": "opensearch"})

        try:
            _base = os.path.dirname(
                os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            )
            load_dotenv(os.path.join(_base, ".env"))
            endpoint = (
                os.getenv("AZURE_SEARCH_ENDPOINT")
                or os.getenv("AZURE_SEARCH_SERVICE_NAME", "")
            )
            api_key = (
                os.getenv("AZURE_SEARCH_ADMIN_KEY") or os.getenv("AZURE_SEARCH_KEY", "")
            )
            if endpoint and ".search.windows.net" not in endpoint:
                endpoint = f"https://{endpoint}.search.windows.net"
            if endpoint and api_key:
                verify = os.getenv("AZURE_SEARCH_SSL_VERIFY", "true").lower() not in (
                    "0",
                    "false",
                    "no",
                )
                credential = AzureKeyCredential(api_key)
                index_client = SearchIndexClient(
                    endpoint=endpoint,
                    credential=credential,
                    connection_verify=verify,
                )
                for index in index_client.list_indexes():
                    dup = any(
                        i["name"] == index.name and i["type"] == "azure"
                        for i in indexes
                    )
                    if not dup:
                        indexes.append({"name": index.name, "type": "azure"})
        except Exception as e:
            log.warning(f"Failed to get Azure Search indexes: {str(e)}")

        result = {"success": True, "indexes": indexes}
        cache_set(key, result)
        return result
    except Exception as e:
        log.error(f"Failed to get available indexes: {str(e)}", exc_info=True)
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
        active_instance = config_manager.get_active_instance()
        if not active_instance:
            result = {
                "success": False,
                "default_index": "",
                "message": "No active Jira instance",
            }
            cache_set(key, result)
            return result

        instance_config = active_instance.get("config", {})
        default_index = instance_config.get("default_index", "")
        result = {"success": True, "default_index": default_index}
        cache_set(key, result)
        return result
    except Exception as e:
        log.error(f"Failed to get default index: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Failed to get default index: {str(e)}"
        )


@jira_config_router.put("/default-index")
def update_default_index(request: Dict[str, Any] = Body(...)):
    try:
        default_index = request.get("default_index", "")
        if not default_index:
            raise HTTPException(status_code=400, detail="default_index is required")

        active_instance = config_manager.get_active_instance()
        if not active_instance:
            raise HTTPException(status_code=404, detail="No active Jira instance found")

        instance_id = active_instance.get("id")
        instance_config = active_instance.get("config", {})
        instance_config["default_index"] = default_index

        updated_instance = {**active_instance, "config": instance_config}

        updated = config_manager.update_instance(instance_id, updated_instance)
        if not updated:
            raise HTTPException(
                status_code=500, detail="Failed to update default index"
            )

        clear_pattern(_CACHE_PREFIX)
        cache_set(
            f"{_CACHE_PREFIX}:default_index",
            {"success": True, "default_index": default_index},
        )
        return {
            "success": True,
            "message": f"Default index updated to '{default_index}'",
            "default_index": default_index,
        }
    except HTTPException:
        raise
    except Exception as e:
        log.error(f"Failed to update default index: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Failed to update default index: {str(e)}"
        )
