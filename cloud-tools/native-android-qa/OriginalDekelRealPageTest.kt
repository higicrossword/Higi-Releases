package com.example.hebrewcrossword

import android.graphics.BitmapFactory
import android.graphics.PointF
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.security.MessageDigest

/** Offline QA only: calls the original Android OCR on verified public source images.
 * Exports normalized crop coordinates, not clue text or source pixels.
 */
@RunWith(AndroidJUnit4::class)
class OriginalDekelRealPageTest {
    @Test fun runOriginalProductionRoute() {
        val instrumentation = InstrumentationRegistry.getInstrumentation()
        val context = instrumentation.targetContext
        val assets = instrumentation.context.assets
        val date = InstrumentationRegistry.getArguments().getString("higi.fixture.date")
            ?: error("FIXTURE_DATE_MISSING")
        require(date == "20261202" || date == "20261104")
        val row = assets.open("native-android-qa/manifest.tsv").bufferedReader().use { reader ->
            reader.readLines().filter { it.isNotBlank() }
                .map { it.split('\t') }.single { it.first() == date }
        }
        require(row.size == 6)
        val (fixtureDate, filename, sha, title, issueKey) = row
        val blocked = row[5]
        require(fixtureDate == date && filename == "$date.jpg" && blocked.length == 81)
        val bytes = assets.open("native-android-qa/$filename").use { it.readBytes() }
        val actual = MessageDigest.getInstance("SHA-256").digest(bytes)
            .joinToString("") { "%02x".format(it.toInt() and 255) }
        check(actual == sha) { "SOURCE_SHA_MISMATCH" }
        val image = BitmapFactory.decodeByteArray(bytes,0,bytes.size)
            ?: error("IMAGE_DECODE_FAILED")
        val report = File(context.filesDir, "original-dekel-$date.tsv")
        report.writeText(listOf("SOURCE",date,actual,image.width,image.height).joinToString("\t")+"\n")
        fun stage(code: String) { report.appendText("STAGE\t$code\n") }
        try {
            val cells = MutableList(9) { r ->
                MutableList(9) { c -> Cell(blocked = blocked[r*9+c]=='#', letter = "") }
            }
            val template = Crossword(9,9,cells).also { it.assignNumbers() }
            val expected = Direction.entries.flatMap { d ->
                template.startNumbers(d).map { ClueEditorModel.Key(it,d) }
            }.toSet()
            check(expected.size == 16) { "CANONICAL_TEMPLATE_INVALID" }
            val proof = DekelReviewEvidence.create(image,title,issueKey)
                ?: error("IDENTITY_OR_PHYSICAL_GRID_UNVERIFIED")
            stage("IDENTITY_VERIFIED")
            val located = proof.locate(GridDetector.locateMatching(image,template))
                ?: error("ORIGINAL_GRID_NOT_FOUND")
            val cw = located.result.crossword
            check(cw.rows == 9 && cw.cols == 9) { "GRID_SIZE_MISMATCH" }
            check((0 until 81).all { i -> cw.cell(i/9,i%9).blocked == (blocked[i]=='#') }) {
                "CANONICAL_GRID_MISMATCH"
            }
            val b = located.bounds
            val corners = listOf(PointF(b.left,b.top),PointF(b.right,b.top),
                PointF(b.right,b.bottom),PointF(b.left,b.bottom))
            check(proof.usable(image,cw,corners)) { "ORIGINAL_GRID_PROOF_REJECTED" }
            stage("PHYSICAL_GRID_VERIFIED")
            val began = System.nanoTime()
            val result = LocalOcrCropPass.runForSource(context,image,cw,corners,title,issueKey) { }
            val elapsed = (System.nanoTime()-began)/1000000
            stage("ORIGINAL_OCR_RETURNED")
            val keys = result.trusted.keys + result.previewOnly.keys
            check(keys.all { it in expected }) { "UNEXPECTED_CLUE_KEY" }
            fun key(k: ClueEditorModel.Key) =
                (if(k.direction == Direction.HORIZONTAL) "H_" else "V_")+k.number
            for (k in expected.sortedWith(compareBy({ it.direction.name },{ it.number }))) {
                val trusted = result.trusted[k]
                val candidate = trusted ?: result.previewOnly[k]
                if(candidate==null) {
                    report.appendText("MISSING\t"+key(k)+"\n")
                    continue
                }
                val status = if(trusted!=null) "TRUSTED" else "REVIEW"
                check(candidate.lines.isNotEmpty()) { "EMPTY_CROP_GEOMETRY" }
                candidate.lines.forEachIndexed { i, r ->
                    check(r.left.isFinite() && r.top.isFinite() && r.right.isFinite() &&
                        r.bottom.isFinite() && r.left>=0f && r.top>=0f &&
                        r.right<=1f && r.bottom<=1f && r.right>r.left && r.bottom>r.top) {
                        "INVALID_CROP_GEOMETRY"
                    }
                    report.appendText(listOf("CROP",key(k),status,i,
                        r.left,r.top,r.right,r.bottom).joinToString("\t")+"\n")
                }
            }
            report.appendText(listOf("SUMMARY",date,expected.size,result.trusted.size,
                (result.previewOnly.keys-result.trusted.keys).size,
                result.ocrLineCount,elapsed,result.attempted).joinToString("\t")+"\n")
            check(result.attempted && result.ocrLineCount>0) { "ORIGINAL_OCR_NOT_EXECUTED" }
            check(result.trusted.keys.containsAll(expected)) { "TRUSTED_CROPS_INCOMPLETE" }
        } finally { image.recycle() }
    }
}
