package com.example.hebrewcrossword

import java.io.File
import javax.imageio.ImageIO
import java.awt.image.BufferedImage
import java.util.Base64
import kotlin.math.roundToInt

// Diagnostic adapters only. The actual printed-column parser is compiled verbatim
// from the SHA-verified v223 overlay. Never use these classes in the Android app.
internal data class CropRect(val left:Int,val top:Int,val right:Int,val bottom:Int) {
    val valid:Boolean get()=left>=0&&top>=0&&right>left&&bottom>top
}
internal object DekelGridFallbackWip {
    const val MONDAY="YEDIOTH_MONDAY_DEKEL"
    const val WEDNESDAY="YEDIOTH_WEDNESDAY_DEKEL"
    fun supports(s:String?)=s==MONDAY||s==WEDNESDAY
}
internal object NativeDekelQA {
    private val series=DekelGridFallbackWip.WEDNESDAY
    private fun luma(im:BufferedImage,x:Int,y:Int):Int {
        val rgb=im.getRGB(x,y)
        return (299*((rgb shr 16) and 255)+587*((rgb shr 8) and 255)+114*(rgb and 255))/1000
    }
    private fun words(file:File)=file.readLines().filter{it.isNotBlank()}.map{line->
        val p=line.split('\t')
        check(p.size==6)
        val text=String(Base64.getDecoder().decode(p[0]),Charsets.UTF_8)
        DekelColumnSegmentationV223.Word(text,CropRect(p[1].toInt(),p[2].toInt(),p[3].toInt(),p[4].toInt()),p[5].toInt())
    }
    fun selftest(){
        val lane=CropRect(0,0,520,190)
        val expected=listOf(1 to 8,5 to 3,6 to 5,8 to 4,9 to 4,11 to 5,13 to 3,14 to 7)
            .map{DekelColumnSegmentationV223.Expected(it.first,it.second)}
        val words=expected.flatMapIndexed{i,e->
            val y=12+(i/2)*40;val x=if(i%2==0)505 else 245
            listOf(DekelColumnSegmentationV223.Word("${e.number}.",CropRect(x-25,y,x,y+16),95),
                DekelColumnSegmentationV223.Word("\u05d4\u05d2\u05d3\u05e8\u05d4",CropRect(x-155,y,x-35,y+16),95),
                DekelColumnSegmentationV223.Word("(${e.length});",CropRect(x-215,y,x-165,y+16),95))
        }
        fun ink(x:Int,y:Int)=if(words.any{w->x in w.box.left until w.box.right && y in w.box.top until w.box.bottom})0 else 255
        fun run(w:List<DekelColumnSegmentationV223.Word>,s:String?,verified:Boolean)=
            DekelColumnSegmentationV223.parse(s,verified,lane,expected,w,emptyList(),luma=::ink)
        check(run(words,series,true).crops.keys==expected.map{it.number}.toSet())
        check(run(words.drop(1),series,true).crops.isEmpty())
        check(run(words,"HAFUCH_DEKEL",true).crops.isEmpty())
        check(run(words,series,false).crops.isEmpty())
        check(run(words.mapIndexed{i,w->if(i==2)w.copy(text="(9);")else w},series,true).crops.isEmpty())
        println("PASS JVM exact sealed parser: full synthetic column, missing start, wrong series, unverified grid, wrong length")
    }
    @JvmStatic fun main(args:Array<String>){
        if(args.contentEquals(arrayOf("selftest"))){selftest();return}
        require(args.size>=2)
        val im=ImageIO.read(File(args[1]))?:error("Invalid image")
        val lum:(Int,Int)->Int={x,y->luma(im,x,y)}
        when(args[0]){
            "lanes"->{
                require(args.size==5)
                val lanes=DekelColumnSegmentationV223.lanes(im.width,im.height,args[2].toInt(),args[3].toInt(),args[4].toInt(),lum)
                for((key,box) in lanes)println(listOf(key,box.left,box.top,box.right,box.bottom).joinToString("\t"))
            }
            "parse"->{
                require(args.size==9)
                val direction=args[2]
                val lane=CropRect(args[3].toInt(),args[4].toInt(),args[5].toInt(),args[6].toInt())
                val directory=File(args[7])
                val output=File(args[8])
                require(direction=="H"||direction=="V")
                val expected=File(directory,"expected-$direction.tsv").readLines().map{
                    val p=it.split('\t');DekelColumnSegmentationV223.Expected(p[0].toInt(),p[1].toInt())
                }
                val page=words(File(directory,"page.tsv"))
                val first=words(File(directory,"$direction-27.tsv"))
                fun parse(a:List<DekelColumnSegmentationV223.Word>,b:List<DekelColumnSegmentationV223.Word>)=
                    DekelColumnSegmentationV223.parse(series,true,lane,expected,a,b,luma=lum)
                var result=parse(first,page)
                var scan="2.7+page"
                for(scale in listOf("20","35")){
                    if(result.crops.size==expected.size)break
                    val alternate=words(File(directory,"$direction-$scale.tsv"))
                    val attempts=listOf(alternate to page,first to alternate,alternate to first)
                    for((i,pair) in attempts.withIndex()){
                        val candidate=parse(pair.first,pair.second)
                        if(candidate.crops.size==expected.size){result=candidate;scan="$scale:$i";break}
                    }
                }
                // No Android physical marker reader or fallback yet. This result is
                // diagnostic, never a canonical approval or production write.
                output.writeText(result.crops.flatMap{(n,parts)->parts.map{r->
                    listOf(direction,n,r.left,r.top,r.right,r.bottom).joinToString("\t")
                }}.joinToString("\n"))
                println("SEALED_PARSER direction=$direction proposed=${result.crops.size}/${expected.size} scan=$scan reason=${result.reason}")
            }
            else->error("Unknown diagnostic command")
        }
    }
}
