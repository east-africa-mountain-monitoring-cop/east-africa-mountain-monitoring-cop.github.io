#!/usr/bin/env python3
"""Generate a print-friendly complete programme directly from the built HTML.

Native <details> elements are read regardless of their open/closed state.
All abstract hyperlinks are preserved as absolute URLs in the PDF.
"""
import argparse
import html
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin

from lxml import html as lh
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate, Paragraph, KeepTogether, HRFlowable

def class_test(cls):
    return f'contains(concat(" ", normalize-space(@class), " "), " {cls} ")'

def txt(el):
    return ' '.join(el.text_content().split())

def inner(el, base):
    """Convert the supported programme HTML to ReportLab paragraph markup."""
    def walk(n):
        tag=n.tag.lower() if isinstance(n.tag,str) else ''
        text=html.escape(n.text or '')
        content=text+''.join(walk(c)+html.escape(c.tail or '') for c in n)
        if tag in ('strong','b'): return '<b>'+content+'</b>'
        if tag in ('em','i'): return '<i>'+content+'</i>'
        if tag=='br': return '<br/>'
        if tag=='a':
            href=n.get('href','')
            link=html.escape(urljoin(base.rstrip('/')+'/',href),quote=True)
            return f'<a href="{link}" color="#1f695f">{content}</a>'
        return content
    return re.sub(r'\s+',' ',walk(el)).strip()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('html',type=Path)
    p.add_argument('pdf',type=Path)
    p.add_argument('--site-url',default='https://east-africa-mountain-monitoring-cop.github.io')
    p.add_argument('--font-dir',type=Path,default=Path('/usr/share/fonts/truetype/dejavu'))
    a=p.parse_args()
    doc=lh.fromstring(a.html.read_bytes())
    days=doc.xpath(f'//section[{class_test("program-day")}]')
    if not days:
        raise SystemExit('No programme days found; check page template.')
    dates=doc.xpath(f'//span[{class_test("program-updated")}]//time/text()')
    if not dates or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',dates[0].strip()):
        raise SystemExit('No valid programme last-updated date found.')
    last_updated=dates[0].strip()
    day_dates=[datetime.strptime(txt(day.xpath('./div/span')[0]),'%A, %d %B %Y') for day in days]
    start,end=day_dates[0],day_dates[-1]
    if start.month==end.month and start.year==end.year:
        date_range=f'{start.day}–{end.day} {end:%B %Y}'
    else:
        date_range=f'{start.day} {start:%B %Y} – {end.day} {end:%B %Y}'
    eyebrows=doc.xpath('//div[contains(@class,"page-header--symposium")]//p[contains(@class,"eyebrow")]')
    conference=txt(eyebrows[0]) if eyebrows else 'GEOMountain Symposium'
    for name,suffix in [('DV',''),('DV-Bold','-Bold'),('DV-Italic','-Oblique'),('DV-BoldItalic','-BoldOblique')]:
        pdfmetrics.registerFont(TTFont(name,str(a.font_dir/f'DejaVuSans{suffix}.ttf')))
    pdfmetrics.registerFontFamily('DV',normal='DV',bold='DV-Bold',italic='DV-Italic',boldItalic='DV-BoldItalic')
    ink=colors.HexColor('#17313a')
    teal=colors.HexColor('#1f695f')
    muted=colors.HexColor('#5b6d73')
    line=colors.HexColor('#dce5e1')
    styles={}
    def st(name,size,leading,**kwargs):
        styles[name]=ParagraphStyle(name,fontName='DV',fontSize=size,leading=leading,textColor=ink,**kwargs)
    st('title',23,28,spaceAfter=4)
    st('sub',10,14,spaceAfter=7)
    st('day',14,18,spaceBefore=11,spaceAfter=4,keepWithNext=True)
    st('event',10.5,14,spaceBefore=7,spaceAfter=2)
    st('short',10.5,14,spaceBefore=5,spaceAfter=1)
    st('content',9.3,12.5,leftIndent=9,spaceAfter=5)
    st('poster',9.3,12.5,leftIndent=9,spaceAfter=3)
    st('posthead',9.5,13,leftIndent=9,spaceBefore=3,spaceAfter=3)
    st('track',10,13,leftIndent=9,spaceBefore=3,spaceAfter=2,keepWithNext=True)
    flow=[]
    def para(text,style='content'):
        return Paragraph(text,styles[style])
    flow.extend([para('<b>'+html.escape(conference)+'</b>','title'),
        para('Programme | '+html.escape(date_range),'sub'),
        para(f'<font color="#5b6d73">Last updated: {last_updated}</font>','sub'),
        HRFlowable(width='100%',color=line,thickness=.8,spaceAfter=3)])
    def content_blocks(el):
        markup=inner(el,a.site_url)
        if not markup: return []
        groups=re.split(r'(?:<br/>\s*){2,}',markup)
        result=[]
        for g in groups:
            g=g.strip()
            if not g:continue
            # Each individual poster gets its own paragraph to keep titles and names together.
            if g.startswith('<b>Posters</b>'):
                posters=[para(term.strip(),'poster')
                         for term in re.split(r'<br/>\s*',g[len('<b>Posters</b>'):])
                         if term.strip()]
                if posters:
                    result.append([para('<b>Posters</b>','posthead'),posters[0]])
                    result.extend([p] for p in posters[1:])
            else:
                result.append([para(g)])
        return result
    def render_item(item,parallel=False):
        timecls='parallel-track__time' if parallel else 'program-time'
        timenodes=item.xpath(f'./div[{class_test(timecls)}]')
        clock=txt(timenodes[0]) if timenodes else ''
        title_nodes=item.xpath('./details/summary|./div/h3|./div/h4|./div/details/summary')
        title=txt(title_nodes[0]) if title_nodes else ''
        # Parallel parent has its own title and recursively renders both tracks.
        if 'program-item--parallel' in item.get('class','').split():
            if title:
                flow.append(para(f'<font color="#1f695f">{html.escape(clock)}</font>  <b>{html.escape(title)}</b>','event'))
            for tr in item.xpath(f'./div//section[{class_test("parallel-track")}]'):
                heads=tr.xpath('./header/*')
                for node in heads:
                    is_title=node.tag=='h3' or 'parallel-track__label' in node.get('class','').split()
                    content=inner(node,a.site_url)
                    if is_title:
                        flow.append(para('<b>'+content+'</b>','track'))
                    elif content:
                        flow.append(KeepTogether([para(content)]))
                for sub in tr.xpath(f'.//article[{class_test("parallel-track__item")}]'):
                    render_item(sub,True)
            return
        if not title:
            raise SystemExit('Missing programme item title')
        paragraphs=item.xpath('./details/div/p|./div/p|./div/details/div/p')
        body=[]
        for q in paragraphs:body.extend(content_blocks(q))
        event=f'<font color="#1f695f">{html.escape(clock)}</font>  <b>{html.escape(title)}</b>'
        if body:
            # A heading is never separated from its first content paragraph.
            flow.append(KeepTogether([para(event,'event'),*body[0]]))
            flow.extend(KeepTogether(block) for block in body[1:])
        else:
            flow.append(para(event,'short'))
    for day in days:
        heading=day.xpath('./div/h2')
        date=day.xpath('./div/span')
        daytitle=html.escape(txt(heading[0]))
        datetext=html.escape(txt(date[0])) if date else ''
        flow.extend([para(f'<b>{daytitle}</b><br/><font size="9.5" color="#5b6d73">{datetext}</font>','day'),
            HRFlowable(width='100%',color=line,thickness=.8,spaceAfter=3)])
        for item in day.xpath(f'./div[{class_test("program-list")}]/article'):
            render_item(item)
    a.pdf.parent.mkdir(parents=True,exist_ok=True)
    def footer(canvas,doc):
        canvas.saveState()
        w,h=A4
        canvas.setStrokeColor(line);canvas.line(17*mm,16*mm,w-17*mm,16*mm)
        canvas.setFont('DV',8);canvas.setFillColor(muted)
        canvas.drawString(17*mm,11*mm,conference+'  |  '+date_range)
        canvas.drawRightString(w-17*mm,11*mm,f'{doc.page}')
        canvas.restoreState()
    out=SimpleDocTemplate(str(a.pdf),pagesize=A4,leftMargin=17*mm,rightMargin=17*mm,
                          topMargin=14*mm,bottomMargin=21*mm,
                          title=conference+' Programme',author='East Africa Mountain Monitoring CoP')
    out.build(flow,onFirstPage=footer,onLaterPages=footer)
    print(f'Wrote {a.pdf} from {a.html}; last updated {last_updated}.')
if __name__=='__main__': main()
