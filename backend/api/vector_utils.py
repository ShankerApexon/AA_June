import json
import os
import sys
from typing import Optional

from json_to_azure_uploader import JSONToAzureUploader
from logger import putlog

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
log = putlog(__name__)


def create_vector_azure_ada(
    user_story_id: str, context_content: Optional[str] = None
) -> bool:
    try:
        log.info(f"Creating vector embeddings for user story ID: {user_story_id}")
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
                log.info(f"Loading configuration from: {path}")
                with open(path, "r") as f:
                    config = json.load(f)
                break
        if not config:
            log.error("Could not find configuration file")
            return False
        azure_endpoint = config["AzureCognitiveSearch"].get("SearchServiceEndpoint")
        if not azure_endpoint:
            service_name = config["AzureCognitiveSearch"]["SearchServiceName"]
            azure_endpoint = f"https://{service_name}.search.windows.net"
        azure_key = config["AzureCognitiveSearch"]["SearchAdminKey"]
        index_name = config["AzureCognitiveSearch"]["IndexName"]
        openai_api_key = config["Openai"]["API_Key"]
        openai_api_base = config["Openai"]["API_Base"]
        openai_api_version = config["Openai"]["API_Version"]
        log.info(f"Initializing JSONToAzureUploader with endpoint: {azure_endpoint}")
        uploader = JSONToAzureUploader(
            search_endpoint=azure_endpoint,
            search_key=azure_key,
            openai_api_key=openai_api_key,
            openai_api_base=openai_api_base,
            openai_api_version=openai_api_version,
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
                user_story_data = uploader.load_json_file(user_story_path)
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
        log.info(f"Uploading {user_story_id} to Azure Search index: {index_name}")
        result = uploader.upload_to_azure_search(user_story_data, index_name)
        log.info(
            f"Successfully uploaded {user_story_id} to Azure Search index with {result} documents"
        )
        return True
    except Exception as e:
        import traceback

        log.error(f"Error creating vector for {user_story_id}: {str(e)}")
        log.error(traceback.format_exc())
        return False
