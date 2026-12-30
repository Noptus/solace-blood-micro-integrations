"""Fetch and verify the Solace C SDK. All vendor files stay under work/."""
import hashlib
from pathlib import Path
import subprocess
import tarfile

DEST = Path(__file__).resolve().parents[1]/"work"/"csdk"
NAME = "solclient_Darwin-universal2_opt_10.0.0"
URL = "https://products.solace.com/download/C_API_OSX"
SHA = "0b427c2821feeacf4ebd5bc3f73516ae120dce5c89e044f30f79f2ebedc212c3"

def main():
    DEST.mkdir(parents=True,exist_ok=True)
    package = DEST/"sdk.pkg"
    if not package.exists():
        subprocess.run(["curl","-fsSL","--retry","3",URL,"-o",str(package)], check=True)
    if hashlib.sha256(package.read_bytes()).hexdigest()!=SHA:
        raise SystemExit(f"SDK version mismatch. Place the original {NAME}.tar.gz in {package} to reproduce this build.")
    root=DEST/"expanded"/NAME
    with tarfile.open(package,"r:gz") as archive:
        for obj in archive:
            parts=Path(obj.name).parts
            if len(parts)<3 or parts[0]!=NAME or ".." in parts or not obj.isfile():
                continue
            if parts[1]!="include" and "/".join(parts[1:]) not in (
                    "lib/libsolclient.a.10.0.0","lib/libssl.a","lib/libcrypto.a","lib/licenses.txt"):
                continue
            target=root.joinpath(*parts[1:])
            target.parent.mkdir(parents=True,exist_ok=True)
            with archive.extractfile(obj) as src:
                data=src.read()
            if not target.is_file() or target.read_bytes()!=data:
                target.write_bytes(data)
    print(root)

if __name__=="__main__":
    main()
