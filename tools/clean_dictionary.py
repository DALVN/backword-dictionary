#!/usr/bin/env python3
"""Build one game-ready definition per word using a local Ollama model.

Input: public/dictionary/d[123]-*.json
Output: public/dictionary-clean/d[123]-*.json
Progress is checkpointed per source shard so interrupted runs can resume.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from wordfreq import zipf_frequency

SYSTEM = """You are an expert learner's-dictionary editor. Return ONLY valid JSON:
{"items":[{"word":"...","omit":false,"partOfSpeech":"noun|verb|adjective|adverb|other","definition":"..."}]}
For every input word choose its most useful everyday sense and write exactly ONE short,
plain-English definition. Use the supplied source senses only as meaning evidence.
Rules:
- Omit proper names, people, places, brands, titles, and words whose useful meaning
  depends on a proper name. Also omit if a clear, simple definition is not possible.
- The definition must not contain the answer, any spelling/capitalization of it, or
  an inflected/derived form that gives it away. Do not define a word by saying
  "the act/state/process of [answer]" or by using a word from the same word family.
- Explain the meaning directly in easy language. No example sentence, etymology,
  specialist jargon, circular wording, or answer hints.
- Prefer common everyday meanings. Omit obscure, technical, archaic, or specialist
  meanings if no common meaning is available.
- Do not put proper names in definitions. Keep definitions concise (normally 5–18 words).
- Include every input word exactly once in the output. Set omit=true when any rule applies.
Do not add commentary or markdown fences."""


def call_ollama(url: str, model: str, words: list[dict], timeout: int) -> list[dict]:
    payload = {
        "model": model,
        "stream": False,
        "format": "json",
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": json.dumps(words, ensure_ascii=False)},
        ],
        "options": {"temperature": 0.1},
    }
    req = urllib.request.Request(
        url.rstrip("/") + "/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as response:
        body = json.loads(response.read().decode("utf-8"))
    parsed = json.loads(body["message"]["content"])
    items = parsed.get("items")
    if not isinstance(items, list):
        raise ValueError("Ollama response has no items array")
    return items


def target_leak(word: str, definition: str) -> bool:
    w = word.casefold()
    d = definition.casefold()
    if re.search(r"(?<!\w)" + re.escape(w) + r"(?!\w)", d):
        return True
    # Catch common inflections and transparent derivations of the answer.
    forms = {w}
    for suffix in ("s", "es", "ed", "d", "ing", "er", "ers", "est",
                   "ly", "ness", "ment", "ments", "tion", "tions",
                   "able", "ible", "ful", "less"):
        if len(w) > 3:
            forms.add(w + suffix)
    if w.endswith("e"):
        forms.update({w[:-1] + "ing", w[:-1] + "ed", w[:-1] + "er"})
    if w.endswith("y") and len(w) > 3:
        forms.update({w[:-1] + "ies", w[:-1] + "ied", w[:-1] + "ier"})
    return any(re.search(r"(?<!\w)" + re.escape(f) + r"(?!\w)", d) for f in forms)


def looks_like_name_in_definition(definition: str) -> bool:
    # The first token may be capitalized because definitions are sentence-cased.
    tokens = re.findall(r"\b[A-Z][a-z]+(?:['-][A-Z]?[a-z]+)*\b", definition)
    return bool(tokens[1:])


def process_shard(source: Path, out_dir: Path, args) -> tuple[int, int]:
    records = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(records, list):
        raise ValueError(f"{source}: expected a JSON array")
    out_path = out_dir / source.name
    progress_path = out_dir / (source.stem + ".progress.jsonl")
    completed: dict[str, dict | None] = {}
    if progress_path.exists():
        with progress_path.open(encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    item = json.loads(line)
                    completed[item["word"]] = item.get("record")

    candidates = []
    for item in records:
        word = item.get("word", "")
        if not word or word in completed:
            continue
        if zipf_frequency(word, "en") < args.min_zipf:
            completed[word] = None
            with progress_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"word": word, "record": None}, ensure_ascii=False) + "\n")
            continue
        candidates.append(item)

    processed_now = 0
    for start in range(0, len(candidates), args.batch_size):
        batch = candidates[start:start + args.batch_size]
        prompt_items = [{
            "word": item["word"],
            "source_senses": [
                {"partOfSpeech": s.get("partOfSpeech"), "definition": s.get("definition")}
                for s in item.get("senses", [])[:8]
            ],
        } for item in batch]
        for attempt in range(args.retries + 1):
            try:
                generated = call_ollama(args.ollama_url, args.model, prompt_items, args.timeout)
                break
            except Exception:
                if attempt >= args.retries:
                    raise
                time.sleep(min(2 ** attempt, 20))
        by_word = {str(x.get("word", "")).casefold(): x for x in generated}
        for original in batch:
            word = original["word"]
            answer = by_word.get(word.casefold(), {})
            definition = str(answer.get("definition", "")).strip()
            omit = bool(answer.get("omit", True))
            if (not omit and definition and
                answer.get("partOfSpeech") in {"noun", "verb", "adjective", "adverb", "other"} and
                not target_leak(word, definition) and
                not looks_like_name_in_definition(definition)):
                sense = {
                    "id": word + "-1",
                    "partOfSpeech": answer["partOfSpeech"],
                    "definition": definition,
                    "difficulty": original.get("senses", [{}])[0].get("difficulty", 1),
                    "acceptedAnswers": [original.get("normalizedAnswer", word.upper())],
                }
                cleaned = {
                    "word": word,
                    "normalizedAnswer": original.get("normalizedAnswer", word.upper()),
                    "spellingVariants": original.get("spellingVariants", []),
                    "senses": [sense],
                }
            else:
                cleaned = None
            completed[word] = cleaned
            with progress_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"word": word, "record": cleaned}, ensure_ascii=False) + "\n")
            processed_now += 1
        print(f"{source.name}: {min(start + len(batch), len(candidates))}/{len(candidates)} AI-reviewed", flush=True)

    ordered = [completed[item["word"]] for item in records if item.get("word") in completed]
    kept = [item for item in ordered if item is not None]
    temp = out_path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(kept, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    temp.replace(out_path)
    return len(kept), len(records) - len(kept)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("public/dictionary"))
    parser.add_argument("--output", type=Path, default=Path("public/dictionary-clean"))
    parser.add_argument("--ollama-url", default="http://localhost:11434")
    parser.add_argument("--model", default="qwen2.5:7b")
    parser.add_argument("--batch-size", type=int, default=12)
    parser.add_argument("--min-zipf", type=float, default=3.5)
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--retries", type=int, default=3)
    parser.add_argument("--limit-shards", type=int, default=0, help="For a small test; 0 means all shards")
    args = parser.parse_args()
    if args.batch_size < 1:
        parser.error("--batch-size must be at least 1")
    shards = sorted(args.input.glob("d[123]-*.json"))
    if args.limit_shards:
        shards = shards[:args.limit_shards]
    if not shards:
        sys.exit(f"No d[123]-*.json files found in {args.input}")
    args.output.mkdir(parents=True, exist_ok=True)
    total_kept = total_removed = 0
    for shard in shards:
        kept, removed = process_shard(shard, args.output, args)
        total_kept += kept
        total_removed += removed
        print(f"Finished {shard.name}: kept={kept}, omitted={removed}", flush=True)
    print(f"COMPLETE: kept={total_kept}, omitted={total_removed}, output={args.output}")


if __name__ == "__main__":
    main()
