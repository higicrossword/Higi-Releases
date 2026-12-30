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
        # Compile the application's own wire key and signature methods for QA.
        for name in ("PressReaderClueText", "PressReaderBidiFallback"):
            (entry,) = [
                k
                for k in z.namelist()
                if k.endswith("/pressreaderengine/" + name + ".kt")
            ]
            (d / (name + ".kt")).write_bytes(z.read(entry))
        (d / "Article.kt").write_text("""
package com.example.hebrewcrossword.pressreaderengine
object Article {
    @JvmStatic fun main(args: Array<String>) {
        val input=System.`in`.bufferedReader()
        val expected=input.readLine().split(",").map { it.toInt() }
        val raw=input.readText()
        val rows=runCatching { PressReaderClueText.parse(raw).also { parsed -> require(parsed.map { it.number }==expected) } }
            .getOrElse { PressReaderBidiFallback.parse(raw).items }
        require(rows.map { it.number }==expected)
        for (row in rows) println(row.number.toString()+" "+row.text)
    }
}
""")
        methods = []
        for file, start, end in [
            ("SharingCodec", "    fun key(number:", "    fun cellId("),
            ("AnswerChecking", "    fun signature(cw:", "    fun check(cw:"),
        ]:
            (entry,) = [
                k
                for k in z.namelist()
                if k.endswith(
                    "/app/src/main/java/com/example/hebrewcrossword/" + file + ".kt"
                )
            ]
            source = z.read(entry).decode()
            pos = source.index(start)
            methods.append(source[pos : source.index(end, pos)])
        (d / "WireCheck.kt").write_text(
            "package com.example.hebrewcrossword\nimport java.security.MessageDigest\nobject WireCheck {\n"
            + "\n".join(methods)
            + """
    @JvmStatic fun main(args: Array<String>) {
        for (line in System.`in`.bufferedReader().lineSequence()) {
            val (rows,cols,blocked,digest,names)=line.split(" ")
            val cells=blocked.chunked(cols.toInt()).map { row ->
                row.map { Cell(it=='#') }.toMutableList()
            }.toMutableList()
            val cw=Crossword(rows.toInt(),cols.toInt(),cells)
            cw.assignNumbers()
            require(signature(cw)==digest)
            val expected=Direction.entries.flatMap { d -> cw.startNumbers(d).map { key(it,d) } }
            val actual=names.split(",")
            require(actual.size==expected.size && actual.toSet()==expected.toSet())
            actual.forEach { requireNotNull(parseKey(it)) }
            println("ok")
        }
    }
}
"""
        )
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
