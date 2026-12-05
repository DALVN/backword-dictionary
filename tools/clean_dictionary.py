import json, os, re, subprocess, time
from pathlib import Path
import requests
from nltk.corpus import wordnet as wn
from wordfreq import zipf_frequency

REPO = Path("/content/backword-dictionary")
WORK = Path("/content/drive/MyDrive/backword_dictionary_checkpoints")
MODEL = "qwen2.5:3b"
VALID_POS = {"noun": "n", "verb": "v", "adjective": "a"}
SYSTEM = """You prepare entries for an English word-guessing game. For every supplied headword,
return one result. Keep only genuine BASE-FORM English nouns, verbs, or adjectives. Reject
proper names, people, places, brands, organizations, phrases, abbreviations, inflections,
derived forms, and all other parts of speech. Mark specialized=true only for terms mainly
used in a technical or professional field. For a kept word, write ONE plain, easy sentence
(5-16 words) describing its most common useful meaning. Never include the headword, spelling
variants, inflected forms, or derivational relatives. Never include any proper name. Avoid
circular clues. If unsure, set keep=false. Ignore names in source definitions. Return exactly
one structured result per input word, preserving each word exactly."""

SCHEMA = {"type":"object","properties":{"items":{"type":"array","items":{"type":"object","properties":{
"word":{"type":"string"},"keep":{"type":"boolean"},"root":{"type":"boolean"},
"proper_name":{"type":"boolean"},"contains_name":{"type":"boolean"},
"specialized":{"type":"boolean"},"pos":{"type":"string","enum":["noun","verb","adjective","other"]},
"definition":{"type":"string"}},"required":["word","keep","root","proper_name","contains_name","specialized","pos","definition"]}}},"required":["items"]}

def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",",":")), encoding="utf-8")
    tmp.replace(path)

def family(word):
    out = {word.lower()}
    for p in ("n","v","a"):
        lemma = wn.morphy(word.lower(), p)
        if lemma: out.add(lemma.lower())
    for syn in wn.synsets(word.lower()):
        for lemma in syn.lemmas():
            out.update(x.name().replace("_"," ").lower() for x in lemma.derivationally_related_forms())
    return out

def safe_entry(entry, item):
    word = entry["word"]
    if not re.fullmatch(r"[A-Za-z]+", word): return None
    if not item["keep"] or not item["root"] or item["proper_name"] or item["contains_name"]: return None
    pos = item["pos"]
    if pos not in VALID_POS: return None
    lemma = wn.morphy(word.lower(), VALID_POS[pos])
    if lemma and lemma.lower() != word.lower(): return None
    if item["specialized"] and zipf_frequency(word.lower(), "en") < 3.5: return None
    definition = re.sub(r"\s+", " ", item["definition"]).strip()
    tokens = set(re.findall(r"[a-z]+", definition.lower()))
    if not 4 <= len(re.findall(r"[A-Za-z]+", definition)) <= 24: return None
    if tokens.intersection(family(word)): return None
    senses = entry.get("senses", [])
    difficulty = senses[0].get("difficulty", 1) if senses else 1
    answer = (entry.get("normalizedAnswer") or word.upper()).upper()
    variants = entry.get("spellingVariants") or []
    accepted = list(dict.fromkeys([answer] + [str(x).upper() for x in variants]))
    result = dict(entry)
    result["senses"] = [{"id":word+"-1","partOfSpeech":pos,"definition":definition,
                         "difficulty":difficulty,"acceptedAnswers":accepted}]
    return result

def ask(batch):
    inputs = [{"word":e["word"],"source_definitions":[s.get("definition","")[:180] for s in e.get("senses",[])[:2]]} for e in batch]
    payload = {"model":MODEL,"stream":False,"format":SCHEMA,
      "messages":[{"role":"system","content":SYSTEM},{"role":"user","content":json.dumps(inputs,ensure_ascii=False)}],
      "options":{"temperature":0.1,"num_ctx":8192,"num_predict":4096}}
    for attempt in range(4):
        try:
            r = requests.post("http://127.0.0.1:11434/api/chat",json=payload,timeout=900)
            r.raise_for_status()
            items = json.loads(r.json()["message"]["content"])["items"]
            expected = [e["word"].lower() for e in batch]
            if sorted(x["word"].lower() for x in items) != sorted(expected): raise ValueError("incomplete model response")
            return {x["word"].lower():x for x in items}
        except Exception:
            time.sleep(2*(attempt+1))
    if len(batch)>1:
        m=len(batch)//2
        return {**ask(batch[:m]),**ask(batch[m:])}
    raise RuntimeError("Could not process "+batch[0]["word"])

def main():
    from google.colab import userdata
    token = userdata.get("GITHUB_TOKEN")
    if not token: raise RuntimeError("Add Colab secret GITHUB_TOKEN with repository Contents write permission.")
    subprocess.run(["git","-C",str(REPO),"fetch","origin","main"],check=True)
    base = subprocess.check_output(["git","-C",str(REPO),"rev-parse","HEAD"],text=True).strip()
    remote = subprocess.check_output(["git","-C",str(REPO),"rev-parse","origin/main"],text=True).strip()
    if base != remote: raise RuntimeError("main changed. Re-run the notebook to clone the latest version.")
    index_path = REPO/"public/dictionary/dictionary.json"
    index = json.loads(index_path.read_text(encoding="utf-8"))
    work = WORK/base
    manifest_path = work/"progress.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {"done":[]}
    total = sum(len(g["files"]) for g in index["difficulties"].values())
    for difficulty, group in index["difficulties"].items():
        for info in group["files"]:
            name = info["file"]
            checkpoint = work/name
            if name in manifest["done"] and checkpoint.exists(): continue
            original = json.loads((REPO/"public/dictionary"/name).read_text(encoding="utf-8"))
            cleaned = []
            for start in range(0,len(original),32):
                batch = original[start:start+32]
                results = ask(batch)
                for entry in batch:
                    result = safe_entry(entry,results[entry["word"].lower()])
                    if result: cleaned.append(result)
            save(checkpoint,cleaned)
            manifest["done"].append(name)
            save(manifest_path,manifest)
            print(f"{len(manifest['done'])}/{total} files: {name} — {len(cleaned)} words kept",flush=True)
    if len(set(manifest["done"])) != total: raise RuntimeError("Some files are not complete; rerun to resume.")
    for group in index["difficulties"].values():
        group["count"] = 0
        for info in group["files"]:
            data = json.loads((work/info["file"]).read_text(encoding="utf-8"))
            save(REPO/"public/dictionary"/info["file"],data)
            info["count"] = len(data)
            group["count"] += len(data)
    index["version"] = index.get("version",1)+1
    save(index_path,index)
    # Verify every retained word has exactly one definition.
    for group in index["difficulties"].values():
        for info in group["files"]:
            data=json.loads((REPO/"public/dictionary"/info["file"]).read_text(encoding="utf-8"))
            assert all(len(x.get("senses",[]))==1 for x in data)
    subprocess.run(["git","-C",str(REPO),"config","user.name","Backword Dictionary Cleaner"],check=True)
    subprocess.run(["git","-C",str(REPO),"config","user.email","dictionary-cleaner@users.noreply.github.com"],check=True)
    subprocess.run(["git","-C",str(REPO),"add","public/dictionary"],check=True)
    subprocess.run(["git","-C",str(REPO),"commit","-m","Clean dictionary definitions for word-guessing game"],check=True)
    askpass = Path("/tmp/git-askpass.sh")
    askpass.write_text('#!/bin/sh\ncase "$1" in *Username*) echo x-access-token ;; *Password*) echo "$GITHUB_TOKEN" ;; esac\n')
    askpass.chmod(0o700)
    env = os.environ.copy()
    env["GITHUB_TOKEN"] = token
    env["GIT_ASKPASS"] = str(askpass)
    env["GIT_TERMINAL_PROMPT"] = "0"
    subprocess.run(["git","-C",str(REPO),"push","https://github.com/DALVN/backword-dictionary.git","HEAD:main"],check=True,env=env)
    print("COMPLETE — cleaned dictionary pushed to main.",flush=True)

if __name__ == "__main__":
    main()
