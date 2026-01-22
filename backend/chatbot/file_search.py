import os
import re
from pathlib import Path
from typing import Any, Dict, List

PROJECT_ROOT = Path(__file__).parent.parent.parent.absolute()
SEARCHABLE_EXTENSIONS = {
    ".py",
    ".jsx",
    ".js",
    ".ts",
    ".tsx",
    ".json",
    ".md",
    ".html",
    ".css",
    ".yaml",
    ".yml",
    ".txt",
}
EXCLUDED_DIRS = {
    "node_modules",
    "__pycache__",
    ".git",
    "venv",
    "dist",
    "build",
    ".idea",
    "vector_storage",
    "logs",
    "workflows",
}
MAX_FILE_SIZE = 100 * 1024


def get_all_project_files() -> List[Path]:
    files = []
    for root, dirs, filenames in os.walk(PROJECT_ROOT):
        dirs[:] = [d for d in dirs if d not in EXCLUDED_DIRS]
        for filename in filenames:
            ext = os.path.splitext(filename)[1].lower()
            if ext in SEARCHABLE_EXTENSIONS:
                files.append(Path(root) / filename)
    return files


def search_files_by_keywords(query: str, max_results: int = 5) -> List[Dict[str, Any]]:
    stop_words = {
        "the",
        "a",
        "an",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "being",
        "have",
        "has",
        "had",
        "do",
        "does",
        "did",
        "will",
        "would",
        "could",
        "should",
        "may",
        "might",
        "must",
        "can",
        "to",
        "of",
        "in",
        "for",
        "on",
        "with",
        "at",
        "by",
        "from",
        "as",
        "into",
        "through",
        "during",
        "before",
        "after",
        "above",
        "below",
        "between",
        "under",
        "again",
        "further",
        "then",
        "once",
        "here",
        "there",
        "when",
        "where",
        "why",
        "how",
        "all",
        "each",
        "few",
        "more",
        "most",
        "other",
        "some",
        "such",
        "no",
        "nor",
        "not",
        "only",
        "own",
        "same",
        "so",
        "than",
        "too",
        "very",
        "just",
        "and",
        "but",
        "if",
        "or",
        "because",
        "until",
        "while",
        "this",
        "that",
        "these",
        "those",
        "what",
        "which",
        "who",
        "whom",
        "i",
        "me",
        "my",
        "you",
        "your",
        "he",
        "she",
        "it",
        "we",
        "they",
        "find",
        "help",
        "looking",
        "want",
        "need",
        "please",
        "tell",
        "show",
        "get",
        "know",
    }
    words = re.findall("\\b[a-zA-Z_][a-zA-Z0-9_]*\\b", query.lower())
    keywords = [w for w in words if w not in stop_words and len(w) > 2]
    if not keywords:
        return []
    results = []
    files = get_all_project_files()
    for file_path in files:
        try:
            if file_path.stat().st_size > MAX_FILE_SIZE:
                continue
            filename_lower = file_path.name.lower()
            filename_match_score = sum((1 for kw in keywords if kw in filename_lower))
            with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
            content_lower = content.lower()
            content_match_score = 0
            matched_lines = []
            for kw in keywords:
                count = content_lower.count(kw)
                if count > 0:
                    content_match_score += min(count, 10)
                    for i, line in enumerate(content.split("\n")):
                        if kw in line.lower() and len(matched_lines) < 5:
                            matched_lines.append(f"Line {i + 1}: {line.strip()[:150]}")
            total_score = filename_match_score * 5 + content_match_score
            if total_score > 0:
                relative_path = file_path.relative_to(PROJECT_ROOT)
                results.append(
                    {
                        "file": str(relative_path),
                        "score": total_score,
                        "matched_lines": matched_lines[:3],
                        "filename_match": filename_match_score > 0,
                    }
                )
        except Exception:
            continue
    results.sort(key=lambda x: x["score"], reverse=True)
    return results[:max_results]


def search_for_ui_elements(query: str) -> str:
    keywords = re.findall("\\b[a-zA-Z_][a-zA-Z0-9_]*\\b", query.lower())
    jsx_files = []
    for root, dirs, filenames in os.walk(PROJECT_ROOT / "react_frontend" / "src"):
        dirs[:] = [d for d in dirs if d not in EXCLUDED_DIRS]
        for filename in filenames:
            if filename.endswith(".jsx") or filename.endswith(".tsx"):
                jsx_files.append(Path(root) / filename)
    results = []
    for file_path in jsx_files:
        try:
            filename_lower = file_path.stem.lower()
            for kw in keywords:
                if kw in filename_lower or filename_lower in kw:
                    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                        content = f.read()
                    lines = content.split("\n")[:30]
                    preview = "\n".join(
                        [
                            l
                            for l in lines
                            if l.strip() and (not l.strip().startswith("import"))
                        ]
                    )[:500]
                    relative_path = file_path.relative_to(PROJECT_ROOT)
                    results.append(
                        {
                            "component": file_path.stem,
                            "path": str(relative_path),
                            "preview": preview,
                        }
                    )
                    break
        except Exception:
            continue
    if not results:
        return ""
    output = "**Found UI Components:**\n"
    for r in results[:5]:
        output += f"\n- **{r['component']}** (`{r['path']}`)\n"
    return output


def get_project_structure_context() -> str:
    structure = []
    for item in PROJECT_ROOT.iterdir():
        if item.name in EXCLUDED_DIRS or item.name.startswith("."):
            continue
        if item.is_dir():
            file_count = sum(
                (
                    1
                    for _ in item.rglob("*")
                    if _.is_file() and _.suffix in SEARCHABLE_EXTENSIONS
                )
            )
            structure.append(f"📁 **{item.name}/** - {file_count} files")
            subdirs = [
                d.name
                for d in item.iterdir()
                if d.is_dir() and d.name not in EXCLUDED_DIRS
            ][:5]
            if subdirs:
                structure.append(f"   └── Subdirs: {', '.join(subdirs)}")
        elif item.suffix in SEARCHABLE_EXTENSIONS:
            structure.append(f"📄 {item.name}")
    return "\n".join(structure)


def dynamic_search(query: str) -> str:
    results = search_files_by_keywords(query)
    if not results:
        return "No matching files found in the project."
    output = "**Dynamic Search Results from Project Files:**\n\n"
    for r in results:
        output += f"📄 **{r['file']}**"
        if r["filename_match"]:
            output += " (filename match)"
        output += "\n"
        if r["matched_lines"]:
            for line in r["matched_lines"]:
                output += f"   - {line}\n"
        output += "\n"
    return output
