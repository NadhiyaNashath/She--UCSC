import subprocess, glob, os
os.environ["PYTHONPATH"]="."
os.makedirs("scripts/generated_sql",exist_ok=True)
files=[("data/legal/sources/lk-domestic-violence-34-2005.en.json","data/legal/sources/lk-domestic-violence-34-2005.en.md")]
for f in sorted(glob.glob("data/legal/sources/demo-*.json")):
    files.append((f,f.replace(".json",".md")))
out=open("scripts/generated_sql/02_legal_sources.sql","w",encoding="utf-8")
for meta,doc in files:
    r=subprocess.run([".\\.venv\\Scripts\\python.exe","scripts/import_legal_corpus.py","--metadata",meta,"--document",doc],capture_output=True,text=True,cwd=".")
    if r.returncode!=0:
        print("REJECTED",meta,r.stderr.strip())
    else:
        out.write(r.stdout); out.write("\n")
out.close()
print("done")
