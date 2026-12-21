# BACKWORD dictionary export

Generated from the patched `game_vocabulary.sqlite3` dataset.

## Files
- `dictionary.json`: manifest with `totalWords` and shard filenames/counts.
- `d1-*.json`, `d2-*.json`, `d3-*.json`: arrays of `DictionaryWord` records compatible with `types/dictionary.ts`.

## Export rules
- Only alphabetic, single-token headwords are included; hyphenated and apostrophe-containing entries are excluded.
- Only noun, verb, and adjective senses are included.
- Exact duplicate definitions for the same word and part of speech are removed.
- Each sense's `acceptedAnswers` contains the uppercase headword. `spellingVariants` is currently empty because the source data does not provide a reliable spelling-variant field.
- Difficulty 1 = A1–A2, difficulty 2 = B1–B2, difficulty 3 = C1–C2. Estimates use non-Openjam CEFR evidence where available; Openjam-only or unlabelled words default to difficulty 2 because the source's C2 distribution is anomalous.
- All senses for a word share the word's assigned difficulty.
- Shards contain at most 500 words each.

## TypeScript shape
Each record matches:
`{ word, normalizedAnswer, spellingVariants, senses: [{ id, partOfSpeech, definition, difficulty, acceptedAnswers }] }`

Examples are omitted because the current game UI does not use them.
