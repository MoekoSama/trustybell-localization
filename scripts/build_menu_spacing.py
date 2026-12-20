"""Adjust localized menu X coordinates on the verified normal-size Life build."""
import json
import struct
import zipfile
from release_checks import ROOT, AUDIT, digest, require

out = ROOT / 'output'
name = 'default.xex'
with zipfile.ZipFile(out/'TrustyBell-Status-v1.0.4b-Life.zip') as z:
    src = z.read(name)
require(digest(src).lower() == 'd86c9569d52a9b130ffe2b24df1cdc52b08bae346e49b283c342aaabf2d3d73e', 'Base mismatch')
data = bytearray(src)
allowed = set()
changes = []

def read(fmt, p):
    return struct.unpack_from('>'+fmt, src, p)

def write(group, p, fmt, value, old, new):
    span = set(range(p, p+struct.calcsize('>'+fmt)))
    require(not allowed.intersection(span) and 0 < new < old, hex(p))
    allowed.update(span)
    struct.pack_into('>'+fmt, data, p, value)
    changes.append([group, hex(p), old, new])

for p in range(0x16bb0, 0x16d00, 56):
    require(read('14f',p) == (30,5,620,115,30,50,240,50,620,10,620,65,30,10), hex(p))
    write('level', p+24, 'f', 216, 240, 216)
for p in range(0x16d20, 0x17090, 8):
    x,y = read('ff',p)
    require(y in (23,43) and 16 < x < 1000, hex(p))
    write('save hints', p, 'f', x-16, x, x-16)

layouts = {
    0x2d03c: ('main',16), 0x2d7ac: ('items',10), 0x2e2a4: ('status',16),
    0x2f05c: ('party',16), 0x2f9ac: ('settings',16), 0x3069c: ('shop',16),
    0x316d4: ('piano',16), 0x31c14: ('music',10)
}
for start,(group,shift) in layouts.items():
    require(read('7i',start) == (100,347,-370,-15,1000,1000,-1), group)
    p = start+28
    count = 0
    while p != 0x2d194 and read('ii',p) != (3100,0):
        kind,ident,x,y = read('4i',p)
        if kind in (700,100,200) and (0 if group=='main' else 110) < x < 1000:
            require(0 <= y <= 47, hex(p))
            write(group,p+8,'i',x-shift,x,x-shift)
            count += 1
        p += 4*{3000:2,3100:2,707:3,700:7,100:7,200:10}[kind]
    require(count >= 4 and count%2==0, (group,count))

# Reuse existing float literals without editing constants shared by other screens.
pool = {read('f',p)[0]:p-0x72000 for p in range(0x72700,0x735d4,4)}
def pair(group, icon, label, x, text_x, target, text_target):
    require(abs((text_target-target)-(text_x-x)) <= 2, group)
    for p,old,new in [(icon,x,target),(label,text_x,text_target)]:
        word, = read('I',p)
        require(word>>26==48 and ((word>>16)&31)==11 and
                read('f',0x72000+(word&65535))[0]==old, (group,hex(p),hex(word),old))
        write(group,p+2,'H',pool[new],old,new)
        require(read('f',0x72000+struct.unpack_from('>H',data,p+2)[0])[0]==new, hex(p))

pair('music mode',0x1bcf10,0x1bcf34,491,541,475,525)
pair('music mode',0x1bcf50,0x1bcf6c,641,695,631,685)
pair('music mode',0x1bcf8c,0x1bcfa0,300,330,290,320)
pair('music mode',0x1bd0c8,0x1bd0ec,240,270,225,255)
pair('music mode',0x1bd110,0x1bd12c,431,485,410,465)
pair('music mode',0x1bd148,0x1bd15c,641,695,631,685)
pair('score',0x1c2678,0x1c2694,341,395,331,385)
pair('score',0x1c26b0,0x1c26cc,491,545,481,535)
pair('score',0x1c26e8,0x1c26fc,641,695,631,685)
pair('score',0x1c2708,0x1c272c,205,235,192,220)
pair('score',0x1c2748,0x1c2764,331,385,318,372)
pair('score',0x1c2780,0x1c279c,491,545,481,535)
pair('score',0x1c27b8,0x1c27d4,641,695,631,685)
pair('item mode',0x1cc8f8,0x1cc71c,366,396,354,384)
pair('item mode',0x1cc818,0x1cc768,651,705,641,695)
pair('item mode',0x1cc84c,0x1cc78c,481,535,466,520)
pair('item mode',0x1cca50,0x1cc9b4,631,685,618,670)
pair('item mode',0x1ccde4,0x1ccc00,388,418,370,400)
pair('item mode',0x1ccccc,0x1ccc28,506,557,490,541)
pair('item mode',0x1cccfc,0x1ccc4c,631,685,618,670)
pair('item mode',0x1cd094,0x1ccecc,370,400,354,384)
pair('item mode',0x1ccf94,0x1ccef4,486,540,466,520)
pair('item mode',0x1ccfc4,0x1ccf18,651,705,641,695)
pair('item mode',0x1cd358,0x1cd17c,245,275,238,268)
pair('item mode',0x1cd248,0x1cd1a4,356,410,341,395)
pair('item mode',0x1cd278,0x1cd1c8,651,705,641,695)
pair('item mode',0x1cd2ac,0x1cd1ec,521,575,512,566)
pair('item mode',0x1cd5e4,0x1cd41c,385,415,370,400)
pair('item mode',0x1cd4e8,0x1cd444,496,550,481,535)
pair('item mode',0x1cd518,0x1cd468,631,685,618,670)
pair('item mode',0x1cd8ac,0x1cd6d0,238,268,230,258)
pair('item mode',0x1cd79c,0x1cd6f8,356,407,350,401)
pair('item mode',0x1cd7cc,0x1cd71c,651,705,641,695)
pair('item mode',0x1cd800,0x1cd740,481,535,466,520)

diff = {i for i,(a,b) in enumerate(zip(src,data)) if a!=b}
require(len(src)==len(data) and diff <= allowed, 'Unexpected bytes')
report = dict(size=len(src),changed_bytes=len(diff),changes=changes)
for kind,payload in [('Menu-v1.0.4c',data),('Rollback-v1.0.4b',src)]:
    path = out/('TrustyBell-'+kind+'.zip')
    with zipfile.ZipFile(path,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr(name,payload)
    with zipfile.ZipFile(path) as z:
        require(z.namelist()==[name] and z.read(name)==payload,kind)
    report[kind]=dict(executable=digest(payload),archive=digest(path.read_bytes()))
(AUDIT/'menu104c.json').write_text(json.dumps(report,indent=2),encoding='utf8')
print(len(changes),len(diff),report['Menu-v1.0.4c'])
