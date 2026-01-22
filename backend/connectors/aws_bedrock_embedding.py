import json
import os
import sys
from typing import Any, Dict, List, Optional

import boto3
from logger import putlog

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
log = putlog(__file__)


class AWSBedrockEmbedding:

    def __init__(
        self,
        region_name: str = "ap-southeast-1",
        model_id: str = "amazon.titan-embed-text-v1",
    ):
        self.region_name = region_name
        self.model_id = model_id
        self.client = self._get_bedrock_runtime_client()
        log.info(f"AWS Bedrock Embedding initialized for region: {region_name}")
        log.info(f"Using model: {model_id}")

    def _get_bedrock_runtime_client(self):
        try:
            access_key = None
            secret_key = None
            try:
                import json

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
                        log.info("Using AWS credentials from app.setting.json")
            except Exception as config_error:
                log.warning(f"Could not load credentials from config: {config_error}")
            if access_key and secret_key:
                client = boto3.client(
                    "bedrock-runtime",
                    region_name=self.region_name,
                    aws_access_key_id=access_key,
                    aws_secret_access_key=secret_key,
                )
            else:
                client = boto3.client("bedrock-runtime", region_name=self.region_name)
            log.info(
                f"Bedrock Runtime client initialized for region: {self.region_name}"
            )
            return client
        except Exception as e:
            log.error(f"Error initializing Bedrock Runtime client: {e}")
            raise

    def generate_embedding(
        self, text: str, max_tokens: int = 8000
    ) -> Optional[List[float]]:
        if not text or not text.strip():
            log.warning("Empty text provided for embedding generation")
            return None
        try:
            if len(text) > max_tokens:
                text = text[:max_tokens]
                log.warning(f"Text truncated to {max_tokens} characters for embedding")
            log.info(f"Generating embedding for text: {text[:100]}...")
            if self.model_id.startswith("amazon.titan"):
                request_body = self._prepare_titan_request(text)
            elif self.model_id.startswith("cohere"):
                request_body = self._prepare_cohere_request(text)
            else:
                request_body = self._prepare_titan_request(text)
            response = self.client.invoke_model(
                modelId=self.model_id,
                body=json.dumps(request_body),
                contentType="application/json",
                accept="application/json",
            )
            response_body = json.loads(response["body"].read())
            embedding = self._extract_embedding_from_response(response_body)
            if embedding:
                log.info(
                    f"Successfully generated embedding with {len(embedding)} dimensions"
                )
                return embedding
            else:
                log.error("Failed to extract embedding from response")
                return None
        except Exception as e:
            log.error(f"Error generating embedding: {e}")
            return None

    def _prepare_titan_request(self, text: str) -> Dict[str, Any]:
        return {"inputText": text}

    def _prepare_cohere_request(self, text: str) -> Dict[str, Any]:
        return {"texts": [text], "input_type": "search_document"}

    def _extract_embedding_from_response(
        self, response_body: Dict[str, Any]
    ) -> Optional[List[float]]:
        try:
            if self.model_id.startswith("amazon.titan"):
                if "embedding" in response_body:
                    return response_body["embedding"]
                elif "embeddings" in response_body:
                    return response_body["embeddings"][0]
            elif self.model_id.startswith("cohere"):
                if "embeddings" in response_body:
                    return response_body["embeddings"][0]
            log.error(f"Unexpected response format: {response_body}")
            return None
        except Exception as e:
            log.error(f"Error extracting embedding from response: {e}")
            return None

    def generate_embeddings_batch(
        self, texts: List[str], batch_size: int = 10
    ) -> List[Optional[List[float]]]:
        embeddings = []
        for i in range(0, len(texts), batch_size):
            batch = texts[i : i + batch_size]
            log.info(f"Processing batch {i // batch_size + 1}: {len(batch)} texts")
            for text in batch:
                embedding = self.generate_embedding(text)
                embeddings.append(embedding)
        log.info(f"Generated {len(embeddings)} embeddings for {len(texts)} texts")
        return embeddings

    def get_embedding_dimensions(self) -> int:
        model_dimensions = {
            "amazon.titan-embed-text-v1": 1024,
            "amazon.titan-embed-text-v2": 1024,
            "cohere.embed-english-v3": 1024,
            "cohere.embed-multilingual-v3": 1024,
        }
        return model_dimensions.get(self.model_id, 1024)

    def test_connection(self) -> bool:
        try:
            test_text = "Test embedding generation"
            embedding = self.generate_embedding(test_text)
            if embedding and len(embedding) > 0:
                log.info(
                    f"Bedrock connection test successful. Embedding dimensions: {len(embedding)}"
                )
                return True
            else:
                log.error("Bedrock connection test failed: No embedding generated")
                return False
        except Exception as e:
            log.error(f"Bedrock connection test failed: {e}")
            return False


def get_aws_bedrock_embedding(
    region_name: str = "ap-southeast-1", model_id: str = "amazon.titan-embed-text-v1"
):
    return AWSBedrockEmbedding(region_name=region_name, model_id=model_id)


def test_aws_bedrock_embedding(
    region_name: str = "ap-southeast-1", model_id: str = "amazon.titan-embed-text-v1"
):
    try:
        embedding_service = get_aws_bedrock_embedding(
            region_name=region_name, model_id=model_id
        )
        return embedding_service.test_connection()
    except Exception as e:
        log.error(f"AWS Bedrock embedding test failed: {e}")
        return False


if __name__ == "__main__":
    print("🧪 Testing AWS Bedrock Embedding Service")
    print("=" * 50)
    success = test_aws_bedrock_embedding()
    if success:
        print("AWS Bedrock Embedding test successful!")
    else:
        print("AWS Bedrock Embedding test failed!")
        print("Please check your AWS credentials and Bedrock access.")
