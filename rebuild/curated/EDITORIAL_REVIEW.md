# Curated candidate v1 — editorial review notes

Status: **curated candidate; not production-approved**.

## Scope

This is a compact, independently authored subset intended to establish a quality baseline before scaling the dictionary. It contains 60 headwords: 20 at each difficulty level. Each headword has one selected part of speech and one selected everyday sense. Definitions in this subset are original Backword wording; they are not copied from Open English WordNet.

The large OEWN/wordfreq queue remains a separate machine-screened research resource. Its 15,242 rows are not part of this 60-word curated dataset and must not be treated as approved game content.

## Editorial decisions

- Selected familiar, independently guessable everyday words; excluded proper names, brands, organizations, place names, abbreviations, and specialist-only terms.
- Selected one clear sense per headword rather than carrying over source sense ordering.
- Rewrote definitions in concise, self-contained general English.
- Kept one canonical accepted answer per entry. No synonyms are accepted unless they are genuinely interchangeable for the selected sense.
- Added the standard British spelling `sceptical` as a spelling variant of `skeptical`; no other spelling variants were needed.
- Difficulty is a first editorial estimate of familiarity for a broad English-speaking audience, not a validated psychometric score. The levels are intended to align with the game's easy / medium / hard progression.

## Counts

| Difficulty | Entries | Intended level |
|---|---:|---|
| 1 | 20 | Common concrete words and everyday actions or qualities |
| 2 | 20 | Common but somewhat less immediate vocabulary |
| 3 | 20 | Less frequent or more abstract general vocabulary |
| **Total** | **60** | One sense per headword |

## Validation

The CI validator checks:
- JSON and manifest counts;
- unique headwords and sense IDs across all shards;
- canonical normalized answer;
- allowed part of speech and difficulty/shard consistency;
- non-empty definitions and accepted-answer arrays;
- obvious direct circularity and proper-name / acronym clue patterns;
- spelling-variant format and duplicate values.

These checks cannot establish that every clue has exactly one plausible answer, that all accepted-answer equivalences are perfect, or that difficulty matches every player's experience. Those require native-speaker playtesting. This subset is therefore a curated editorial draft, not a claim of exhaustive independent human review or production certification.

## Release boundary

Do not copy this folder into `public/dictionary/`, change the game app's dictionary URL, merge the staging pull request, or deploy until the dataset has passed representative playtesting and a final production build validation. The live dictionary remains unchanged.
