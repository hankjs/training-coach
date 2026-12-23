"""Rebuild the original input pictograms with fontTools. No game assets required."""
import math
from pathlib import Path
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen


def build():
    glyphs={}
    def glyph(name,*paths):
        pen=TTGlyphPen(None)
        for points in paths:
            pts=[(round(x),round(y)) for x,y in points]
            if sum(a*d-b*c for (a,b),(c,d) in zip(pts,pts[1:]+pts[:1]))>0:
                pts.reverse()
            pen.moveTo(pts[0])
            for p in pts[1:]:
                pen.lineTo(p)
            pen.closePath()
        glyphs[name]=pen.glyph()
    glyph('.notdef')
    glyph('space')
    def disk(r):
        return [(500+r*math.cos(i*math.pi/24),500+r*math.sin(i*math.pi/24)) for i in range(48)]
    glyph('B',disk(470))
    glyph('5',disk(145))
    arrow=[(105,408),(540,408),(390,246),(510,124),(895,500),(510,876),(390,754),(540,592),(105,592)]
    for i,key in enumerate('69874123'):
        c,s=math.cos(i*math.pi/4),math.sin(i*math.pi/4)
        glyph(key,[(500+(x-500)*c-(y-500)*s,500+(y-500)*c+(x-500)*s) for x,y in arrow])
    glyph('P',[(145,640),(215,755),(478,828),(580,797),(660,763),(775,729),(850,619),
               (800,404),(644,283),(624,179),(285,179),(286,297),(181,394),(141,522),
               (315,560),(480,542),(494,435),(565,467),(524,624),(311,648)],
          [(321,738),(368,757),(375,653),(332,654)])
    glyph('K',[(405,828),(756,780),(703,434),(771,292),(690,212),(486,228),(343,184),
               (158,223),(137,338),(265,400),(401,517)])
    def rect(x,y,w,h):
        return [(x,y),(x+w,y),(x+w,y+h),(x,y+h)]
    glyph('+',rect(150,443,700,114),rect(443,150,114,700))
    glyph('L',[(297,786),(447,786),(447,331),(730,331),(730,209),(297,209)])
    glyph('M',[(175,240),(175,760),(335,760),(500,479),(665,760),(825,760),(825,240),
               (690,240),(690,536),(539,308),(461,308),(310,536),(310,240)])
    glyph('H',rect(228,237,144,526),rect(628,237,144,526),rect(372,448,256,112))
    glyph('S',[(466,706),(235,706),(162,636),(162,508),(231,450),(369,450),(369,382),
               (163,382),(163,287),(391,287),(470,350),(470,487),(402,546),(262,546),(262,610),(466,610)],
          rect(519,287,100,419),rect(619,614,174,92),rect(619,426,174,92),rect(748,518,96,96))
    glyph('D',rect(195,267,110,466),rect(305,630,245,103),rect(305,267,245,103),rect(480,340,110,320),rect(674,267,110,466))
    glyph('A',[(178,245),(407,756),(585,756),(818,245),(659,245),(495,630),(337,245)],
          rect(341,330,312,105))
    font=FontBuilder(1000,isTTF=True)
    font.setupGlyphOrder(list(glyphs))
    font.setupCharacterMap({32:'space',**{ord(k):k for k in glyphs if len(k)==1}})
    font.setupGlyf(glyphs)
    font.setupHorizontalMetrics({k:(1000,getattr(v,'xMin',0)) for k,v in glyphs.items()})
    font.setupHorizontalHeader(ascent=1000,descent=0)
    font.setupNameTable(dict(familyName='Footwork Inputs',styleName='Regular',psName='FootworkInputs-Regular'))
    font.setupOS2(sTypoAscender=1000,sTypoDescender=0,usWinAscent=1000,usWinDescent=0)
    font.setupPost()
    font.font['head'].created=font.font['head'].modified=3800000000
    font.save(Path(__file__).resolve().parents[1]/'reframework/fonts/FootworkCoach-Inputs.ttf')


if __name__=='__main__':
    build()
