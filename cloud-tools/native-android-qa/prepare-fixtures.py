"""Prepare two public source fixtures in disposable androidTest assets. No Firebase access."""
from pathlib import Path
import hashlib
import shutil
import subprocess
import sys

ROOT=Path(sys.argv[1])
HERE=Path(__file__).resolve().parent
ASSETS=ROOT/'app/src/androidTest/assets/native-android-qa'
TEST=ROOT/'app/src/androidTest/java/com/example/hebrewcrossword/OriginalDekelRealPageTest.kt'
MASK='#........##.#.#.#......#....#.#.#.##....#.....#.#.###....#......#.#.#.#.##.......'
FIXTURES=[
    ('20261202','ac283d5e0a92ad93d51ef72dba3872833306574b9c1274ba26844213d4c7e640',
     'דקל בנו רביעי · הורדת הקובץ ידיעות אחרונות דקל בנו 2-12-26 — 02/12/26',
     'YEDIOTH_WEDNESDAY_DEKEL:20261202:v:e90164517f9043260d57cf3c',
     'https://groups.google.com/group/tartey_mashma/attach/5b0e358d7e7ee/%D7%99%D7%93%D7%99%D7%A2%D7%95%D7%AA%20%D7%90%D7%97%D7%A8%D7%95%D7%A0%D7%95%D7%AA%20%D7%93%D7%A7%D7%9C%20%D7%91%D7%A0%D7%95%202-12-26.jpg?part=0.1'),
    ('20261104','c67321dd91b9ec440e72fd65650b22b24420ab6fe6576b6318376e9103805402',
     'דקל בנו רביעי · הורדת הקובץ ידיעות אחרונות דקל בנו 4-11-26 — 04/11/26',
     'YEDIOTH_WEDNESDAY_DEKEL:20261104:v:cd97134d2d09c7c9d159a55d',
     'https://groups.google.com/group/tartey_mashma/attach/570b90809fdc6/%D7%99%D7%93%D7%99%D7%A2%D7%95%D7%AA%20%D7%90%D7%97%D7%A8%D7%95%D7%A0%D7%95%D7%AA%20%D7%93%D7%A7%D7%9C%20%D7%91%D7%A0%D7%95%204-11-26.jpg?part=0.1')
]
assert len(MASK)==81 and set(MASK)=={'#','.'}
assert not ASSETS.exists() and not TEST.exists()
ASSETS.mkdir(parents=True)
TEST.parent.mkdir(parents=True,exist_ok=True)
shutil.copyfile(HERE/TEST.name,TEST)
dynamic=TEST.with_name("ServerOcrRequestTest.kt")
if (HERE/dynamic.name).is_file():
    assert not dynamic.exists()
    shutil.copyfile(HERE/dynamic.name,dynamic)
rows=[]
for date,sha,title,key,url in FIXTURES:
    name=date+'.jpg'
    dst=ASSETS/name
    subprocess.run(['curl','--silent','--show-error','--fail','--location','--max-time','60',
                    '--max-filesize','15000000','-A','Mozilla/5.0','-o',str(dst),url],check=True)
    data=dst.read_bytes()
    assert data.startswith(b'\xff\xd8\xff') and hashlib.sha256(data).hexdigest()==sha, date+' SOURCE_SHA_MISMATCH'
    rows.append('\t'.join((date,name,sha,title,key,MASK)))
    print('QA_FIXTURE_SHA_OK',date,sha,flush=True)
(ASSETS/'manifest.tsv').write_text('\n'.join(rows)+'\n',encoding='utf-8')
