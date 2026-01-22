import os
import sys
import traceback
from typing import Any, Dict

from logger import putlog

log = putlog(__name__)


def upload_to_azure_search(self, data: Dict[str, Any], index_name: str) -> int:
    try:
        log.info(f"Starting upload to Azure Search index: {index_name}")
        if not data:
            log.error("No data provided for upload")
            return 0
        if "user_stories" not in data:
            log.info("Reformatting data to include user_stories key")
            data = {"user_stories": [data]}
        documents = self.flatten_test_cases_with_embeddings(data)
        log.info(f"Generated {len(documents)} flattened documents for upload")
        result = self.upload_documents_to_index(documents, index_name)
        uploaded = result.get("uploaded", 0)
        log.info(f"Successfully uploaded {uploaded} documents to index {index_name}")
        return uploaded
    except Exception as e:
        log.error(f"Error uploading to Azure Search: {str(e)}")
        log.error(traceback.format_exc())
        return 0


def add_upload_method():
    try:
        parent_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        if parent_dir not in sys.path:
            sys.path.append(parent_dir)
        from json_to_azure_uploader import JSONToAzureUploader

        if not hasattr(JSONToAzureUploader, "upload_to_azure_search"):
            JSONToAzureUploader.upload_to_azure_search = upload_to_azure_search
            log.info(
                "Successfully added upload_to_azure_search method to JSONToAzureUploader class"
            )
            return True
        else:
            log.info(
                "upload_to_azure_search method already exists in JSONToAzureUploader class"
            )
            return True
    except Exception as e:
        log.error(f"Error adding upload method to JSONToAzureUploader: {str(e)}")
        log.error(traceback.format_exc())
        return False


success = add_upload_method()
if success:
    log.info("Successfully patched JSONToAzureUploader class")
else:
    log.error("Failed to patch JSONToAzureUploader class")
