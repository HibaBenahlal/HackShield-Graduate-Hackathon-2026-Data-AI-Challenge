"""Recherche lexicale BM25 sur les clauses du contrat."""
import math
import re
from collections import Counter


def tokens(text):
    return re.findall(r"[a-z]+", text.lower())


def rank(clauses, query):
    if not clauses:
        return []
    documents = {identifier: Counter(tokens(body)) for identifier, body in clauses.items()}
    average = sum(sum(document.values()) for document in documents.values()) / len(documents)
    terms = set(tokens(query))
    weights = {}
    for term in terms:
        frequency = sum(term in document for document in documents.values())
        weights[term] = math.log1p((len(documents) - frequency + .5) / (frequency + .5))
    scores = {}
    for identifier, document in documents.items():
        length = sum(document.values())
        normalizer = 1.5 * (.25 + .75 * length / max(average, 1))
        scores[identifier] = sum(weights[term] * document[term] * 2.5 / (document[term] + normalizer)
                                 for term in terms if document[term])
    return sorted((identifier for identifier, score in scores.items() if score > 0),
                  key=lambda identifier: (-scores[identifier], identifier))


def retrieve(clauses, entries, fraud, consistency, ranker=None):
    form = next((entry["attributes"] for entry in entries if entry["source_type"] == "form"), {})
    kind = form.get("incident_type")
    queries = ["mechanical failure excluded" if kind == "mechanical_failure" else
               "collision damage covered policy effective dates"]
    if kind == "collision":
        queries.append("deductible subtracted eligible repair amount")
    if consistency["status"] == "ambiguous" or not fraud["assessable"]:
        queries.append("missing evidence requires human review")
    if consistency["status"] == "inconsistent" or fraud["score"] >= .5:
        queries.append("material contradictions fraud review")
    matches = {}
    for query in queries:
        ranking = rank(clauses, query)
        if ranker:
            ranking = ranker(clauses, query, ranking)
        for identifier in ranking[:2]:
            matches[identifier] = clauses[identifier]
    return matches
