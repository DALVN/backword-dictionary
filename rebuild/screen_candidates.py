#!/usr/bin/env python3
"""Second-pass lexical triage. Output is an editorial queue, never game-ready data."""
import argparse, csv, re
from pathlib import Path

STOP = set("""a an the and or but if then else when while because as at by for from in into of on onto out over under to up down with without within about above below after before between through during against among around across behind beside near beyond per since than until via is am are was were be been being have has had having do does did doing can could may might must shall should will would ought i me my mine we us our ours you your yours he him his she her hers it its they them their theirs this that these those who whom whose which what where why how not no nor so too very just also only own same such there here all any both each few more most other some much many every either neither one ones once twice""".split())

# These terms are reliable warning signs of domain-specific senses, not a complete ontology.
SPECIALIST = re.compile(r"\b(?:anatomy|botany|chemistry|computing|computer science|economics|engineering|genetics|geology|jurisprudence|linguistics|mathematics|medicine|medical|pathology|pharmacology|physics|physiology|statistics|taxonomy|zoology|enzyme|chromosome|neuron|molecule|isotope|polynomial|algorithm|myocardium|leukocyte|haematology|hematology|subspecies|genotype|phenotype|morpheme|phoneme|allomorph|eigenvalue|eigenvector)\b", re.I)
ENTITY = re.compile(r"\b(?:United States|American|British|English|French|German|Canadian|Australian|New York|London|Hollywood|Middle Ages|Wicca|Christian|Catholic|Buddhist|Islamic)\b", re.I)
NAME_CUES = re.compile(r"\b(?:surname|family name|given name|born in|named after|city of|town of|village of|capital of|brand of|company called|fictional character|mythical character|proper name)\b", re.I)
ACRONYM_CUES = re.compile(r"\b(?:abbreviation|initialism|acronym|operating system|computer system|government department)\b", re.I)
INCOMPLETE = re.compile(r"^(?:of |to |in |on |at |for |from |with |without |by |having |being |used of |relating to |pertaining to |characterized by )", re.I)
MIN_WORDS, MAX_WORDS = 5, 26

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("--output", default="build/screened-review-queue.csv")
    ap.add_argument("--min-zipf", type=float, default=3.0)
    args = ap.parse_args()
    rows, rejects = [], []
    with open(args.input, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            w = (row.get("word") or "").strip()
            pos = row.get("part_of_speech", "")
            freq = float(row.get("zipf_frequency") or 0)
            reason = ""
            if not re.fullmatch(r"[a-z]{3,16}", w): reason = "invalid/abbreviated headword form"
            elif w in STOP: reason = "function word"
            elif pos not in {"n","v","a","r"}: reason = "unsupported part of speech"
            elif freq < args.min_zipf: reason = "below frequency threshold"
            if reason:
                row["screen_status"], row["screen_reason"] = "REJECTED", reason
                rejects.append(row); continue

            senses = []
            for s in (row.get("definitions") or "").split(" || "):
                s = " ".join(s.split()).strip()
                wc = len(s.split())
                if wc < MIN_WORDS or wc > MAX_WORDS: continue
                if any(c in s for c in "()[]"): continue
                if SPECIALIST.search(s) or NAME_CUES.search(s) or ACRONYM_CUES.search(s): continue
                if ENTITY.search(s): continue
                if INCOMPLETE.search(s): continue
                if re.search(rf"\b{re.escape(w)}(?:s|es|ed|ing)?\b", s, re.I): continue
                if re.search(r"\b(?:surname|abbreviation|acronym|initialism)\b", s, re.I): continue
                senses.append(s)
            # Do not retain a headword unless at least one definition survives.
            if not senses:
                row["screen_status"], row["screen_reason"] = "REJECTED", "no sense passed plain-language triage"
                rejects.append(row); continue
            # Cap sense count; preserve source ordering, not alphabetic ordering.
            row["definitions"] = " || ".join(senses[:5])
            row["source_first_definition"] = senses[0]
            row["sense_order_status"] = "SOURCE_ORDER_UNVERIFIED_NOT_A_DEFAULT_GAME_SENSE"
            row["retained_sense_count"] = len(senses[:5])
            row["editorial_status"] = "MACHINE_SCREENED_NEEDS_HUMAN_REVIEW"
            row["screen_status"] = "PASS_TO_EDITOR"
            row["screen_reason"] = "frequency and heuristic sense filters passed; not semantically verified"
            rows.append(row)

    rows.sort(key=lambda r: (-float(r["zipf_frequency"]), r["word"], r["part_of_speech"]))
    out = Path(args.output); out.parent.mkdir(parents=True, exist_ok=True)
    fields = ["word","part_of_speech","zipf_frequency","suggested_difficulty","definitions","source_first_definition","sense_order_status","retained_sense_count","editorial_status","review_notes","screen_status","screen_reason"]
    with out.open("w", newline="", encoding="utf-8") as f:
        wr=csv.DictWriter(f, fieldnames=fields); wr.writeheader(); wr.writerows(rows)
    reject_path = out.with_name("screened-rejections.csv")
    with reject_path.open("w", newline="", encoding="utf-8") as f:
        wr=csv.DictWriter(f, fieldnames=fields); wr.writeheader(); wr.writerows(rejects)
    print(f"Passed to editor: {len(rows):,} entries / {len(set(r['word'] for r in rows)):,} headwords")
    print(f"Rejected: {len(rejects):,} entries")
    print(f"Output: {out}")
    print(f"Rejections: {reject_path}")
    print("WARNING: PASS_TO_EDITOR is not approval for production.")
if __name__ == "__main__": main()
