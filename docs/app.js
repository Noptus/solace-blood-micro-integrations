"use strict";

const byId = id => document.getElementById(id);
const fmt = n => Math.round(n).toLocaleString("en-US");
const pretty = v => JSON.stringify(v,null,2);
const repo = "https://github.com/Noptus/solace-blood-micro-integrations";
const workloads = {
  salesforce: {
    description:"Turn a decoded Salesforce Account change into a routed event. Keep every record ID and map the replay and transaction identifiers.",
    hint:"Change the tenant or changeType.",
    examples:["Grouped update","Account create","Two fields","Three fields"],
    title:"Salesforce account changes"
  },
  order: {
    description:"Route by tenant, country and order ID. Trim the buyer’s name, collect SKUs and add up the quantities across order lines.",
    hint:"Change a quantity or shipTo.country.",
    examples:["4 lines","1 line","12 lines","32 lines"],
    title:"Order transformation"
  },
  source: {
    description:"Start with a device sample grouped from CSV rows. Route by site, device and first channel, and preserve the complete readings.",
    hint:"Change the site or first measurement.",
    examples:["3 readings","2 readings","1 reading","Another site"],
    title:"Sensor ingestion"
  },
  target: {
    description:"Map the order MI’s output to a Salesforce-style custom object. The local adapter previews a PATCH and tests replay handling in SQLite.",
    hint:"Change the order ID or first SKU.",
    examples:["Order 100001","Order 100002","Order 100003","Order 100004"],
    title:"CRM upsert preparation"
  }
};

let scenario = "salesforce", wasm, mapped, revision=0;
const editor = byId("event");
const sample = byId("example");
const run = byId("run");

function choose(buttons,key,active) {
  for (const button of document.querySelectorAll(buttons))
    button.setAttribute("aria-pressed",button.dataset[key]===active?"true":"false");
}

function highlight(el,obj) {
  const pattern = /"(?:\\.|[^"\\])*"(?=:)?|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|true|false|null/g;
  const text = pretty(obj);
  const frag = document.createDocumentFragment();
  let end=0;
  for (const token of text.matchAll(pattern)) {
    frag.append(text.slice(end,token.index));
    const span = document.createElement("span");
    span.textContent = token[0];
    end = token.index+token[0].length;
    span.className = text[end]===":"?"key":token[0][0]==='"'?"str":/[-\d]/.test(token[0][0])?"num":"bool";
    frag.append(span);
  }
  frag.append(text.slice(end));
  el.className="";
  el.replaceChildren(frag);
  el.scrollTop=0;
  el.scrollLeft=0;
}

let fromOrder;
function extra(obj) {
  const panel=byId("adapter-detail");
  const button=byId("chain");
  panel.hidden=true;
  button.hidden=true;
  if (!obj) return;
  if (scenario==="order") {
    button.hidden=!wasm;
    return;
  }
  panel.hidden=false;
  const title=byId("extra-title"), note=byId("extra-note"), raw=byId("extra-value");
  if (scenario==="target") {
    title.textContent="Preview the Salesforce upsert";
    note.textContent="Relative to a versioned REST API root. The custom object and field names are illustrative. No request is sent.";
    raw.textContent="PATCH /sobjects/Order_Summary__c/Order_Id__c/"+encodeURIComponent(obj.headers.externalId)+"\n\n"+pretty(obj.payload);
  } else if (scenario==="source") {
    title.textContent="Inspect the source CSV";
    note.textContent="The Python source adapter groups adjacent rows with a shared trace ID. These rows created the selected sample before you edited it.";
    const trace=DATA.examples.source.input[Number(sample.value)].headers.traceId;
    raw.textContent=DATA.csv.filter((line,i)=>!i || line.startsWith(trace+",")).join("\n");
  } else {
    title.textContent="Inspect the change event metadata";
    note.textContent="The fixture models a decoded Account change. The replay ID travels in a header. Grouped changes keep all affected IDs in one event.";
    raw.textContent=pretty({replayId:obj.headers.replayId,transaction:obj.headers.transaction,recordIds:obj.payload.account.ids,changedFields:obj.payload.fields});
  }
}

byId("chain").onclick=()=>{
  if (!mapped || scenario!=="order") return;
  fromOrder={headers:mapped.headers,payload:mapped.payload};
  loadCase("target",true);
  byId("lab").scrollIntoView();
};

function display(obj,check) {
  mapped=obj;
  extra(obj);
  byId("check").textContent=check;
  byId("topic").textContent=obj.topic;
  byId("copy-output").disabled=false;
  highlight(byId("result"),{headers:obj.headers,payload:obj.payload});
}

function clearResult(label,message) {
  mapped=null;
  extra(null);
  byId("copy-output").disabled=true;
  byId("check").textContent=label;
  byId("topic").textContent="—";
  byId("result").className=message?"error":"";
  byId("result").textContent=message;
}

async function execute() {
  const ticket=++revision;
  const fixture=DATA.examples[scenario];
  const index=Number(sample.value);
  const expected=fixture.output[index];
  if (!wasm) { display(expected,"Saved example"); return; }
  try {
    const text=editor.value;
    if(text.length>64000) throw new Error("Please use a JSON event under 64,000 characters.");
    const event=JSON.parse(text);
    for(const segment of fixture.plan[0].source.split("/")) {
      if(!segment.startsWith("@")) continue;
      const token=segment.slice(1).split(".").reduce((v,k)=>v?.[k],event);
      if(typeof token!=="string" || !/^[a-zA-Z0-9_-]+$/.test(token))
        throw new Error("Topic fields must be nonempty strings with letters, digits, underscores or hyphens. Check "+segment.slice(1)+".");
    }
    const result = JSON.parse(await transform(wasm,fixture.plan,event));
    if(ticket!==revision) return;
    if(result.topic.length>250) throw new Error("Use a topic under 251 characters.");
    const exact=index>=0 && pretty(event)===pretty(fixture.input[index]);
    if(exact && pretty(result)!==pretty(expected)) throw new Error("The runtime output differs from the checked fixture.");
    display(result,exact?"✓ Fixture matched":"✓ Ran locally");
  } catch(e) {
    if(ticket===revision) clearResult("Check input",e instanceof SyntaxError ? "Invalid JSON. Check commas, quotes and brackets." : e.message);
  }
}

function loadSample(){
  editor.value=pretty(sample.value==="-1" ? fromOrder : DATA.examples[scenario].input[Number(sample.value)]);
  editor.scrollTop=editor.scrollLeft=0;
  execute();
}

function loadCase(key,chain=false) {
  byId("adapter-detail").open=false;
  scenario=key;
  choose("[data-case]","case",key);
  const item=workloads[key];
  sample.replaceChildren(...item.examples.map((s,i)=>new Option(s,String(i))));
  if (chain) sample.add(new Option("From order MI","-1"));
  sample.value=chain?"-1":"0";
  byId("description").textContent=item.description;
  byId("hint").textContent=item.hint;
  byId("rules").href=repo+"/blob/main/examples/"+key+"/plan.json";
  loadSample();
}

document.querySelectorAll("[data-case]").forEach(b=>b.onclick=()=>loadCase(b.dataset.case));
sample.onchange=loadSample;
byId("reset").onclick=loadSample;
run.onclick=execute;
editor.oninput=()=>{
  revision++;
  clearResult("Edited","Run Blood to see the new output.");
  byId("result").className="";
};
editor.onkeydown=e=>{
  if(e.key==="Enter" && (e.ctrlKey || e.metaKey)) {e.preventDefault(); execute();}
};
byId("copy-output").onclick=async()=>{
  if (!mapped) return;
  const saved=byId("check").textContent, ticket=revision;
  try {
    await navigator.clipboard.writeText(pretty(mapped));
    byId("check").textContent="Copied";
  } catch {
    byId("check").textContent="Copy unavailable";
  }
  setTimeout(()=>{if(ticket===revision) byId("check").textContent=saved;},1500);
};

async function initialize() {
  editor.readOnly=true;
  const key=new URLSearchParams(location.search).get("mi");
  loadCase(Object.hasOwn(workloads,key)?key:scenario);
  try {
    const response=await fetch("transform.wasm");
    if(!response.ok) throw new Error();
    wasm=await WebAssembly.compile(await response.arrayBuffer());
    byId("status").textContent="Blood 0.0.28 · WebAssembly";
    editor.readOnly=false;
    run.disabled=false;
    await execute();
  } catch {
    byId("status").textContent="WebAssembly unavailable · Saved outputs only";
    byId("status").classList.add("fallback");
    run.textContent="Offline";
  }
}

let mode="32", series="broker";
const labels={blood:"Blood",solace:"Solace Java",jackson:"Java · Jackson",rust:"Rust"};
const workload=byId("workload");
const rowsFor=(name,kind,run)=>DATA[kind==="engine"?"engine":run]
  .filter(row=>row.case===name && (kind==="engine"||row.batch===Number(kind)))
  .sort((a,b)=>b.msg_s-a.msg_s);
function stat(rows,key) {return rows.find(r=>r.engine===key);}
function table() {
  const key=workload.value;
  const engine=mode==="engine";
  choose("[data-mode]","mode",mode);
  choose("[data-series]","series",series);
  const rows=rowsFor(key,mode,series);
  const time=(row,q)=>engine?row[q+"_us"].toFixed(2)+" µs":row[q+"_ms"].toFixed(2)+" ms";
  byId("broker-controls").hidden=byId("comparison").hidden=engine;
  byId("run-label").textContent=series==="broker"?"Solace C API 10.0.0 · Two sessions":"Archived JCSMP run · One session";
  byId("last-col").textContent=engine?"Peak RSS":"Throughput range";
  byId("band").textContent=workloads[key].title+" · "+(engine?"one worker":"batch of "+mode);
  byId("sample-count").textContent=engine?"4 runs · 4,096 timed calls per run":"4 runs · "+(mode==="1"?"256":"1,024")+" messages per run";
  const bars=byId("bars");
  bars.replaceChildren();
  for(const row of rows) {
    const tr=document.createElement("tr");
    tr.className=row.engine;
    const add=v=>{const cell=tr.insertCell();cell.textContent=v;return cell;};
    add(labels[row.engine]);
    const cell=add("");
    const meter=document.createElement("div"), track=document.createElement("div"), bar=document.createElement("div");
    meter.className="meter"; track.className="track"; bar.className="bar";
    bar.style.width=(100*row.msg_s/rows[0].msg_s)+"%";
    track.append(bar);
    meter.append(track,fmt(row.msg_s));
    cell.append(meter);
    add(time(row,"p50"));
    add(time(row,"p99"));
    add(engine ? row.peak_rss_mib.toFixed(1)+" MiB" : fmt(row.low)+"–"+fmt(row.high));
    bars.append(tr);
  }
  const b=stat(rows,"blood"), s=stat(rows,"solace");
  const ratio=b.msg_s/s.msg_s;
  const runName=engine?"Transform only":series==="broker"?"Native C API":"Earlier Java bridge";
  byId("observations").textContent=runName+" · Blood reached "+ratio.toFixed(2)+"× the Solace Java worker’s median throughput. "+
    "Blood ranged from "+fmt(b.low)+" to "+fmt(b.high)+" messages/s.";
  if (!engine) {
    const now=stat(rowsFor(key,mode,"broker"),"blood");
    const old=stat(rowsFor(key,mode,"jcsmp"),"blood");
    byId("rate-native").textContent=fmt(now.msg_s)+" msg/s";
    byId("rate-old").textContent=fmt(old.msg_s)+" msg/s";
    byId("finding").textContent=(now.low<=old.high && old.low<=now.high?"The observed ranges overlap. ":"")+
      "The sessions, timing and VM run also changed. This comparison cannot isolate the cost of the old bridge.";
  }
  byId("method-note").textContent=engine?
    "Earlier transform-only run. p50 and p99 measure a single call. Peak RSS includes the runtime. WebAssembly, transport and file I/O are excluded.":
    series==="broker"?
    "Timed from input preparation to receipt by the observer, including both persistent deliveries. The VM reported storage writes of 10.8 MB/s against its 20 MB/s recommendation. Results include I/O and scheduling delays.":
    "Earlier run with a shared JCSMP client and a worker subprocess. The Java harness sent the entire batch, relayed it over pipes and then drained the outputs.";
}
byId("counts").textContent=fmt(DATA.totals.messages)+" timed events · "+fmt(DATA.totals.confirmations)+" publish confirmations";
document.querySelectorAll("[data-mode]").forEach(b=>b.onclick=()=>{mode=b.dataset.mode;table();});
document.querySelectorAll("[data-series]").forEach(b=>b.onclick=()=>{series=b.dataset.series;table();});
workload.onchange=table;
initialize();
table();
