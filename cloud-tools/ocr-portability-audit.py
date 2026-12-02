"""Offline source dependency audit; output identifiers only, never source, credentials, or puzzle data."""
from pathlib import Path
import hashlib, re, sys, json
root=Path(sys.argv[1])
src=root/'app/src/main/java/com/example/hebrewcrossword'
files={p.stem:p for p in src.rglob('*.kt')}
needed=['LocalOcrCropPass','HigiLocalOcrCropEngine','GridDetector','ClueGeometry','ClueGeometryEvidence','DekelProductionColumnsV223','DekelColumnSegmentationV223','OcrSeriesProfilesV197']
for name in needed[:3]:
    assert name in files, name
sources={name:p.read_text(encoding='utf-8') for name,p in files.items()}
# Identify package-local class/object names without copying their source.
declared={}
for name,s in sources.items():
    for symbol in re.findall(r'(?m)^\s*(?:(?:public|private|internal|sealed|data|enum|abstract|open|value)\s+)*(?:class|object|interface|typealias)\s+([A-Z][A-Za-z0-9_]+)',s):
        declared.setdefault(symbol,set()).add(name)
def inspect(name,s):
    imports=re.findall(r'(?m)^\s*import\s+([\w.*]+)',s)
    platform=[x for x in imports if x.startswith(('android.','androidx.','com.google.mlkit.','com.google.android.gms.','com.google.firebase.','com.googlecode.tesseract.android.','org.opencv.','com.rmtheis.','com.google.api.','org.json.'))]
    words=set(re.findall(r'\b[A-Z][A-Za-z0-9_]+\b',s))
    references=sorted({n for w in words for n in declared.get(w,[]) if n!=name})
    calls=sorted(set(re.findall(r'\b(?:TessBaseAPI|TextRecognition|Recognizer|Tesseract|TessData|GoogleVision|Vision|MlKit|LocalOcrCropPass|HigiLocalOcrCropEngine|ImageLoader|GridDetector|BitmapFactory|Bitmap|Canvas|PointF|RectF|Context|ExifInterface)\b',s)))
    return {'file':name+'.kt','sha256':hashlib.sha256(files[name].read_bytes()).hexdigest(),'platform_imports':platform,'platform_types':calls,'local_references':references}
primary=set(n for n in needed if n in sources)
primary.update(n for n in sources if re.search(r'TessBaseAPI|com\.google\.mlkit\.vision\.text|com\.googlecode\.tesseract\.android',sources[n]))
out=[inspect(n,sources[n]) for n in sorted(primary)]
for item in out:
    print('OCR_AUDIT '+json.dumps(item))
refs={n for x in out for n in x['local_references']}
for n in sorted(refs-primary):
    x=inspect(n,sources[n])
    if x['platform_imports']:
        print('OCR_DEP '+json.dumps({'file':x['file'],'platform_imports':x['platform_imports'],'platform_types':x['platform_types']}))
# Print only declared Maven artifact identifiers, not gradle variables or secrets.
gradle=(root/'app/build.gradle.kts').read_text(encoding='utf-8')
for m in re.findall(r'["\']([A-Za-z0-9_.-]+:[A-Za-z0-9_.-]+:[A-Za-z0-9_.+\-]+)["\']',gradle):
    if re.search(r'tess|ocr|mlkit|vision|opencv|exif',m,re.I): print('OCR_MAVEN '+m)
for p in (root/'app/src/main').rglob('*'):
    if p.is_file() and (p.suffix in ('.traineddata','.tflite','.onnx') or 'tessdata' in p.parts):
        print('OCR_MODEL '+json.dumps({'name':p.name,'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}))
print('OCR_AUDIT_COMPLETE '+str(len(out)))
