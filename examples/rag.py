"""Retrieve documents from a local handbook and generate a cited answer."""

import argparse
import json
import re
from collections import Counter
from collections.abc import Iterable
from hashlib import blake2b
from math import sqrt
from pathlib import Path

from agenttrace import AgentTrace

from ._common import ChatProvider, configure_cli, open_example, print_result

_HANDBOOK = Path(__file__).parent / "data" / "handbook.json"
_WORDS = re.compile(r"[a-z0-9]+")
_SENTENCES = re.compile(r"(?<=[.!?])\s+")
_STOP_WORDS = {
    "a",
    "after",
    "an",
    "and",
    "for",
    "from",
    "how",
    "in",
    "is",
    "it",
    "of",
    "the",
    "to",
    "what",
    "when",
}


def terms(text: str) -> set[str]:
    return set(_WORDS.findall(text.lower())).difference(_STOP_WORDS)


def embedding(text: str) -> dict[int, float]:
    vector: Counter[int] = Counter()
    for token in _WORDS.findall(text.lower()):
        if token in _STOP_WORDS:
            continue
        feature = blake2b(token.encode("utf-8"), digest_size=2).digest()
        vector[feature[0]] += 1 if feature[1] % 2 else -1
    norm = sqrt(sum(weight * weight for weight in vector.values()))
    return {position: weight / norm for position, weight in vector.items()} if norm else {}


def similarity(one: dict[int, float], other: dict[int, float]) -> float:
    return sum(weight * other.get(position, 0.0) for position, weight in one.items())


def by_sentence(texts: Iterable[str]) -> list[str]:
    return [
        sentence.strip()
        for text in texts
        for sentence in _SENTENCES.split(text)
        if sentence.strip()
    ]


def extract_answer(query: str, matches: list[dict[str, str]]) -> str:
    query_terms = terms(query)
    candidates = [
        (len(terms(sentence) & query_terms), sentence, document["id"])
        for document in matches
        for sentence in by_sentence([document["text"]])
    ]
    if not candidates:
        return "I could not verify an answer in the handbook."
    score, sentence, citation = max(candidates)
    return f"{sentence} [{citation}]" if score else "I could not verify an answer in the handbook."


def run(
    client: AgentTrace,
    query: str,
    provider: ChatProvider | None = None,
    *,
    expected_document: str | None = "returns",
) -> tuple[str, str]:
    with client.start_trace("handbook.rag", tags=("example", "rag"), input=query) as trace:
        with trace.span("handbook.load") as span:
            documents: list[dict[str, str]] = json.loads(_HANDBOOK.read_text(encoding="utf-8"))
            span.set_metadata({"documents": len(documents)})
        with trace.span("handbook.retrieve", kind="retrieval", input=query) as retrieval:
            with retrieval.span(
                "feature_hash.embedding",
                kind="embedding",
                provider="local",
                model="signed-hash-256",
            ) as span:
                query_vector = embedding(query)
                ranked = [
                    (similarity(query_vector, embedding(doc["text"])), doc) for doc in documents
                ]
                span.set_metadata({"dimensions": 256})
            ranked.sort(key=lambda item: (-item[0], item[1]["id"]))
            matches = [doc for score, doc in ranked[:2] if score > 0.05]
            retrieval.set_metadata(
                {"documents": [doc["id"] for doc in matches], "metric": "cosine", "top_k": 2}
            )
            retrieval.set_output(matches)
        with trace.span("context.assemble") as context_span:
            context = "\n".join(f"[{doc['id']}] {doc['text']}" for doc in matches)
            context_span.set_metadata({"characters": len(context)})
        if provider:
            with trace.span("handbook.generate", kind="llm") as generation:
                answer = provider.ask(
                    generation,
                    system="Answer using only the handbook and cite document IDs. Say when evidence is missing.",
                    prompt=f"Handbook:\n{context}\n\nQuestion: {query}",
                )
        else:
            with trace.span(
                "handbook.extract_answer",
                kind="custom",
                model="extractive-baseline",
                provider="local",
            ) as baseline:
                answer = extract_answer(query, matches)
                baseline.set_output(answer)
        with trace.span("handbook.evaluate", kind="evaluation") as evaluation:
            answer_without_citations = re.sub(r"\[[a-z0-9_-]+\]", "", answer).strip()
            evidence_sentences = {
                sentence.lower() for sentence in by_sentence(doc["text"] for doc in matches)
            }
            answer_sentences = by_sentence([answer_without_citations])
            overlap = None
            if matches and answer_sentences:
                overlap = sum(
                    sentence.lower() in evidence_sentences for sentence in answer_sentences
                ) / len(answer_sentences)
            evaluation.set_metadata(
                {
                    "retrieval_hit_at_2": expected_document in [doc["id"] for doc in matches]
                    if expected_document
                    else None,
                    "expected_document": expected_document,
                    "sentence_overlap": overlap,
                    "evidence_sentences": len(evidence_sentences),
                    "method": "exact sentence overlap after removing citations; paraphrases may score lower",
                }
            )
        trace.set_output(answer)
    return trace.trace_id, answer


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    configure_cli(parser)
    default_question = "What is the return window after delivery?"
    parser.add_argument("--question", default=default_question)
    parser.add_argument(
        "--expected-document", help="Optional relevance label for a custom question."
    )
    args = parser.parse_args()
    label = args.expected_document or ("returns" if args.question == default_question else None)
    with open_example(args) as (client, provider):
        print_result(*run(client, args.question, provider, expected_document=label))


if __name__ == "__main__":
    main()
