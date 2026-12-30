"""Build a private JVM helper without copying the Android project to the repository."""

import argparse
import ast
import hashlib
import subprocess
import tempfile
import zipfile
from pathlib import Path


def build(archive, workflow, compiler, output):
    if (
        hashlib.sha256(archive.read_bytes()).hexdigest()
        != "ad14647edf7facd1d20309cfd2ae48cca779288ad06488c4d80b2404d8933dd7"
    ):
        raise ValueError("unexpected source archive")
    with tempfile.TemporaryDirectory() as t, zipfile.ZipFile(archive) as z:
        d = Path(t)
        for name in [
            "GridAnalysis",
            "CropGeometry",
            "CrosswordModel",
            "ClueAnnotationSemantics",
            "AnswerLengths",
        ]:
            (path,) = [
                k
                for k in z.namelist()
                if k.endswith(
                    "/app/src/main/java/com/example/hebrewcrossword/" + name + ".kt"
                )
            ]
            (d / (name + ".kt")).write_bytes(z.read(path))
        for name in ["Segments250", "Unique253"]:
            line = (
                workflow.read_text()
                .split("(src/'" + name + ".kt').write_text(")[1]
                .splitlines()[0]
            )
            code = (
                ast.literal_eval(line[:-1])
                .replace("import android.graphics.Bitmap", "")
                .replace("import android.graphics.PointF", "")
            )
            if name == "Segments250":
                code = code.split("    fun refine(")[0] + "\n}"
            (d / (name + ".kt")).write_text(code)
        cmd = ["kotlinc", "-include-runtime"]
        if compiler:
            cmd = [
                "java",
                "-cp",
                str(compiler / "*"),
                "org.jetbrains.kotlin.cli.jvm.K2JVMCompiler",
                "-no-stdlib",
                "-no-reflect",
                "-classpath",
                str(compiler / "kotlin-stdlib.jar"),
            ]
        subprocess.run(
            [
                *cmd,
                *d.glob("*.kt"),
                Path(__file__).with_name("Bridge.kt"),
                "-d",
                output,
            ],
            check=True,
        )
        if compiler:
            with (
                zipfile.ZipFile(compiler / "kotlin-stdlib.jar") as std,
                zipfile.ZipFile(output, "a") as jar,
            ):
                for f in std.namelist():
                    if f.startswith("kotlin/") and f.endswith(".class"):
                        jar.writestr(f, std.read(f), compress_type=zipfile.ZIP_DEFLATED)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("archive", type=Path)
    p.add_argument("workflow", type=Path)
    p.add_argument("--compiler", type=Path)
    p.add_argument("--output", type=Path, default=Path("engine.jar"))
    build(**vars(p.parse_args()))
