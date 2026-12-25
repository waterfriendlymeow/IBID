"""Pretendard의 가로 폭만 줄인 웹폰트를 만든다.

uv run --with fonttools --with brotli python tools/narrow_font.py 입력.woff2 출력.woff2 Light 300
"""
import sys
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

SCALE = 0.95
src, out, style, weight = sys.argv[1:5]
f = TTFont(src)
glyphs, cmap, hmtx = f.getGlyphSet(), f.getBestCmap(), f["hmtx"]
keep = lambda c: 0x20 <= c <= 0x24F or 0x2000 <= c <= 0x22FF or 0x25A0 <= c <= 0x25FF or 0x3000 <= c <= 0x303F or 0x3130 <= c <= 0x318F or 0xAC00 <= c <= 0xD7A3 or 0xFF00 <= c <= 0xFFEF
cmap = {c: g for c, g in cmap.items() if keep(c)}
order = [".notdef"] + sorted(set(cmap.values()) - {".notdef"}, key=f.getGlyphID)

chars, metrics = {}, {}
for name in order:
    width = round(hmtx[name][0] * SCALE)
    pen = T2CharStringPen(width, glyphs)
    glyphs[name].draw(TransformPen(pen, (SCALE, 0, 0, 1, 0, 0)))
    chars[name] = pen.getCharString()
    metrics[name] = (width, round(hmtx[name][1] * SCALE))

family = "Offprint Sans KR"   # 원래 이름은 OFL의 예약 이름이라 쓰지 않는다
ps = f"OffprintSansKR-{style}"
b = FontBuilder(f["head"].unitsPerEm, isTTF=False)
b.setupGlyphOrder(order)
b.setupCharacterMap(cmap)
b.setupCFF(ps, {"FullName": f"{family} {style}"}, chars, {})
b.setupHorizontalMetrics(metrics)
h, o = f["hhea"], f["OS/2"]
b.setupHorizontalHeader(ascent=h.ascent, descent=h.descent, lineGap=h.lineGap)
b.setupNameTable({"familyName": family, "styleName": style, "psName": ps, "fullName": f"{family} {style}",
                  "licenseDescription": "SIL Open Font License 1.1. Pretendard를 가로로 좁힌 수정본."})
b.setupOS2(sTypoAscender=o.sTypoAscender, sTypoDescender=o.sTypoDescender, sTypoLineGap=o.sTypoLineGap,
           usWinAscent=o.usWinAscent, usWinDescent=o.usWinDescent, usWeightClass=int(weight), fsSelection=o.fsSelection & 0x80 | 0x40)
b.setupPost()
b.font.flavor = "woff2"
b.save(out)
print(out, len(order))
