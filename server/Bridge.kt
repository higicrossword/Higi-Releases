package com.example.hebrewcrossword

import java.awt.image.BufferedImage
import java.io.File
import javax.imageio.ImageIO
import com.example.hebrewcrossword.ClueEditorModel.Key

object ClueEditorModel { data class Key(val number:Int,val direction:Direction) }
object DebugLog { fun i(tag:String,message:String) { System.err.println("$tag $message") } }
class Bitmap(val image:BufferedImage) {
    val width=image.width
    val height=image.height
    val isRecycled=false
    fun getPixels(buf:IntArray,offset:Int,stride:Int,x:Int,y:Int,w:Int,h:Int){
        image.getRGB(x,y,w,h,buf,offset,stride)
    }
}

fun main(args:Array<String>){
    val src=Bitmap(ImageIO.read(File(args[0])))
    if(args.size==1){
        val pix=src.image.getRGB(0,0,src.width,src.height,null,0,src.width)
        val img=GrayImage(src.width,src.height,ByteArray(pix.size){(pix[it] and 255).toByte()})
        val c=GridAnalysis.detectRobust(img)?.candidate ?: return
        val cw=GridAnalysis.makeCrossword(img,c.rows,c.cols,c.bounds)
        val b=c.bounds
        println("${b.left} ${b.top} ${b.right} ${b.bottom} ${c.confidence}")
        for(row in cw.cells)println(row.joinToString(""){if(it.blocked)"#" else "."})
        return
    }
    val rows=args[2].split("/")
    val cw=Crossword(rows.size,rows.first().length,rows.map{r->r.map{Cell(it=='#')}.toMutableList()}.toMutableList())
    cw.assignNumbers()
    val input=linkedMapOf<Key,MutableList<BoxF>>()
    val locked=mutableSetOf<Key>()
    for(line in System.`in`.bufferedReader().lineSequence()){
        val f=line.split(" ")
        val k=Key(f[0].drop(1).toInt(),if(f[0][0]=='H') Direction.HORIZONTAL else Direction.VERTICAL)
        if(f[1]=="1")locked.add(k)
        val v=input.getOrPut(k){mutableListOf()}
        if(f.size>2)v.add(BoxF(f[2].toFloat(),f[3].toFloat(),f[4].toFloat(),f[5].toFloat()))
    }
    for((k,boxes) in Unique253.plan(src,cw,args[1],input,locked))
        for(b in boxes)println((if(k.direction==Direction.HORIZONTAL)"H" else "V")+"${k.number} ${b.left} ${b.top} ${b.right} ${b.bottom}")
}
