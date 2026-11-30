#!/usr/bin/env python3
"""Export a large, frequency-ranked review queue from Open English WordNet.

This deliberately creates a REVIEW CSV, not production game data. WordNet
definitions are source text under the source licenses; do not silently present
them as independently authored Backword definitions.
"""
from __future__ import annotations

import argparse
import csv
import re
from collections import defaultdict
from pathlib import Path

import wn
from wordfreq import zipf_frequency

SOURCE_ID = "oewn:2025"
WORDNET_CREDIT = (
    "Open English WordNet 2025, Global Wordnet Association; derived from "
    "Princeton WordNet. CC BY 4.0 plus WordNet License."
)
WORDFREQ_CREDIT = (
    "wordfreq, Robyn Speer (2022); frequency data CC BY-SA 4.0. "
    "Also acknowledges SUBTLEX authors and the source corpora listed by wordfreq."
)

# Strong warning terms, not an exhaustive subject classifier. Candidates
# remain subject to editorial review even when they pass these rules.
SPECIALIST = re.compile(
    r"\b(?:eigenvalue|eigenvector|jurisprudence|jurisdiction|"
    r"hematology|haematology|leukocyte|leucocyte|myocardium|"
    r"pharmacology|pathophysiology|isomer|isotope|morpheme|"
    r"phoneme|allomorph|epistemology|ontological|"
    r"taxonomic|subspecies|genotype|phenotype)\b",
    re.I,
)
NAME_STYLE = re.compile(r"[^a-z'-]")
BAD_DEFINITION = re.compile(
    r"\b(?:surname|family name|given name|born in|located in|"
    r"city of|town of|village of|brand of|company called|"
    r"abbreviation for|initialism for|acronym for)\b",
    re.I,
)
MIN_ZIPF = 3.0
MAX_WORD_LENGTH = 18
MIN_WORD_LENGTH = 3


def clean_lemma(value: str) -> str:
    return value.lower().replace("_", " ").strip()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="build/review-candidates.csv")
    parser.add_argument("--min-zipf", type=float, default=MIN_ZIPF)
    parser.add_argument("--limit", type=int, default=0,
                        help="0 means no limit")
    args = parser.parse_args()

    wn.download(SOURCE_ID)
    lexicon = wn.Wordnet(SOURCE_ID)

    # Merge senses under one spelling/POS while preserving distinct meanings.
    entries: dict[tuple[str, str], dict] = {}
    for word in lexicon.words():
        lemma = clean_lemma(word.lemma())
        pos = word.pos
        if pos not in {"n", "v", "a", "r"}:
            continue
        if not lemma.isascii() or NAME_STYLE.search(lemma):
            continue
        if not (MIN_WORD_LENGTH <= len(lemma) <= MAX_WORD_LENGTH):
            continue
        if " " in lemma or not re.fullmatch(r"[a-z]+(?:'[a-z]+)?", lemma):
            continue

        # Wordfreq is a broad-corpus familiarity signal, not a guarantee
        # that the word is suitable for a casual game.
        frequency = zipf_frequency(lemma, "en")
        if frequency < args.min_zipf:
            continue

        key = (lemma, pos)
        if key not in entries:
            entries[key] = {"word": lemma, "pos": pos,
                            "frequency": frequency, "definitions": [], "definitions_seen": set()}
        for synset in word.synsets():
            definition = " ".join(synset.definition().split())
            if not definition or len(definition) < 18:
                continue
            if BAD_DEFINITION.search(definition) or SPECIALIST.search(definition):
                continue
            # Exclude definitions that directly repeat the answer or a
            # transparent inflection of it.
            if re.search(rf"\b{re.escape(lemma)}(?:s|es|ed|ing)?\b", definition, re.I):
                continue
            if definition not in entries[key]["definitions_seen"]:\n                entries[key]["definitions"].append(definition)\n                entries[key]["definitions_seen"].add(definition)

    rows = []
    for item in entries.values():
        if not item["definitions"]:
            continue
        # Frequency bands are only a first-pass difficulty estimate.
        f = item["frequency"]
        difficulty = 1 if f >= 4.5 else 2 if f >= 3.9 else 3
        rows.append({
            "word": item["word"],
            "part_of_speech": item["pos"],
            "zipf_frequency": f,
            "suggested_difficulty": difficulty,
            "definitions": " || ".join(item["definitions"]),
            "editorial_status": "UNREVIEWED",
            "review_notes": "",
        })

    rows.sort(key=lambda x: (-x["zipf_frequency"], x["word"], x["part_of_speech"]))
    if args.limit:
        rows = rows[:args.limit]

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    fields = list(rows[0].keys()) if rows else [
        "word", "part_of_speech", "zipf_frequency", "suggested_difficulty",
        "definitions", "editorial_status", "review_notes"
    ]
    with output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    print(f"Source: {SOURCE_ID}")
    print(f"Candidates exported: {len(rows):,}")
    print(f"Output: {output}")
    print("WordNet attribution:", WORDNET_CREDIT)
    print("Frequency attribution:", WORDFREQ_CREDIT)
    print("WARNING: candidates are unreviewed; do not deploy as game data.")


if __name__ == "__main__":
    main()
