package com.example.hebrewcrossword.pressreaderengine

import org.junit.Assert.*
import org.junit.Test

/** Structural fixture only; original publisher words are replaced. */
class PressReaderMixedSpanV238Test {
    private val across=".1 אא אאא אאאאאא, א \u202a.5 )4 ,3( 120\u202c אאאא אאאאאאא אאאא אאאא אאאאא )3( .7 אאאאא אאאאאאא אאאאא \u202a.8 )5 ,6(\u202c אאאא אאאא \u202a.10 )4(\u202c אאאא, אא אא א'אאא אאאאא \u202a.11 )6(\u202c אאאאא אא אאא אאאאאא \u202a.12 )3(\u202c אאאאאא אא אאאא אאאא (דו\"ש) \u202a.13 )6(\u202c אאאא אאאאא \u202a.16 )4(\u202c אאאאא אאאאאאאא אאאא אאאאאא אאאאא אאאאא \u202a.18 )5 ,6(\u202c אאאא אאאאאא אאאאא \u202a.19 )3(\u202c אאא אאאאא אאאא .)7("
    private val down=".1 אאאא אא אא אאא אא אאאא אאאאא \u202a.2 )5(\u202c אאאאאא אאאאאאא אאא אאאא )3( .3 אאא אאאאא אאאאא אאא \u202a.4 )4(\u202c אאאא אאאא אאאאאא אאאאא \u202a.5 )6(\u202c אא אאאאא אאאא אאאא \u202a.6 )7(\u202c אאאא אאאאא אאא אאאא \u202a.9 )5(\u202c אאאאא אא אאאא אאאאא )7( .10 אאאאא אאא אאאאא \u202a.11 )3(\u202c אאאאאאא אאאא אאאאאא \u202a.12 )6(\u202c אאא אאא אאאא אא אאא אאאאאא \u202a.14 )5(\u202c אאאאא אאאאא אאאאא אאאאאא \u202aA .15 )5(\u202c אאאאאא אאא \u202a.17 )4(\u202c אאא אאאאאאא אאאא אאאאא אאאאאאא .)3("
    private fun result()=PressReaderGeneralParser.parse(listOf(
        PressReaderParagraphAudit.Paragraph("title","מאוזן:",""),
        PressReaderParagraphAudit.Paragraph("text",across,""),
        PressReaderParagraphAudit.Paragraph("title","מאונך:",""),
        PressReaderParagraphAudit.Paragraph("text",down,""),
        PressReaderParagraphAudit.Paragraph("image","","synthetic-grid")))
    private fun shape(items:List<PressReaderClueText.Item>)=
        items.associate{it.number to it.printedParts}
    private fun expected(raw:String)=raw.split(" ").associate{
        val (n,parts)=it.split(":")
        n.toInt() to parts.split(",").map(String::toInt)
    }
    @Test fun completeFiveParagraphShapeKeepsAllNumbersAndLengths(){
        val r=result()
        // Exact numbers and sums independently extracted from the supplied
        // source. Mirrored order below intentionally matches the prior policy,
        // not a claim of visual verification of the printed page.
        assertEquals(expected("1:3,4 5:3 7:6,5 8:4 10:6 11:3 12:6 13:4 16:6,5 18:3 19:7"),shape(r.acrossAudit.experimental))
        assertEquals(expected("1:5 2:3 3:4 4:6 5:7 6:5 9:7 10:3 11:6 12:5 14:5 15:4 17:3"),shape(r.downAudit.experimental))
        assertTrue(r.acrossCheck.internallyConsistent)
        assertTrue(r.downCheck.internallyConsistent)
    }
    @Test fun trailingNumberPreservedExactlyOnceInPriorClue(){
        val r=result()
        assertTrue(r.acrossAudit.experimental.single{it.number==1}.text.endsWith("120 (3,4)"))
        assertEquals(1,r.acrossAudit.experimental.sumOf{Regex("\\b120\\b").findAll(it.text).count()})
        assertTrue(r.acrossBidi!!.transformations.contains("trailing_text_number_mirrored_tuple"))
    }
    @Test fun leadingLetterPreservedExactlyOnceAsPrefix(){
        val r=result()
        assertTrue(r.downAudit.experimental.single{it.number==15}.text.startsWith("A "))
        assertEquals(1,r.downAudit.experimental.sumOf{Regex("\\bA\\b").findAll(it.text).count()})
        assertTrue(r.downBidi!!.transformations.contains("leading_text_ascii_letter"))
    }
    @Test fun ordinaryInlineAndMirroredTerminalAreStillSupported(){
        val r=result()
        assertEquals(listOf(3),r.acrossAudit.experimental.single{it.number==5}.printedParts)
        assertEquals(listOf(7),r.acrossAudit.experimental.last().printedParts)
        assertEquals(listOf(3),r.downAudit.experimental.last().printedParts)
        assertTrue(r.acrossAudit.experimental.single{it.number==12}.text.contains("(דו\"ש)"))
    }
    @Test fun ambiguousExtraTextIsNotSilentlyDiscarded(){
        for(raw in listOf(
            across.replace("120\u202c","120 XX\u202c"),
            across.replace("120\u202c","120 121\u202c"),
            across.replace(")4 ,3( 120",")4 ,0( 120"))){
            assertTrue(runCatching{PressReaderBidiFallback.parse(raw)}.isFailure)
        }
    }
    @Test fun duplicateMarkerStillRejected(){
        assertTrue(runCatching{PressReaderBidiFallback.parse(across.replace(".8 )5 ,6(",".5 )5 ,6("))}.isFailure)
    }
    @Test fun v236OrdinaryOrderUnchanged(){
        val r=PressReaderClueText.parse(".1 טקסט ראשון ארוך \u202a.5 (4 ,3)\u202c טקסט שני לבדיקה \u202a(5 ,3)\u202c")
        assertEquals(listOf(4,3),r.first().printedParts)
        assertEquals(listOf(5,3),r.last().printedParts)
    }
}
