import glob
import json
import os
import sys
from typing import Any, Dict, List

_project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

import numpy as np
from config.config_file import configuration
from openai import AzureOpenAI, OpenAI

VECTOR_STORAGE_PATH = os.path.join(
    os.path.dirname(os.path.dirname(__file__)), "vector_storage"
)
INDEX_FILE = os.path.join(VECTOR_STORAGE_PATH, "chatbot_index.json")


class CodebaseEmbedder:

    def __init__(self):
        self.vectors: List[Dict[str, Any]] = []
        self.client = self._init_client()
        self._load_index()

    def _init_client(self):
        azure_config = configuration.get("Azure", {})
        openai_config = configuration.get("Openai", {})
        if azure_config.get("AzureEndpoint") and azure_config.get("AzureApiKey"):
            return AzureOpenAI(
                api_key=azure_config.get("AzureApiKey"),
                api_version=openai_config.get("API_Version", "2023-05-15"),
                azure_endpoint=azure_config.get("AzureEndpoint"),
            )
        if openai_config.get("API_Type") == "azure":
            return AzureOpenAI(
                api_key=openai_config.get("API_Key"),
                api_version=openai_config.get("API_Version"),
                azure_endpoint=openai_config.get("API_Base"),
            )
        else:
            return OpenAI(api_key=openai_config.get("API_Key"))

    def _get_embedding(self, text: str) -> List[float]:
        try:
            model = configuration.get("Azure", {}).get(
                "EmbeddingModel", "text-embedding-ada-002"
            )
            response = self.client.embeddings.create(input=text, model=model)
            return response.data[0].embedding
        except Exception as e:
            print(f"Error generating embedding: {e}")
            return []

    def scan_codebase(self, root_dir: str):
        print(f"Scanning codebase at {root_dir}...")
        py_files = glob.glob(os.path.join(root_dir, "**", "*.py"), recursive=True)
        js_files = glob.glob(
            os.path.join(root_dir, "**", "*.jsx"), recursive=True
        ) + glob.glob(os.path.join(root_dir, "**", "*.js"), recursive=True)
        all_files = py_files + js_files
        for file_path in all_files:
            if "venv" in file_path or ".git" in file_path or "__pycache__" in file_path:
                continue
            try:
                with open(file_path, "r", encoding="utf-8") as f:
                    content = f.read()
                chunks = self._chunk_text(content)
                for i, chunk in enumerate(chunks):
                    embedding = self._get_embedding(chunk)
                    if embedding:
                        self.vectors.append(
                            {
                                "id": f"{file_path}_{i}",
                                "content": chunk,
                                "metadata": {"file_path": file_path, "type": "code"},
                                "embedding": embedding,
                            }
                        )
            except Exception as e:
                print(f"Failed to process {file_path}: {e}")
        self._save_index()
        return len(self.vectors)

    def _chunk_text(self, text: str, max_chars: int = 2000) -> List[str]:
        return [text[i : i + max_chars] for i in range(0, len(text), max_chars)]

    def _save_index(self):
        if not os.path.exists(VECTOR_STORAGE_PATH):
            os.makedirs(VECTOR_STORAGE_PATH)
        with open(INDEX_FILE, "w", encoding="utf-8") as f:
            json.dump(self.vectors, f)

    def _load_index(self):
        if os.path.exists(INDEX_FILE):
            with open(INDEX_FILE, "r", encoding="utf-8") as f:
                self.vectors = json.load(f)

    def search(self, query: str, top_k: int = 5) -> List[Dict[str, Any]]:
        query_vec = self._get_embedding(query)
        if not query_vec:
            return []
        results = []
        for item in self.vectors:
            vec = item["embedding"]
            score = np.dot(query_vec, vec) / (
                np.linalg.norm(query_vec) * np.linalg.norm(vec)
            )
            results.append((score, item))
        results.sort(key=lambda x: x[0], reverse=True)
        return [r[1] for r in results[:top_k]]


embedder = CodebaseEmbedder()
