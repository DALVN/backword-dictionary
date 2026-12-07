# Backword Dictionary

Dictionary data for the Backword game.

## Clean the dictionary for the definition-guessing game

A Google Colab notebook is available to create a filtered copy of the dictionary:

[**Open the dictionary cleaner in Google Colab**](https://colab.research.google.com/github/DALVN/backword-dictionary/blob/main/notebooks/backword_dictionary_cleaner.ipynb)

1. In Colab, select **Runtime → Change runtime type → T4 GPU**.
2. Click **Run all**.
3. When prompted, enter a GitHub Personal Access Token with **Contents: Read and write** access to this repository.

The notebook uses Python libraries for deterministic filtering and Ollama (qwen2.5:3b-instruct) only for selected ambiguous specialist-term checks. It writes its results to public/dictionary-clean/ and pushes them to main. The original files in public/dictionary/ are preserved.

The output includes dictionary.json (the cleaned chunk index) and filter-report.json (processing counts and method notes).
