"""Install the published processor's unmodified Java libraries in a private local cache."""
import hashlib
import json
from pathlib import Path
import subprocess
import tarfile
import shutil

BASE=Path(__file__).resolve().parents[1]/"work"/"processor"
REPO="solace/pubsubplus-processor-message-transformer"
PIN="5148a94b8d36eed4d1caa8e6a38a6a0f985d4b780550d83d81738aee72180895"
REG=f"https://registry-1.docker.io/v2/{REPO}"
def fetch(url, headers=()):
    return subprocess.check_output(["curl","-fsSL","--retry","3",*headers,url])
def cached(file, url, digest, auth):
    if not file.exists() or hashlib.sha256(file.read_bytes()).hexdigest()!=digest:
        data=fetch(url,auth)
        if hashlib.sha256(data).hexdigest()!=digest: raise RuntimeError(f"Unexpected digest for {file}")
        file.write_bytes(data)
    return file
def main():
    BASE.mkdir(parents=True,exist_ok=True)
    if (BASE/"pinned").exists() and (BASE/"pinned").read_text()==PIN and (BASE/"app"/"libs").exists(): return
    token=json.loads(fetch(f"https://auth.docker.io/token?service=registry.docker.io&scope=repository:{REPO}:pull"))["token"]
    auth=["-H",f"Authorization: Bearer {token}","-H","Accept: application/vnd.docker.distribution.manifest.v2+json, application/vnd.oci.image.manifest.v1+json"]
    mf=json.loads(cached(BASE/"manifest.json",f"{REG}/manifests/sha256:{PIN}",PIN,auth).read_bytes())
    for i,layer in enumerate(mf["layers"][7:],7):
        digest=layer["digest"]
        file=cached(BASE/f"layer{i}.tgz",f"{REG}/blobs/{digest}",digest.split(":")[1],auth)
        with tarfile.open(file) as archive:
            for part in archive:
                if not part.isfile() or not part.name.startswith("app/") or ".." in Path(part.name).parts: continue
                dest=BASE/part.name
                dest.parent.mkdir(parents=True,exist_ok=True)
                with archive.extractfile(part) as src, dest.open("wb") as out: shutil.copyfileobj(src,out)
    (BASE/"pinned").write_text(PIN)
if __name__=="__main__": main()
