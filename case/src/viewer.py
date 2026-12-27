"""Build a portable viewer from the print meshes. Run from the case directory."""
from pathlib import Path
import base64
import json
import struct
from package import mesh

def encode(fmt, items):
    pack = struct.Struct('<' + fmt).pack
    return base64.b64encode(b''.join(pack(*p) for p in items)).decode('ascii')

def build():
    board, window = [list(map(float, line.split())) for line in Path('layout.txt').read_text().splitlines()[:2]]
    w,d,W,D,H,split,z = board
    seat = window[-1]
    parts = {}
    for name in ('base','lid','grille','pixels','window'):
        positions, triangles = mesh(name)
        height = max(p[2] for p in positions)
        def assembled(x,y,z):
            if name=='lid':
                y,z = d-y,H-z
            elif name!='base':
                z += seat-height
            return x-w/2,y-d/2,z-H/2
        assert len(positions)<65536
        parts[name] = [encode('fff',(assembled(*p) for p in positions)),encode('HHH',triangles)]
    template = Path('src/viewer.html').read_text()
    html = template.replace('__PARTS__', json.dumps(parts)).replace('__SIZE__', json.dumps([W,D,H]))
    Path('UNO-Q-viewer.html').write_text(html)
if __name__=='__main__':
    build()
