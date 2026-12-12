import os
import unittest
from unittest.mock import patch

from backend.app.embeddings import (
    EMBEDDING_DIMENSIONS,
    FASTEMBED_MODEL_DIMENSIONS,
    _embed_fast,
    embedding_profile,
)


class FakeEmbeddingModel:
    def __init__(self, vector):
        self.vector = vector

    def embed(self, _texts):
        return iter([self.vector])


class EmbeddingProviderTests(unittest.TestCase):
    def test_fastembed_embedding_is_padded_to_database_dimension(self):
        values = [0.25] * FASTEMBED_MODEL_DIMENSIONS
        with patch("backend.app.embeddings._fastembed_model", return_value=FakeEmbeddingModel(values)):
            embedding = _embed_fast("diwali payment offer").to_list()

        self.assertEqual(len(embedding), EMBEDDING_DIMENSIONS)
        self.assertEqual(embedding[:FASTEMBED_MODEL_DIMENSIONS], values)
        self.assertEqual(embedding[FASTEMBED_MODEL_DIMENSIONS:], [0.0] * (
            EMBEDDING_DIMENSIONS - FASTEMBED_MODEL_DIMENSIONS
        ))

    def test_fastembed_dimension_mismatch_is_reported(self):
        with patch(
            "backend.app.embeddings._fastembed_model",
            return_value=FakeEmbeddingModel([0.1, 0.2]),
        ):
            with self.assertRaisesRegex(RuntimeError, "expected 384"):
                _embed_fast("diwali payment offer")

    def test_fastembed_is_the_default_provider(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(
                embedding_profile(),
                f"fastembed:BAAI/bge-small-en-v1.5:{EMBEDDING_DIMENSIONS}",
            )

    def test_openai_provider_requires_a_key(self):
        with patch.dict(
            os.environ,
            {"EMBEDDING_PROVIDER": "openai", "OPENAI_API_KEY": ""},
            clear=True,
        ):
            with self.assertRaisesRegex(RuntimeError, "OPENAI_API_KEY is required"):
                embedding_profile()


if __name__ == "__main__":
    unittest.main()
