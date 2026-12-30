const fs = require("node:fs");
const assert = require("node:assert/strict");
const transform = require("../docs/runtime.js");
const lines = path => fs.readFileSync(path,"utf8").trimEnd().split("\n");

async function main() {
  const mod = await WebAssembly.compile(fs.readFileSync("docs/transform.wasm"));
  for (const name of ["salesforce","order","source","target"]) {
    const plan = JSON.parse(fs.readFileSync("work/data/"+name+".json"));
    const expected = lines("work/data/"+name+".expected");
    const rows = lines("work/data/"+name+".jsonl");
    for (const [i,row] of rows.entries()) {
      const out = await transform(mod,plan,JSON.parse(row));
      assert.equal(out,expected[i]);
    }
    await assert.rejects(transform(mod,plan,{}));
    console.log("WASM PASS",name,rows.length);
  }
}
main().catch(e=>{console.error(e);process.exitCode=1;});
