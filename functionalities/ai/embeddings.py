"""Optional CPU embeddings; local cache only, no downloads during requests."""
from functools import lru_cache

SMALL_MODEL = 'sentence-transformers/paraphrase-MiniLM-L3-v2'


@lru_cache(maxsize=1)
def encoder():
    from sentence_transformers import SentenceTransformer
    model = SentenceTransformer(SMALL_MODEL, device='cpu', local_files_only=True, trust_remote_code=False)
    model.max_seq_length = 256
    return model


def embed(model, texts):
    if not model.startswith('sentence-transformers/'):
        from .ollama import embed as ollama_embed
        return ollama_embed(model, texts)
    if model != SMALL_MODEL:
        raise ValueError('Choose the supported small sentence-transformer model.')
    try:
        return encoder().encode(texts, batch_size=8, normalize_embeddings=True, show_progress_bar=False).tolist()
    except (ImportError, OSError, RuntimeError, MemoryError, ValueError):
        raise ValueError('Local embeddings are not ready. Install and cache the small sentence-transformer model; text retrieval remains available.')
