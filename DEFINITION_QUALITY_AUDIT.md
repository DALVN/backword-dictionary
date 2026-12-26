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
- The only remaining match was the plural acronym `SNPs` in the definition of `snp`, which is a legitimate plural form, not a circular clue.
- All edits were committed directly to the repository's default branch.

## Limitation
This is a focused definition-quality pass, not a guarantee that every possible semantic clue or ambiguous definition in the dictionary has been eliminated. Synonym-based clues can require contextual judgment beyond lexical matching.
