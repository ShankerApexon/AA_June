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
        try:
            self.client = self._init_client()
        except Exception as e:
            print(f"Embedder client init failed: {e}")
            self.client = None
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
        if self.client is None:
            return []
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
        if not root_dir or not os.path.isdir(root_dir):
            print(f"Scan skipped: root_dir not found or not a directory: {root_dir}")
            return 0
        print(f"Scanning codebase at {root_dir}...")
        skip_parts = ("venv", ".git", "__pycache__", "node_modules", "dist", "build", "vector_storage", ".idea", "logs")
        py_files = glob.glob(os.path.join(root_dir, "**", "*.py"), recursive=True)
        js_files = glob.glob(os.path.join(root_dir, "**", "*.jsx"), recursive=True)
        js_files += glob.glob(os.path.join(root_dir, "**", "*.js"), recursive=True)
        ts_files = glob.glob(os.path.join(root_dir, "**", "*.ts"), recursive=True)
        ts_files += glob.glob(os.path.join(root_dir, "**", "*.tsx"), recursive=True)
        md_files = glob.glob(os.path.join(root_dir, "**", "*.md"), recursive=True)
        config_jsons = []
        for base in ("config", "backend/config", "react_frontend/src"):
            path = os.path.join(root_dir, base)
            if os.path.isdir(path):
                config_jsons.extend(glob.glob(os.path.join(path, "**", "*.json"), recursive=True))
        app_config = os.path.join(root_dir, "react_frontend", "src", "app_config.json")
        if os.path.isfile(app_config) and app_config not in config_jsons:
            config_jsons.append(app_config)
        all_files = py_files + js_files + ts_files + md_files + config_jsons
        seen = set()
        for file_path in all_files:
            if any(part in file_path for part in skip_parts):
                continue
            if file_path in seen:
                continue
            seen.add(file_path)
            try:
                with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                    content = f.read()
                if len(content) > 500000:
                    content = content[:500000]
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
        try:
            self._save_index()
        except Exception as e:
            print(f"Could not save index (e.g. read-only): {e}")
        return len(self.vectors)

    def _chunk_text(self, text: str, max_chars: int = 2500) -> List[str]:
        return [text[i : i + max_chars] for i in range(0, len(text), max_chars)]

    def _save_index(self):
        try:
            if not os.path.exists(VECTOR_STORAGE_PATH):
                os.makedirs(VECTOR_STORAGE_PATH)
            with open(INDEX_FILE, "w", encoding="utf-8") as f:
                json.dump(self.vectors, f)
        except OSError as e:
            print(f"Could not write vector index: {e}")
            raise

    def _load_index(self):
        if not os.path.exists(INDEX_FILE):
            return
        try:
            with open(INDEX_FILE, "r", encoding="utf-8", errors="ignore") as f:
                loaded = json.load(f)
            if isinstance(loaded, list):
                self.vectors = [v for v in loaded if isinstance(v, dict) and v.get("embedding")]
            else:
                self.vectors = []
        except (json.JSONDecodeError, OSError) as e:
            print(f"Could not load index, using empty: {e}")
            self.vectors = []

    def search(self, query: str, top_k: int = 5) -> List[Dict[str, Any]]:
        query_vec = self._get_embedding(query)
        if not query_vec:
            return []
        qnorm = np.linalg.norm(query_vec)
        if qnorm == 0:
            return []
        results = []
        for item in self.vectors:
            vec = item.get("embedding")
            if not vec:
                continue
            vnorm = np.linalg.norm(vec)
            if vnorm == 0:
                continue
            score = np.dot(query_vec, vec) / (qnorm * vnorm)
            results.append((score, item))
        results.sort(key=lambda x: x[0], reverse=True)
        return [r[1] for r in results[:top_k]]


embedder = CodebaseEmbedder()
