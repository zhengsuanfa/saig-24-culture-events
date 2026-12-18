"""Offline integrity checks for the design and review kit only; never a business E2E result."""
from pathlib import Path
import json, csv, zipfile, hashlib, struct, re, io
repo=Path(__file__).resolve().parents[1]; web=repo/'docs'; data=web/'fixtures'
def read(p): return json.loads(p.read_text())
def rows(name):
 with (data/name).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def sha(b):return hashlib.sha256(b).hexdigest()
s=(web/'data.js').read_text().strip()
d=json.loads(s.split('=',1)[1].rstrip(';'));n=d['n'];cases=read(data/'cases.json')
assert d['cases']==cases and len(cases)==len({r['id'] for r in cases})==[8,20,8,23][n-22]
assert sum(int(x[1]) for x in d['scores'])==100 and all(t['input'] and t['expected'] for t in cases)
assert len(d['screens'])==len(d['links'])==5
with zipfile.ZipFile(web/'kit.zip') as z:
 assert not z.testzip() and set(z.namelist())=={p.name for p in data.iterdir()}
 for name,t in d['files']:assert z.read(name)==(data/name).read_bytes()
for f in ('style.css','review.js','data.js','index.html'):assert (web/f).is_file()
m=read(repo/'figma-map.json')
assert m['pageId']==d['page'] and m['startingPoints'][0]['nodeId']==d['start']
seen={d['start']}
for _ in m['frames']:
 for f in m['frames']:
  if f['id'] in seen:seen.update(l[2] for l in f['links'] if l[2])
for i,f in enumerate(m['frames'][:5],1):
 assert f['id'] in seen and f['textCount']>0 and f['links']
 assert d['links'][i-1].endswith(f['id'].replace(':','-'))
 img=(web/'design'/f'0{i}.png').read_bytes();assert img[:8]==b'\x89PNG\r\n\x1a\n' and min(struct.unpack('>II',img[16:24]))>700
if n==22:
 assert len(rows('expected-manifest.csv'))==9
 specs=read(data/'print-spec.json');assert len(specs)==3
 pdf=(data/'size-check.pdf').read_text('ascii')
 for box,fields in [('TrimBox',[(o['widthMm'],o['heightMm']) for o in specs]),('BleedBox',[o['bleedSizeMm'] for o in specs])]:
  boxes=re.findall('/'+box+r' \[([^\]]+)\]',pdf);assert len(boxes)==3
  for (w,h),b in zip(fields,boxes):
   x,y,r,t=map(float,b.split());assert abs((r-x)*25.4/72-w)<.01 and abs((t-y)*25.4/72-h)<.01
elif n==23:
 assert len(read(data/'sources.json')['buildings'])==10 and len(rows('questions.csv'))==20
 assert sum(bool(t['url']) for t in cases)==18 and sum(t['tag'].startswith('English') for t in cases)==10
elif n==24:
 x=rows('registrations.csv');assert len({r['contact'] for r in x})==20 and sum(r['signed_in']=='true' for r in x)==18
 assert all(r['contact'].endswith('.invalid') for r in x) and sum(read(data/'event.json')['sounds'].values())==36
 assert sum(r['expected']=='accepted' for r in rows('challenge.csv'))==4
else:
 a=rows('answer-key.csv');assert len(a)==20 and sum(int(r['visible']) for r in a)==10
 with zipfile.ZipFile(data/'blind-20.zip') as z:
  assert len(z.namelist())==20 and len({sha(z.read(f)) for f in z.namelist()})==20
  assert all(sha(z.read(r['id']))==r['sha256'] for r in a)
 assert sha((data/'authorized.png').read_bytes())==read(data/'source-record.json')['hash']
print(f'#{n}: five primary screens reachable, {len(cases)} evaluation cases, fixtures verified. No product API results claimed.')
