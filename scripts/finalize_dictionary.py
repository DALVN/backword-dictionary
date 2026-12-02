#!/usr/bin/env python3
"""Validate cleaned chunks and generate a matching dictionary index."""
import argparse, json
from pathlib import Path

p=argparse.ArgumentParser()
p.add_argument("--source",type=Path,required=True)
p.add_argument("--cleaned",type=Path,required=True)
p.add_argument("--test-files",type=int,default=0)
a=p.parse_args()
index=json.loads((a.source/"dictionary.json").read_text(encoding="utf-8"))
new={"version":index.get("version",1),"chunkSize":index.get("chunkSize",1000),"difficulties":{}}
for level,meta in index["difficulties"].items():
    files=[]; count=0
    for entry in meta["files"]:
        name=entry["file"]; path=a.cleaned/name
        if not path.exists():
            if a.test_files>0: continue
            raise SystemExit(f"Missing output chunk: {name}")
        rows=json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(rows,list): raise SystemExit(f"Not a JSON array: {name}")
        for row in rows:
            if not row.get("word") or len(row.get("senses",[]))!=1:
                raise SystemExit(f"Invalid entry in {name}: {row.get('word')}")
            sense=row["senses"][0]
            if not sense.get("definition"): raise SystemExit(f"Empty definition: {row['word']}")
        if rows:
            files.append({"file":name,"count":len(rows)})
            count+=len(rows)
    new["difficulties"][level]={"count":count,"files":files}
(a.cleaned/"dictionary.json").write_text(json.dumps(new,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
print("Cleaned chunks validated; index generated.")
