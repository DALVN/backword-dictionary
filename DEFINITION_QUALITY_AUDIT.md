# Definition quality audit

Date: 2026-12-26

## Scope
- Reviewed all 27 JSON shards under `public/dictionary-clean/`.
- Audited definitions for circular wording, direct word-family giveaways, and obvious synonym clues.
- Rewrote 118 definition strings across 24 shards. The remaining 3 shards did not require changes in this pass.

## Changes
- Replaced definitions that repeated the answer or an obvious derivative (for example, *agree/agreement*, *discover/discovery*, *govern/government*, and *treat/treatment*).
- Reworded direct synonym clues and circular definitions, including entries such as *blonde*, *humane*, *confidante*, *licensee*, *secrete*, *adrenaline*, and *encircle*.
- Kept legitimate inflections and technical usages where the matching form was not functioning as an answer giveaway.

## Verification
- Re-ran the word-family candidate scan across all 27 shards after the edits.
- Removed the `snp` entry (an initialism for “single nucleotide polymorphism”) and the `laser` entry (explicitly defined as an acronym).
- All edits were committed directly to the repository's default branch.

## Limitation
This is a focused definition-quality pass, not a guarantee that every possible semantic clue or ambiguous definition in the dictionary has been eliminated. Synonym-based clues can require contextual judgment beyond lexical matching.

## Acronym cleanup
- Removed `snp` and `laser` from the playable dictionary.
- Scanned all 27 shards for definitions explicitly identifying entries as acronyms, initialisms, or abbreviations. No other entries were flagged by that scan.

## Final residual acronym/abbreviation pass
- Re-scanned all 27 JSON shards (13,164 headwords and 64,829 senses) for explicit acronym, initialism, abbreviation, and “short for” wording.
- Removed the two duplicate BASIC programming-language senses that expanded the acronym.
- Removed abbreviation-only senses for SHORT, ATTORNEY, LINK, and RAIL.
- Reworded the two PERIOD punctuation definitions so they no longer mention abbreviations.
- This cleanup removes the remaining matches found by that lexical scan. It does not establish that every possible acronym or semantic clue is absent; lexical scans cannot reliably identify every initialism or context-dependent definition.
