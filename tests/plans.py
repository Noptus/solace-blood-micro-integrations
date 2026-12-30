"""Static checks for the ordered, trusted plans shipped with the demonstrations."""
import json
from pathlib import Path
import re
import unittest

EXAMPLES=Path(__file__).resolve().parents[1]/"examples"
FIELD=r"[A-Za-z_][A-Za-z0-9_]*"
SOURCE=rf"(?:headers|payload)(?:\.(?:{FIELD}|[0-9]+))+"

class Examples(unittest.TestCase):
    def test_plans(self):
        for case in ["salesforce","order","source","target"]:
            rules=json.loads((EXAMPLES/case/"plan.json").read_text())
            self.assertEqual((rules[0]["op"],rules[0]["target"]),("topic","topic"))
            self.assertTrue(rules[0]["source"].startswith("mi/"))
            for segment in rules[0]["source"].split("/"):
                pattern=rf"@{SOURCE}" if segment.startswith("@") else r"[A-Za-z0-9_-]+"
                self.assertIsNotNone(re.fullmatch(pattern,segment))
            seen=set()
            previous=()
            closed=set()
            for row in rules[1:]:
                self.assertIn(row["op"],["copy","trim","count","sum","pluck"])
                self.assertIsNotNone(re.fullmatch(SOURCE,row["source"]))
                self.assertIsNotNone(re.fullmatch(rf"headers\.{FIELD}|payload(?:\.{FIELD})+",row["target"]))
                self.assertIsNotNone(re.fullmatch(FIELD if row["op"] in ("pluck","sum") else "",row["arg"]))
                target=tuple(row["target"].split("."))
                self.assertFalse(any(target[:len(k)]==k or k[:len(target)]==target for k in seen))
                seen.add(target)
                for n in range(1,len(previous)):
                    if target[:n]!=previous[:n]: closed.add(previous[:n])
                self.assertFalse(any(target[:n] in closed for n in range(1,len(target))))
                previous=target

    def test_outputs(self):
        for folder in (path for path in EXAMPLES.iterdir() if path.is_dir() and not path.name.startswith(".")):
            out=(folder/"output.jsonl").read_text().splitlines()
            self.assertEqual(len(out),4)
            self.assertGreater(len({json.loads(s)["topic"] for s in out}),1)
            for s in out:
                obj=json.loads(s)
                self.assertRegex(obj["topic"],r"^mi(?:/[A-Za-z0-9_-]+)+$")
                self.assertTrue(all(isinstance(v,str) for v in obj["headers"].values()))
                self.assertIsInstance(obj["payload"],dict)

if __name__=="__main__":
    unittest.main()
