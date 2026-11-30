#!/usr/bin/env python3
"""Conservative, offline quality audit for Backword dictionary shards.

Only deterministic structural defects are auto-fixed. Semantic risks are reported
for human review; frequency is a signal, never a deletion rule.
"""
import argparse
import csv
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

try:
    from wordfreq import zipf_frequency
except ImportError:
    print("Missing dependency: wordfreq", file=sys.stderr)
    raise

ROOT = Path("public/dictionary")
VALID_POS = {
    "noun", "verb", "adjective", "adverb", "pronoun", "preposition",
    "conjunction", "interjection", "determiner", "article", "numeral",
    "particle", "prefix", "suffix", "affix", "proper noun", "adj", "adv",
    "n", "v", "prep", "conj", "pron", "int", "det", "modal verb",
    "auxiliary verb", "phrasal verb", "abbreviation", "initialism",
    "acronym", "symbol", "phrase"
}
# Flag only explicit domain labels, not ordinary mentions of law, medicine,
# chemistry, etc. in otherwise general-English definitions.
SPECIALIST_CUES = re.compile(
    r"(?:^|[;,.]\\s*)\\((?:medical|medicine|anatomy|pathology|clinical|surgical|"
    r"law|legal|chemistry|chemical|physics|mathematics|mathematical|engineering|"
    r"geology|botany|zoology|taxonomy|biochemistry|pharmacology|linguistics|"
    r"computer science|electrical engineering)\\)\\s*",
    re.I
)
TOKEN_RE = re.compile(r"[\w'-]+", re.UNICODE)


def norm(text):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(text or "")).casefold()).strip()


def is_clear_self_definition(word, definition):
    w, d = norm(word), norm(definition)
    if not w or not d:
        return True
    if d == w:
        return True
    # Obvious direct self-reference, not ordinary examples that happen to mention the word.
    return bool(re.match(rf"^{re.escape(w)}\s+(?:is|means|refers to|:)", d))


def audit_sense(word, sense, difficulty):
    flags = []
    definition = str(sense.get("definition") or "").strip()
    pos = norm(sense.get("partOfSpeech"))
    if not definition:
        flags.append("empty_definition")
    if not pos:
        flags.append("missing_pos")
    elif pos not in VALID_POS:
        flags.append("unrecognized_pos")
    if definition and is_clear_self_definition(word, definition):
        flags.append("direct_self_definition")
    if definition and SPECIALIST_CUES.search(definition):
        flags.append("specialist_domain_definition")
    if definition and (len(definition) > 420 or re.search(r"\b(?:see also|compare with|q\.v\.|etc\.)", definition, re.I)):
        flags.append("definition_needs_editorial_review")
    if definition and norm(word) in {norm(t) for t in TOKEN_RE.findall(definition)}:
        flags.append("headword_mentioned_in_definition")
    return flags



FORM_OF_RE = re.compile(
    r"^(?:(?:the )?(?:plural|third[- ]person singular(?: simple present indicative| present indicative)?|"
    r"simple past(?: and past participle)?|past tense(?: and past participle)?|past participle|"
    r"present participle(?: and gerund)?|gerund|comparative|superlative)(?: form)? of)\s+"
    r"([A-Za-z][A-Za-z -]*)[.!]?$",
    re.I
)

def find_explicit_inflection_only_entries(manifest):
    """Remove only headwords whose every sense explicitly labels it as a form of an existing headword."""
    entries = {}
    for group in manifest["difficulties"].values():
        for item in group["files"]:
            for entry in json.loads((ROOT / item["file"]).read_text(encoding="utf-8")):
                word = norm(entry.get("word"))
                if word:
                    entries[word] = entry
    headwords = set(entries)
    removals = {}
    for word, entry in entries.items():
        senses = entry.get("senses") or []
        bases = []
        for sense in senses:
            match = FORM_OF_RE.match(str(sense.get("definition") or "").strip())
            if not match:
                bases = []
                break
            base = norm(match.group(1))
            if base == word or base not in headwords:
                bases = []
                break
            bases.append(base)
        if senses and len(bases) == len(senses):
            removals[word] = ", ".join(sorted(set(bases)))
    return removals


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="apply only safe deterministic fixes")
    args = parser.parse_args()

    manifest_path = ROOT / "dictionary.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    inflection_removals = find_explicit_inflection_only_entries(manifest)
    print(f"Explicit inflection-only headwords: {len(inflection_removals):,}")
    report_rows = []
    duplicate_words = defaultdict(list)
    total_words = 0
    total_senses_before = 0
    total_senses_after = 0
    removed_senses = Counter()
    removed_words = 0
    changed_files = 0

    for difficulty_key in sorted(manifest["difficulties"], key=int):
        difficulty = int(difficulty_key)
        group = manifest["difficulties"][difficulty_key]
        for item in group["files"]:
            path = ROOT / item["file"]
            words = json.loads(path.read_text(encoding="utf-8"))
            original_count = len(words)
            cleaned_words = []
            file_changed = False

            for entry in words:
                total_words += 1
                word = str(entry.get("word") or "").strip()
                key = norm(word)
                duplicate_words[key].append((item["file"], word))
                senses = entry.get("senses") if isinstance(entry.get("senses"), list) else []
                total_senses_before += len(senses)

                if key in inflection_removals:
                    report_rows.append({"file": item["file"], "word": word, "difficulty": difficulty,
                        "sense_id": "", "part_of_speech": "", "flags": f"inflection_only_headword_base_{inflection_removals[key]}", "definition": ""})
                    if args.apply:
                        removed_words += 1
                        file_changed = True
                        continue

                normalized_answer = str(entry.get("normalizedAnswer") or "")
                if not normalized_answer or norm(normalized_answer) != key:
                    report_rows.append({"file": item["file"], "word": word, "difficulty": difficulty,
                        "sense_id": "", "part_of_speech": "", "flags": "normalized_answer_missing_or_mismatched", "definition": ""})
                variants = entry.get("spellingVariants", [])
                if not isinstance(variants, list) or len({norm(x) for x in variants if isinstance(x, str)}) != len(variants):
                    report_rows.append({"file": item["file"], "word": word, "difficulty": difficulty,
                        "sense_id": "", "part_of_speech": "", "flags": "spelling_variants_malformed_or_duplicated", "definition": ""})

                # Exact duplicate senses are safe to collapse. Keep first occurrence and ID.
                seen_senses = set()
                kept_senses = []
                for sense in senses:
                    definition = str(sense.get("definition") or "").strip()
                    signature = (
                        norm(sense.get("partOfSpeech")), norm(definition),
                        tuple(sorted(norm(x) for x in (sense.get("acceptedAnswers") or []) if isinstance(x, str))),
                        tuple(norm(x) for x in (sense.get("examples") or []) if isinstance(x, str)),
                        sense.get("difficulty")
                    )
                    flags = audit_sense(word, sense, difficulty)
                    accepted = sense.get("acceptedAnswers")
                    if not isinstance(accepted, list) or not accepted:
                        flags.append("sense_accepted_answers_missing")
                    elif normalized_answer and norm(normalized_answer) not in {norm(x) for x in accepted if isinstance(x, str)}:
                        flags.append("normalized_answer_not_accepted")
                    if sense.get("difficulty") != difficulty:
                        flags.append("sense_difficulty_mismatches_shard")
                    safe_remove = (not definition) or ("direct_self_definition" in flags)
                    if args.apply and safe_remove:
                        reason = "empty_definition" if not definition else "direct_self_definition"
                        removed_senses[reason] += 1
                        report_rows.append({"file": item["file"], "word": word, "difficulty": difficulty,
                            "sense_id": sense.get("id", ""), "part_of_speech": sense.get("partOfSpeech", ""),
                            "flags": "auto_removed_" + reason, "definition": definition})
                        file_changed = True
                        continue
                    if signature in seen_senses:
                        if args.apply:
                            removed_senses["exact_duplicate_sense"] += 1
                            report_rows.append({"file": item["file"], "word": word, "difficulty": difficulty,
                                "sense_id": sense.get("id", ""), "part_of_speech": sense.get("partOfSpeech", ""),
                                "flags": "auto_removed_exact_duplicate_sense", "definition": definition})
                            file_changed = True
                            continue
                        flags.append("exact_duplicate_sense")
                    seen_senses.add(signature)
                    kept_senses.append(sense)
                    if flags:
                        report_rows.append({
                            "file": item["file"], "word": word, "difficulty": difficulty,
                            "sense_id": sense.get("id", ""), "part_of_speech": sense.get("partOfSpeech", ""),
                            "flags": ";".join(sorted(set(flags))), "definition": definition
                        })

                if args.apply:
                    if len(kept_senses) != len(senses):
                        entry["senses"] = kept_senses
                    if not kept_senses:
                        removed_words += 1
                        file_changed = True
                        continue
                total_senses_after += len(kept_senses) if args.apply else len(senses)

                # Frequency and form are review signals only; never auto-delete a word.
                if word and not re.fullmatch(r"[\w'-]+", word, re.UNICODE):
                    report_rows.append({"file": item["file"], "word": word, "difficulty": difficulty,
                        "sense_id": "", "part_of_speech": "", "flags": "nonstandard_headword_form", "definition": ""})
                if word and word != word.casefold():
                    report_rows.append({"file": item["file"], "word": word, "difficulty": difficulty,
                        "sense_id": "", "part_of_speech": "", "flags": "capitalization_or_proper_name_candidate", "definition": ""})
                freq = zipf_frequency(word.casefold(), "en") if word else 0.0
                if word and freq < 2.0:
                    report_rows.append({"file": item["file"], "word": word, "difficulty": difficulty,
                        "sense_id": "", "part_of_speech": "", "flags": f"very_rare_or_name_candidate_zipf_{freq:.2f}", "definition": ""})
                if word and ((difficulty == 1 and freq < 3.0) or (difficulty == 2 and freq < 2.3) or (difficulty == 3 and freq > 4.5)):
                    report_rows.append({"file": item["file"], "word": word, "difficulty": difficulty,
                        "sense_id": "", "part_of_speech": "", "flags": f"possible_difficulty_mismatch_zipf_{freq:.2f}", "definition": ""})

                cleaned_words.append(entry)

            if args.apply and len(cleaned_words) != len(words):
                file_changed = True
            if args.apply and file_changed:
                path.write_text(json.dumps(cleaned_words, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
                changed_files += 1
            item["count"] = len(cleaned_words) if args.apply else original_count

        group["count"] = sum(x["count"] for x in group["files"])

    # Cross-shard duplicate headwords are review-only because merging senses can alter game behavior.
    for key, locations in duplicate_words.items():
        if key and len(locations) > 1:
            for filename, word in locations:
                report_rows.append({"file": filename, "word": word, "difficulty": "", "sense_id": "",
                    "part_of_speech": "", "flags": "duplicate_headword_across_shards", "definition": ""})

    if args.apply:
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    report_path = Path("dictionary-review-report.csv")
    fields = ["file", "word", "difficulty", "sense_id", "part_of_speech", "flags", "definition"]
    with report_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(report_rows)

    summary = {
        "mode": "apply_safe_fixes" if args.apply else "audit_only",
        "entries_scanned": total_words,
        "senses_before": total_senses_before,
        "senses_after": total_senses_after,
        "safe_sense_removals": dict(removed_senses),
        "empty_entries_removed": removed_words,
        "explicit_inflection_only_headwords_removed": len(inflection_removals) if args.apply else 0,
        "shards_changed": changed_files,
        "review_flags": len(report_rows),
        "report": str(report_path),
        "note": "Semantic, proper-name, specialist-term and difficulty flags are review candidates, not proof of an error."
    }
    Path("dictionary-review-summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
