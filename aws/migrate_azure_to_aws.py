import json
import os
import sys
from datetime import datetime, timezone
from typing import Any, Dict, List

from logger import putlog

from aws.config.aws_settings import (
    load_aws_settings,
    test_aws_credentials,
    validate_aws_settings,
)
from aws.connectors.aws_bedrock_embedding import (
    get_aws_bedrock_embedding,
    test_aws_bedrock_embedding,
)
from aws.connectors.aws_opensearch_vector import (
    get_aws_opensearch_vector,
    test_aws_opensearch_vector,
)
from aws.utils.aws_vector_utils import get_aws_vector_utils

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.append(
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "backend")
)
log = putlog(__file__)


class AzureToAWSMigrator:

    def __init__(self):
        self.settings = load_aws_settings()
        self.vector_utils = get_aws_vector_utils()
        self.embedding_service = None
        self.vector_service = None
        log.info("Azure to AWS Migrator initialized")

    def validate_aws_setup(self) -> Dict[str, Any]:
        try:
            log.info("Validating AWS setup...")
            settings_validation = validate_aws_settings()
            credentials_valid = test_aws_credentials()
            bedrock_region = self.settings.get("AWSBedrock", {}).get(
                "Region", "ap-southeast-1"
            )
            bedrock_model = self.settings.get("AWSBedrock", {}).get(
                "ModelId", "amazon.titan-embed-text-v1"
            )
            bedrock_valid = test_aws_bedrock_embedding(
                region_name=bedrock_region, model_id=bedrock_model
            )
            opensearch_endpoint = self.settings.get("AWSOpenSearch", {}).get(
                "Endpoint", ""
            )
            opensearch_region = self.settings.get("AWSBedrock", {}).get(
                "Region", "ap-southeast-1"
            )
            opensearch_index = self.settings.get("AWSOpenSearch", {}).get(
                "IndexName", "test-cases-vector"
            )
            opensearch_valid = False
            if opensearch_endpoint:
                opensearch_valid = test_aws_opensearch_vector(
                    opensearch_endpoint=opensearch_endpoint,
                    region_name=opensearch_region,
                    index_name=opensearch_index,
                )
            else:
                log.warning("OpenSearch endpoint not configured")
            validation_results = {
                "overall_success": settings_validation["valid"]
                and credentials_valid
                and bedrock_valid
                and opensearch_valid,
                "settings_valid": settings_validation["valid"],
                "credentials_valid": credentials_valid,
                "bedrock_valid": bedrock_valid,
                "opensearch_valid": opensearch_valid,
                "errors": settings_validation.get("errors", []),
                "warnings": settings_validation.get("warnings", []),
            }
            if not opensearch_endpoint:
                validation_results["warnings"].append(
                    "OpenSearch endpoint not configured"
                )
            log.info(
                f"AWS setup validation completed. Overall success: {validation_results['overall_success']}"
            )
            return validation_results
        except Exception as e:
            log.error(f"Error validating AWS setup: {e}")
            return {
                "overall_success": False,
                "settings_valid": False,
                "credentials_valid": False,
                "bedrock_valid": False,
                "opensearch_valid": False,
                "errors": [f"Validation error: {e}"],
                "warnings": [],
            }

    def initialize_aws_services(self) -> bool:
        try:
            log.info("Initializing AWS services...")
            bedrock_region = self.settings.get("AWSBedrock", {}).get(
                "Region", "ap-southeast-1"
            )
            bedrock_model = self.settings.get("AWSBedrock", {}).get(
                "ModelId", "amazon.titan-embed-text-v1"
            )
            self.embedding_service = get_aws_bedrock_embedding(
                region_name=bedrock_region, model_id=bedrock_model
            )
            opensearch_endpoint = self.settings.get("AWSOpenSearch", {}).get(
                "Endpoint", ""
            )
            opensearch_region = self.settings.get("AWSBedrock", {}).get(
                "Region", "ap-southeast-1"
            )
            opensearch_index = self.settings.get("AWSOpenSearch", {}).get(
                "IndexName", "test-cases-vector"
            )
            if opensearch_endpoint:
                self.vector_service = get_aws_opensearch_vector(
                    opensearch_endpoint=opensearch_endpoint,
                    region_name=opensearch_region,
                    index_name=opensearch_index,
                )
            else:
                log.error("OpenSearch endpoint not configured")
                return False
            log.info("AWS services initialized successfully")
            return True
        except Exception as e:
            log.error(f"Error initializing AWS services: {e}")
            return False

    def export_azure_data(
        self, azure_data: List[Dict[str, Any]], output_file: str
    ) -> bool:
        try:
            log.info(f"Exporting {len(azure_data)} Azure documents to {output_file}")
            export_data = {
                "export_timestamp": datetime.now(timezone.utc).isoformat(),
                "source": "azure_cognitive_search",
                "total_documents": len(azure_data),
                "documents": azure_data,
            }
            with open(output_file, "w", encoding="utf-8") as f:
                json.dump(export_data, f, indent=2, ensure_ascii=False)
            log.info(f"Azure data exported successfully to {output_file}")
            return True
        except Exception as e:
            log.error(f"Error exporting Azure data: {e}")
            return False

    def import_azure_data(self, input_file: str) -> List[Dict[str, Any]]:
        try:
            log.info(f"Importing Azure data from {input_file}")
            with open(input_file, "r", encoding="utf-8") as f:
                import_data = json.load(f)
            documents = import_data.get("documents", [])
            log.info(f"Imported {len(documents)} Azure documents from {input_file}")
            return documents
        except Exception as e:
            log.error(f"Error importing Azure data: {e}")
            return []

    def convert_azure_to_aws_format(
        self, azure_documents: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        try:
            log.info(f"Converting {len(azure_documents)} Azure documents to AWS format")
            aws_documents = []
            for azure_doc in azure_documents:
                aws_doc = self.vector_utils.convert_azure_to_aws_format(azure_doc)
                if aws_doc:
                    aws_documents.append(aws_doc)
            log.info(f"Converted {len(aws_documents)} documents to AWS format")
            return aws_documents
        except Exception as e:
            log.error(f"Error converting Azure to AWS format: {e}")
            return []

    def migrate_data(self, azure_documents: List[Dict[str, Any]]) -> Dict[str, Any]:
        try:
            log.info(f"Starting migration of {len(azure_documents)} documents")
            aws_documents = self.convert_azure_to_aws_format(azure_documents)
            if not aws_documents:
                return {
                    "success": False,
                    "error": "No documents converted to AWS format",
                    "total_documents": len(azure_documents),
                    "migrated": 0,
                    "failed": len(azure_documents),
                }
            vector_dimensions = self.settings.get("AWSOpenSearch", {}).get(
                "VectorDimensions", 1024
            )
            similarity_metric = self.settings.get("AWSOpenSearch", {}).get(
                "SimilarityMetric", "cosine"
            )
            if not self.vector_service.create_vector_index(
                vector_dimensions=vector_dimensions, similarity_metric=similarity_metric
            ):
                return {
                    "success": False,
                    "error": "Failed to create vector index",
                    "total_documents": len(azure_documents),
                    "migrated": 0,
                    "failed": len(azure_documents),
                }
            batch_size = self.settings.get("AWSOpenSearch", {}).get("BatchSize", 100)
            result = self.vector_service.index_documents_batch(
                aws_documents, batch_size
            )
            log.info(
                f"Migration completed: {result['indexed']} migrated, {result['failed']} failed"
            )
            return result
        except Exception as e:
            log.error(f"Error migrating data: {e}")
            return {
                "success": False,
                "error": str(e),
                "total_documents": len(azure_documents),
                "migrated": 0,
                "failed": len(azure_documents),
            }

    def run_migration(
        self, azure_data_file: str = None, export_file: str = None
    ) -> Dict[str, Any]:
        try:
            log.info("Starting Azure to AWS migration process")
            validation = self.validate_aws_setup()
            if not validation["overall_success"]:
                return {
                    "success": False,
                    "error": "AWS setup validation failed",
                    "validation_results": validation,
                }
            if not self.initialize_aws_services():
                return {"success": False, "error": "Failed to initialize AWS services"}
            if azure_data_file and os.path.exists(azure_data_file):
                azure_documents = self.import_azure_data(azure_data_file)
            else:
                log.info(
                    "No Azure data file provided, creating sample data for demonstration"
                )
                azure_documents = self._create_sample_azure_data()
            if not azure_documents:
                return {"success": False, "error": "No Azure documents to migrate"}
            if export_file:
                self.export_azure_data(azure_documents, export_file)
            migration_result = self.migrate_data(azure_documents)
            if migration_result["success"]:
                document_count = self.vector_service.get_document_count()
                log.info(
                    f"Migration verification: {document_count} documents in AWS OpenSearch"
                )
                migration_result["aws_document_count"] = document_count
            return migration_result
        except Exception as e:
            log.error(f"Error in migration process: {e}")
            return {"success": False, "error": str(e)}

    def _create_sample_azure_data(self) -> List[Dict[str, Any]]:
        sample_data = [
            {
                "id": "sample_1",
                "content": "Test user login functionality",
                "contentVector": [0.1] * 1024,
                "user_story_id": "US-001",
                "user_story_title": "User Login",
                "user_story_description": "As a user, I want to login to the system",
                "test_case_id": "TC-001",
                "test_case_title": "Valid Login",
                "test_case_description": "Test valid user login",
                "test_steps_text": "Enter username and password, click login",
                "expected_result": "User should be logged in successfully",
                "createdDate": datetime.now(timezone.utc).isoformat(),
                "updatedDate": datetime.now(timezone.utc).isoformat(),
            },
            {
                "id": "sample_2",
                "content": "Test user logout functionality",
                "contentVector": [0.2] * 1024,
                "user_story_id": "US-002",
                "user_story_title": "User Logout",
                "user_story_description": "As a user, I want to logout from the system",
                "test_case_id": "TC-002",
                "test_case_title": "Valid Logout",
                "test_case_description": "Test valid user logout",
                "test_steps_text": "Click logout button",
                "expected_result": "User should be logged out successfully",
                "createdDate": datetime.now(timezone.utc).isoformat(),
                "updatedDate": datetime.now(timezone.utc).isoformat(),
            },
        ]
        log.info(f"Created {len(sample_data)} sample Azure documents")
        return sample_data


def main():
    print("🚀 Azure to AWS Migration Tool")
    print("=" * 60)
    migrator = AzureToAWSMigrator()
    import argparse

    parser = argparse.ArgumentParser(description="Migrate from Azure to AWS")
    parser.add_argument("--azure-file", help="Path to Azure data file")
    parser.add_argument("--export-file", help="Path to export file")
    parser.add_argument(
        "--validate-only", action="store_true", help="Only validate AWS setup"
    )
    args = parser.parse_args()
    if args.validate_only:
        print("🔍 Validating AWS setup...")
        validation = migrator.validate_aws_setup()
        print("\n📋 Validation Results:")
        print(
            f"   Overall Success: {('✅' if validation['overall_success'] else '❌')}"
        )
        print(f"   Settings Valid: {('✅' if validation['settings_valid'] else '❌')}")
        print(
            f"   Credentials Valid: {('✅' if validation['credentials_valid'] else '❌')}"
        )
        print(f"   Bedrock Valid: {('✅' if validation['bedrock_valid'] else '❌')}")
        print(
            f"   OpenSearch Valid: {('✅' if validation['opensearch_valid'] else '❌')}"
        )
        if validation["errors"]:
            print("\n❌ Errors:")
            for error in validation["errors"]:
                print(f"   - {error}")
        if validation["warnings"]:
            print("\n⚠️ Warnings:")
            for warning in validation["warnings"]:
                print(f"   - {warning}")
        return
    print("🔄 Starting migration process...")
    result = migrator.run_migration(
        azure_data_file=args.azure_file, export_file=args.export_file
    )
    print("\n" + "=" * 50)
    print("MIGRATION RESULTS")
    print("=" * 50)
    if result["success"]:
        print("✅ SUCCESS: Migration completed!")
        print(f"   Total documents: {result['total_documents']}")
        print(f"   Migrated: {result['migrated']}")
        print(f"   Failed: {result['failed']}")
        if "aws_document_count" in result:
            print(f"   AWS document count: {result['aws_document_count']}")
    else:
        print(f"❌ FAILED: {result.get('error', 'Unknown error')}")
    print(f"\nMigration completed at: {datetime.now().isoformat()}")


if __name__ == "__main__":
    main()
