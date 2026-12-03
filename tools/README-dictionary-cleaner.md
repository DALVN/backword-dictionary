# Local dictionary cleaner

This tool creates a separate, cleaned dictionary with one learner-friendly definition per retained word. It uses a local Ollama model; it does not call a paid AI API.

## Requirements

- Python 3.10+
- [Ollama](https://ollama.com/)
- Enough RAM for the model you choose (Qwen 2.5 7B is a reasonable starting point).

## Setup

From the repository root:

\`\`\`bash
python -m pip install -r requirements-dictionary-cleaner.txt
ollama pull qwen2.5:7b
ollama serve
\`\`\`

In a second terminal, run a small test first:

\`\`\`bash
python tools/clean_dictionary.py --limit-shards 1
\`\`\`

Review the result in \`public/dictionary-clean/\`. If it looks good, run the full dataset:

\`\`\`bash
python tools/clean_dictionary.py
\`\`\`

The full run can take a long time: the source contains about 637,000 entries. Keep the computer awake and ensure Ollama is running. The script resumes from per-shard \`.progress.jsonl\` checkpoints after interruption.

## Rules implemented

- One selected definition per retained word.
- Zipf frequency below 3.5 is excluded using the \`wordfreq\` English frequency corpus.
- The local model is instructed to omit proper names, obscure/specialist senses, and words that cannot be defined simply.
- A post-generation check rejects definitions containing the answer or common inflected/derived forms, plus definitions with likely proper-name tokens.
- Original source files are never overwritten. Output is written to \`public/dictionary-clean/\`.

## Important review step

This is an AI-assisted filter, not a guarantee of perfect editorial accuracy. In particular, proper-name detection and morphological leakage are imperfect. Review samples from every difficulty level before switching the game to the cleaned directory. The output does not replace the original dictionary until you choose to do so.
