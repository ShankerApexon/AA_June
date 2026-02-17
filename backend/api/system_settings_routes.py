import json
import os
import sys
from typing import Any, Dict
import requests
from requests.auth import HTTPBasicAuth

_project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from config.system_settings import settings_manager
from fastapi import APIRouter, HTTPException
from utils.cache import clear_pattern, get as cache_get, set as cache_set

from knowledge_graph.ingestion.jira_fetch import fetch_jira_issues

system_settings_router = APIRouter(prefix="/system-settings", tags=["System Settings"])

_CACHE_PREFIX = "system_settings"


@system_settings_router.get("/")
def get_settings():
    key = f"{_CACHE_PREFIX}:root"
    cached = cache_get(key)
    if cached is not None:
        return cached
    try:
        settings = settings_manager.export_settings()
        cache_set(key, settings)
        return settings
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error getting settings: {str(e)}")


@system_settings_router.get("/default")
def get_default_settings():
    key = f"{_CACHE_PREFIX}:default"
    cached = cache_get(key)
    if cached is not None:
        return cached
    try:
        default_model = settings_manager.get_default_model()
        cache_set(key, default_model)
        return default_model
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Error getting default settings: {str(e)}"
        )


@system_settings_router.post("/default")
def set_default_settings(request: Dict[str, Any]):
    try:
        model_type = request.get("model_type", "openai")
        model_params = request.get("model_params", {})
        success = settings_manager.set_default_model(model_type, model_params)
        if success:
            clear_pattern(_CACHE_PREFIX)
            return {"status": "success", "message": "Default settings updated"}
        else:
            raise HTTPException(
                status_code=500, detail="Failed to save default settings"
            )
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Error setting default settings: {str(e)}"
        )


@system_settings_router.get("/module/{module}")
def get_module_settings(module: str):
    key = f"{_CACHE_PREFIX}:module:{module}"
    cached = cache_get(key)
    if cached is not None:
        return cached
    try:
        module_config = settings_manager.get_module_model(module)
        cache_set(key, module_config)
        return module_config
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Error getting module settings: {str(e)}"
        )


@system_settings_router.post("/module")
def set_module_settings(request: Dict[str, Any]):
    try:
        module = request.get("module")
        model_type = request.get("model_type", "openai")
        model_params = request.get("model_params", {})
        if not module:
            raise HTTPException(status_code=400, detail="Module name is required")
        success = settings_manager.set_module_model(module, model_type, model_params)
        if success:
            clear_pattern(_CACHE_PREFIX)
            return {"status": "success", "message": f"Module {module} settings updated"}
        else:
            raise HTTPException(
                status_code=500, detail=f"Failed to save module {module} settings"
            )
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Error setting module settings: {str(e)}"
        )


@system_settings_router.delete("/module/{module}")
def reset_module_settings(module: str):
    try:
        success = settings_manager.reset_module_to_default(module)
        if success:
            clear_pattern(_CACHE_PREFIX)
            return {
                "status": "success",
                "message": f"Module {module} settings reset to default",
            }
        else:
            raise HTTPException(
                status_code=500, detail=f"Failed to reset module {module} settings"
            )
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Error resetting module settings: {str(e)}"
        )


@system_settings_router.get("/model-config")
def get_model_config():
    key = f"{_CACHE_PREFIX}:model_config"
    cached = cache_get(key)
    if cached is not None:
        return cached
    try:
        default_model = settings_manager.get_default_model()
        model_type = default_model.get("type", "openai")
        params = default_model.get("params", {})
        claude_config = settings_manager.get_claude_config()
        config = {
            "model_type": model_type,
            "primary_model": params.get("model", "gpt-4-32k"),
            "claude_model_id": params.get("model_id", ""),
            "aws_region": params.get(
                "region_name", claude_config.get("default_region", "ap-south-1")
            ),
            "secondary_model": "gpt-3.5-turbo",
            "temperature": params.get("temperature", 0.5),
            "max_tokens": params.get("max_tokens", 3000),
        }
        cache_set(key, config)
        return config
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Error getting model config: {str(e)}"
        )


@system_settings_router.post("/model-config")
def update_model_config(request: Dict[str, Any]):
    try:
        model_type = request.get("model_type", "openai")
        temperature = request.get("temperature", 0.5)
        max_tokens = request.get("max_tokens", 3000)
        if model_type == "claude":
            model_params = {
                "model_id": request.get("claude_model_id", ""),
                "region_name": request.get("aws_region", "ap-south-1"),
                "temperature": temperature,
                "max_tokens": max_tokens,
            }
        else:
            model_params = {
                "model": request.get("primary_model", "gpt-4-32k"),
                "temperature": temperature,
                "max_tokens": max_tokens,
            }
        success = settings_manager.set_default_model(model_type, model_params)
        if success:
            clear_pattern(_CACHE_PREFIX)
            return {
                "status": "success",
                "message": "Model configuration updated successfully",
            }
        else:
            raise HTTPException(
                status_code=500, detail="Failed to save model configuration"
            )
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Error updating model config: {str(e)}"
        )


@system_settings_router.get("/modules")
def get_available_modules():
    key = f"{_CACHE_PREFIX}:modules"
    cached = cache_get(key)
    if cached is not None:
        return cached
    try:
        modules = settings_manager.get_all_modules()
        result = {"modules": modules}
        cache_set(key, result)
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error getting modules: {str(e)}")


@system_settings_router.get("/models")
def get_available_models():
    key = f"{_CACHE_PREFIX}:models"
    cached = cache_get(key)
    if cached is not None:
        return cached
    try:
        models = settings_manager.get_available_models()
        cache_set(key, models)
        return models
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Error getting available models: {str(e)}"
        )


@system_settings_router.get("/claude-config")
def get_claude_config():
    key = f"{_CACHE_PREFIX}:claude_config"
    cached = cache_get(key)
    if cached is not None:
        return cached
    try:
        claude_config = settings_manager.get_claude_config()
        cache_set(key, claude_config)
        return claude_config
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Error getting Claude config: {str(e)}"
        )


@system_settings_router.post("/reset")
def reset_settings():
    try:
        success = settings_manager.reset_to_defaults()
        if success:
            clear_pattern(_CACHE_PREFIX)
            return {"status": "success", "message": "Settings reset to defaults"}
        else:
            raise HTTPException(status_code=500, detail="Failed to reset settings")
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Error resetting settings: {str(e)}"
        )


@system_settings_router.post("/reset-all")
def reset_all_settings():
    try:
        success = settings_manager.reset_to_defaults()
        if success:
            clear_pattern(_CACHE_PREFIX)
            return {"status": "success", "message": "All settings reset to defaults"}
        else:
            raise HTTPException(status_code=500, detail="Failed to reset all settings")
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Error resetting all settings: {str(e)}"
        )


@system_settings_router.post("/import")
def import_settings(request: Dict[str, Any]):
    try:
        success = settings_manager.import_settings(request)
        if success:
            clear_pattern(_CACHE_PREFIX)
            return {"status": "success", "message": "Settings imported successfully"}
        else:
            raise HTTPException(status_code=500, detail="Failed to import settings")
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Error importing settings: {str(e)}"
        )


@system_settings_router.get("/export")
def export_settings():
    key = f"{_CACHE_PREFIX}:export"
    cached = cache_get(key)
    if cached is not None:
        return cached
    try:
        settings = settings_manager.export_settings()
        cache_set(key, settings)
        return settings
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Error exporting settings: {str(e)}"
        )


@system_settings_router.get("/status")
def get_system_status():
    key = f"{_CACHE_PREFIX}:status"
    cached = cache_get(key)
    if cached is not None:
        return cached
    try:
        settings = settings_manager.export_settings()
        default_model = settings.get("default_model", {})
        module_models = settings.get("module_models", {})
        status = {
            "default_model": default_model,
            "configured_modules": len(module_models),
            "total_modules": len(settings_manager.get_all_modules()),
            "available_models": {
                "openai": len(
                    settings_manager.get_available_models().get("openai", [])
                ),
                "claude": len(
                    settings_manager.get_available_models().get("claude", [])
                ),
            },
            "claude_regions": settings_manager.get_claude_config().get(
                "available_regions", []
            ),
        }
        cache_set(key, status)
        return status
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Error getting system status: {str(e)}"
        )


@system_settings_router.post("/test-connection")
def test_model_connection(request: Dict[str, Any]):
    try:
        model_type = request.get("model_type", "openai")
        model_params = request.get("model_params", {})
        if model_type == "claude":
            import logging

            from connectors.claude_connector import ClaudeConnector

            region_name = model_params.get("region_name", "ap-south-1")
            model_id = model_params.get("model_id", None)
            logging.info(
                f"Testing Claude connection - Region: {region_name}, Model: {model_id}"
            )
            try:
                connector = ClaudeConnector(region_name=region_name, model_id=model_id)
                if not connector.client:
                    return {
                        "status": "error",
                        "message": "Failed to initialize AWS Bedrock client. Check AWS credentials.",
                    }
                success = connector.test_connection()
                if success:
                    return {
                        "status": "success",
                        "message": "Claude connection successful",
                    }
                else:
                    return {
                        "status": "error",
                        "message": "Claude connection failed. Check if model is enabled in AWS Bedrock console.",
                    }
            except Exception as claude_error:
                error_msg = str(claude_error)
                logging.error(f"Claude connection error: {error_msg}")
                if "AccessDeniedException" in error_msg:
                    return {
                        "status": "error",
                        "message": f"Access denied to Claude model. Please enable the model in AWS Bedrock console. Error: {error_msg}",
                    }
                elif "ResourceNotFoundException" in error_msg:
                    return {
                        "status": "error",
                        "message": f"Model not found. Check if the model ID is correct. Error: {error_msg}",
                    }
                elif "ValidationException" in error_msg:
                    return {
                        "status": "error",
                        "message": f"Invalid model ID format. Error: {error_msg}",
                    }
                else:
                    return {
                        "status": "error",
                        "message": f"Claude connection error: {error_msg}",
                    }
        elif model_type == "openai":
            try:
                from postgresDB.fetch_config import fetch_app_config_from_db
                from openai import AzureOpenAI, OpenAI
                import os
                
                config = fetch_app_config_from_db()
                openai_config = config.get("Openai", {})
                azure_config = config.get("Azure", {})
                
                api_type = openai_config.get("API_Type", "").lower()
                model_name = model_params.get("model") or openai_config.get("Engine", "gpt-4")
                
                if api_type == "azure":
                    api_key = (
                        azure_config.get("AzureApiKey") 
                        or openai_config.get("API_Key")
                        or os.getenv("AZURE_OPENAI_API_KEY")
                        or os.getenv("OPENAI_API_KEY")
                    )
                    api_base = (
                        azure_config.get("AzureEndpoint")
                        or openai_config.get("API_Base")
                        or os.getenv("AZURE_OPENAI_ENDPOINT")
                    )
                    api_version = (
                        openai_config.get("API_Version")
                        or os.getenv("AZURE_OPENAI_API_VERSION")
                    )
                    
                    if not api_key:
                        return {
                            "status": "error",
                            "message": "Azure OpenAI API key not configured",
                        }
                    if not api_base:
                        return {
                            "status": "error",
                            "message": "Azure OpenAI endpoint not configured",
                        }
                    if not api_version:
                        return {
                            "status": "error",
                            "message": "Azure OpenAI API version not configured",
                        }
                    if not model_name:
                        return {
                            "status": "error",
                            "message": "Model/Deployment name not configured",
                        }
                    
                    api_base = api_base.rstrip("/")
                    client = AzureOpenAI(
                        api_key=api_key,
                        api_version=api_version,
                        azure_endpoint=api_base,
                    )
                    
                    try:
                        response = client.chat.completions.create(
                            model=model_name,
                            messages=[
                                {"role": "user", "content": "Say 'Hi' if you can hear me."}
                            ],
                            max_tokens=10,
                            temperature=0.3
                        )
                        if response and response.choices:
                            return {
                                "status": "success",
                                "message": f"Azure OpenAI connection successful. Model: {model_name}",
                            }
                        else:
                            return {
                                "status": "error",
                                "message": "Azure OpenAI connection test failed - no response received",
                            }
                    except Exception as api_error:
                        error_msg = str(api_error)
                        if "DeploymentNotFound" in error_msg or "404" in error_msg:
                            return {
                                "status": "error",
                                "message": f"Deployment '{model_name}' not found. Please verify the deployment name in Azure OpenAI.",
                            }
                        elif "401" in error_msg or "Unauthorized" in error_msg:
                            return {
                                "status": "error",
                                "message": "Authentication failed. Please check your API key.",
                            }
                        else:
                            return {
                                "status": "error",
                                "message": f"Azure OpenAI connection test failed: {error_msg}",
                            }
                else:
                    api_key = (
                        openai_config.get("API_Key")
                        or os.getenv("OPENAI_API_KEY")
                    )
                    
                    if not api_key:
                        return {
                            "status": "error",
                            "message": "OpenAI API key not configured",
                        }
                    
                    client = OpenAI(api_key=api_key)
                    
                    try:
                        response = client.chat.completions.create(
                            model=model_name,
                            messages=[
                                {"role": "user", "content": "Say 'Hi' if you can hear me."}
                            ],
                            max_tokens=10,
                            temperature=0.3
                        )
                        if response and response.choices:
                            return {
                                "status": "success",
                                "message": f"OpenAI connection successful. Model: {model_name}",
                            }
                        else:
                            return {
                                "status": "error",
                                "message": "OpenAI connection test failed - no response received",
                            }
                    except Exception as api_error:
                        error_msg = str(api_error)
                        if "401" in error_msg or "Unauthorized" in error_msg:
                            return {
                                "status": "error",
                                "message": "Authentication failed. Please check your API key.",
                            }
                        elif "404" in error_msg or "model_not_found" in error_msg.lower():
                            return {
                                "status": "error",
                                "message": f"Model '{model_name}' not found. Please verify the model name.",
                            }
                        else:
                            return {
                                "status": "error",
                                "message": f"OpenAI connection test failed: {error_msg}",
                            }
            except Exception as e:
                return {
                    "status": "error",
                    "message": f"OpenAI configuration error: {str(e)}",
                }
        else:
            return {"status": "error", "message": f"Unknown model type: {model_type}"}
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Error testing connection: {str(e)}"
        )


@system_settings_router.get("/storage-provider")
def get_storage_provider():
    key = f"{_CACHE_PREFIX}:storage_provider"
    cached = cache_get(key)
    if cached is not None:
        return cached
    try:
        config_paths = [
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
            result = {"storage_provider": "azure", "aws_config": {}, "azure_config": {}}
        else:
            result = {
                "storage_provider": config.get("storage_provider", "azure"),
                "aws_config": config.get("aws_config", {}),
                "azure_config": config.get("azure_config", {}),
            }
        cache_set(key, result)
        return result
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Error getting storage provider: {str(e)}"
        )


@system_settings_router.post("/storage-provider")
def update_storage_provider(request: Dict[str, Any]):
    try:
        config_paths = [
            "config/app.setting.json",
            "../config/app.setting.json",
            "../../config/app.setting.json",
        ]
        config = None
        config_path = None
        for path in config_paths:
            if os.path.exists(path):
                with open(path, "r") as f:
                    config = json.load(f)
                config_path = path
                break
        if not config:
            BASE_DIR = os.path.dirname(
                os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            )
            config_path = os.path.join(BASE_DIR, "config", "app.setting.json")
            os.makedirs(os.path.dirname(config_path), exist_ok=True)
            config = {}
        if "storage_provider" in request:
            config["storage_provider"] = request["storage_provider"]
        if "aws_config" in request:
            if "aws_config" not in config:
                config["aws_config"] = {}
            config["aws_config"].update(request["aws_config"])
        if "azure_config" in request:
            if "azure_config" not in config:
                config["azure_config"] = {}
            config["azure_config"].update(request["azure_config"])
        with open(config_path, "w") as f:
            json.dump(config, f, indent=2)
        clear_pattern(_CACHE_PREFIX)
        return {
            "status": "success",
            "message": "Storage provider configuration updated",
        }
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Error updating storage provider: {str(e)}"
        )


@system_settings_router.post("/test-storage-connection")
def test_storage_connection(request: Dict[str, Any]):
    try:
        storage_provider = request.get("storage_provider", "azure")
        if not storage_provider:
            return {"success": False, "message": "Storage provider not specified"}
        if storage_provider == "azure":
            from azure.core.credentials import AzureKeyCredential
            from azure.search.documents.indexes import SearchIndexClient

            config_paths = [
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
                return {"success": False, "message": "Configuration file not found"}
            azure_config = config.get("AzureCognitiveSearch", {})
            endpoint = azure_config.get("SearchServiceEndpoint")
            if not endpoint:
                service_name = azure_config.get("SearchServiceName")
                if not service_name:
                    return {
                        "success": False,
                        "message": "Azure Search Service Name or Endpoint not configured",
                    }
                endpoint = f"https://{service_name}.search.windows.net"
            key = azure_config.get("SearchAdminKey")
            if not key:
                return {
                    "success": False,
                    "message": "Azure Search Admin Key not configured",
                }
            try:
                credential = AzureKeyCredential(key)
                client = SearchIndexClient(endpoint=endpoint, credential=credential)
                indexes = list(client.list_indexes())
                return {
                    "success": True,
                    "message": f"Azure connection successful. Found {len(indexes)} index(es).",
                }
            except Exception as e:
                return {
                    "success": False,
                    "message": f"Azure connection failed: {str(e)}",
                }
        elif storage_provider == "aws":
            try:
                from connectors.aws_bedrock_embedding import test_aws_bedrock_embedding
            except ImportError as ie:
                return {
                    "success": False,
                    "message": f"Failed to import AWS Bedrock connector: {str(ie)}",
                }
            try:
                from connectors.aws_opensearch_vector import test_aws_opensearch_vector
            except ImportError as ie:
                test_aws_opensearch_vector = None
                error_str = str(ie).lower()
                if "opensearchpy" in error_str or "opensearch-py" in error_str:
                    return {
                        "success": False,
                        "message": "OpenSearch connector not available. Please install: pip install opensearch-py",
                    }
            config_paths = [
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
                return {"success": False, "message": "Configuration file not found"}
            aws_config = config.get("AWS", {})
            bedrock_config = config.get("AWSBedrock", {})
            opensearch_config = config.get("AWSOpenSearch", {})
            region_name = aws_config.get("Region", "ap-south-1")
            model_id = bedrock_config.get("ModelId", "amazon.titan-embed-text-v2:0")
            opensearch_endpoint = opensearch_config.get("Endpoint")
            results = {"bedrock": False, "opensearch": False}
            messages = []
            try:
                bedrock_success = test_aws_bedrock_embedding(region_name, model_id)
                results["bedrock"] = bedrock_success
                if bedrock_success:
                    messages.append("AWS Bedrock connection successful")
                else:
                    messages.append("AWS Bedrock connection failed")
            except Exception as e:
                error_msg = str(e)
                messages.append(f"AWS Bedrock connection failed: {error_msg}")
            if opensearch_endpoint:
                if test_aws_opensearch_vector is None:
                    messages.append(
                        "AWS OpenSearch connector not available (opensearch-py not installed)"
                    )
                else:
                    try:
                        opensearch_success = test_aws_opensearch_vector(
                            opensearch_endpoint, region_name, "test-cases-vector1"
                        )
                        results["opensearch"] = opensearch_success
                        if opensearch_success:
                            messages.append("AWS OpenSearch connection successful")
                        else:
                            messages.append("AWS OpenSearch connection failed")
                    except Exception as e:
                        error_msg = str(e)
                        messages.append(
                            f"AWS OpenSearch connection failed: {error_msg}"
                        )
            else:
                messages.append("AWS OpenSearch endpoint not configured")
            overall_success = results["bedrock"] or results["opensearch"]
            return {
                "success": overall_success,
                "message": "; ".join(messages),
                "results": results,
            }
        else:
            return {
                "success": False,
                "message": f"Unknown storage provider: {storage_provider}",
            }
    except Exception as e:
        import traceback

        error_trace = traceback.format_exc()
        return {
            "success": False,
            "message": f"Error testing storage connection: {str(e)}",
            "error": error_trace if os.environ.get("DEBUG") else None,
        }


@system_settings_router.get("/aws-options")
def get_aws_options():
    key = f"{_CACHE_PREFIX}:aws_options"
    cached = cache_get(key)
    if cached is not None:
        return cached
    try:
        config_paths = [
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
        
        current_index = "assurealpha-index"  # Default
        if config:
            opensearch_config = config.get("AWSOpenSearch", {})
            aws_config = config.get("AWS", {})
            current_index = opensearch_config.get("IndexName") or aws_config.get("OpenSearchIndex") or "assurealpha-index"
        
        available_indexes = [current_index]  # Start with current index
        try:
            opensearch_config = config.get("AWSOpenSearch", {}) if config else {}
            endpoint = opensearch_config.get("Endpoint")
            use_fgac = opensearch_config.get("UseFGAC", False)
            master_user = opensearch_config.get("MasterUser")
            master_password = opensearch_config.get("MasterPassword")
            
            if endpoint and use_fgac and master_user and master_password:
                from connectors.aws_opensearch_vector import get_aws_opensearch_vector
                vector_service = get_aws_opensearch_vector(
                    opensearch_endpoint=endpoint,
                    region_name=config.get("AWS", {}).get("Region", "ap-south-1"),
                    index_name=current_index
                )
                if vector_service.client:
                    indices_response = vector_service.client.cat.indices(format='json')
                    for idx in indices_response:
                        idx_name = idx.get('index', '')
                        if idx_name and not idx_name.startswith('.'):  # Skip system indexes
                            if idx_name not in available_indexes:
                                available_indexes.append(idx_name)
        except Exception as e:
            print(f"Could not fetch indexes from OpenSearch: {e}")
        
        default_indexes = ["assurealpha-index", "test-cases-vector", "user-stories-vector", "knowledge_graph_poc"]
        for idx in default_indexes:
            if idx not in available_indexes:
                available_indexes.append(idx)
        
        result = {
            "regions": ["ap-south-1", "us-east-1", "us-west-2", "eu-west-1"],
            "bedrock_models": [
                "amazon.titan-embed-text-v2:0",
                "cohere.embed-english-v3",
            ],
            "opensearch_indexes": available_indexes,
            "default_opensearch_index": current_index,
        }
        cache_set(key, result)
        return result
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Error getting AWS options: {str(e)}"
        )


@system_settings_router.get("/opensearch-index")
def get_opensearch_index():
    key = f"{_CACHE_PREFIX}:opensearch_index"
    cached = cache_get(key)
    if cached is not None:
        return cached
    try:
        config_paths = [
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
            result = {"default_index": "assurealpha-index", "success": True}
        else:
            opensearch_config = config.get("AWSOpenSearch", {})
            aws_config = config.get("AWS", {})
            default_index = opensearch_config.get("IndexName") or aws_config.get("OpenSearchIndex") or "assurealpha-index"
            result = {"default_index": default_index, "success": True}
        cache_set(key, result)
        return result
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Error getting OpenSearch index: {str(e)}"
        )


@system_settings_router.post("/opensearch-index")
def update_opensearch_index(request: Dict[str, Any]):
    """Update the default OpenSearch index name"""
    try:
        new_index = request.get("index_name")
        if not new_index:
            raise HTTPException(status_code=400, detail="index_name is required")
        
        config_paths = [
            "config/app.setting.json",
            "../config/app.setting.json",
            "../../config/app.setting.json",
        ]
        config = None
        config_path = None
        for path in config_paths:
            if os.path.exists(path):
                with open(path, "r") as f:
                    config = json.load(f)
                config_path = path
                break
        
        if not config:
            BASE_DIR = os.path.dirname(
                os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            )
            config_path = os.path.join(BASE_DIR, "config", "app.setting.json")
            os.makedirs(os.path.dirname(config_path), exist_ok=True)
            config = {}
        
        if "AWS" in config:
            config["AWS"]["OpenSearchIndex"] = new_index
        
        if "AWSOpenSearch" in config:
            config["AWSOpenSearch"]["IndexName"] = new_index
        
        if "aws_config" in config:
            config["aws_config"]["opensearch_index"] = new_index
        
        with open(config_path, "w") as f:
            json.dump(config, f, indent=2)
        clear_pattern(_CACHE_PREFIX)
        return {
            "success": True,
            "message": f"OpenSearch index updated to '{new_index}'",
            "index_name": new_index
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Error updating OpenSearch index: {str(e)}"
        )


@system_settings_router.get("/general")
def get_general_settings():
    key = f"{_CACHE_PREFIX}:general"
    cached = cache_get(key)
    if cached is not None:
        return cached
    try:
        config_paths = [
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
            result = {
                "settings": {
                    "default_priority": "High",
                    "auto_save": True,
                    "email_notifications": True,
                    "jira_integration": False,
                    "slack_integration": False,
                    "api_timeout": 30,
                }
            }
        else:
            general_settings = config.get("GeneralSettings", {})
            default_settings = {
                "default_priority": general_settings.get("default_priority", "High"),
                "auto_save": general_settings.get("auto_save", True),
                "email_notifications": general_settings.get("email_notifications", True),
                "jira_integration": general_settings.get("jira_integration", False),
                "slack_integration": general_settings.get("slack_integration", False),
                "api_timeout": general_settings.get("api_timeout", 30),
            }
            result = {"settings": default_settings}
        cache_set(key, result)
        return result
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Error getting general settings: {str(e)}"
        )


@system_settings_router.post("/general")
def update_general_settings(request: Dict[str, Any]):
    try:
        config_paths = [
            "config/app.setting.json",
            "../config/app.setting.json",
            "../../config/app.setting.json",
        ]
        config = None
        config_path = None
        for path in config_paths:
            if os.path.exists(path):
                with open(path, "r") as f:
                    config = json.load(f)
                config_path = path
                break
        if not config:
            BASE_DIR = os.path.dirname(
                os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            )
            config_path = os.path.join(BASE_DIR, "config", "app.setting.json")
            os.makedirs(os.path.dirname(config_path), exist_ok=True)
            config = {}
        if "GeneralSettings" not in config:
            config["GeneralSettings"] = {}
        config["GeneralSettings"].update(request)
        with open(config_path, "w") as f:
            json.dump(config, f, indent=2)
        clear_pattern(_CACHE_PREFIX)
        return {"status": "success", "message": "General settings updated successfully"}
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Error updating general settings: {str(e)}"
        )


@system_settings_router.post("/jira/fetch")
def fetch_jira_from_ui(request: Dict[str, Any]):
    print('inside /jira/fetch', request.get("projects"),request.get("fieldconfig"))
    nodes = fetch_jira_issues(
        base_url=request.get("base_url"),
        EMAIL=request.get("email"),
        API_TOKEN=request.get("api_token"),
        PROJECT_KEY=request.get("projects"),
        field_config=request.get("field_config"),
        pull_from_date=request.get("pull_from_date")
    )

    return nodes



@system_settings_router.post("/jira/test-connection")
def test_jira_connection(request: Dict[str, Any]):

    base_url = request.get("base_url")
    email = request.get("email")
    api_token = request.get("api_token")
    print(base_url,email,api_token)
    if not base_url or not email or not api_token:
        return {
            "status": "failed",
            "message": "Missing required fields"
        }


    auth = HTTPBasicAuth(email, api_token)
    headers = {"Accept": "application/json"}

    # Step 1 — Test credentials
    auth_url = f"{base_url}/rest/api/3/myself"
    auth_response = requests.get(auth_url, headers=headers, auth=auth)

    if auth_response.status_code != 200:
        return {
            "status": "error",
            "message": "Invalid credentials or Jira URL"
        }

    # Step 2 — Fetch all projects
    project_url = f"{base_url}/rest/api/3/project/search"
    project_response = requests.get(project_url, headers=headers, auth=auth)

    if project_response.status_code != 200:
        return {
            "status": "error",
            "message": "Connected but failed to fetch projects"
        }

    projects_data = project_response.json().get("values", [])

    projects = [
        {
            "key": p["key"],
            "name": p["name"]
        }
        for p in projects_data
    ]

    return {
        "status": "success",
        "message": "Connection successful",
        "projects": projects
    }
