#!/usr/bin/env python3
"""Generate one clean, single-JSON dictionary without modifying source shards."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

from openai import AsyncOpenAI
from wordfreq import zipf_frequency

SYSTEM_PROMPT = """You are editing a word-guessing-game dictionary.
For each input word, choose at most ONE clear, general-English definition.
Return JSON only, shaped as {"items":[{"id":"...","keep":true,"definition":"...","is_proper_name":false,"contains_person_or_place_name":false,"is_specialized":false,"reason":""}]}.
Rules:
- Definition must be short, plain, self-contained, and understandable to a general reader.
- Do not include the answer, any spelling variant, inflection, derivation, or a direct synonym that gives the answer away.
- Do not use the target word as a root or as part of another word.
- Do not define a word by repeating another sense; select the most useful everyday sense.
- Set keep=false for proper names, people, places, brands, organizations, abbreviations that are not ordinary words, offensive slurs, or words that cannot be safely and clearly defined without revealing the answer.
- Set contains_person_or_place_name=true if your proposed definition contains any person's name or place name. Avoid all names.
- Set is_specialized=true for technical, scientific, medical, legal, highly domain-specific, or specialist jargon; ordinary everyday words are false.
- If no safe definition is possible, set keep=false.
- Do not include example sentences, etymology, labels, or quoted clues.
"""

def load_entries(input_dir: Path) -> list[dict[str, Any]]:
    manifest = input_dir / "dictionary.json"
    files = sorted(p for p in input_dir.glob("*.json") if p.name != "dictionary.json")
    if not files:
        raise FileNotFoundError(f"No shard JSON files found in {input_dir}")
    all_entries: list[dict[str, Any]] = []
    for path in files:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data = data.get("entries", [])
        if not isinstance(data, list):
            raise ValueError(f"Unexpected shard structure: {path}")
        for item in data:
            if isinstance(item, dict) and item.get("word"):
                all_entries.append(item)
    return all_entries

def variants_for(entry: dict[str, Any]) -> set[str]:
    values = {
        str(entry.get("word", "")),
        str(entry.get("normalizedAnswer", "")),
    }
    values.update(str(x) for x in (entry.get("spellingVariants") or []) if x)
    word = str(entry.get("word", "")).strip().lower()
    if word:
        values.update({word + "s", word + "es", word + "ed", word + "ing"})
        if word.endswith("y") and len(word) > 1:
            values.add(word[:-1] + "ies")
        if word.endswith("e") and len(word) > 1:
            values.add(word[:-1] + "ing")
    return {v.strip().lower() for v in values if v.strip()}

def unsafe_definition(definition: str, forbidden: set[str]) -> bool:
    text = definition.strip().lower()
    if not text or len(text) > 240:
        return True
    tokens = re.findall(r"[a-z]+(?:'[a-z]+)?", text)
    if not tokens:
        return True
    # Block exact answer forms and multi-token variants.
    padded = f" {re.sub(r'[^a-z0-9]+', ' ', text)} "
    for form in forbidden:
        norm = re.sub(r"[^a-z0-9]+", " ", form).strip()
        if not norm:
            continue
        if re.fullmatch(r"[a-z]+", norm) and norm in tokens:
            return True
        if f" {norm} " in padded:
            return True
    # Capitalized words after the first token are likely proper names.
    words = definition.split()
    for token in words[1:]:
        clean = re.sub(r"^[^A-Za-z]+|[^A-Za-z]+$", "", token)
        if len(clean) > 1 and clean[0].isupper() and clean[1:].islower():
            return True
    return False

async def classify_batch(client: AsyncOpenAI, model: str, batch: list[dict[str, Any]]) -> list[dict[str, Any]]:
    payload = []
    for e in batch:
        senses = e.get("senses") or []
        payload.append({
            "id": str(e.get("word", "")),
            "word": e.get("word", ""),
            "partOfSpeech": [s.get("partOfSpeech") for s in senses if isinstance(s, dict)],
            "existingDefinitions": [s.get("definition", "") for s in senses if isinstance(s, dict) and s.get("definition")][:6],
        })
    response = await client.chat.completions.create(
        model=model,
        temperature=0,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps({"words": payload}, ensure_ascii=False)},
        ],
    )
    raw = response.choices[0].message.content or "{}"
    parsed = json.loads(raw)
    items = parsed.get("items", [])
    return items if isinstance(items, list) else []

async def main_async(args: argparse.Namespace) -> None:
    if not os.getenv("OPENAI_API_KEY"):
        raise RuntimeError("Set OPENAI_API_KEY before running.")
    entries = load_entries(args.input_dir)
    if args.limit:
        entries = entries[:args.limit]

    output = args.output
    checkpoint = output.with_suffix(output.suffix + ".checkpoint.jsonl")
    output.parent.mkdir(parents=True, exist_ok=True)
    done: dict[str, dict[str, Any]] = {}
    if checkpoint.exists() and not args.fresh:
        for line in checkpoint.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
                done[row["word"]] = row
            except Exception:
                continue
    elif args.fresh and checkpoint.exists():
        checkpoint.unlink()

    todo = [e for e in entries if str(e.get("word", "")) not in done]
    client = AsyncOpenAI()
    semaphore = asyncio.Semaphore(args.concurrency)
    checkpoint_lock = asyncio.Lock()
    rejection_counts: dict[str, int] = {}

    async def worker(batch: list[dict[str, Any]]) -> None:
        async with semaphore:
            for attempt in range(5):
                try:
                    results = await classify_batch(client, args.model, batch)
                    by_id = {str(x.get("id", "")): x for x in results if isinstance(x, dict)}
                    rows = []
                    for entry in batch:
                        word = str(entry.get("word", ""))
                        item = by_id.get(word, {})
                        keep = bool(item.get("keep"))
                        reason = str(item.get("reason") or "model_rejected")
                        definition = str(item.get("definition") or "").strip()
                        forbidden = variants_for(entry)
                        if item.get("is_proper_name"):
                            keep, reason = False, "proper_name"
                        elif item.get("contains_person_or_place_name"):
                            keep, reason = False, "name_in_definition"
                        elif not keep:
                            reason = reason[:80]
                        elif item.get("is_specialized"):
                            score = zipf_frequency(word.lower(), "en")
                            if score < 3.0:
                                keep, reason = False, "specialized_zipf_below_3"
                        else:
                            score = zipf_frequency(word.lower(), "en")
                        if keep and unsafe_definition(definition, forbidden):
                            keep, reason = False, "definition_leaks_answer_or_name"
                        if keep:
                            rows.append({"word": word, "definition": definition, "zipf": round(score, 3)})
                        else:
                            rejection_counts[reason] = rejection_counts.get(reason, 0) + 1
                        done[word] = {"word": word, "result": rows[-1] if keep else None, "reason": None if keep else reason}
                    async with checkpoint_lock:
                        with checkpoint.open("a", encoding="utf-8") as f:
                            for entry in batch:
                                f.write(json.dumps(done[str(entry.get("word", ""))], ensure_ascii=False) + "\n")
                    return
                except Exception as exc:
                    if attempt == 4:
                        print(f"Batch failed after retries: {exc}", file=sys.stderr)
                        async with checkpoint_lock:
                            with checkpoint.open("a", encoding="utf-8") as f:
                                for entry in batch:
                                    word = str(entry.get("word", ""))
                                    done[word] = {"word": word, "result": None, "reason": "batch_error"}
                                    f.write(json.dumps(done[word], ensure_ascii=False) + "\n")
                    else:
                        await asyncio.sleep(2 ** attempt)

    batches = [todo[i:i + args.batch_size] for i in range(0, len(todo), args.batch_size)]
    tasks = [asyncio.create_task(worker(b)) for b in batches]
    for i, task in enumerate(asyncio.as_completed(tasks), 1):
        await task
        if i % 25 == 0:
            print(f"Completed {i}/{len(tasks)} batches; words checkpointed: {len(done)}")

    accepted = [row["result"] for row in done.values() if row.get("result")]
    accepted.sort(key=lambda x: x["word"].casefold())
    rejected: dict[str, int] = {}
    for row in done.values():
        if row.get("reason"):
            rejected[row["reason"]] = rejected.get(row["reason"], 0) + 1
    result = {
        "schemaVersion": 1,
        "sourceWordCount": len(entries),
        "includedWordCount": len(accepted),
        "entries": accepted,
        "rejectionCounts": rejected,
    }
    output.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {len(accepted)} entries to {output}")

def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input-dir", type=Path, default=Path("public/dictionary"))
    p.add_argument("--output", type=Path, default=Path("public/dictionary-clean.json"))
    p.add_argument("--model", default="gpt-4.1-mini")
    p.add_argument("--batch-size", type=int, default=20)
    p.add_argument("--concurrency", type=int, default=4)
    p.add_argument("--limit", type=int, default=0, help="Process only the first N words (for a smoke test).")
    p.add_argument("--fresh", action="store_true", help="Ignore and delete the existing checkpoint.")
    return p.parse_args()

if __name__ == "__main__":
    asyncio.run(main_async(parse_args()))
