#!/usr/bin/env python3
"""Rewrite/filter dictionary chunks using a local Ollama model."""
import argparse, json, re, time
from pathlib import Path
import requests
from wordfreq import zipf_frequency

TOKENS = re.compile(r"[A-Za-z]+(?:['-][A-Za-z]+)*")

def forms(word):
    w=word.lower()
    out={w,w+"s",w+"es",w+"ed",w+"ing",w+"er",w+"est"}
    if w.endswith("y"): out.update({w[:-1]+"ies",w[:-1]+"ied"})
    if w.endswith("e"): out.update({w[:-1]+"ing",w[:-1]+"ed",w[:-1]+"er"})
    return out

def decide(session,args,batch):
    rows=[]
    for e in batch:
        rows.append({"word":e.get("word",""),
          "zipf":round(zipf_frequency(str(e.get("word","")),"en"),2),
          "senses":[{"index":i,"pos":s.get("partOfSpeech",""),"definition":s.get("definition","")}
                    for i,s in enumerate(e.get("senses",[]))]})
    prompt="""You edit an English learner dictionary. For each input word select at most one supplied sense and rewrite it as one concise, clear, standalone definition in plain English. Do not invent facts. Never use the headword, its inflections, derivations or spelling variants in the definition. Reject circular definitions, grammatical-form hints (such as 'past tense of'), proper names (people, places, brands, organizations, titles), senses containing/identifying proper names, acronyms, and entries without a reliable ordinary meaning. Reject specialized/technical senses only when Zipf is below 3.5; do not reject ordinary words just because frequency is low. Keep part of speech. Return JSON only in this schema: {"results":[{"word":"exact","keep":true,"index":0,"definition":"...","proper_name":false,"specialized":false}]}. Use keep=false for rejected entries.
INPUT:
"""+json.dumps(rows,ensure_ascii=False)
    r=session.post(args.url.rstrip("/")+"/api/generate",
      json={"model":args.model,"prompt":prompt,"stream":False,"format":"json","options":{"temperature":0.1}},
      timeout=args.timeout)
    r.raise_for_status()
    return {str(x.get("word","")).lower():x for x in json.loads(r.json()["response"]).get("results",[])}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--input-dir",type=Path,default=Path("public/dictionary"))
    p.add_argument("--output-dir",type=Path,default=Path("public/dictionary-cleaned"))
    p.add_argument("--model",default="qwen2.5:7b")
    p.add_argument("--url",default="http://localhost:11434")
    p.add_argument("--batch-size",type=int,default=8)
    p.add_argument("--timeout",type=int,default=300)
    p.add_argument("--retries",type=int,default=3)
    p.add_argument("--limit-files",type=int,default=0)
    a=p.parse_args()
    files=sorted(a.input_dir.glob("d[123]-*.json"))
    if a.limit_files: files=files[:a.limit_files]
    if not files: raise SystemExit("No dictionary chunks found")
    session=requests.Session(); total=kept=0
    for fi,path in enumerate(files,1):
        entries=json.loads(path.read_text(encoding="utf-8")); output=[]
        for start in range(0,len(entries),a.batch_size):
            batch=entries[start:start+a.batch_size]
            for attempt in range(a.retries+1):
                try: decisions=decide(session,a,batch); break
                except Exception:
                    if attempt==a.retries: raise
                    time.sleep(min(60,2**attempt))
            for e in batch:
                word=str(e.get("word","")); d=decisions.get(word.lower(),{})
                if not d.get("keep") or d.get("proper_name"): continue
                if d.get("specialized") and zipf_frequency(word,"en")<3.5: continue
                definition=str(d.get("definition","")).strip()
                tokens={t.lower() for t in TOKENS.findall(definition)}
                if len(definition)<8 or len(definition)>350 or tokens & forms(word): continue
                senses=e.get("senses",[])
                try: idx=int(d["index"])
                except (KeyError,TypeError,ValueError): continue
                if not 0<=idx<len(senses): continue
                item=dict(e); sense=dict(senses[idx]); sense["definition"]=definition
                item["senses"]=[sense]; output.append(item)
        dest=a.output_dir/path.name; dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_text(json.dumps(output,ensure_ascii=False,separators=(",",":")),encoding="utf-8")
        total+=len(entries); kept+=len(output)
        print(f"[{fi}/{len(files)}] {path.name}: {len(output)}/{len(entries)} kept",flush=True)
    print(f"Retained {kept:,} of {total:,} entries")

if __name__=="__main__": main()
