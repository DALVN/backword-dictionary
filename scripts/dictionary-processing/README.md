# Full dictionary definition pipeline

This pipeline creates a **new, single JSON output** from the source shards in `public/dictionary/`. It never edits the source dictionary.

## What it does

1. Reads every shard and extracts one candidate record per word.
2. Sends batches of words and their existing senses to an LLM to select/write one plain-English definition.
3. Rejects proper names, definitions containing names, empty/ambiguous results, and definitions that repeat the answer or a known spelling/inflection.
4. Uses `wordfreq` Zipf frequency. The model flags specialized vocabulary; flagged words with Zipf < 3.0 are omitted.
5. Writes resumable JSONL checkpoints and finally one JSON file: `public/dictionary-clean.json`.

The model is a screening and drafting step, not a perfect semantic proof. Review the rejection/quality report and manually sample the output before shipping it in a game.

## Run

Python 3.11+ recommended.

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
pip install -r scripts/dictionary-processing/requirements.txt
```

Set `OPENAI_API_KEY`, then:

```bash
python scripts/dictionary-processing/process_dictionary.py \
  --input-dir public/dictionary \
  --output public/dictionary-clean.json \
  --model gpt-4.1-mini \
  --batch-size 20 \
  --concurrency 4
```

PowerShell example:

```powershell
$env:OPENAI_API_KEY="..."
python scripts/dictionary-processing/process_dictionary.py --input-dir public/dictionary --output public/dictionary-clean.json
```

To resume after interruption, rerun the same command. Completed word IDs are read from the checkpoint file next to the output. Use `--fresh` to discard the checkpoint and start over.

## Output format

```json
{
  "schemaVersion": 1,
  "sourceWordCount": 637296,
  "includedWordCount": 123,
  "entries": [
    { "word": "...", "definition": "...", "zipf": 4.2 }
  ],
  "rejectionCounts": { "...": 0 }
}
```

Counts shown above are illustrative; the actual counts are produced by the run. The output is a single JSON document, as requested.

## Important operational notes

- A complete run processes roughly 637k words. API usage and runtime can be substantial; test with `--limit 100` first.
- The script keeps source shards untouched and writes only to the new output path.
- Zipf is a frequency scale, not a direct measure of whether a word is specialized. The threshold is applied only after the model labels a word as specialized.
- Checkpoint files and the final JSON can be large. Do not commit the generated output to GitHub; GitHub has file-size limits. Keep the output as a build artifact or upload it to object storage.
- The pipeline deliberately prefers omission over a questionable definition.
