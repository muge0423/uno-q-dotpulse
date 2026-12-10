from pathlib import Path
import zipfile
root=Path(__file__).resolve().parent.parent
out=root/"deliverables"/"DotPulse_source.zip"
dirs=("board","firmware","pc","mcp_relay","ops","docs","deliverables/slides_src","deliverables/video_src")
keep={".py",".ps1",".sh",".cmd",".bat",".ino",".cpp",".c",".h",".hpp",".js",".mjs",".html",".css",".md",".json",".yaml",".yml",".toml",".svg",".srt",".ass",".txt"}
skip={".build",".runtime","__pycache__",".git","node_modules",".cache","profile","frames","tmp","dist","build"}
paths=[root/"README.md",root/"start_unoq_dot.cmd",root/"start_dashboard.bat"]
for d in dirs:
    for p in (root/d).rglob("*"):
        rel=p.relative_to(root)
        if p.is_file() and not p.is_symlink() and p.suffix.lower() in keep and not any(x.lower() in skip or x.startswith(".") for x in rel.parts):
            if p.stat().st_size<=1_500_000:
                paths.append(p)
tmp=out.with_suffix(".zip.new")
with zipfile.ZipFile(tmp,"w",zipfile.ZIP_DEFLATED,compresslevel=7) as z:
    for path in sorted(set(paths)):
        z.write(path,Path("DotPulse")/path.relative_to(root))
tmp.replace(out)
with zipfile.ZipFile(out) as z:
    bad=z.testzip()
    if bad: raise RuntimeError(bad)
    print(f"{len(z.namelist())} files, {out.stat().st_size} bytes")
    for n in z.namelist(): print(n)
