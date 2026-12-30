"""Publish only the four synthetic fixtures per case and audited aggregate measurements."""
import csv
import json
from corpus import EXAMPLES, CASES, BASE

def make_data(folder):
    data={"examples":{},"csv":(EXAMPLES/"source"/"sensors.csv").read_text().splitlines()}
    for case in CASES:
        root=EXAMPLES/case
        example={"plan":json.loads((root/"plan.json").read_text())}
        for kind in ("input","output"):
            example[kind]=[json.loads(s) for s in (root/f"{kind}.jsonl").read_text().splitlines()]
        data["examples"][case]=example
    for name in ("engine","broker"):
        src=folder/(name+"-summary.csv")
        with src.open() as stream:
            data[name]=[{k:v if k in ["engine","case"] or not v else float(v)
                for k,v in row.items()} for row in csv.DictReader(stream)]
    return "const DATA = "+json.dumps(data,ensure_ascii=False,separators=(",",":"))+";\n"

if __name__=="__main__":
    (BASE/"docs/data.js").write_text(make_data(BASE/"results"))
