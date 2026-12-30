"""Build a downloadable, self-contained version of the playground from the Pages assets."""
import zipfile
import base64, html
import re
from pathlib import Path
src=Path("docs")
def txt(name):
    return (src/name).read_text()
def base(name):
    return base64.b64encode((src/name).read_bytes()).decode('ascii')

page=txt("index.html")
for name in ["flow.svg","mark.svg"]:
    page=page.replace('"'+name+'"','"data:image/svg+xml;base64,'+base(name)+'"')
page=page.replace('<link rel="stylesheet" href="styles.css">','<style>'+txt("styles.css")+'</style>')
page=re.sub(r'  <script defer.*?</script>\n','',page)
code=txt("app.js").replace('const response=await fetch("transform.wasm");','const response=new Response(Uint8Array.from(atob("'+base("transform.wasm")+'"),c=>c.charCodeAt(0)));')
scripts=[txt("data.js"),txt("runtime.js"),code]
assert all('</script>' not in data for data in scripts)
page=page.replace('<a href="third-party/THIRD-PARTY-NOTICES.md">Notices</a>','<a href="#notices">Notices</a>')
licenses="\n\n".join(txt("third-party/"+name) for name in ["LICENSE","UNICODE-LICENSE.txt","THIRD-PARTY-NOTICES.md"])
notice='<details id="notices" class="wrap"><summary>Blood and third-party notices</summary><pre style="white-space:pre-wrap;overflow-wrap:anywhere">'+html.escape(licenses)+'</pre></details>'
page=page.replace('</body>', notice+'\n'+"\n".join("<script>"+data+"</script>" for data in scripts)+'</body>')
destination=Path("downloads")
destination.mkdir(exist_ok=True)
with zipfile.ZipFile(destination/"Solace-Blood-Micro-Integrations.zip","w") as archive:
    member=zipfile.ZipInfo("Solace-Blood-Micro-Integrations.html")
    member.external_attr=0o100644 << 16
    archive.writestr(member,page.encode("utf-8"),compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
