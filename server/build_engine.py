"""Build a private JVM helper without copying the Android project to the repository."""

import argparse
import ast
import hashlib
import subprocess
import tempfile
import zipfile
from pathlib import Path


def prompt_helper(d, z, series_patch):
    if (
        hashlib.sha256(series_patch.read_bytes()).hexdigest()
        != "0768fe0b9ac2893b41fe9725d42f53dc1aaa6be396bc4911baf06b5e86572886"
    ):
        raise ValueError("unexpected series patch")
    series = (
        series_patch.read_text()
        .split("files[src/'SeriesPrompt.kt']=r'''")[1]
        .split("'''")[0]
    )
    (entry,) = [
        k for k in z.namelist() if k.endswith("/hebrewcrossword/GeminiSmartOcr.kt")
    ]
    src = z.read(entry).decode()
    block = (
        src[src.index("        val retryText = if (retry)") :].split(
            '""".trimIndent()', 1
        )[0]
        + '""".trimIndent()'
    )
    block = "\n".join(
        line for line in block.splitlines() if "val effectiveModel =" not in line
    )
    (d / "FullPrompt.kt").write_text(
        series
        + """
object FullPrompt {
    @JvmStatic fun main(args:Array<String>) {
        fun numbers()=readln().split(",").filter { it.isNotBlank() }.map { it.toInt() }
        val requestedHorizontal=numbers()
        val requestedVertical=numbers()
        val retry=false
        val verifyPrintedLengthsOverride:Boolean?=null
"""
        + block
        + """
        println(SeriesPrompt.resolve(args.single(),null).render(prompt))
    }
}
"""
    )

    # Extract only text templates from the pinned app archive. Keep the same
    # target limit, enumeration order and crop rounding as the Android engine.
    multi = src.split("private suspend fun requestBestFullPage(", 1)[1]
    multi = (
        multi[multi.index("        val hExpected") :].split('""".trimIndent()', 1)[0]
        + '""".trimIndent()'
    )
    repair = src.split("private suspend fun repairMissingGeminiClues(", 1)[1]
    repair = (
        repair[repair.index("        val wanted=") :].split('""".trimIndent()', 1)[0]
        + '""".trimIndent()'
    )
    (d / "ExtraPrompt.kt").write_text(
        """
package com.example.hebrewcrossword
object ExtraPrompt {
    @JvmStatic fun main(args:Array<String>) {
        fun numbers()=readln().split(",").filter { it.isNotBlank() }.map { it.toInt() }.toSet()
        val requestedHorizontal=numbers()
        val requestedVertical=numbers()
        val series=SeriesPrompt.resolve(args[0],null)
        if(args[1]=="multi"){
            val images=1..args[2].toInt()
"""
        + multi.replace("images.size", "images.count()")
        + """
            println(series.render(prompt))
            return
        }
        val missing=GeminiClueRepairPolicy.targets(requestedHorizontal,requestedVertical,numbers(),numbers())
        if(missing.isEmpty())return
        val regions=GeminiClueRepairFocusTiles.plan(args[2].toInt(),args[3].toInt())
        println(regions.size)
        for(r in regions) println("${r.label} ${r.left} ${r.top} ${r.right} ${r.bottom}")
"""
        + repair
        + """
        println(series.render(prompt))
    }
}
"""
    )


def build(archive, workflow, compiler, output, series_patch=None):
    if (
        hashlib.sha256(archive.read_bytes()).hexdigest()
        != "ad14647edf7facd1d20309cfd2ae48cca779288ad06488c4d80b2404d8933dd7"
    ):
        raise ValueError("unexpected source archive")
    with tempfile.TemporaryDirectory() as t, zipfile.ZipFile(archive) as z:
        d = Path(t)
        if series_patch:
            prompt_helper(d, z, series_patch)
        for name in [
            "GeminiClueRepairFocusTiles",
            "GeminiClueRepairPolicy",
            "GridAnalysis",
            "MakorRishonGridTemplate",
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
        # Keep the phone's exact reduced-scale and pixel-verified recovery logic.
        (entry,) = [
            k for k in z.namelist() if k.endswith("/hebrewcrossword/GridDetector.kt")
        ]
        detector = z.read(entry).decode().split("    /** Companion-only")[0]
        detector = "\n".join(
            line
            for line in detector.splitlines()
            if not line.startswith("import android.")
        )
        (d / "GridDetector.kt").write_text(detector + "\n}")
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
        for name in (
            "WeeklyCrosswordsFetcher",
            "CrosswordCatalog",
            "AutoSolutionMatcher",
        ):
            (entry,) = [
                k
                for k in z.namelist()
                if k.endswith(
                    "/app/src/main/java/com/example/hebrewcrossword/" + name + ".kt"
                )
            ]
            code = z.read(entry).decode()
            if name == "WeeklyCrosswordsFetcher":
                code = (
                    code[: code.index("    private fun get(url:")]
                    + '    private fun get(url:String):String = error("offline")\n'
                    + code[code.index("    private fun absoluteGroupsUrl") :]
                )
            if name == "AutoSolutionMatcher":
                header = code[: code.index("    data class DateParts")]
                fields = [
                    s
                    for s in code.splitlines()
                    if "data class DateParts" in s or "private val dateRegex" in s
                ]
                code = (
                    header
                    + "\n".join(fields)
                    + "\n"
                    + code[
                        code.index("    fun parseDate(") : code.index(
                            "    private fun shiftDate("
                        )
                    ]
                    + "}"
                )
            (d / (name + ".kt")).write_text(code)
        (d / "Identity.kt").write_text("""
package com.example.hebrewcrossword
object Identity {
    @JvmStatic fun main(args:Array<String>){
        java.util.TimeZone.setDefault(java.util.TimeZone.getTimeZone("Asia/Jerusalem"))
        val input=System.`in`.bufferedReader()
        val url=input.readLine()
        val subject=input.readLine()
        val listing=String(java.util.Base64.getDecoder().decode(input.readLine()),Charsets.UTF_8)
        val hint=WeeklyCrosswordsFetcher.recentListingDateHints(listing)[url]
        val page=input.readText()
        val items=WeeklyCrosswordsFetcher.parseThreadItems(page,url,subject,hint)
        for(item in items){
            val issue=CrosswordCatalog.issueKey(item) ?: continue
            val source=CrosswordCatalog.sourceKey(item) ?: continue
            println(issue+" "+source)
        }
    }
}
""")

        # Compile the application's own wire key and signature methods for QA.
        def app_source(name):
            (entry,) = [
                k
                for k in z.namelist()
                if k.endswith("/hebrewcrossword/" + name + ".kt")
            ]
            return z.read(entry).decode()

        parser = app_source("ClueParser")
        (d / "ClueParser.kt").write_text(
            parser[: parser.index("    data class Section")]
            + parser[
                parser.index("    fun cleanClueText(") : parser.index(
                    "    private fun normalize(s:"
                )
            ]
            + "\n}"
        )
        gallery = app_source("GalleryRecoveryPolicy")
        (d / "GalleryRecoveryPolicy.kt").write_text(
            gallery[: gallery.index("    /** A single missing")] + "\n}"
        )
        qa = workflow.read_text()
        linked = qa.split("patch('CompoundClues',anchor,r'''", 1)[1].split(
            "'''+anchor)", 1
        )[0]
        for name, cut in [
            ("ClueDisplay", "    fun rows("),
            ("CompoundClues", "    fun referenceAnswerLengthMatches("),
        ]:
            (entry,) = [
                k
                for k in z.namelist()
                if k.endswith("/hebrewcrossword/" + name + ".kt")
            ]
            source = z.read(entry).decode()
            if name == "CompoundClues":
                anchor = "    private fun keyOf(clue: Clue)"
                source = source.replace(anchor, linked + anchor)
            (d / (name + ".kt")).write_text(source[: source.index(cut)] + "\n}")
        for name in (
            "PressReaderClueText",
            "PressReaderBidiFallback",
            "PressReaderGeneralParser",
            "PressReaderParagraphAudit",
            "PressReaderClueAudit",
            "PressReaderClueConsistency",
            "PressReaderExploratoryParser",
            "PressReaderTextShape",
            "PressReaderPositionHypothesis",
            "PressReaderGridModel",
            "PressReaderGridAnalysis",
            "PressReaderGridDetector",
            "PressReaderGridVerification",
            "GridBoundarySweep",
            "GridStructuralRepair",
            "GridBorderRecovery",
            "GridCellRecovery",
            "PressReaderNonLlmAmbiguity",
            "PressReaderJointClues",
        ):
            (entry,) = [
                k
                for k in z.namelist()
                if k.endswith("/pressreaderengine/" + name + ".kt")
            ]
            code = (
                z.read(entry)
                .decode()
                .replace(
                    "import android.graphics.Bitmap",
                    "import com.example.hebrewcrossword.Bitmap",
                )
                .replace(
                    "import android.graphics.Color",
                    "import com.example.hebrewcrossword.Color",
                )
                .replace("import android.graphics.Rect", "")
            )
            if name == "PressReaderClueAudit":
                # Read literal replacements only. Do not execute workflow code.
                import textwrap

                block = qa.split(
                    "# all increasing-number, duplicate, length and geometry checks remain.",
                    1,
                )[1].split("# Annotation stays", 1)[0]
                a, b, *changes = ast.parse(textwrap.dedent(block)).body
                replacements = [(ast.literal_eval(a.value), ast.literal_eval(b.value))]
                for change in changes[1:]:
                    replacements.append(
                        tuple(ast.literal_eval(x) for x in change.value.args)
                    )
                for old, new in replacements:
                    if code.count(old) != 1:
                        raise ValueError("unexpected PressReader patch")
                    code = code.replace(old, new)
            if name == "PressReaderGridDetector":
                code = code[: code.index("    fun suggestGridBounds(")] + "\n}"
            (d / (name + ".kt")).write_text(code)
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
            val fields=line.split(" ")
            val (rows,cols,blocked,digest,names)=fields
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
            if(fields.size>5){
                val sizes=fields[5].split(",").map { it.toInt() }
                require(sizes.size==actual.size)
                actual.zip(sizes).forEach { (k,size) ->
                    val dir=if(k.startsWith("H_")) Direction.HORIZONTAL else Direction.VERTICAL
                    require(cw.wordLengthForNumber(k.substring(2).toInt(),dir)==size)
                }
            }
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
                Path(__file__).with_name("PublisherCheck.kt"),
                Path(__file__).with_name("LogicalCheck.kt"),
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
    p.add_argument("--series-patch", type=Path)
    build(**vars(p.parse_args()))
