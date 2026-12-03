#!/usr/bin/env bash
set -euo pipefail
app=com.example.hebrewcrossword
qa_dir="$(cd "$(dirname "$0")" && pwd)"
python "$qa_dir/compare-approved.py" --selftest
adb shell svc wifi disable
adb shell svc data disable
adb install -t "$HIGI_ROOT/app/build/outputs/apk/debug/app-debug.apk"
adb install -t "$HIGI_ROOT/app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk"
adb shell pm list instrumentation
adb shell pm clear "$app"
failed=0
for date in 20261202 20261104; do
  echo "::group::Original Android OCR $date"
  log="$RUNNER_TEMP/instrument-$date.log"
  status=0
  timeout --signal=TERM --kill-after=10s 240s adb shell am instrument -w -r \
    -e class "$app.OriginalDekelRealPageTest" \
    -e higi.fixture.date "$date" \
    "$app.test/androidx.test.runner.AndroidJUnitRunner" </dev/null > "$log" 2>&1 || status=$?
  echo "QA_INSTRUMENT_EXIT $date $status"
  python - "$log" <<'PY'
import re,sys
from pathlib import Path
for line in Path(sys.argv[1]).read_text(encoding='utf-8',errors='replace').splitlines():
    t=line.strip()
    if re.fullmatch(r'OK \(\d+ tests?\)|Tests run: \d+, Failures: \d+|FAILURES!!!|INSTRUMENTATION_(?:STATUS_CODE|CODE): -?\d+|INSTRUMENTATION_STATUS: (?:class|test)=[\w.$]+',t):
        print(t)
    for error in re.findall(r'(?<![\w.])(?:[A-Za-z_$][\w$]*\.)*(?:[A-Za-z_$][\w$]*(?:Exception|Error)|Throwable)(?=[:\s]|$)',t):
        print('QA_EXCEPTION_TYPE',error)
    for code in re.findall(r'\b(?:SOURCE_SHA_MISMATCH|IMAGE_DECODE_FAILED|FIXTURE_DATE_MISSING|CANONICAL_TEMPLATE_INVALID|IDENTITY_OR_PHYSICAL_GRID_UNVERIFIED|ORIGINAL_GRID_NOT_FOUND|GRID_SIZE_MISMATCH|CANONICAL_GRID_MISMATCH|ORIGINAL_GRID_PROOF_REJECTED|UNEXPECTED_CLUE_KEY|EMPTY_CROP_GEOMETRY|INVALID_CROP_GEOMETRY|ORIGINAL_OCR_NOT_EXECUTED|TRUSTED_CROPS_INCOMPLETE)\b',t):
        print('QA_FAILURE_CODE',code)
    if re.fullmatch(r'at [\w.$<>]+\([\w.$]+(?::\d+)?\)',t):
        print('QA_STACK',t)
PY
  report="$RUNNER_TEMP/report-$date.tsv"
  regression=1
  if adb exec-out run-as "$app" cat "files/original-dekel-$date.tsv" > "$report" 2>/dev/null; then
    python - "$report" <<'PY'
import re,sys
from pathlib import Path
patterns=[
    r'SOURCE\t20\d{6}\t[a-f0-9]{64}\t\d+\t\d+',
    r'STAGE\t(?:IDENTITY_VERIFIED|PHYSICAL_GRID_VERIFIED|ORIGINAL_OCR_RETURNED)',
    r'MISSING\t[HV]_\d+',
    r'CROP\t[HV]_\d+\t(?:TRUSTED|REVIEW)\t\d+\t'+r'\t'.join([r'(?:0(?:\.\d+)?|1(?:\.0+)?)(?:[Ee][+-]?\d+)?']*4),
    r'SUMMARY\t20\d{6}\t\d+\t\d+\t\d+\t\d+\t\d+\t(?:true|false)'
]
for line in Path(sys.argv[1]).read_text(encoding='utf-8',errors='replace').splitlines():
    if any(re.fullmatch(p,line) for p in patterns):print('QA_REPORT',line)
    else:print('QA_REPORT_LINE_REDACTED')
PY
    if python "$qa_dir/compare-approved.py" --date "$date" --report "$report"; then
      regression=0
    else
      echo "QA_REFERENCE_REVIEW_REQUIRED $date"
    fi
  else
    echo "QA_NO_REPORT $date"
  fi
  if [ "$status" -ne 0 ] || [ "$regression" -ne 0 ] || ! grep -Eq 'OK \(1 test\)' "$log" || grep -Eq 'FAILURES!!!|INSTRUMENTATION_FAILED|INSTRUMENTATION_ABORTED|Process crashed' "$log"; then
    failed=$((failed+1))
    echo "QA_REAL_PAGE_FAILED $date"
    adb shell am force-stop "$app.test" || true
    adb shell am force-stop "$app" || true
  else
    echo "QA_REAL_PAGE_PASSED $date"
  fi
  rm -f "$log" "$report"
  echo "::endgroup::"
done
echo "QA_REAL_PAGE_TOTAL 2 FAILED $failed"
test "$failed" -eq 0

# Test the server worker with the same real source bytes supplied at runtime,
# not read from the test APK assets. Compare to the exact visual baseline.
export ANDROID_SERIAL="${ANDROID_SERIAL:-emulator-5554}"
python - "$qa_dir" "$HIGI_ROOT" "$ANDROID_SERIAL" <<'PY'
import importlib.util,json,os,sys,tempfile
from pathlib import Path
qa,root,serial=Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3]
spec=importlib.util.spec_from_file_location("worker",qa/"worker.py")
worker=importlib.util.module_from_spec(spec);spec.loader.exec_module(worker)
fixtures=root/"app/src/androidTest/assets/native-android-qa"
seen=set()
for row in (fixtures/"manifest.tsv").read_text(encoding="utf-8").splitlines():
    date,name,sha,title,key,blocked=row.split("\t")
    req=dict(date=date,sourceSha256=sha,title=title,issueKey=key,blocked=blocked)
    data=(fixtures/name).read_bytes()
    # Verify invalid inputs are rejected before any emulator call.
    wrong=dict(req,sourceSha256="0"*64)
    try:
        worker.validate_request(wrong,data)
    except ValueError as e:
        assert str(e)=="SOURCE_SHA_MISMATCH"
    else:
        raise AssertionError("wrong source accepted")
    result=worker.run_request(req,data,serial)
    assert result["status"]=="COMPLETE_REVIEW_ONLY"
    assert worker.geometry.compare(worker.geometry.load_reference(date),result)==[]
    seen.add(date)
    print("QA_DYNAMIC_REFERENCE_MATCH",date,"16/16","EXACT_PIXELS",flush=True)
assert seen=={"20261202","20261104"}
print("QA_DYNAMIC_RUNTIME_INPUT_32_OF_32_OK",flush=True)
PY

# Execute the exact credential-free web OCR bridge in the same live emulator.
node --check "$qa_dir/ocr-bridge.cjs"
node "$qa_dir/test-web-real-worker.cjs"
