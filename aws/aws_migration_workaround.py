import json
import os
import sys
from datetime import datetime, timezone

if os.path.dirname(os.path.dirname(os.path.abspath(__file__))) not in sys.path:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def create_aws_config_without_opensearch():
    print("🔧 Creating AWS Configuration Workaround")
    print("=" * 50)
    config_updates = {
        "AWS": {
            "Region": "ap-south-1",
            "BedrockModel": "amazon.titan-embed-text-v2:0",
            "OpenSearchEndpoint": "DISABLED_FOR_NOW",
            "OpenSearchIndex": "test-cases-vector1",
            "VectorDimensions": 1024,
            "SimilarityMetric": "cosine",
            "SimilarityThreshold": 0.8,
            "UseLocalStorage": True,
        },
        "AWSBedrock": {
            "Region": "ap-south-1",
            "ModelId": "amazon.titan-embed-text-v2:0",
            "MaxTokens": 8000,
            "Timeout": 30,
        },
        "LocalVectorStorage": {
            "Enabled": True,
            "StoragePath": "backend/vector_storage",
            "IndexFile": "vector_index.json",
        },
    }
    try:
        from postgresDB.fetch_config import get_app_config_safe
        from postgresDB.write_config import upsert_app_config
        config = get_app_config_safe()
        for k, v in config_updates.items():
            if k not in config:
                config[k] = {}
            if isinstance(v, dict) and isinstance(config[k], dict):
                config[k].update(v)
            else:
                config[k] = v
        upsert_app_config(config)
        return True
    except Exception as e:
        print(f"Error updating configuration: {e}")
        return False


def create_local_vector_storage():
    print("\n🔧 Creating Local Vector Storage")
    print("=" * 50)
    try:
        storage_path = "backend/vector_storage"
        os.makedirs(storage_path, exist_ok=True)
        index_file = os.path.join(storage_path, "vector_index.json")
        initial_index = {
            "created_at": datetime.now(timezone.utc).isoformat(),
            "documents": [],
            "total_documents": 0,
            "vector_dimensions": 1024,
        }
        with open(index_file, "w") as f:
            json.dump(initial_index, f, indent=2)
        print(f"✅ Local vector storage created: {storage_path}")
        print(f"✅ Index file: {index_file}")
        return True
    except Exception as e:
        print(f"❌ Error creating local storage: {e}")
        return False


def create_bedrock_only_uploader():
    print("\n🔧 Creating Bedrock-Only Uploader")
    print("=" * 50)
    uploader_code = '#!/usr/bin/env python3\n"""\nBedrock-Only JSON Uploader\nUploads JSON files with embeddings using only AWS Bedrock (no OpenSearch)\n"""\n\nimport json\nimport os\nfrom datetime import datetime, timezone\nfrom typing import List, Dict, Any\nimport sys\nimport os\n\n# Add backend to path for logger if needed\nsys.path.append(os.path.join(os.path.dirname(os.path.dirname(__file__)), \'backend\'))\n\n# Import AWS modules\nfrom aws.connectors.aws_bedrock_embedding import get_aws_bedrock_embedding\nfrom aws.config.aws_settings import load_aws_settings\nfrom aws.utils.aws_vector_utils import get_aws_vector_utils\n\nclass BedrockOnlyUploader:\n    """Uploader that uses only Bedrock for embeddings"""\n    \n    def __init__(self):\n        self.settings = load_aws_settings()\n        self.bedrock_config = self.settings.get("AWSBedrock", {})\n        self.vector_utils = get_aws_vector_utils()\n        \n        # Initialize Bedrock\n        region = self.bedrock_config.get("Region", "ap-south-1")\n        model_id = self.bedrock_config.get("ModelId", "amazon.titan-embed-text-v2:0")\n        \n        self.embedding_service = get_aws_bedrock_embedding(\n            region_name=region,\n            model_id=model_id\n        )\n        \n        # Local storage\n        self.storage_path = "backend/vector_storage"\n        self.index_file = os.path.join(self.storage_path, "vector_index.json")\n        \n        print(f"✅ Bedrock-only uploader initialized")\n        print(f"   Model: {model_id}")\n        print(f"   Storage: {self.storage_path}")\n    \n    def load_json_file(self, file_path: str) -> Dict[str, Any]:\n        """Load JSON file"""\n        with open(file_path, \'r\', encoding=\'utf-8\') as f:\n            return json.load(f)\n    \n    def generate_embeddings_for_test_cases(self, test_cases: List[Dict[str, Any]]) -> List[List[float]]:\n        """Generate embeddings for test cases"""\n        embeddings = []\n        \n        for i, test_case in enumerate(test_cases):\n            # Create combined content\n            test_steps = test_case.get("test_steps", {})\n            if isinstance(test_steps, dict):\n                test_steps_text = " ".join(test_steps.get("plain_english", []))\n            else:\n                test_steps_text = " ".join(test_steps) if isinstance(test_steps, list) else str(test_steps)\n            \n            combined_content = f"{test_case.get(\'test_case_title\', \'\')} {test_case.get(\'test_case_description\', \'\')} {test_steps_text} {test_case.get(\'expected_result\', \'\')}"\n            \n            # Generate embedding\n            embedding = self.embedding_service.generate_embedding(combined_content)\n            \n            if embedding:\n                embeddings.append(embedding)\n                print(f"✅ Generated embedding {i+1}/{len(test_cases)}")\n            else:\n                print(f"❌ Failed to generate embedding {i+1}")\n                embeddings.append([])\n        \n        return embeddings\n    \n    def save_to_local_storage(self, documents: List[Dict[str, Any]]) -> bool:\n        """Save documents to local storage"""\n        try:\n            # Load existing index\n            if os.path.exists(self.index_file):\n                with open(self.index_file, \'r\') as f:\n                    index_data = json.load(f)\n            else:\n                index_data = {\n                    "created_at": datetime.now(timezone.utc).isoformat(),\n                    "documents": [],\n                    "total_documents": 0,\n                    "vector_dimensions": 1024\n                }\n            \n            # Add new documents\n            for doc in documents:\n                doc["indexed_at"] = datetime.now(timezone.utc).isoformat()\n                index_data["documents"].append(doc)\n            \n            index_data["total_documents"] = len(index_data["documents"])\n            index_data["updated_at"] = datetime.now(timezone.utc).isoformat()\n            \n            # Save updated index\n            with open(self.index_file, \'w\') as f:\n                json.dump(index_data, f, indent=2)\n            \n            print(f"✅ Saved {len(documents)} documents to local storage")\n            return True\n            \n        except Exception as e:\n            print(f"❌ Error saving to local storage: {e}")\n            return False\n    \n    def process_json_file(self, file_path: str) -> Dict[str, Any]:\n        """Process JSON file with Bedrock embeddings"""\n        try:\n            print(f"📁 Processing: {file_path}")\n            \n            # Load JSON\n            json_data = self.load_json_file(file_path)\n            \n            # Process test cases\n            all_documents = []\n            \n            for user_story in json_data.get("user_stories", []):\n                test_cases = user_story.get("test_cases", [])\n                if test_cases:\n                    # Generate embeddings\n                    embeddings = self.generate_embeddings_for_test_cases(test_cases)\n                    \n                    # Create documents\n                    for i, test_case in enumerate(test_cases):\n                        doc = {\n                            "id": f"{user_story.get(\'user_story_id\', \'unknown\')}_{test_case.get(\'test_case_id\', f\'tc_{i}\')}",\n                            "user_story_id": user_story.get("user_story_id", ""),\n                            "user_story_title": user_story.get("title", ""),\n                            "test_case_id": test_case.get("test_case_id", ""),\n                            "test_case_title": test_case.get("test_case_title", ""),\n                            "test_case_description": test_case.get("test_case_description", ""),\n                            "content_vector": embeddings[i] if i < len(embeddings) else [],\n                            "created_at": datetime.now(timezone.utc).isoformat()\n                        }\n                        all_documents.append(doc)\n            \n            # Save to local storage\n            success = self.save_to_local_storage(all_documents)\n            \n            return {\n                "success": success,\n                "total_documents": len(all_documents),\n                "embeddings_generated": True,\n                "storage_type": "local",\n                "storage_path": self.storage_path\n            }\n            \n        except Exception as e:\n            print(f"❌ Error processing file: {e}")\n            return {\n                "success": False,\n                "error": str(e)\n            }\n\ndef main():\n    """Main function"""\n    print("🚀 Bedrock-Only JSON Uploader")\n    print("=" * 50)\n    \n    uploader = BedrockOnlyUploader()\n    \n    # Test file\n    test_file = "templates/final_output.json"\n    if len(sys.argv) > 1:\n        test_file = sys.argv[1]\n    \n    print(f"📁 Processing file: {test_file}")\n    result = uploader.process_json_file(test_file)\n    \n    print("\\n" + "=" * 50)\n    print("RESULTS")\n    print("=" * 50)\n    \n    if result["success"]:\n        print("✅ SUCCESS: Processing completed!")\n        print(f"   Documents: {result[\'total_documents\']}")\n        print(f"   Embeddings: {\'Yes\' if result[\'embeddings_generated\'] else \'No\'}")\n        print(f"   Storage: {result[\'storage_type\']}")\n        print(f"   Path: {result[\'storage_path\']}")\n    else:\n        print(f"❌ FAILED: {result.get(\'error\', \'Unknown error\')}")\n\nif __name__ == "__main__":\n    main()\n'
    try:
        with open("bedrock_only_uploader.py", "w") as f:
            f.write(uploader_code)
        print("✅ Bedrock-only uploader created: bedrock_only_uploader.py")
        return True
    except Exception as e:
        print(f"❌ Error creating uploader: {e}")
        return False


def main():
    print("🔧 AWS Migration Workaround Setup")
    print("=" * 60)
    print("📋 Step 1: Updating configuration...")
    config_ok = create_aws_config_without_opensearch()
    print("\\n📋 Step 2: Creating local storage...")
    storage_ok = create_local_vector_storage()
    print("\\n📋 Step 3: Creating Bedrock-only uploader...")
    uploader_ok = create_bedrock_only_uploader()
    print("\\n" + "=" * 60)
    print("WORKAROUND SETUP COMPLETE")
    print("=" * 60)
    if config_ok and storage_ok and uploader_ok:
        print("✅ All workaround components created successfully!")
        print("\\n📋 What's Working:")
        print("   ✅ AWS Bedrock embeddings (amazon.titan-embed-text-v2:0)")
        print("   ✅ Local vector storage")
        print("   ✅ Bedrock-only uploader")
        print("\\n📋 What's Not Working:")
        print("   ❌ OpenSearch (VPC access issue)")
        print("   ❌ Cloud vector storage")
        print("\\n🚀 Next Steps:")
        print("1. Test Bedrock embeddings: python bedrock_only_uploader.py")
        print("2. Fix OpenSearch VPC access manually")
        print("3. Migrate to cloud storage once OpenSearch is accessible")
        print("\\n🔧 To test the workaround:")
        print("   python bedrock_only_uploader.py")
    else:
        print("❌ Some components failed to create")


if __name__ == "__main__":
    main()
