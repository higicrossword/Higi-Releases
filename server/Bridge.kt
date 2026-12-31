package com.example.hebrewcrossword

import java.awt.image.BufferedImage
import java.io.File
import javax.imageio.ImageIO
import com.example.hebrewcrossword.ClueEditorModel.Key

object ClueEditorModel { data class Key(val number:Int,val direction:Direction) }
object DebugLog { fun i(tag:String,message:String) { System.err.println("$tag $message") } }
object Color {
    fun red(v:Int) = (v ushr 16) and 255
    fun green(v:Int) = (v ushr 8) and 255
    fun blue(v:Int) = v and 255
}
class Bitmap(val image:BufferedImage) {
    fun recycle() = image.flush()
    companion object {
        fun createScaledBitmap(src:Bitmap,w:Int,h:Int,filter:Boolean):Bitmap {
            val dest=BufferedImage(w,h,BufferedImage.TYPE_INT_RGB)
            val g=dest.createGraphics()
            try {
                if(filter) g.setRenderingHint(java.awt.RenderingHints.KEY_INTERPOLATION,
                    java.awt.RenderingHints.VALUE_INTERPOLATION_BILINEAR)
                g.drawImage(src.image,0,0,w,h,null)
            } finally { g.dispose() }
            return Bitmap(dest)
        }
    }
    val width=image.width
    val height=image.height
    val isRecycled=false
    fun getPixels(buf:IntArray,offset:Int,stride:Int,x:Int,y:Int,w:Int,h:Int){
        image.getRGB(x,y,w,h,buf,offset,stride)
    }
}

internal object HafuchGridTemplate {
    const val SERIES_ID = "HAFUCH_DEKEL"
    private val rows = listOf(
        ".....#.......",
        ".#.#.#.#.#.#.",
        ".......#.....",
        ".#.#.#.#.###.",
        "...#........#",
        ".#.###.#.#.#.",
        "......#......",
        ".#.#.#.###.#.",
        "#........#...",
        ".###.#.#.#.#.",
        ".....#.......",
        ".#.#.#.#.#.#.",
        ".......#....."
    )

    fun forSeries(seriesId: String?): Crossword? =
        if(seriesId == SERIES_ID) crossword() else null

    fun crossword(): Crossword = Crossword(13, 13,
        MutableList(13) { r -> MutableList(13) { c -> Cell(blocked = rows[r][c] == '#') } }
    ).also { it.assignNumbers() }
}

fun main(args:Array<String>){
    val src=Bitmap(ImageIO.read(File(args[0])))
    if(args.size<=2){
        val series=args.getOrNull(1)
        val template=if(series=="MAKOR_RISHON" && MakorRishonGridTemplate.matchesTitle(System.`in`.bufferedReader().readLine()))
            MakorRishonGridTemplate.crossword() else HafuchGridTemplate.forSeries(series)
        val located=GridDetector.locate(src,template) ?: return
        val cw=located.result.crossword
        val b=located.bounds
        println("${b.left} ${b.top} ${b.right} ${b.bottom} ${located.result.confidence}")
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
