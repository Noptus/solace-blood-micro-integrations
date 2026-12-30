"""Single-process, single-worker benchmark driver. Run from the project root after sourcing scripts/env.sh."""
import argparse, csv, gzip, hashlib, json, math, os, platform, re, statistics, subprocess, time
from pathlib import Path
from corpus import COUNTS, DATA, BASE, main as corpus

RESULTS = BASE/"results"
ENGINES = ["solace", "blood", "rust", "jackson"]
JAVA = ["java","-Xms64m","-Xmx512m","-Duser.language=en","-Duser.country=US"]
def cmd(engine, case):
    start={"solace": JAVA+["Transform"], "jackson": JAVA+["-Ddirect=true","Transform"],
           "blood":["work/bin/transform"], "rust":["work/target/release/mi-transform"]}[engine]
    return start+[str(DATA/f"{case}.json")]

def write_csv(name, rows):
    with (RESULTS/name).open("w",newline="") as stream:
        writer=csv.DictWriter(stream,fieldnames=rows[0].keys(),lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

def pct(seq, p):
    return sorted(seq)[math.ceil(len(seq)*p/100)-1]

def run(cmdline):
    return subprocess.check_output(cmdline,stderr=subprocess.STDOUT,text=True).strip()

def verify():
    corpus()
    details=[]
    for case, count in COUNTS.items():
        data=(DATA/f"{case}.jsonl").read_bytes()
        expected=(DATA/f"{case}.expected").read_bytes()
        for engine in ENGINES:
            out=subprocess.run(cmd(engine,case),input=data,capture_output=True,timeout=100)
            if out.returncode: raise RuntimeError(f"{engine}/{case}: {out.stderr[:1500]}")
            if out.stdout!=expected:
                for i,(a,b) in enumerate(zip(out.stdout.splitlines(),expected.splitlines(),strict=True)):
                    if a!=b: raise ValueError(f"{case}/{engine} mismatch #{i}: {a[:550]} vs {b[:550]}")
                raise ValueError(f"{case}/{engine} end-of-stream mismatch")
            assert out.stdout.count(b"\n")==count
            details.append(dict(case=case,engine=engine,records=count,input_bytes_mean=round(len(data)/count-1,2),
               output_bytes_mean=round(len(expected)/count-1,2),sha256=hashlib.sha256(out.stdout).hexdigest(),
               input_sha256=hashlib.sha256(data).hexdigest(),plan_sha256=hashlib.sha256((DATA/f"{case}.json").read_bytes()).hexdigest()))
            print("PASS", case,engine,count,flush=True)
    write_csv("validation.csv",details)

def startup(engine,case):
    # Start to first correct response. Keep stdin open until after the first result.
    first=(DATA/f"{case}.jsonl").read_bytes().splitlines(keepends=True)[0]
    expected=(DATA/f"{case}.expected").read_bytes().splitlines(keepends=True)[0]
    args=cmd(engine,case)
    start=time.perf_counter_ns()
    with subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.PIPE) as p:
        p.stdin.write(first)
        p.stdin.flush()
        out=p.stdout.readline()
        elapsed=time.perf_counter_ns()-start
        p.stdin.close()
        if p.wait(timeout=15)!=0 or out!=expected: raise ValueError((engine,"startup"))
    return round(elapsed/1e6,4)

def order(i):
    # Balanced Latin square. Each engine occupies every position once in 4 forks.
    return [ENGINES[(i+k)%4] for k in (0,1,3,2)]

def benchmark(opts):
    meta=dict(machine=platform.machine(),macos=platform.mac_ver()[0],chip=run(["sysctl","-n","machdep.cpu.brand_string"]),
        memory=run(["sysctl","-n","hw.memsize"]), blood=run(["blood","--version"]),rust=run(["rustc","-V"]),
        java=run(["java","-version"]),java_flags=JAVA[1:],python=platform.python_version(),
        processor="3.3.0", framework="4.4.1", manifest=(BASE/"work/processor/pinned").read_text(),
        started_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime()), params=vars(opts),
        executables={p:dict(size=Path(p).stat().st_size,sha256=hashlib.sha256(Path(p).read_bytes()).hexdigest()) for p in ["work/bin/transform","work/target/release/mi-transform","work/classes/Transform.class"]})
    (RESULTS/"environment.json").write_text(json.dumps(meta,indent=2)+"\n")
    observations=[]
    cases=list(COUNTS)
    with gzip.open(RESULTS/"samples.ndjson.gz","wt") as raw:
        for i in range(opts.forks):
            for j,case in enumerate(cases[i%4:]+cases[:i%4]):
                for engine in order(i+2*j):
                    start_ms = startup(engine,case) if case=="order" else ""
                    args=["/usr/bin/time","-l"]+cmd(engine,case)+[str(DATA/f"{case}.jsonl"),
                          str(opts.warm),str(opts.ms),str(opts.samples)]
                    r=subprocess.run(args,capture_output=True,text=True,timeout=130)
                    if r.returncode: raise RuntimeError(r.stderr)
                    result=json.loads(r.stdout)
                    samples=result["times"]
                    assert result["n"]>=64 and result["ns"]>=opts.ms*1000000 and result["check"]>0
                    assert len(samples)==opts.samples and min(samples)>0
                    rss=int(re.search(r'(\d+)\s+maximum resident set size',r.stderr)[1])
                    label=dict(fork=i+1,case=case,engine=engine)
                    raw.write(json.dumps({**label,**result,"max_rss":rss,"startup_ms":start_ms})+"\n")
                    row=dict(**label, messages=result["n"], ns=result["ns"],warm_messages=result["warm"],
                        msg_s=round(result["n"]*1e9/result["ns"],2),p50_us=pct(samples,50)/1000,
                        p95_us=pct(samples,95)/1000,p99_us=pct(samples,99)/1000,peak_rss_mib=round(rss/(1024**2),3),
                        startup_ms=start_ms)
                    print(i+1,case,engine,row["msg_s"],row["p99_us"],row["peak_rss_mib"],start_ms,flush=True)
                    observations.append(row)
                    write_csv("engine.csv",observations)
    summary=[]
    for case in cases:
        for engine in ENGINES:
            group=[r for r in observations if r["engine"]==engine and r["case"]==case]
            vals={k:round(statistics.median(r[k] for r in group),4) if group[0][k]!="" else ""
                  for k in ("msg_s","p50_us","p95_us","p99_us","peak_rss_mib","startup_ms")}
            summary.append(dict(case=case,engine=engine,**vals,low=min(r["msg_s"] for r in group),
                                high=max(r["msg_s"] for r in group)))
    write_csv("engine-summary.csv",summary)

if __name__=="__main__":
    os.chdir(BASE)
    parser=argparse.ArgumentParser()
    parser.add_argument("--verify-only",action="store_true")
    parser.add_argument("--forks",type=int,default=4)
    parser.add_argument("--warm",type=int,default=2500)
    parser.add_argument("--ms",type=int,default=1500)
    parser.add_argument("--samples",type=int,default=4096)
    parser.add_argument("--out",default="results")
    opts=parser.parse_args()
    RESULTS=Path(opts.out)
    RESULTS.mkdir(exist_ok=True,parents=True)
    verify()
    if not opts.verify_only: benchmark(opts)
