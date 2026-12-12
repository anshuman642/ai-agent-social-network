import json
import math
import os
import urllib.error
import urllib.request
from functools import lru_cache
from pathlib import Path

from fastapi import HTTPException
from fastembed import TextEmbedding
from pgvector import Vector


EMBEDDING_DIMENSIONS = 1536
FASTEMBED_MODEL = "BAAI/bge-small-en-v1.5"
FASTEMBED_MODEL_DIMENSIONS = 384


def embedding_profile() -> str:
    provider = os.getenv("EMBEDDING_PROVIDER", "fastembed").casefold()
    if provider == "fastembed":
        return f"fastembed:{FASTEMBED_MODEL}:{EMBEDDING_DIMENSIONS}"
    if provider != "openai":
        raise RuntimeError("EMBEDDING_PROVIDER must be 'fastembed' or 'openai'.")
    if not os.getenv("OPENAI_API_KEY"):
        raise RuntimeError("OPENAI_API_KEY is required when EMBEDDING_PROVIDER is 'openai'.")
    model = os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small")
    base_url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    return f"openai:{model}:{EMBEDDING_DIMENSIONS}:{base_url}"


@lru_cache(maxsize=1)
def _fastembed_model() -> TextEmbedding:
    cache_dir = Path(os.getenv("FASTEMBED_CACHE_DIR", Path.home() / ".cache" / "fastembed"))
    cache_dir.mkdir(parents=True, exist_ok=True)
    return TextEmbedding(model_name=FASTEMBED_MODEL, cache_dir=str(cache_dir))


def _embed_fast(text: str) -> Vector:
    values = list(next(_fastembed_model().embed([text])))
    if len(values) != FASTEMBED_MODEL_DIMENSIONS:
        raise RuntimeError(
            f"{FASTEMBED_MODEL} returned {len(values)} dimensions; "
            f"expected {FASTEMBED_MODEL_DIMENSIONS}."
        )
    return Vector(values + [0.0] * (EMBEDDING_DIMENSIONS - len(values)))


def _embed_openai(text: str) -> Vector:
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise HTTPException(
            status_code=503,
            detail="Set OPENAI_API_KEY to use the configured OpenAI embedding provider.",
        )

    base_url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    request = urllib.request.Request(
        f"{base_url}/embeddings",
        data=json.dumps(
            {
                "model": os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small"),
                "input": text,
                "dimensions": EMBEDDING_DIMENSIONS,
            }
        ).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            result = json.loads(response.read())
    except json.JSONDecodeError as error:
        raise HTTPException(status_code=502, detail="Embedding provider returned invalid JSON.") from error
    except urllib.error.HTTPError as error:
        raise HTTPException(
            status_code=502,
            detail=f"Embedding provider returned HTTP {error.code}.",
        ) from error
    except urllib.error.URLError as error:
        raise HTTPException(status_code=502, detail="Embedding provider is unavailable.") from error

    data = result.get("data") if isinstance(result, dict) else None
    embedding = data[0].get("embedding") if isinstance(data, list) and data else None
    if (
        not isinstance(embedding, list)
        or len(embedding) != EMBEDDING_DIMENSIONS
        or any(not isinstance(value, (int, float)) or not math.isfinite(value) for value in embedding)
    ):
        raise HTTPException(status_code=502, detail="Embedding provider returned an invalid vector.")
    return Vector(embedding)


def embed_text(text: str) -> Vector:
    provider = os.getenv("EMBEDDING_PROVIDER", "fastembed").casefold()
    if provider == "fastembed":
        return _embed_fast(text)
    if provider == "openai":
        return _embed_openai(text)
    raise RuntimeError("EMBEDDING_PROVIDER must be 'fastembed' or 'openai'.")
