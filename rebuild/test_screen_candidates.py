#!/usr/bin/env python3
"""Regression tests for the candidate-screening regexes and CSV contract."""
import csv
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT = Path(__file__).with_name("screen_candidates.py")

def main():
    cases = [
        {"word":"apple","part_of_speech":"n","zipf_frequency":"4.2","suggested_difficulty":"2","definitions":"edible fruit produced by a tree","review_notes":""},
        {"word":"bridge","part_of_speech":"n","zipf_frequency":"4.1","suggested_difficulty":"2","definitions":"a structure built to cross a river or road","review_notes":""},
        {"word":"capital","part_of_speech":"n","zipf_frequency":"4.0","suggested_difficulty":"2","definitions":"the capital of a country where its government is based","review_notes":""},
        {"word":"particle","part_of_speech":"n","zipf_frequency":"4.0","suggested_difficulty":"2","definitions":"a molecule made of two or more atoms","review_notes":""},
        {"word":"nickname","part_of_speech":"n","zipf_frequency":"4.0","suggested_difficulty":"2","definitions":"a surname passed down through a family line","review_notes":""},
        {"word":"harbor","part_of_speech":"n","zipf_frequency":"4.0","suggested_difficulty":"2","definitions":"a sheltered place where ships can anchor safely","review_notes":""},
        {"word":"bank","part_of_speech":"n","zipf_frequency":"4.5","suggested_difficulty":"1","definitions":"a financial institution that accepts deposits and lends money || the land alongside a river","review_notes":""},
    ]
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp); source=root/"input.csv"; output=root/"screened.csv"
        with source.open("w",newline="",encoding="utf-8") as f:
            writer=csv.DictWriter(f,fieldnames=list(cases[0]));writer.writeheader();writer.writerows(cases)
        subprocess.run([sys.executable,str(SCRIPT),str(source),"--output",str(output)],check=True,capture_output=True,text=True)
        with output.open(newline="",encoding="utf-8") as f:
            passed=list(csv.DictReader(f))
        with (root/"screened-rejections.csv").open(newline="",encoding="utf-8") as f:
            rejected=list(csv.DictReader(f))
        accepted={r["word"] for r in passed}
        rejected_words={r["word"] for r in rejected}
        assert {"apple","bridge","harbor","bank"} <= accepted, accepted
        assert {"capital","particle","nickname"} <= rejected_words, rejected_words
        assert all(r["screen_status"]=="PASS_TO_EDITOR" for r in passed)
        bank=next(r for r in passed if r["word"]=="bank")
        assert bank["source_first_definition"].startswith("a financial institution"), bank["source_first_definition"]
        assert bank["sense_order_status"] == "SOURCE_ORDER_UNVERIFIED_NOT_A_DEFAULT_GAME_SENSE"
        assert int(bank["retained_sense_count"]) == 2
    print("Screening regression tests passed.")

if __name__=="__main__": main()
