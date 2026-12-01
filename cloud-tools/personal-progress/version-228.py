#!/usr/bin/env python3
from pathlib import Path
import re,sys
root=Path(sys.argv[1])
p=root/"app/build.gradle.kts"
s=p.read_text(encoding="utf-8")
s,n=re.subn(r'(?m)^([ \t]*versionCode[ \t]*=[ \t]*)377[ \t]*$',r'\g<1>378',s);assert n==1
s,n=re.subn(r'(?m)^([ \t]*versionName[ \t]*=[ \t]*)"0\.15\.227"[ \t]*$',r'\g<1>"0.15.228"',s);assert n==1
p.write_text(s,encoding="utf-8",newline="\n")
print("PASS version 0.15.228/378 metadata bumped from exact v227 base")
