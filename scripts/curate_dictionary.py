#!/usr/bin/env python3
"""Conservatively reduce the existing dictionary to one game-safe definition per word.

This is an offline curation pass: it does not invent definitions or call a paid API.
It keeps the best existing sense that passes lexical, name, and frequency checks.
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path

from nltk.stem import PorterStemmer
from spacy import load
from wordfreq import zipf_frequency

ROOT = Path(__file__).resolve().parents[1]
DICT_DIR = ROOT / "public" / "dictionary"
MANIFEST = DICT_DIR / "dictionary.json"
CHUNK_SIZE = 1000
TOKEN_RE = re.compile(r"[a-z]+(?:'[a-z]+)?", re.I)
STEMMER = PorterStemmer()

# These phrases are strong evidence that a sense is field-specific.
FIELD_MARKERS = re.compile(
    r"\b(in|of|used in|relating to|pertaining to|branch of|study of) "
    r"(anatomy|biology|botany|chemistry|computing|computer science|"
    r"economics|engineering|finance|geology|law|linguistics|mathematics|"
    r"medicine|meteorology|music theory|physics|psychology|statistics|"
    r"zoology|astronomy|agriculture|architecture|navigation|military)\b",
    re.I,
)
ENTITY_LABELS = {
    "PERSON", "NORP", "FAC", "ORG", "GPE", "LOC", "PRODUCT",
    "EVENT", "WORK_OF_ART", "LAW",
}
BAD_DEFINITION_PATTERNS = [
    re.compile(r"\b(?:someone|something) named [A-Z]", re.I),
    re.compile(r"\b(?:named after|called after) [A-Z]", re.I),
    re.compile(r"\b(?:e\.g\.|such as) [A-Z][a-z]+\b"),
]


def tokens(text: str) -> list[str]:
    return [t.lower() for t in TOKEN_RE.findall(text)]


def target_stems(word: str) -> set[str]:
    forms = {word.lower(), STEMMER.stem(word.lower())}
    # Common inflections and derivations; stemming catches many remaining forms.
    for suffix in ("s", "es", "ed", "ing", "er", "ers", "est", "ly",
                   "ness", "ment", "ments", "tion", "tions", "able",
                   "ible", "ful", "less", "ize", "ise", "ation"):
        if word.lower().endswith(suffix) and len(word) > len(suffix) + 2:
            forms.add(word[:-len(suffix)].lower())
    return {STEMMER.stem(x) for x in forms} | forms


def leaks_answer(word: str, definition: str) -> bool:
    forbidden = target_stems(word)
    return any(t in forbidden or STEMMER.stem(t) in forbidden for t in tokens(definition))


def is_specialized(word: str, definition: str) -> bool:
    return bool(FIELD_MARKERS.search(definition))


def simple_score(definition: str) -> tuple[float, int, int]:
    ts = tokens(definition)
    if not ts:
        return (999.0, 999, 999)
    # Prefer concise, plain-language senses over long, technical or parenthetical ones.
    avg_zipf = sum(zipf_frequency(t, "en") for t in ts) / len(ts)
    penalty = 2.0 * definition.count(";") + 1.2 * definition.count("(")
    penalty += 0.8 * definition.count(",")
    return (len(ts) / max(avg_zipf, 1.0) + penalty, len(ts), len(definition))


def load_entries():
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    for difficulty, group in manifest["difficulties"].items():
        for item in group["files"]:
            path = DICT_DIR / item["file"]
            if not path.exists():
                raise FileNotFoundError(path)
            data = json.loads(path.read_text(encoding="utf-8"))
            for entry in data:
                yield str(difficulty), entry


def main():
    entries = list(load_entries())
    print(f"Loaded {len(entries):,} words", flush=True)
    nlp = load("en_core_web_sm", disable=["parser", "tagger", "lemmatizer", "attribute_ruler"])

    # Choose a single concise sense first. Definitions that repeat the answer,
    # use an inflection of it, or have no usable text are rejected.
    candidates = []
    for difficulty, entry in entries:
        word = str(entry.get("word", "")).strip()
        if not word or not re.fullmatch(r"[A-Za-z][A-Za-z'-]*", word):
            continue
        senses = entry.get("senses") or []
        valid = []
        for sense in senses:
            definition = str(sense.get("definition", "")).strip()
            if not definition or len(definition) < 8:
                continue
            if leaks_answer(word, definition):
                continue
            if is_specialized(word, definition) and zipf_frequency(word.lower(), "en") < 3.5:
                continue
            if any(p.search(definition) for p in BAD_DEFINITION_PATTERNS):
                continue
            valid.append((simple_score(definition), sense, definition))
        if valid:
            valid.sort(key=lambda x: x[0])
            candidates.append((difficulty, entry, valid[0][1], valid[0][2]))

    print(f"{len(candidates):,} candidate words before name filtering", flush=True)

    # spaCy NER is used on both the headword and the proposed definition.
    # A named entity in either causes the word to be excluded.
    keep = []
    texts = []
    contexts = []
    for candidate in candidates:
        difficulty, entry, sense, definition = candidate
        texts.append(str(entry["word"]))
        contexts.append((candidate, "word"))
        texts.append(definition)
        contexts.append((candidate, "definition"))

    rejected = set()
    for doc, (candidate, kind) in zip(nlp.pipe(texts, batch_size=512), contexts):
        if any(ent.label_ in ENTITY_LABELS for ent in doc.ents):
            rejected.add(id(candidate))
    for candidate in candidates:
        if id(candidate) in rejected:
            continue
        difficulty, entry, sense, definition = candidate
        clean = dict(entry)
        selected = dict(sense)
        selected["definition"] = definition
        clean["senses"] = [selected]
        keep.append((difficulty, clean))

    # Rebuild chunks and the manifest while retaining the public/dictionary layout.
    by_difficulty = defaultdict(list)
    for difficulty, entry in keep:
        by_difficulty[difficulty].append(entry)

    new_manifest = {"version": 1, "chunkSize": CHUNK_SIZE, "difficulties": {}}
    expected_names = set()
    for difficulty in sorted(by_difficulty, key=int):
        words = sorted(by_difficulty[difficulty], key=lambda x: x["word"].casefold())
        files = []
        for offset in range(0, len(words), CHUNK_SIZE):
            chunk_number = offset // CHUNK_SIZE + 1
            filename = f"d{difficulty}-{chunk_number:03d}.json"
            expected_names.add(filename)
            chunk = words[offset:offset + CHUNK_SIZE]
            (DICT_DIR / filename).write_text(
                json.dumps(chunk, ensure_ascii=False, separators=(",", ":")) + "\n",
                encoding="utf-8",
            )
            files.append({"file": filename, "count": len(chunk)})
        new_manifest["difficulties"][difficulty] = {
            "count": len(words), "files": files
        }

    # Remove stale shard files left over after filtering/rechunking.
    for path in DICT_DIR.glob("d[0-9]-*.json"):
        if path.name not in expected_names:
            path.unlink()
    MANIFEST.write_text(
        json.dumps(new_manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    total = sum(group["count"] for group in new_manifest["difficulties"].values())
    print(f"Finished: kept {total:,} words; removed {len(entries)-total:,}.", flush=True)


if __name__ == "__main__":
    main()
