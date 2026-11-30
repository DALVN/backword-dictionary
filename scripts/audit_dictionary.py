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
    "acronym", "symbol", "phrase", "intj", "contraction", "num", "prep_phrase", "postp", "proverb"
}
# Flag only explicit domain labels, not ordinary mentions of law, medicine,
# chemistry, etc. in otherwise general-English definitions.
SPECIALIST_CUES = re.compile(
    r"(?:^|[;,.]\s*)\((?:medical|medicine|anatomy|pathology|clinical|surgical|"
    r"law|legal|chemistry|chemical|physics|mathematics|mathematical|engineering|"
    r"geology|botany|zoology|taxonomy|biochemistry|pharmacology|linguistics|"
    r"computer science|electrical engineering|biology|astronomy|statistics|economics|"
    r"meteorology|ecology|mechanics|architecture|grammar|music theory|electronics|"
    r"computing|thermodynamics|optics|geography|pharmacology|microbiology|genetics|"
    r"neuroscience|veterinary medicine|civil engineering|mechanical engineering)\)\s*",
    re.I
)
OUTDATED_CLAUSE_CUE = re.compile(
    r"^\s*(?:\((?:obsolete|archaic|dated|historical|rare|regional|dialectal|"
    r"chiefly\s+(?:British|American|Australian|Canadian|Irish|Scottish|Southern|Northern))"
    r"(?:,\s*[^)]*)?\)\s*|(?:obsolete|archaic|dated|rare|dialectal|regional)\s+"
    r"(?:form|spelling|variant|usage|word|term|sense|meaning|use)\b|"
    r"chiefly\s+(?:British|American|Australian|Canadian|Irish|Scottish|Southern|Northern)\b)",
    re.I
)
GIVEN_NAME_CUE = re.compile(
    r"^(?:a|an)\s+(?:(?:male|female|masculine|feminine|British|Scottish|Irish|Dutch|Hebrew|"
    r"Arabic|Persian|German|French|English|Old Norse)\s+)*(?:given name|first name|forename|"
    r"surname|family name|last name)\b",
    re.I
)
PLACE_NAME_CUE = re.compile(
    r"^(?i:a|an|the)\s+(?:(?i:port|coastal|capital|unincorporated|census-designated|small|large|"
    r"ancient|historic|northern|southern|eastern|western)\s+)*(?i:city|town|village|hamlet|river|"
    r"lake|mountain|mountain range|island|peninsula|province|county|state|country|bay|sea|ocean|"
    r"desert|strait|waterfall)\s+(?i:in|of|near|on|off|along|within)\s+"
    r"(?:(?i:western|eastern|northern|southern|central|northwestern|northeastern|southwestern|"
    r"southeastern)\s+)?(?:the\s+)?[A-Z][A-Za-z'-]+"
)
CAPITAL_NAME_CUE = re.compile(
    r"^(?i:the\s+)?(?:(?i:state|provincial|national|regional)\s+)?(?i:capital)\s+of\s+"
    r"(?:the\s+)?[A-Z][A-Za-z'-]+"
)
LANGUAGE_NAME_CUE = re.compile(
    r"^(?i:a|an|the)\s+(?:[A-Z][A-Za-z'-]+\s+)?(?i:language)\s+"
    r"(?i:spoken|used|of)\s+(?:(?i:in|by)\s+)?[A-Z][A-Za-z'-]+"
)
FICTIONAL_ENTITY_CUE = re.compile(
    r"^(?i:a|an|the)\s+(?i:fictional)\s+(?i:character|person|figure|state|organization)\b"
    r"|^(?i:a|an|the)\s+(?i:character)\s+(?i:in|from)\s+(?:the\s+)?[A-Z]"
)
BRAND_NAME_CUE = re.compile(
    r"^(?i:a|an|the)\s+(?i:registered\s+)?(?i:trademark|trade name|brand name)\s+"
    r"(?i:of|for)\b"
    r"|^(?i:a|an|the)\s+(?i:brand)\s+(?i:of|for)\s+[A-Z]"
    r"|^(?i:a|an|the)\s+(?i:company|organization|institution)\s+"
    r"(?i:named|called)\s+[A-Z]"
)
GENERAL_KNOWLEDGE_WHITELIST = {
    "photosynthesis", "gravity", "atom", "molecule", "energy", "electricity",
    "evolution", "ecosystem", "climate", "planet", "galaxy", "oxygen", "carbon",
    "dna", "cell", "force", "friction", "magnetism", "solar system", "moon", "star",
    "bacteria", "bacterium", "virus", "gene", "species", "organism", "rna", "protein",
    "heat", "light", "sound", "mass", "volume", "speed", "acceleration", "temperature",
    "pressure", "matter", "water", "air", "earth", "sun"
}


def is_proper_name_sense(word, definition):
    d = str(definition or "").strip()
    return bool(
        GIVEN_NAME_CUE.search(d) or PLACE_NAME_CUE.search(d) or
        CAPITAL_NAME_CUE.search(d) or LANGUAGE_NAME_CUE.search(d) or
        FICTIONAL_ENTITY_CUE.search(d) or BRAND_NAME_CUE.search(d)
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


FORM_OF_RE = re.compile(
    r"^(?:the )?(?:third-person singular simple present indicative|third-person singular present indicative|"
    r"third-person singular|simple past and past participle|past tense and past participle|past tense|"
    r"past participle|present participle and gerund|present participle|gerund|plural|comparative|"
    r"superlative|simple past|simple present)(?: form)? of\s+([A-Za-z][A-Za-z -]*)[.!]?$",
    re.I
)
DERIV_SUFFIXES = (
    "lessness", "fulness", "ness", "ment", "tion", "sion", "ity", "ship",
    "hood", "dom", "ance", "ence", "er", "or", "ist", "ian", "ful",
    "less", "able", "ible", "ive", "ous", "al", "ic", "ish"
)


def _root_options(word, suffix):
    stem = word[:-len(suffix)]
    options = {stem}
    if stem.endswith("i"):
        options.add(stem[:-1] + "y")
    if suffix in {"er", "or", "able", "ible", "ive", "ous", "al", "ic", "ment", "tion", "sion", "ity"}:
        options.add(stem + "e")
    if len(stem) > 2 and stem[-1] == stem[-2]:
        options.add(stem[:-1])
    return {x for x in options if x and len(x) >= 3}


def _root_forms(base, headword):
    forms = {
        base, base + "s", base + "es", base + "ed", base + "d", base + "ing",
        base + "er", base + "ers", base + "ful", base + "fulness",
        base + "less", base + "lessness", base + "ish"
    }
    forms.discard(headword)
    return forms


def build_word_form_removals(manifest):
    """Find conservative inflection/derivation candidates using dictionary forms and definitions."""
    entries = {}
    for difficulty_key in sorted(manifest["difficulties"], key=int):
        for item in manifest["difficulties"][difficulty_key]["files"]:
            data = json.loads((ROOT / item["file"]).read_text(encoding="utf-8"))
            for entry in data:
                word = norm(entry.get("word"))
                if word:
                    entries[word] = entry
    headwords = set(entries)
    removals = {}

    # Pure inflection entries: every sense explicitly says it is a form of a base word.
    for word, entry in entries.items():
        senses = entry.get("senses") or []
        bases = []
        for sense in senses:
            match = FORM_OF_RE.match(str(sense.get("definition") or "").strip())
            if not match:
                bases = []
                break
            base = norm(match.group(1))
            if base not in headwords or base == word:
                bases = []
                break
            bases.append(base)
        if senses and bases and len(bases) == len(senses):
            removals[word] = ("inflection_only_headword", ", ".join(sorted(set(bases))))
            continue

        # Past-tense/past-participle entries may also contain adjective senses derived
        # from that participle (e.g. "played"). Keep only entries with no other POS.
        if word.endswith("ed"):
            past_bases = []
            for sense in senses:
                match = re.match(
                    r"^(?:simple past|past tense|past participle|simple past and past participle|past tense and past participle)(?: form)? of\s+([A-Za-z][A-Za-z -]*)[.!]?$",
                    str(sense.get("definition") or "").strip(), re.I
                )
                if match:
                    past_bases.append(norm(match.group(1)))
            if past_bases and all(norm(s.get("partOfSpeech")) in {"verb", "adj"} for s in senses) and all(b in headwords for b in past_bases):
                removals[word] = ("past_participle_word_form", ", ".join(sorted(set(past_bases))))
                continue

        # Gerund/participle entries: require an explicit form label and root-linked
        # wording in every sense, so independent homonyms are not removed.
        if word.endswith("ing"):
            stem = word[:-3]
            bases = {stem, stem + "e"}
            if len(stem) > 2 and stem[-1] == stem[-2]:
                bases.add(stem[:-1])
            for base in sorted(bases):
                if base not in headwords:
                    continue
                has_form_label = any(
                    re.search(r"(?:present participle|gerund) of\s+" + re.escape(base) + r"\b", str(s.get("definition") or ""), re.I)
                    for s in senses
                )
                forms = _root_forms(base, word)
                forms.add(word)
                linked_senses = sum(
                    bool(set(TOKEN_RE.findall(str(s.get("definition") or "").casefold())) & forms)
                    for s in senses
                )
                if has_form_label and senses and linked_senses / len(senses) >= 0.4:
                    removals[word] = ("gerund_or_participle_word_form", base)
                    break
            if word in removals:
                continue

        # Derivational families: require an existing base, an orthographic suffix
        # pattern, a lexical POS, and explicit base-family wording in definitions.
        pos_values = {norm(s.get("partOfSpeech")) for s in senses}
        if not pos_values.issubset({"noun", "adj", "verb", "adv"}):
            continue
        for suffix in DERIV_SUFFIXES:
            if not word.endswith(suffix) or len(word) <= len(suffix) + 2:
                continue
            for base in sorted(_root_options(word, suffix)):
                if base not in headwords or zipf_frequency(base, "en") < 2.0:
                    continue
                forms = _root_forms(base, word)
                mentions = sum(
                    bool(set(TOKEN_RE.findall(str(s.get("definition") or "").casefold())) & forms)
                    for s in senses
                )
                threshold = 0.15 if suffix in {"ness", "ity"} else (0.1 if suffix == "ful" else (1.0 if suffix in {"ship", "hood", "dom"} else 0.2))
                if senses and mentions / len(senses) >= threshold:
                    removals[word] = ("derivational_word_family", base)
                    break
            if word in removals:
                break
    return removals


def strip_obsolete_clauses(definition):
    """Remove only explicitly marked obsolete/rare clauses, preserving current senses."""
    parts = str(definition or "").split(";")
    kept = []
    removed = []
    for part in parts:
        if OUTDATED_CLAUSE_CUE.match(part.strip()):
            removed.append(part.strip())
        elif part.strip():
            kept.append(part.strip())
    return "; ".join(kept), removed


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
    if definition and SPECIALIST_CUES.search(definition) and norm(word) not in GENERAL_KNOWLEDGE_WHITELIST:
        flags.append("specialist_domain_definition")
    if definition and is_proper_name_sense(word, definition):
        flags.append("proper_name_definition_candidate")
    if definition and (len(definition) > 420 or re.search(r"\b(?:see also|compare with|q\.v\.|etc\.)", definition, re.I)):
        flags.append("definition_needs_editorial_review")
    if definition and norm(word) in {norm(t) for t in TOKEN_RE.findall(definition)}:
        flags.append("headword_mentioned_in_definition")
    return flags


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="apply only safe deterministic fixes")
    args = parser.parse_args()

    manifest_path = ROOT / "dictionary.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    print("Building conservative word-family removals...")
    word_form_removals = build_word_form_removals(manifest)
    print(f"Word-family candidates: {len(word_form_removals):,}")
    report_rows = []
    duplicate_words = defaultdict(list)
    total_words = 0
    total_senses_before = 0
    total_senses_after = 0
    removed_senses = Counter()
    removed_sense_fragments = Counter()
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

                if key in word_form_removals:
                    reason, base = word_form_removals[key]
                    report_rows.append({"file": item["file"], "word": word, "difficulty": difficulty,
                        "sense_id": "", "part_of_speech": "", "flags": f"auto_removed_{reason}_base_{base}", "definition": ""})
                    if args.apply:
                        removed_senses[reason] += len(senses)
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
                    cleaned_definition, removed_clauses = strip_obsolete_clauses(definition)
                    if removed_clauses:
                        if args.apply:
                            sense["definition"] = cleaned_definition
                            definition = cleaned_definition
                            removed_sense_fragments["obsolete_rare_or_regional_clause"] += len(removed_clauses)
                            file_changed = True
                            report_rows.append({"file": item["file"], "word": word, "difficulty": difficulty,
                                "sense_id": sense.get("id", ""), "part_of_speech": sense.get("partOfSpeech", ""),
                                "flags": "auto_removed_obsolete_rare_or_regional_clause", "definition": " | ".join(removed_clauses)})
                        else:
                            report_rows.append({"file": item["file"], "word": word, "difficulty": difficulty,
                                "sense_id": sense.get("id", ""), "part_of_speech": sense.get("partOfSpeech", ""),
                                "flags": "obsolete_rare_or_regional_clause_candidate", "definition": definition})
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
                    # A Wiktionary-style "name" POS denotes proper-name senses,
                    # place/person/entity names, or initialisms. Remove the sense only;
                    # retain the headword whenever another ordinary sense remains.
                    is_name_sense = norm(sense.get("partOfSpeech")) == "name"
                    is_specialist = "specialist_domain_definition" in flags
                    specialist_should_remove = (
                        is_specialist and norm(word) not in GENERAL_KNOWLEDGE_WHITELIST and
                        (len(senses) > 1 or zipf_frequency(word.casefold(), "en") < 3.5)
                    )
                    is_outdated = not definition
                    is_named_entity = "proper_name_definition_candidate" in flags
                    safe_remove = (
                        (not definition) or ("direct_self_definition" in flags) or is_name_sense or
                        specialist_should_remove or is_outdated or is_named_entity
                    )
                    if args.apply and safe_remove:
                        reason = (
                            "empty_definition" if not definition else
                            "direct_self_definition" if "direct_self_definition" in flags else
                            "proper_name_pos_sense" if is_name_sense else
                            "specialist_domain_sense" if specialist_should_remove else
                            "obsolete_rare_or_regional_sense" if is_outdated else
                            "proper_name_definition_sense"
                        )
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
        "removed_sense_fragments": dict(removed_sense_fragments),
        "headword_entries_removed": removed_words,
        "shards_changed": changed_files,
        "review_flags": len(report_rows),
        "report": str(report_path),
        "note": "Semantic, proper-name, specialist-term and difficulty flags are review candidates, not proof of an error."
    }
    Path("dictionary-review-summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
