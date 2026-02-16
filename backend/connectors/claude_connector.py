import json
import logging
from typing import Any, Dict, List, Optional

try:
    import boto3

    BOTO3_AVAILABLE = True
except ImportError:
    BOTO3_AVAILABLE = False
    boto3 = None


class ClaudeConnector:

    def __init__(self, region_name: str = "ap-south-1", model_id: str = None):
        self.region_name = region_name
        self.model_id = (
            model_id
            or "arn:aws:bedrock:ap-south-1:840648909882:inference-profile/global.anthropic.claude-sonnet-4-5-20250929-v1:0"
        )
        self.client = None
        self.logger = logging.getLogger(__name__)
        if not BOTO3_AVAILABLE:
            self.logger.warning("boto3 not available - Claude connector will not work")
            self.client = None
            return
        try:
            access_key = None
            secret_key = None
            try:
                import os
                from postgresDB.fetch_config import fetch_app_config_from_db

                config = fetch_app_config_from_db()
                aws_config = config.get("AWS", {})
                access_key = aws_config.get("AccessKey")
                secret_key = aws_config.get("SecretKey")
                if access_key and secret_key:
                    self.logger.info("Using AWS credentials from database")
            except Exception as config_error:
                self.logger.warning(
                    f"Could not load credentials from database: {config_error}"
                )
                try:
                    import os
                    config_path = os.path.join(
                        os.path.dirname(
                            os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
                        ),
                        "config",
                        "app.setting.json",
                    )
                    if os.path.exists(config_path):
                        with open(config_path, "r") as f:
                            config = json.load(f)
                        aws_config = config.get("AWS", {})
                        access_key = aws_config.get("AccessKey")
                        secret_key = aws_config.get("SecretKey")
                        if access_key and secret_key:
                            self.logger.info("Using AWS credentials from app.setting.json")
                except Exception as fallback_error:
                    self.logger.warning(
                        f"Could not load credentials from config file: {fallback_error}"
                    )
            if access_key and secret_key:
                self.client = boto3.client(
                    "bedrock-runtime",
                    region_name=region_name,
                    aws_access_key_id=access_key,
                    aws_secret_access_key=secret_key,
                )
            else:
                self.client = boto3.client("bedrock-runtime", region_name=region_name)
            self.logger.info(f"Claude connector initialized for region: {region_name}")
        except Exception as e:
            self.logger.error(f"Failed to initialize Claude connector: {e}")
            self.client = None

    def generate_response(
        self, prompt: str, max_tokens: int = 3000, temperature: float = 0.5
    ) -> Optional[str]:
        if not self.client:
            self.logger.error(
                "Claude client not initialized - boto3 may not be available"
            )
            return None
        try:
            request_body = {
                "anthropic_version": "bedrock-2023-05-31",
                "max_tokens": max_tokens,
                "temperature": temperature,
                "messages": [
                    {"role": "user", "content": [{"type": "text", "text": prompt}]}
                ],
            }
            response = self.client.invoke_model(
                modelId=self.model_id, body=json.dumps(request_body)
            )
            response_body = json.loads(response["body"].read())
            if "content" in response_body:
                content = response_body["content"]
                if isinstance(content, list) and len(content) > 0:
                    return content[0].get("text", "")
            self.logger.warning("No content found in Claude response")
            return None
        except Exception as e:
            self.logger.error(f"Error generating Claude response: {e}")
            return None

    def generate_streaming_response(
        self, prompt: str, max_tokens: int = 3000, temperature: float = 0.5
    ):
        if not self.client:
            self.logger.error(
                "Claude client not initialized - boto3 may not be available"
            )
            yield "Error: Claude client not available"
            return
        try:
            request_body = {
                "anthropic_version": "bedrock-2023-05-31",
                "max_tokens": max_tokens,
                "temperature": temperature,
                "messages": [
                    {"role": "user", "content": [{"type": "text", "text": prompt}]}
                ],
            }
            response = self.client.invoke_model_with_response_stream(
                modelId=self.model_id, body=json.dumps(request_body)
            )
            for event in response["body"]:
                chunk = json.loads(event["chunk"]["bytes"])
                if chunk["type"] == "content_block_delta":
                    yield chunk["delta"].get("text", "")
        except Exception as e:
            self.logger.error(f"Error generating streaming Claude response: {e}")
            yield f"Error: {e}"

    def test_connection(self) -> bool:
        if not self.client:
            self.logger.error(
                "Claude client not initialized - boto3 may not be available"
            )
            return False
        try:
            self.logger.info(f"Testing connection to model: {self.model_id}")
            test_prompt = "Hello, respond with just 'Hi there!'"
            response = self.generate_response(test_prompt, max_tokens=10)
            if response and "hi" in response.lower():
                self.logger.info("Claude connection test successful")
                return True
            elif response:
                self.logger.warning(
                    f"Claude connection test - got response but unexpected content: {response[:100]}"
                )
                return True
            else:
                self.logger.warning(
                    "Claude connection test failed - no response received"
                )
                return False
        except Exception as e:
            error_msg = str(e)
            self.logger.error(f"Claude connection test failed: {error_msg}")
            if "AccessDeniedException" in error_msg:
                self.logger.error(
                    "Access denied - model may not be enabled in AWS Bedrock console"
                )
            elif "ResourceNotFoundException" in error_msg:
                self.logger.error("Model not found - check if the model ID is correct")
            elif "ValidationException" in error_msg:
                self.logger.error("Validation error - check model ID format")
            return False

    def get_available_models(self) -> List[Dict[str, Any]]:
        if not BOTO3_AVAILABLE:
            self.logger.warning("boto3 not available - cannot get available models")
            return []
        try:
            bedrock_client = boto3.client("bedrock", region_name=self.region_name)
            response = bedrock_client.list_foundation_models()
            claude_models = []
            for model in response["modelSummaries"]:
                if "anthropic" in model["modelId"].lower():
                    claude_models.append(
                        {
                            "model_id": model["modelId"],
                            "provider": model["providerName"],
                            "status": model["modelLifecycle"]["status"],
                        }
                    )
            return claude_models
        except Exception as e:
            self.logger.error(f"Error getting available models: {e}")
            return []

    def update_model(self, new_model_id: str) -> bool:
        try:
            self.model_id = new_model_id
            self.logger.info(f"Model ID updated to: {new_model_id}")
            return True
        except Exception as e:
            self.logger.error(f"Error updating model ID: {e}")
            return False


claude_connector = None


def get_claude_connector(
    region_name: str = "ap-south-1", model_id: str = None
) -> ClaudeConnector:
    global claude_connector
    if claude_connector is None:
        claude_connector = ClaudeConnector(region_name=region_name, model_id=model_id)
    return claude_connector


def test_claude_connection(
    region_name: str = "ap-south-1", model_id: str = None
) -> bool:
    try:
        connector = get_claude_connector(region_name=region_name, model_id=model_id)
        return connector.test_connection()
    except Exception as e:
        logging.error(f"Claude connection test failed: {e}")
        return False
