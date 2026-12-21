# Backword Dictionary

A vocabulary dataset for an English definition-based word-guessing game.

## Patched dataset

The current release contains:
- 15,118 playable headwords
- 88,449 retained definitions/senses
- 53,895 examples
- 15,130 CEFR evidence rows

The dataset is distributed as SQLite and CSV files. The patch removes direct target-word/derivative leakage, selected synonym/antonym hints, and curated inappropriate content. Automated filtering is not exhaustive; see `PATCH_REPORT.md` for methods and limitations.

## Release archive

The patched release archive is not included in this repository yet. It is available in the ChatGPT conversation where this repository upload was prepared.
