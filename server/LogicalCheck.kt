package com.example.hebrewcrossword

import java.util.Base64

object LogicalCheck {
    @JvmStatic fun main(args:Array<String>) {
        fun wire(k:ClueEditorModel.Key)=(if(k.direction==Direction.HORIZONTAL)"H" else "V")+k.number
        val input=System.`in`.bufferedReader()
        for(line in input.lineSequence()){
            val fields=line.split(" ")
            val rows=fields.first().split("/")
            val cw=Crossword(rows.size,rows.first().length,rows.map { row ->
                row.map { Cell(it=='#') }.toMutableList()
            }.toMutableList())
            cw.assignNumbers()
            for(field in fields.drop(1)){
                val (key,encoded)=field.split(":")
                val dir=if(key.first()=='H') Direction.HORIZONTAL else Direction.VERTICAL
                cw.clues.add(Clue(key.drop(1).toInt(),dir,String(Base64.getDecoder().decode(encoded),Charsets.UTF_8)))
            }
            fun entries(dir:Direction)=cw.clues.filter{it.direction==dir}.associate{it.number to it.text}
            val parsed=ClueParser.Parsed(entries(Direction.HORIZONTAL),entries(Direction.VERTICAL),emptySet(),emptySet())
            val accepted=CompoundClues.validatedLinkedEntries(cw,parsed)
            val links=CompoundClues.logicalClues(cw).filter { it.segments.size>1 }
            val refs=cw.clues.filter { CompoundClues.isReferenceOnly(it.text) }.map{ClueEditorModel.Key(it.number,it.direction)}
            print(accepted.joinToString(","){wire(it)}+"|"+refs.joinToString(","){wire(it)}+"|")
            println(links.joinToString(";") { link ->
                val total=AnswerLengths.last(link.text)?.total ?: 0
                wire(link.primary)+":"+link.segments.joinToString(","){wire(it)}+":"+total
            })
        }
    }
}
