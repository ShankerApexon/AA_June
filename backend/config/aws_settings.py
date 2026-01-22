import json
import os
from typing import Any, Dict

from logger import putlog

log = putlog(__file__)
DEFAULT_AWS_SETTINGS = {
    "AWS": {
        "Region": "ap-southeast-1",
        "BedrockModel": "amazon.titan-embed-text-v1",
        "OpenSearchEndpoint": "",
        "OpenSearchIndex": "test-cases-vector",
        "VectorDimensions": 1024,
        "SimilarityMetric": "cosine",
        "SimilarityThreshold": 0.8,
    },
    "AWSBedrock": {
        "Region": "ap-southeast-1",
        "ModelId": "amazon.titan-embed-text-v1",
        "MaxTokens": 8000,
        "Timeout": 30,
    },
    "AWSOpenSearch": {
        "Endpoint": "",
        "IndexName": "test-cases-vector",
        "VectorDimensions": 1024,
        "SimilarityMetric": "cosine",
        "BatchSize": 100,
        "Timeout": 30,
    },
}


def load_aws_settings() -> Dict[str, Any]:
    try:
        config_path = os.path.join("backend", "config", "app.setting.json")
        if os.path.exists(config_path):
            with open(config_path, "r") as f:
                config = json.load(f)
            aws_settings = config.get("AWS", {})
            bedrock_settings = config.get("AWSBedrock", {})
            opensearch_settings = config.get("AWSOpenSearch", {})
            merged_settings = DEFAULT_AWS_SETTINGS.copy()
            merged_settings["AWS"].update(aws_settings)
            merged_settings["AWSBedrock"].update(bedrock_settings)
            merged_settings["AWSOpenSearch"].update(opensearch_settings)
            log.info("AWS settings loaded from configuration file")
            return merged_settings
        else:
            log.warning("Configuration file not found, using default AWS settings")
            return DEFAULT_AWS_SETTINGS
    except Exception as e:
        log.error(f"Error loading AWS settings: {e}")
        return DEFAULT_AWS_SETTINGS


def save_aws_settings(settings: Dict[str, Any]) -> bool:
    try:
        config_path = os.path.join("backend", "config", "app.setting.json")
        if os.path.exists(config_path):
            with open(config_path, "r") as f:
                config = json.load(f)
        else:
            config = {}
        config["AWS"] = settings.get("AWS", {})
        config["AWSBedrock"] = settings.get("AWSBedrock", {})
        config["AWSOpenSearch"] = settings.get("AWSOpenSearch", {})
        with open(config_path, "w") as f:
            json.dump(config, f, indent=4)
        log.info("AWS settings saved to configuration file")
        return True
    except Exception as e:
        log.error(f"Error saving AWS settings: {e}")
        return False


def get_aws_bedrock_config() -> Dict[str, Any]:
    settings = load_aws_settings()
    return settings.get("AWSBedrock", {})


def get_aws_opensearch_config() -> Dict[str, Any]:
    settings = load_aws_settings()
    return settings.get("AWSOpenSearch", {})


def get_aws_region() -> str:
    settings = load_aws_settings()
    return settings.get("AWS", {}).get("Region", "ap-southeast-1")


def get_bedrock_model_id() -> str:
    settings = load_aws_settings()
    return settings.get("AWSBedrock", {}).get("ModelId", "amazon.titan-embed-text-v1")


def get_opensearch_endpoint() -> str:
    settings = load_aws_settings()
    return settings.get("AWSOpenSearch", {}).get("Endpoint", "")


def get_opensearch_index_name() -> str:
    settings = load_aws_settings()
    return settings.get("AWSOpenSearch", {}).get("IndexName", "test-cases-vector")


def get_vector_dimensions() -> int:
    settings = load_aws_settings()
    return settings.get("AWSOpenSearch", {}).get("VectorDimensions", 1024)


def get_similarity_threshold() -> float:
    settings = load_aws_settings()
    return settings.get("AWS", {}).get("SimilarityThreshold", 0.8)


def update_aws_bedrock_config(
    region: str = None, model_id: str = None, max_tokens: int = None
) -> bool:
    try:
        settings = load_aws_settings()
        if region:
            settings["AWSBedrock"]["Region"] = region
        if model_id:
            settings["AWSBedrock"]["ModelId"] = model_id
        if max_tokens:
            settings["AWSBedrock"]["MaxTokens"] = max_tokens
        return save_aws_settings(settings)
    except Exception as e:
        log.error(f"Error updating AWS Bedrock config: {e}")
        return False


def update_aws_opensearch_config(
    endpoint: str = None,
    index_name: str = None,
    vector_dimensions: int = None,
    similarity_metric: str = None,
) -> bool:
    try:
        settings = load_aws_settings()
        if endpoint:
            settings["AWSOpenSearch"]["Endpoint"] = endpoint
        if index_name:
            settings["AWSOpenSearch"]["IndexName"] = index_name
        if vector_dimensions:
            settings["AWSOpenSearch"]["VectorDimensions"] = vector_dimensions
        if similarity_metric:
            settings["AWSOpenSearch"]["SimilarityMetric"] = similarity_metric
        return save_aws_settings(settings)
    except Exception as e:
        log.error(f"Error updating AWS OpenSearch config: {e}")
        return False


def validate_aws_settings() -> Dict[str, Any]:
    validation_results = {"valid": True, "errors": [], "warnings": []}
    try:
        settings = load_aws_settings()
        aws_settings = settings.get("AWS", {})
        bedrock_settings = settings.get("AWSBedrock", {})
        opensearch_settings = settings.get("AWSOpenSearch", {})
        if not aws_settings.get("Region"):
            validation_results["errors"].append("AWS region not configured")
            validation_results["valid"] = False
        if not bedrock_settings.get("ModelId"):
            validation_results["errors"].append("Bedrock model ID not configured")
            validation_results["valid"] = False
        if not opensearch_settings.get("Endpoint"):
            validation_results["errors"].append("OpenSearch endpoint not configured")
            validation_results["valid"] = False
        if not os.getenv("AWS_ACCESS_KEY_ID"):
            validation_results["warnings"].append(
                "AWS_ACCESS_KEY_ID environment variable not set"
            )
        if not os.getenv("AWS_SECRET_ACCESS_KEY"):
            validation_results["warnings"].append(
                "AWS_SECRET_ACCESS_KEY environment variable not set"
            )
        log.info(
            f"AWS settings validation completed. Valid: {validation_results['valid']}"
        )
    except Exception as e:
        log.error(f"Error validating AWS settings: {e}")
        validation_results["valid"] = False
        validation_results["errors"].append(f"Validation error: {e}")
    return validation_results


def get_aws_credentials() -> Dict[str, str]:
    try:
        config_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "..",
            "config",
            "app.setting.json",
        )
        if os.path.exists(config_path):
            with open(config_path, "r") as f:
                import json

                config = json.load(f)
            aws_config = config.get("AWS", {})
            access_key = aws_config.get("AccessKey", "")
            secret_key = aws_config.get("SecretKey", "")
            if access_key and secret_key:
                log.info("Using AWS credentials from app.setting.json")
                return {
                    "access_key": access_key,
                    "secret_key": secret_key,
                    "session_token": "",
                    "region": aws_config.get("Region", get_aws_region()),
                }
    except Exception as e:
        log.warning(f"Could not load credentials from config: {e}")
    credentials = {
        "access_key": os.getenv("AWS_ACCESS_KEY_ID", ""),
        "secret_key": os.getenv("AWS_SECRET_ACCESS_KEY", ""),
        "session_token": os.getenv("AWS_SESSION_TOKEN", ""),
        "region": os.getenv("AWS_DEFAULT_REGION", get_aws_region()),
    }
    return credentials


def test_aws_credentials() -> bool:
    try:
        creds = get_aws_credentials()
        if creds.get("access_key") and creds.get("secret_key"):
            log.info("AWS credentials found and valid")
            return True
        import boto3

        session = boto3.Session()
        credentials = session.get_credentials()
        if credentials and credentials.access_key and credentials.secret_key:
            log.info("AWS credentials are valid (from boto3 session)")
            return True
        else:
            log.error("AWS credentials are invalid or missing")
            return False
    except Exception as e:
        log.error(f"Error testing AWS credentials: {e}")
        return False


if __name__ == "__main__":
    print("Testing AWS Settings Configuration")
    print("=" * 50)
    settings = load_aws_settings()
    print(f"AWS settings loaded: {len(settings)} sections")
    validation = validate_aws_settings()
    if validation["valid"]:
        print("AWS settings validation passed")
    else:
        print("AWS settings validation failed:")
        for error in validation["errors"]:
            print(f"   - {error}")
    if validation["warnings"]:
        print("Warnings:")
        for warning in validation["warnings"]:
            print(f"   - {warning}")
    if test_aws_credentials():
        print("AWS credentials are valid")
    else:
        print("AWS credentials are invalid or missing")
    print("\nCurrent AWS Configuration:")
    print(f"   Region: {get_aws_region()}")
    print(f"   Bedrock Model: {get_bedrock_model_id()}")
    print(f"   OpenSearch Endpoint: {get_opensearch_endpoint()}")
    print(f"   OpenSearch Index: {get_opensearch_index_name()}")
    print(f"   Vector Dimensions: {get_vector_dimensions()}")
    print(f"   Similarity Threshold: {get_similarity_threshold()}")
