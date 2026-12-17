"""共用文字處理：正規化比對與離線向量。"""
from __future__ import annotations

import os
import re
import unicodedata
import zlib
from functools import lru_cache

import numpy as np


def normalize(text: str) -> str:
    """去除空白與標點差異，讓「逐字引用」的檢查不受排版影響。"""
    text = unicodedata.normalize("NFKC", text).lower()
    return re.sub(r"[\W_]+", "", text)


def contains_quote(source: str, quote: str) -> bool:
    q = normalize(quote)
    return len(q) >= 2 and q in normalize(source)


DIM = 512


def _hash_embed(text: str) -> np.ndarray:
    """字元 bigram 雜湊向量：離線、可重現，但只反映字面相似度。"""
    vec = np.zeros(DIM, dtype=np.float32)
    s = normalize(text)
    for i in range(max(len(s) - 1, 0)):
        vec[zlib.crc32(s[i : i + 2].encode()) % DIM] += 1
    return vec


@lru_cache(maxsize=1)
def _provider_embedder():
    from langchain.embeddings import init_embeddings

    return init_embeddings(os.environ["EMBEDDING_MODEL"])


@lru_cache(maxsize=4096)
def embed(text: str) -> np.ndarray:
    """EMBEDDING_MODEL 有設定時使用語意模型，否則使用離線字元向量。"""
    if os.getenv("EMBEDDING_MODEL"):
        vec = np.asarray(_provider_embedder().embed_query(text), dtype=np.float32)
    else:
        vec = _hash_embed(text)
    norm = float(np.linalg.norm(vec))
    return vec / norm if norm else vec


def similarity(a: str, b: str) -> float:
    return float(embed(a) @ embed(b))
