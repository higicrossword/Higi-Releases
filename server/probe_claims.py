"""Run the app's private reservation methods against a local transaction double."""

import argparse
import hashlib
import subprocess
import tempfile
import zipfile
from pathlib import Path


def run(archive, compiler=None):
    if (
        hashlib.sha256(archive.read_bytes()).hexdigest()
        != "ad14647edf7facd1d20309cfd2ae48cca779288ad06488c4d80b2404d8933dd7"
    ):
        raise ValueError("unexpected archive")
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(archive) as z:
        folder = Path(tmp)

        def source(name):
            (path,) = [
                s
                for s in z.namelist()
                if s.endswith(
                    "/app/src/main/java/com/example/hebrewcrossword/" + name + ".kt"
                )
            ]
            return z.read(path).decode()

        cloud = source("CanonicalPuzzleCloud")
        methods = []
        for start, end in [
            ("private fun nodeKey(", "fun claimFirstAiAttemptBlocking("),
            ("fun claimDecode(", "fun claimDecodeBlocking("),
            ("fun releaseDecodeClaim(", "fun watch("),
        ]:
            pos = cloud.index(start)
            methods.append(cloud[pos : cloud.index(end, pos)])
        template = Path(__file__).with_name("ClaimsProbe.kt").read_text()
        (folder / "ClaimsProbe.kt").write_text(
            template.replace("// INSERT_PRIVATE_METHODS", "\n".join(methods))
        )
        (folder / "CanonicalNodeRoute.kt").write_text(source("CanonicalNodeRoute"))
        jar = folder / "probe.jar"
        cmd = ["kotlinc", "-include-runtime"]
        cp = str(jar)
        if compiler:
            libs = str(compiler / "*")
            cmd = [
                "java",
                "-cp",
                libs,
                "org.jetbrains.kotlin.cli.jvm.K2JVMCompiler",
                "-no-stdlib",
                "-no-reflect",
                "-classpath",
                str(compiler / "kotlin-stdlib.jar"),
            ]
            cp += ":" + libs
        subprocess.run([*cmd, *folder.glob("*.kt"), "-d", jar], check=True)
        keys = ["SERIES:20261231", "SERIES:20261231:v:" + "1" * 24]
        cases = [
            (k, state)
            for k in keys
            for state in ("fresh", "attempt", "locked", "expired")
        ]
        result = subprocess.run(
            ["java", "-cp", cp, "com.example.hebrewcrossword.ClaimsProbeKt"],
            input="".join(f"{k} {s}\n" for k, s in cases),
            text=True,
            stdout=subprocess.PIPE,
            check=True,
            timeout=30,
        )
        if result.stdout.splitlines() != [
            "ok " + hashlib.sha256(k.encode()).hexdigest() for k, _ in cases
        ]:
            raise ValueError("claim test failed")
        print("Kotlin claim scenarios passed", len(cases))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("archive", type=Path)
    p.add_argument("--compiler", type=Path)
    run(**vars(p.parse_args()))
