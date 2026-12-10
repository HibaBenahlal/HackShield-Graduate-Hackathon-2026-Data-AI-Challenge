"""Modèles locaux optionnels pour la recherche et l'orientation."""
from collections import defaultdict


class HybridRanker:
    def __init__(self, encoder, reranker):
        self.encoder = encoder
        self.reranker = reranker
        self._documents = None
        self._vectors = None

    @classmethod
    def load(cls, encoder_name, reranker_name):
        from sentence_transformers import CrossEncoder, SentenceTransformer

        return cls(SentenceTransformer(encoder_name), CrossEncoder(reranker_name))

    def __call__(self, clauses, query, lexical):
        identifiers = list(clauses)
        if not identifiers:
            return []
        documents = tuple(clauses.values())
        if documents != self._documents:
            self._vectors = self.encoder.encode(list(documents), normalize_embeddings=True)
            self._documents = documents
        vector = self.encoder.encode([query], normalize_embeddings=True)[0]
        dense = sorted(identifiers, key=dict(zip(identifiers, self._vectors @ vector)).get, reverse=True)
        reciprocal_rank = defaultdict(float)
        for ranking in (lexical, dense):
            for index, identifier in enumerate(ranking, 1):
                reciprocal_rank[identifier] += 1 / (60 + index)
        candidates = sorted(reciprocal_rank, key=reciprocal_rank.get, reverse=True)[:8]
        scores = self.reranker.predict([(query, clauses[item]) for item in candidates])
        return [item for item, _ in sorted(zip(candidates, scores), key=lambda pair: float(pair[1]), reverse=True)]


class BartRouter:
    def __init__(self, model):
        from transformers import pipeline

        self.classifier = pipeline("zero-shot-classification", model=model, device=-1)

    def __call__(self, text):
        if not isinstance(text, str) or not text.strip():
            return None
        result = self.classifier(text, candidate_labels=[
            "automobile insurance claim", "home insurance claim", "health insurance claim",
            "professional liability claim",
        ])
        return result["labels"][0] == "automobile insurance claim" if result["scores"][0] >= .65 else None
