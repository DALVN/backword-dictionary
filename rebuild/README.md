# Backword dictionary rebuild

This branch is a staging area. The current `public/dictionary/` dataset on `main` is intentionally unchanged.

## Editorial standard

Backword is a general-audience word game, not a complete lexical database. Include a headword only when it is a useful, independently guessable English word for a broad adult audience.

- Exclude people, surnames, fictional characters, place names, organizations, brands, product names, and other proper-name entries.
- Exclude initialisms, acronyms, abbreviations, codes, and letter strings that are not ordinary words.
- Exclude specialist-only medical, legal, scientific, engineering, mathematical, and academic vocabulary. Retain widely taught general knowledge (for example, photosynthesis).
- Exclude obsolete, highly regional, offensive-slur, and extremely rare senses unless there is a compelling everyday use.
- Prefer concise, plain-English definitions that explain the meaning without requiring specialist knowledge.
- Do not define a word using itself, a direct inflection, a trivial derivative, or a chain of definitions that leads back to the answer.
- Remove duplicate senses and senses that differ only in wording.
- Keep accepted answers and spelling variants only when they are genuinely interchangeable in the intended sense.
- Difficulty measures likely familiarity to a general English speaker, not spelling length or how technical a definition sounds.

## Validation policy

Automated checks can detect malformed records, duplicate headwords/senses, direct circular definitions, obvious proper-name/acronym signals, and inconsistent difficulty metadata. They cannot prove that a definition is accessible, accurate, or free of indirect semantic circularity. Those require editorial review.

No files in the live dictionary directory should be deleted or overwritten until the candidate dataset has passed structural validation and a representative human review.

## Data format

Candidate shards must preserve the existing `DictionaryWord` / `WordSense` shape used by Backword:
`word`, `normalizedAnswer`, `spellingVariants`, `senses`; and per sense `id`, `partOfSpeech`, `definition`, `difficulty`, `acceptedAnswers`, optional `examples`.


## Bulk candidate pipeline

The GitHub Actions workflow `Build dictionary review queue` builds a frequency-ranked source queue and runs a second-pass heuristic screen. The screen is intentionally conservative but is not a semantic review. See [SCREENING_REPORT.md](SCREENING_REPORT.md) for the latest measured counts and release gate. Candidate rows marked `MACHINE_SCREENED_NEEDS_HUMAN_REVIEW` are not approved game content.


## Curated candidate subset

A separate 60-word editorial draft is stored in `rebuild/curated/`. It has 20 entries per difficulty, original definitions, and a dedicated manifest and validator. See [editorial review notes](curated/EDITORIAL_REVIEW.md). It is not production data; the main dictionary and app URL remain unchanged.
