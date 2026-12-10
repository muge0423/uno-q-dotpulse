# -*- coding: utf-8 -*-
"""Check the PDF backup against the slide count, aspect ratio, and running footer."""
from pathlib import Path
import json,re,sys
from pypdf import PdfReader
from PIL import Image
here=Path(__file__).resolve().parents[2]
e=here/'evidence'/'slides'/('draft_render' if '--draft' in sys.argv else 'final_render')
pdf=PdfReader(e/'print-test.pdf')
rows=[]
for n,p in enumerate(pdf.pages,1):
    media=p.mediabox; tx=p.extract_text() or ''
    ok=bool(re.search(str(n).zfill(2)+r'\s*/\s*12',tx))
    rows.append({'page':n,'width_pt':float(media.width),'height_pt':float(media.height),'chars':len(tx),'footer_found':ok})
    assert abs(float(media.width)/float(media.height)-16/9)<.002 and len(tx)>60 and ok, rows[-1]
assert len(pdf.pages)==12
(e/'print-layout.json').write_text(json.dumps(rows,indent=2),encoding='utf8')
for idx in range(1,4):
    path=e/('contact-'+str(idx)+'.jpg')
    with Image.open(path) as im:
        im.thumbnail((850,479),Image.Resampling.LANCZOS)
        im.save(e/('review-'+str(idx)+'.jpg'),quality=88)
print('12 printed pages: 16:9; page number and extractable text verified on every page.')