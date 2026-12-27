"""Check print meshes, make a generic 3MF plate and draw the true-size check sheet."""
from collections import Counter
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import struct

def mesh(name):
    data = Path(f'print/{name}.stl').read_bytes()
    count, = struct.unpack_from('<I',data,80)
    assert len(data)==84+50*count
    vertices, edges, faces = {}, Counter(), []
    volume = 0
    for tri in struct.iter_unpack('<12fH',data[84:]):
        coords = [tuple(round(n,5) for n in tri[i:i+3]) for i in (3,6,9)]
        ids = [vertices.setdefault(p,len(vertices)) for p in coords]
        assert len(set(ids))==3, (name,'degenerate triangle',ids)
        edges.update(zip(ids,ids[1:]+ids[:1]))
        faces.append(ids)
        (a,b,c),(d,e,f),(g,h,i) = coords
        volume += (a*(e*i-f*h)+b*(f*g-d*i)+c*(d*h-e*g))/6
    assert all(n==1 and edges[v,u]==1 for (u,v),n in edges.items()), (name,'mesh seam')
    assert min(z for x,y,z in vertices)==0 and volume>0
    print(f'{name:8} {count:6} triangles   {volume/1000:5.2f} cm³   closed')
    return vertices,faces

def plate(filename, inserts):
    resources,items=[],[]
    for idx,(name,dx,dy) in enumerate([('base',10,7),('lid',10,73),*inserts],1):
        vertices,faces = mesh(name)
        points=''.join(f'<vertex x="{x}" y="{y}" z="{z}"/>' for x,y,z in vertices)
        triangles=''.join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a,b,c in faces)
        resources.append(f'<object id="{idx}" type="model" name="{name}"><mesh><vertices>{points}</vertices><triangles>{triangles}</triangles></mesh></object>')
        items.append(f'<item objectid="{idx}" transform="1 0 0 0 1 0 0 0 1 {dx} {dy} 0"/>')
    with ZipFile(filename,'w',ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml','<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
        z.writestr('_rels/.rels','<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
        z.writestr('3D/3dmodel.model','<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"><resources>'+''.join(resources)+'</resources><build>'+''.join(items)+'</build></model>')

def template():
    board,win,port,grid,*holes = [list(map(float,l.split())) for l in Path('layout.txt').read_text().splitlines()]
    w,d,W,D,H,split,z = board
    x,y,width,height,r,seat = win
    cy,cw,low,high = port
    cx,cy_led,dx,dy,cols,rows=grid
    dots=''.join(f'<circle cx="{cx+dx*(i-(cols-1)/2):.3f}" cy="{d-cy_led-dy*(j-(rows-1)/2):.3f}" r=".75"/>'
                 for i in range(int(cols)) for j in range(int(rows)))
    marks=''.join(f'<circle cx="{u}" cy="{d-v}" r="1.6"/><path d="M{u-2.2},{d-v}h4.4 M{u},{d-v-2.2}v4.4"/>' for u,v in holes)
    Path('fit-check.svg').write_text(f'''<svg xmlns="http://www.w3.org/2000/svg" width="210mm" height="297mm" viewBox="0 0 210 297">
    <rect width="210" height="297" fill="white"/>
    <g font-family="DejaVu Sans,sans-serif" fill="#182a3a" font-size="3.5">
      <text x="22" y="25" font-size="4" fill="#007978" font-weight="bold" letter-spacing=".6">UNO Q   /   S300 EQUALISER</text>
      <text x="22" y="38" font-size="8" font-weight="bold">Check the fit before printing</text>
      <text x="22" y="49">Print on A4 paper at 100% with scaling disabled. Check the reference line with a ruler.</text>
      <path d="M22,58v4m0,-2h50m0,-2v4" fill="none" stroke="#182a3a" stroke-width=".3"/>
      <text x="76" y="61">50 mm</text>
      <text x="22" y="78" font-weight="bold" font-size="4.5">01    Board and display</text>
      <g transform="translate(28,91)" stroke="#142c3a" stroke-width=".2" fill="none">
        <rect width="{w}" height="{d}" stroke-dasharray="1 .7"/>
        <rect x="{x}" y="{d-y-height}" width="{width}" height="{height}" rx="{r}" stroke="#007978" stroke-width=".35"/>
        {marks}
        <path d="M0,{d-cy-cw/2}v{cw}" stroke="#d07634" stroke-width="1"/>
        <g fill="#007978" stroke="none" text-anchor="middle" font-size="3">
          <g fill="#a6d9d6">{dots}</g>
          <text x="{x+width/2}" y="{d-y-height-4}">{width:g} × {height:g} mm</text>
          <text transform="translate(-3,{d-cy}) rotate(-90)" fill="#b6571d">USB-C</text>
        </g>
      </g>
      <text x="110" y="96">Unplug the board first. Cut along</text>
      <text x="110" y="102">the dashed rectangle and remove</text>
      <text x="110" y="108">the panel inside the green line.</text>
      <text x="110" y="119">Hold the paper level above the PCB.</text>
      <text x="110" y="125">Align its lower and left edges with</text>
      <text x="110" y="131">the board. Check all four hole centres</text>
      <text x="110" y="137">and all four corners of the LED grid.</text>
      <text x="22" y="168" font-weight="bold" font-size="4.5">02    USB-C end</text>
      <g transform="translate(28,184)" stroke="#182a3a" stroke-width=".2" fill="none">
        <rect width="{D}" height="{H}"/>
        <path d="M0,{H-split}h{D} M{(D-d)/2},{H-z}h{d}" stroke-dasharray="1 .7"/>
        <rect x="{(D-d)/2+d-cy-cw/2}" y="{H-high}" width="{cw}" height="{high-low}" stroke="#d07634" stroke-width=".35" fill="white"/>
        <text x="{(D-d)/2+d-cy}" y="{H-(high+low)/2+1}" text-anchor="middle" font-size="2.8" stroke="none" fill="#b6571d">USB-C</text>
      </g>
      <text x="110" y="185">Look into the socket from the left.</text>
      <text x="110" y="191">Align the underside of the PCB with</text>
      <text x="110" y="197">the lower dashed line, centred.</text>
      <text x="110" y="207">The orange rectangle should clear</text>
      <text x="110" y="213">the plug including its plastic body.</text>
      <path d="M22,234h166" stroke="#acc0c5" stroke-width=".3"/>
      <text x="22" y="245" font-weight="bold">If anything is off</text>
      <text x="22" y="253">Measure from the left and bottom PCB edges in the top view. Record the LED grid bounds</text>
      <text x="22" y="259">and USB-C centre in millimetres. The case source uses these same reference edges.</text>
    </g></svg>''')

if __name__=='__main__':
    plate('UNO-Q-solid.3mf', [('window',69,8)])
    plate('UNO-Q.3mf', [('grille',69,8),('pixels',69,38)])
    template()
