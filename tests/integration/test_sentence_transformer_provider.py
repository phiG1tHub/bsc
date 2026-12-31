import os
import time
import unittest


@unittest.skipUnless(
    os.environ.get("RUN_REAL_MODEL_TESTS") == "1",
    "set RUN_REAL_MODEL_TESTS=1 to run the real embedding-model test",
)
class SentenceTransformerProviderIntegrationTests(unittest.TestCase):
    def test_real_provider_can_encode(self):
        from clause_selection.embeddings.sentence_transformer_provider import (
            SentenceTransformerProvider,
        )

        provider = SentenceTransformerProvider(
            model_name="sentence-transformers/all-MiniLM-L6-v2",
            device="cpu",
            batch_size=64,
        )
        started = time.monotonic()
        result = provider.encode(["test clause"])
        elapsed = time.monotonic() - started

        print(f"Encoding took {elapsed:.2f} seconds")
        self.assertEqual(len(result), 1)
