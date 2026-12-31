package com.example.hebrewcrossword.pressreaderengine

import com.example.hebrewcrossword.Bitmap
import java.io.File
import java.util.Base64
import javax.imageio.ImageIO

object PublisherCheck {
    @JvmStatic fun main(args:Array<String>) {
        val input=System.`in`.bufferedReader()
        fun decode(s:String)=String(Base64.getDecoder().decode(s),Charsets.UTF_8)
        val paragraphs=input.lineSequence().map { line ->
            val (type,text,imageId)=line.split(":")
            PressReaderParagraphAudit.Paragraph(decode(type),decode(text),decode(imageId))
        }.toList()
        val parsed=PressReaderGeneralParser.parse(paragraphs)
        val across=parsed.acrossAudit.experimental
        val down=parsed.downAudit.experimental
        val result=PressReaderGridVerification.inspect(
            Bitmap(ImageIO.read(File(args.single()))),across,down,
            PressReaderNonLlmAmbiguity.DecodeOrigin.STRUCTURED_NO_LLM)
        println(result.status.name+" "+result.reason)
        if(result.status!=PressReaderGridVerification.Status.VERIFIED) return
        val grid=requireNotNull(result.acceptedGrid)
        require(PressReaderGridVerification.compare(grid,across,down).matches)
        for((prefix,items) in listOf("H" to across,"V" to down))
            for(item in items) println(prefix+"_"+item.number+":"+Base64.getEncoder().encodeToString(item.text.toByteArray()))
        for(row in grid.cells) println(row.joinToString("") { if(it.blocked) "#" else "." })
    }
}
