import hashlib,zipfile
from pathlib import Path
root=Path(__file__).resolve().parents[2]; out=root/"dist/XSX-Studio-0.2.0-windows.zip"; out.parent.mkdir(exist_ok=True)
files=[]
for base in ["platform/desktop","xsx","studio_addon","platform/sync"]:
 for p in (root/base).rglob("*"):
  if p.is_file() and "__pycache__" not in p.parts and p.suffix not in {".pyc"}: files.append(p)
with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as z:
 for p in sorted(files): z.write(p,p.relative_to(root))
 digest=hashlib.sha256(out.read_bytes()).hexdigest()
out.with_suffix(".zip.sha256").write_text(f"{digest}  {out.name}\n")
print(out,out.stat().st_size,digest)
