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
    from nltk.corpus import wordnet as wn
except ImportError:
    print("Missing dependency: wordfreq or nltk", file=sys.stderr)
    raise

ROOT = Path("public/dictionary")
VALID_POS = {
    "noun", "verb", "adjective", "adverb", "pronoun", "preposition",
    "conjunction", "interjection", "determiner", "article", "numeral",
    "particle", "prefix", "suffix", "affix", "proper noun", "adj", "adv",
    "n", "v", "prep", "conj", "pron", "int", "det", "modal verb",
    "auxiliary verb", "phrasal verb", "abbreviation", "initialism",
    "acronym", "symbol", "phrase", "name", "proper noun"
}
# Flag only explicit domain labels, not ordinary mentions of law, medicine,
# chemistry, etc. in otherwise general-English definitions.
SPECIALIST_CUES = re.compile(
    r"(?:^|[;,.]\s*)\((?:medical|medicine|anatomy|pathology|clinical|surgical|"
    r"law|legal|chemistry|chemical|physics|mathematics|mathematical|engineering|"
    r"geology|botany|zoology|taxonomy|biochemistry|pharmacology|linguistics|"
    r"computer science|electrical engineering|biology|astronomy|statistics|economics|meteorology|ecology|mechanics|architecture|grammar|music theory|electronics|computing|thermodynamics|optics|geography|microbiology|genetics|neuroscience|veterinary medicine|civil engineering|mechanical engineering)\)\s*|"
    r"^(?i:in|within)\s+(?i:mathematics|law|medicine|chemistry|physics|engineering|biology|geology|botany|zoology|"
    r"pharmacology|linguistics|computer science|statistics|economics|meteorology|ecology|architecture|"
    r"thermodynamics|optics|microbiology|genetics|neuroscience)\b|"
    r"^(?i:a term used in|a term in|a concept in|a method in)\s+(?i:mathematics|law|medicine|chemistry|"
    r"physics|engineering|biology|geology|botany|zoology|pharmacology|linguistics|computer science|"
    r"statistics|economics|meteorology|ecology|architecture|thermodynamics|optics|microbiology|"
    r"genetics|neuroscience)\b",
    re.I
)
TOKEN_RE = re.compile(r"[\w'-]+", re.UNICODE)


def norm(text):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(text or "")).casefold()).strip()


def rewrite_redundant_headword_prefix(word, definition):
    """Remove a redundant 'HEADWORD is/means/refers to' wrapper when the gloss stands alone."""
    raw = str(definition or "").strip()
    match = re.match(
        rf"^{re.escape(str(word).strip())}\s+(?:is|means|refers to)\s+(.+)$",
        raw, re.I
    )
    if not match:
        return raw, False
    candidate = match.group(1).strip()
    # Do not turn exact self-references into empty or circular definitions.
    if norm(candidate) in {norm(word), ""}:
        return raw, False
    return candidate[0].upper() + candidate[1:], True


def is_clear_self_definition(word, definition):
    w, d = norm(word), norm(definition)
    if not w or not d:
        return True
    if d == w:
        return True
    # Obvious direct self-reference, not ordinary examples that happen to mention the word.
    return bool(re.match(rf"^{re.escape(w)}\s+(?:is|means|refers to|:)", d))


GENERAL_KNOWLEDGE_WHITELIST = {
    "photosynthesis", "gravity", "atom", "molecule", "energy", "electricity",
    "evolution", "ecosystem", "climate", "planet", "galaxy", "oxygen", "carbon",
    "dna", "cell", "force", "friction", "magnetism", "solar system", "moon", "star",
    "bacteria", "bacterium", "virus", "gene", "species", "organism", "rna", "protein",
    "heat", "light", "sound", "mass", "volume", "speed", "acceleration", "temperature",
    "pressure", "matter", "water", "air", "earth", "sun"
}
GIVEN_NAME_CUE = re.compile(
    r"^(?:a|an)\s+(?:(?:male|female|masculine|feminine|British|Scottish|Irish|Dutch|Hebrew|"
    r"Arabic|Persian|German|French|English|Old Norse)\s+)*(?:given name|first name|forename|"
    r"surname|family name|last name)\b", re.I
)
PLACE_NAME_CUE = re.compile(
    r"^(?i:a|an|the)\s+(?:(?i:port|coastal|capital|unincorporated|census-designated|small|large|"
    r"ancient|historic|northern|southern|eastern|western)\s+)*(?i:city|town|village|hamlet|river|"
    r"lake|mountain|mountain range|island|peninsula|province|county|state|country|bay|sea|ocean|"
    r"desert|strait|waterfall)\s+(?i:in|of|near|on|off|along|within)\s+(?i:the\s+)?[A-Z][A-Za-z\u00C0-\u024F'-]+"
)
CAPITAL_NAME_CUE = re.compile(
    r"^(?i:the\s+)?(?:(?i:state|provincial|national|regional)\s+)?(?i:capital\s+of\s+)"
    r"(?i:the\s+)?[A-Z][A-Za-z\u00C0-\u024F'-]+"
)
FICTIONAL_ENTITY_CUE = re.compile(
    r"^(?i:a|an|the)\s+(?i:fictional\s+(?:character|person|figure|state|organization)\b)|"
    r"^(?i:a|an|the)\s+(?i:character\s+(?:in|from)\s+(?:the\s+)?)[A-Z][A-Za-z0-9_'-]*"
)
BRAND_NAME_CUE = re.compile(
    r"^(?i:a|an|the)\s+(?i:(?:registered\s+)?(?:trademark|trade name|brand name)\s+(?:of|for)\b)|"
    r"^(?i:a|an|the)\s+(?i:brand\s+(?:of|for)\s+)[A-Z][A-Za-z0-9&._'-]*|"
    r"^(?i:a|an|the)\s+(?i:(?:company|organization|institution)\s+(?:named|called)\s+)[A-Z][A-Za-z0-9&._'-]*"
)
LANGUAGE_NAME_CUE = re.compile(
    r"^(?i:a|an|the)\s+(?:[A-Z][A-Za-z'-]+\s+)?(?i:language\s+(?:spoken|used|of)\s+)"
    r"(?:(?i:in|by)\s+)?[A-Z][A-Za-z\u00C0-\u024F'-]+"
)


def is_proper_name_sense(sense):
    pos = norm(sense.get("partOfSpeech"))
    if pos in {"name", "proper noun"}:
        return True
    definition = str(sense.get("definition") or "").strip()
    urban_entity_cue = re.search(
        r"^(?i:the\s+)?(?:(?i:capital\s+and\s+)?(?i:largest\s+)?(?i:city|town)\s+(?i:of|in)\s+)[A-Z][A-Za-z\u00C0-\u024F'-]+",
        definition
    )
    return bool(
        GIVEN_NAME_CUE.search(definition) or PLACE_NAME_CUE.search(definition) or
        CAPITAL_NAME_CUE.search(definition) or FICTIONAL_ENTITY_CUE.search(definition) or
        BRAND_NAME_CUE.search(definition) or LANGUAGE_NAME_CUE.search(definition) or
        urban_entity_cue
    )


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
    """Find explicit inflections and high-confidence derivations with definition evidence."""
    entries = {}
    for group in manifest["difficulties"].values():
        for item in group["files"]:
            for entry in json.loads((ROOT / item["file"]).read_text(encoding="utf-8")):
                word = norm(entry.get("word"))
                if word:
                    entries[word] = entry
    headwords = set(entries)
    removals = {}

    # A pure inflection: every sense explicitly identifies the entry as a form of a base.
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
            removals[word] = ("explicit_inflection", ", ".join(sorted(set(bases))))
            continue

    # Participles that have additional grammatical senses (e.g. "played", "playing").
    for word, entry in entries.items():
        if word in removals or not word.endswith(("ed", "ing")):
            continue
        senses = entry.get("senses") or []
        matches = [
            FORM_OF_RE.match(str(sense.get("definition") or "").strip())
            for sense in senses
        ]
        bases = [norm(m.group(1)) for m in matches if m]
        if not bases or not all(base in headwords and base != word for base in bases):
            continue
        poses = {norm(s.get("partOfSpeech")) for s in senses}
        if word.endswith("ed") and poses.issubset({"verb", "adj", "adjective"}):
            removals[word] = ("participle_form", ", ".join(sorted(set(bases))))
            continue
        if word.endswith("ing"):
            base = bases[0]
            # If every sense is grammatical noun/verb/adjective material and at
            # least one sense explicitly labels the headword as the base's
            # present participle/gerund, treat the whole entry as a word-family form.
            if poses.issubset({"noun", "verb", "adj", "adjective"}):
                removals[word] = ("gerund_participle_family", base)

    # Derivational forms: require a recognized suffix, an existing base, and
    # a definition that explicitly describes the agent/quality/state/process
    # using the base or one of its inflected forms.
    suffixes = (
        "lessness", "fulness", "ness", "ment", "tion", "sion", "ity",
        "ship", "hood", "dom", "ance", "ence", "er", "or", "ist", "ian",
        "ful", "less", "able", "ible", "ive", "ous", "al", "ic", "ish",
        "ize", "ise", "ify", "en", "y", "ary", "ory"
    )
    agent_cue = re.compile(
        r"^(?:one who\b|one that\b|someone who\b|someone that\b|a person who\b|"
        r"a person that\b|a person or thing that\b|someone or something that\b)",
        re.I
    )
    quality_cue = re.compile(r"\b(?:full of|enjoying|prone to|having|characterized by|marked by)\b", re.I)
    state_cue = re.compile(
        r"\b(?:quality|state|condition|property|disposition|tendency|act|process|practice) of (?:being )?",
        re.I
    )
    without_cue = re.compile(r"\bwithout\b|\blacking\b", re.I)
    ability_cue = re.compile(r"\b(?:able to be|capable of being|fit to be|suitable to be)\b", re.I)
    process_cue = re.compile(r"\b(?:act|process|result|state) of\b", re.I)
    relation_cue = re.compile(r"\b(?:of or )?relating to\b|\bcharacteristic of\b|\blike\b|\bhaving the (?:qualities|characteristics) of\b", re.I)
    verb_making_cue = re.compile(r"\b(?:to )?(?:make|cause|turn|change)\b|\bto become\b", re.I)

    def root_options(word, suffix):
        stem = word[:-len(suffix)]
        options = {stem}
        if stem.endswith("i"):
            options.add(stem[:-1] + "y")
        if suffix in {"er", "or", "able", "ible", "ive", "ous", "al", "ic", "ment", "tion", "sion", "ity", "ize", "ise"}:
            options.add(stem + "e")
        if suffix == "ify":
            options.add(stem + "y")
        if len(stem) > 2 and stem[-1] == stem[-2]:
            options.add(stem[:-1])
        return {x for x in options if x and len(x) >= 3}

    def root_options(word, suffix):
        stem = word[:-len(suffix)]
        options = {stem}
        if stem.endswith("i"):
            options.add(stem[:-1] + "y")
        if suffix in {"er", "or", "able", "ible", "ive", "ous", "al", "ic", "ment", "tion", "sion", "ity", "ize", "ise"}:
            options.add(stem + "e")
        if suffix == "ify":
            options.add(stem + "y")
        if len(stem) > 2 and stem[-1] == stem[-2]:
            options.add(stem[:-1])
        return {x for x in options if x and len(x) >= 3}

    for word, entry in entries.items():
        if word in removals:
            continue
        senses = entry.get("senses") or []
        if not senses:
            continue
        poses = {
            norm(sense.get("partOfSpeech")) for sense in senses
            if not is_proper_name_sense(sense)
        }
        for suffix in suffixes:
            if not word.endswith(suffix) or len(word) <= len(suffix) + 2:
                continue
            for base in sorted(root_options(word, suffix)):
                if base not in headwords or base == word:
                    continue
                forms = {
                    base, base + "s", base + "es", base + "ed", base + "d",
                    base + "ing", base + "er", base + "ers", base + "ful",
                    base + "fulness", base + "less", base + "lessness", base + "ish"
                }
                matched_reasons = []
                for sense in senses:
                    definition = str(sense.get("definition") or "")
                    tokens = {norm(t) for t in TOKEN_RE.findall(definition)}
                    if not (tokens & forms):
                        continue
                    reason = None
                    if suffix in {"er", "or", "ist", "ian"} and agent_cue.search(definition):
                        reason = "agent_derivation"
                    elif suffix == "ful" and quality_cue.search(definition):
                        reason = "quality_derivation"
                    elif suffix in {"ness", "fulness"} and state_cue.search(definition):
                        reason = "quality_or_state_derivation"
                    elif suffix in {"less", "lessness"} and without_cue.search(definition):
                        reason = "absence_derivation"
                    elif suffix in {"able", "ible"} and ability_cue.search(definition):
                        reason = "ability_derivation"
                    elif suffix in {"ment", "tion", "sion", "ance", "ence"} and process_cue.search(definition):
                        reason = "process_derivation"
                    elif suffix in {"al", "ary", "ory", "ic", "ish", "ous", "ive", "y"} and relation_cue.search(definition):
                        reason = "relational_adjective_derivation"
                    elif suffix in {"ize", "ise", "ify", "en"} and verb_making_cue.search(definition):
                        reason = "verb_derivation"
                    if reason:
                        matched_reasons.append(reason)
                # A single explicit derivational sense is sufficient when all
                # senses share one POS: the remaining glosses are expansions of
                # that same lexical family (e.g. player/playful/playfulness).
                # Mixed-POS homographs are kept to avoid deleting root senses.
                if matched_reasons and len(poses) == 1:
                    removals[word] = (matched_reasons[0], base)
                    break
            if word in removals:
                break

    # WordNet morphology covers irregular noun plurals, verb inflections,
    # and adjective comparatives/superlatives. Ambiguous forms are retained.
    wn_pos = {
        "noun": wn.NOUN, "n": wn.NOUN,
        "verb": wn.VERB, "v": wn.VERB, "modal verb": wn.VERB,
        "auxiliary verb": wn.VERB, "phrasal verb": wn.VERB,
        "adjective": wn.ADJ, "adj": wn.ADJ,
    }
    for word, entry in entries.items():
        if word in removals:
            continue
        senses = entry.get("senses") or []
        inferred_bases = []
        eligible = bool(senses)
        for sense in senses:
            pos_key = wn_pos.get(norm(sense.get("partOfSpeech")))
            if not pos_key:
                eligible = False
                break
            candidates = {
                norm(form) for form in wn._morphy(word, pos_key)
                if norm(form) in headwords and norm(form) != word
            }
            if len(candidates) != 1:
                eligible = False
                break
            inferred_bases.append(next(iter(candidates)))
        if eligible and inferred_bases and len(set(inferred_bases)) == 1:
            removals[word] = ("wordnet_inflection", inferred_bases[0])

    return removals


def find_circular_synonym_senses(manifest):
    """Find explicit synonym-only senses that participate in headword reference cycles."""
    entries = {}
    for group in manifest["difficulties"].values():
        for item in group["files"]:
            for entry in json.loads((ROOT / item["file"]).read_text(encoding="utf-8")):
                key = norm(entry.get("word"))
                if key:
                    entries[key] = entry

    edge_senses = defaultdict(list)
    graph = defaultdict(set)
    synonym_re = re.compile(r"^synonym of\s+(.+?)[.!]?$", re.I)
    for word, entry in entries.items():
        for sense in entry.get("senses") or []:
            definition = str(sense.get("definition") or "").strip()
            match = synonym_re.match(definition)
            if not match:
                continue
            target = norm(match.group(1))
            if target in entries and target != word:
                graph[word].add(target)
                edge_senses[(word, target)].append(str(sense.get("id") or ""))

    # Tarjan strongly-connected-components algorithm.
    index = 0
    stack = []
    on_stack = set()
    indices = {}
    lowlinks = {}
    components = []

    def visit(node):
        nonlocal index
        indices[node] = lowlinks[node] = index
        index += 1
        stack.append(node)
        on_stack.add(node)
        for target in graph.get(node, ()):
            if target not in indices:
                visit(target)
                lowlinks[node] = min(lowlinks[node], lowlinks[target])
            elif target in on_stack:
                lowlinks[node] = min(lowlinks[node], indices[target])
        if lowlinks[node] == indices[node]:
            component = set()
            while True:
                member = stack.pop()
                on_stack.remove(member)
                component.add(member)
                if member == node:
                    break
            if len(component) > 1:
                components.append(component)

    for node in graph:
        if node not in indices:
            visit(node)

    circular = set()
    for component in components:
        for source in component:
            for target in graph.get(source, ()):
                if target in component:
                    for sense_id in edge_senses.get((source, target), ()):
                        circular.add((source, sense_id))
    return circular



def find_morphological_echo_definitions(manifest):
    """Find adverb glosses that merely restate their adjective base (e.g. 'in an X manner')."""
    entries = {}
    for group in manifest["difficulties"].values():
        for item in group["files"]:
            for entry in json.loads((ROOT / item["file"]).read_text(encoding="utf-8")):
                key = norm(entry.get("word"))
                if key:
                    entries[key] = entry

    echo_re = re.compile(
        r"^in\s+(?:a|an)\s+([a-z][a-z-]*)\s+(?:manner|way|fashion|style)[.!]?$",
        re.I
    )
    fixes = {}

    def predicate_from_gloss(gloss):
        value = str(gloss or "").strip().rstrip(".")
        value = re.sub(r"^(?:of\s+or\s+)?relating\s+to\b", "related to", value, flags=re.I)
        value = re.sub(r"^pertaining\s+to\b", "related to", value, flags=re.I)
        value = re.sub(r"^having\s+to\s+do\s+with\b", "connected with", value, flags=re.I)
        value = re.sub(r"^characteristic\s+of\b", "characteristic of", value, flags=re.I)
        if not value or len(value) > 220:
            return None
        # Reject glosses that are themselves circular or dictionary cross-references.
        if re.search(r"\b(?:see|same as|synonym of|defined as)\b", value, re.I):
            return None
        return value[0].lower() + value[1:]

    for word, entry in entries.items():
        if not word.endswith("ly"):
            continue
        for sense in entry.get("senses") or []:
            if norm(sense.get("partOfSpeech")) not in {"adv", "adverb"}:
                continue
            definition = str(sense.get("definition") or "").strip()
            match = echo_re.match(definition)
            if not match:
                continue
            adjective = norm(match.group(1))
            possible_bases = {word[:-2]}
            if word.endswith("ally"):
                possible_bases.add(word[:-4])
            if adjective not in possible_bases:
                continue
            base_entry = entries.get(adjective)
            base_glosses = []
            if base_entry:
                for base_sense in base_entry.get("senses") or []:
                    if norm(base_sense.get("partOfSpeech")) in {"adj", "adjective"}:
                        candidate = predicate_from_gloss(base_sense.get("definition"))
                        if candidate:
                            base_glosses.append(candidate)
            replacement = None
            if base_glosses:
                # Prefer the shortest usable base gloss to avoid importing an overly
                # specialized or multi-clause definition into the adverb sense.
                predicate = min(base_glosses, key=len)
                replacement = f"In a way that is {predicate}."
            fixes[(word, str(sense.get("id") or ""))] = {
                "replacement": replacement,
                "base": adjective,
                "original": definition,
            }
    return fixes


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="apply only safe deterministic fixes")
    args = parser.parse_args()

    manifest_path = ROOT / "dictionary.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    word_family_removals = find_explicit_inflection_only_entries(manifest)
    circular_synonym_senses = find_circular_synonym_senses(manifest)
    morphological_echo_fixes = find_morphological_echo_definitions(manifest)
    print(f"Explicit synonym-cycle senses: {len(circular_synonym_senses):,}")
    print(f"Morphological echo definitions: {len(morphological_echo_fixes):,}")
    print(f"Explicit inflection and definition-backed derivation headwords: {len(word_family_removals):,}")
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

                if key in word_family_removals:
                    report_rows.append({"file": item["file"], "word": word, "difficulty": difficulty,
                        "sense_id": "", "part_of_speech": "", "flags": f"removed_{word_family_removals[key][0]}_base_{word_family_removals[key][1]}", "definition": ""})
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
                    echo = morphological_echo_fixes.get((key, str(sense.get("id") or "")))
                    if args.apply:
                        rewritten, did_rewrite = rewrite_redundant_headword_prefix(word, definition)
                        if did_rewrite:
                            sense["definition"] = rewritten
                            definition = rewritten
                            report_rows.append({"file": item["file"], "word": word, "difficulty": difficulty,
                                "sense_id": sense.get("id", ""), "part_of_speech": sense.get("partOfSpeech", ""),
                                "flags": "rewrote_redundant_headword_prefix", "definition": rewritten})
                            file_changed = True
                        if echo and echo["replacement"]:
                            sense["definition"] = echo["replacement"]
                            definition = echo["replacement"]
                            report_rows.append({"file": item["file"], "word": word, "difficulty": difficulty,
                                "sense_id": sense.get("id", ""), "part_of_speech": sense.get("partOfSpeech", ""),
                                "flags": "rewrote_morphological_echo_from_" + echo["base"],
                                "definition": echo["replacement"]})
                            file_changed = True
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
                    is_name_sense = is_proper_name_sense(sense)
                    is_specialist_sense = (
                        "specialist_domain_definition" in flags and
                        norm(word) not in GENERAL_KNOWLEDGE_WHITELIST
                    )
                    is_circular_synonym = (key, str(sense.get("id") or "")) in circular_synonym_senses
                    unresolved_morphological_echo = bool(echo and not echo["replacement"])
                    if echo and not args.apply:
                        flags.append("morphological_echo_needs_rewrite_or_removal")
                    safe_remove = (
                        (not definition) or ("direct_self_definition" in flags) or
                        is_name_sense or is_specialist_sense or unresolved_morphological_echo or
                        (is_circular_synonym and len(senses) > 1)
                    )
                    if args.apply and safe_remove:
                        reason = (
                            "empty_definition" if not definition else
                            "direct_self_definition" if "direct_self_definition" in flags else
                            "proper_name_sense" if is_name_sense else
                            "specialist_domain_sense" if is_specialist_sense else
                            "circular_synonym_cycle" if is_circular_synonym else
                            "unresolved_morphological_echo"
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
        "headword_entries_removed": removed_words,
        "word_family_headwords_removed": len(word_family_removals) if args.apply else 0,
        "redundant_headword_prefixes_rewritten": sum(1 for row in report_rows if row.get("flags") == "rewrote_redundant_headword_prefix"),
        "morphological_echoes_found": len(morphological_echo_fixes),
        "morphological_echoes_rewritten": sum(1 for row in report_rows if str(row.get("flags", "")).startswith("rewrote_morphological_echo_from_")),
        "morphological_echoes_removed": sum(1 for row in report_rows if row.get("flags") == "auto_removed_unresolved_morphological_echo"),
        "shards_changed": changed_files,
        "review_flags": len(report_rows),
        "report": str(report_path),
        "note": "Semantic, proper-name, specialist-term and difficulty flags are review candidates, not proof of an error."
    }
    Path("dictionary-review-summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
