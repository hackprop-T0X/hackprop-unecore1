"""Detect accidental changes to the files shipped in this kit."""
from pathlib import Path
import hashlib,json,sys
here=Path(__file__).resolve().parent
m=json.loads((here/'release.json').read_text(encoding='utf-8'))
bad=[]
for name,expect in m["sha256"].items():
    f=here/name
    if not f.is_file() or hashlib.sha256(f.read_bytes()).hexdigest()!=expect:bad.append(name)
if bad:
    print("Files changed or missing:",*bad,sep='\n')
    sys.exit(1)
print(m["name"],len(m["sha256"]),"files OK")
