import json
import os
import pickle
import re
from typing import Optional

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer


class Chunk:
    def __init__(self, text: str, chapter: str = "", section: str = "", article: str = ""):
        self.text = text
        self.chapter = chapter
        self.section = section
        self.article = article


CHUNK_CACHE_PATH = os.path.join(
    os.path.dirname(__file__), "..", "..", "data", "guidelines_chunks", "chunks.json"
)
VECTORIZER_CACHE_PATH = os.path.join(
    os.path.dirname(__file__), "..", "..", "data", "guidelines_chunks", "vectorizer.pkl"
)
GUIDELINES_PATH = os.path.join(
    os.path.dirname(__file__), "..", "..", "data", "guidelines_full.txt"
)


class KnowledgeBase:
    def __init__(self):
        self.chunks: list[Chunk] = []
        self._vectorizer: Optional[TfidfVectorizer] = None
        self._tfidf_matrix = None

    def build(self, force: bool = False):
        if not force and os.path.exists(CHUNK_CACHE_PATH):
            self._load_cache()
            return

        if not os.path.exists(GUIDELINES_PATH):
            raise FileNotFoundError(
                f"审查指南全文未找到: {GUIDELINES_PATH}\n"
                f"请将 patent-exam-agent/data/guidelines_full.txt 放置好"
            )

        with open(GUIDELINES_PATH, "r", encoding="utf-8") as f:
            text = f.read()

        self.chunks = self._chunk_text(text)
        self._build_index()
        self._save_cache()

    def _chunk_text(self, text: str) -> list[Chunk]:
        chunks = []
        pages = re.split(r"={3,}\s*Page \d+\s*={3,}", text)

        for page_text in pages:
            page_text = page_text.strip()
            if not page_text or len(page_text) < 50:
                continue

            paragraphs = re.split(r"\n\s*\n", page_text)
            buffer = ""
            for para in paragraphs:
                para = para.strip()
                if not para:
                    continue
                if len(buffer) + len(para) > 800:
                    if buffer:
                        chunks.append(self._classify_chunk(buffer.strip()))
                    buffer = para
                else:
                    buffer += "\n" + para if buffer else para
            if buffer:
                chunks.append(self._classify_chunk(buffer.strip()))

        return chunks

    def _classify_chunk(self, text: str) -> Chunk:
        chapter = ""
        section = ""
        article = ""

        patterns = {
            "chapter": r"(?:第[一二三四五六]部分|第[一二三四五六七八九十]+章)\s*(.+?)(?:\n|$)",
            "section": r"(\d+[\.\d]*\s*.+?)(?:\n|$)",
            "article": r"(?:法|专利法)\s*(\d+(?:\.\d+)?)",
        }

        for match in re.finditer(patterns["article"], text):
            article = f"专利法第{match.group(1)}条"
            break

        for match in re.finditer(patterns["chapter"], text):
            chapter = match.group(1).strip()
            break

        return Chunk(text=text, chapter=chapter, section=section, article=article)

    def _build_index(self):
        texts = [c.text for c in self.chunks]
        self._vectorizer = TfidfVectorizer(
            analyzer="char",
            ngram_range=(2, 4),
            max_features=50000,
            dtype=np.float32,
        )
        self._tfidf_matrix = self._vectorizer.fit_transform(texts)

    def _save_cache(self):
        import time
        os.makedirs(os.path.dirname(CHUNK_CACHE_PATH), exist_ok=True)
        data = []
        for c in self.chunks:
            data.append({
                "text": c.text,
                "chapter": c.chapter,
                "section": c.section,
                "article": c.article,
            })
        with open(CHUNK_CACHE_PATH, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        with open(VECTORIZER_CACHE_PATH, "wb") as f:
            pickle.dump(self._vectorizer, f)

    def _load_cache(self):
        with open(CHUNK_CACHE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        self.chunks = []
        for item in data:
            chunk = Chunk(
                text=item["text"],
                chapter=item.get("chapter", ""),
                section=item.get("section", ""),
                article=item.get("article", ""),
            )
            self.chunks.append(chunk)
        with open(VECTORIZER_CACHE_PATH, "rb") as f:
            self._vectorizer = pickle.load(f)
        texts = [c.text for c in self.chunks]
        self._tfidf_matrix = self._vectorizer.transform(texts)

    def search(self, query: str, top_k: int = 5, chapter_filter: str = "") -> list[Chunk]:
        if not self.chunks:
            self.build()

        query_vec = self._vectorizer.transform([query])

        candidates = self.chunks
        if chapter_filter:
            candidates = [c for c in candidates if chapter_filter in c.chapter]
        if not candidates:
            candidates = self.chunks

        idx_map = {id(c): i for i, c in enumerate(self.chunks)}
        scores = []
        for c in candidates:
            idx = idx_map[id(c)]
            sim = (query_vec @ self._tfidf_matrix[idx].T).toarray()[0, 0]
            scores.append((sim, c))

        scores.sort(key=lambda x: x[0], reverse=True)
        return [c for _, c in scores[:top_k]]
