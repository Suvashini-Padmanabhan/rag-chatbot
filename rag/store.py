"""ChromaDB (meaning) + BM25 (keywords), merged with Reciprocal Rank Fusion."""
import re

from chromadb.config import Settings
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_ollama import OllamaEmbeddings
from rank_bm25 import BM25Plus

import config


class PrefixedEmbeddings(Embeddings):
    """nomic-embed-text works best when documents and queries are labelled."""

    def __init__(self, base):
        self.base = base

    def embed_documents(self, texts):
        return self.base.embed_documents([f"search_document: {t}" for t in texts])

    def embed_query(self, text):
        return self.base.embed_query(f"search_query: {text}")


def default_embeddings():
    base = OllamaEmbeddings(model=config.EMBED_MODEL, base_url=config.OLLAMA_URL,
                            num_gpu=config.NUM_GPU)
    return PrefixedEmbeddings(base) if "nomic" in config.EMBED_MODEL else base


def tokenize(text):
    return re.findall(r"\w+", text.lower())


class HybridStore:
    def __init__(self, embeddings=None, directory=None):
        self.db = Chroma(
            collection_name="documents",
            embedding_function=embeddings or default_embeddings(),
            persist_directory=str(directory or config.DB_DIR),
            client_settings=Settings(anonymized_telemetry=False, is_persistent=True,
                                     persist_directory=str(directory or config.DB_DIR)),
            collection_metadata={"hnsw:space": "cosine"},
        )
        self._rebuild_bm25()

    def _rebuild_bm25(self):
        stored = self.db.get(include=["documents", "metadatas"])
        self.docs = {
            i: Document(id=i, page_content=text, metadata=meta)
            for i, text, meta in zip(stored["ids"], stored["documents"], stored["metadatas"])
        }
        self.ids = list(self.docs)
        self.tokens = [set(tokenize(self.docs[i].page_content)) for i in self.ids]
        self.bm25 = BM25Plus(
            [tokenize(self.docs[i].page_content) for i in self.ids]
        ) if self.ids else None

    def add(self, name, chunks):
        """Add a file's chunks, replacing an older version with the same name."""
        if not chunks:
            return 0
        old = self.db.get(where={"source": name})["ids"]
        for start in range(0, len(chunks), 64):
            batch = chunks[start:start + 64]
            self.db.add_documents(batch, ids=[c.id for c in batch])
        stale = sorted(set(old) - {c.id for c in chunks})
        if stale:  # removed only after the new version was saved
            self.db.delete(ids=stale)
        self._rebuild_bm25()
        return len(chunks)

    def delete(self, name):
        ids = self.db.get(where={"source": name})["ids"]
        if ids:
            self.db.delete(ids=ids)
            self._rebuild_bm25()

    def sources(self):
        return sorted({d.metadata["source"] for d in self.docs.values()})

    def keyword_search(self, query, k):
        words = set(tokenize(query))
        if not self.bm25 or not words:
            return []
        scores = self.bm25.get_scores(tokenize(query))
        hits = [n for n in range(len(self.ids)) if words & self.tokens[n]]
        hits.sort(key=lambda n: scores[n], reverse=True)
        return [self.ids[n] for n in hits[:k]]

    def vector_search(self, query, k):
        if not self.ids:
            return []
        return [d.id for d in self.db.similarity_search(query, k=min(k, len(self.ids)))]

    def search(self, query, k=None, keyword_weight=0.5):
        rankings = [
            (keyword_weight, self.keyword_search(query, config.CANDIDATES)),
            (1 - keyword_weight, self.vector_search(query, config.CANDIDATES)),
        ]
        scores = {}
        for weight, ranking in rankings:
            if weight <= 0:
                continue
            for rank, doc_id in enumerate(ranking, start=1):
                scores[doc_id] = scores.get(doc_id, 0) + weight / (60 + rank)
        best = sorted(scores, key=scores.get, reverse=True)[: k or config.TOP_K]
        return [self.docs[i] for i in best]
