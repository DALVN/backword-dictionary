# Patched vocabulary release report

## What changed
- Removed definitions that contain the target headword or common inflection/derivation patterns.
- Removed definitions containing high-confidence synonym/antonym hints from a curated relation list, when the related term is also a playable headword.
- Removed inappropriate headwords and definitions containing a curated list of profanity, slurs, and sexually explicit/vulgar terms.
- Removed examples containing the curated inappropriate-language vocabulary.
- Preserved the original wording and provenance of all retained records. Removed records are included in audit CSVs.

## Counts
- Playable headwords: 15,118
- Retained definitions/senses: 88,449
- Removed definitions/senses: 8,351
- Retained examples: 53,895
- Removed examples: 913
- Retained CEFR evidence rows: 15,130
- Newly excluded headwords: 118

## Sense exclusion reasons
- target_word_or_derivative_in_definition: 6,822
- synonym_or_antonym_hint: 576
- inappropriate_definition: 652
- inappropriate_headword: 301

## Important limitations
- Synonym/antonym detection uses a curated relation list, not a complete thesaurus. It catches common, high-confidence pairs only; indirect or context-specific semantic hints can remain.
- Derivational and inflectional matching is rule-based and conservative. It may miss irregular forms and may occasionally flag a legitimate related word.
- The inappropriate-language list is curated, not exhaustive. Context-sensitive terms can be benign in some definitions; the filter errs toward removing a record when a listed term occurs.
- No automated filter can guarantee that every clue leak or inappropriate item has been removed. The audit files make every automatic exclusion inspectable.
