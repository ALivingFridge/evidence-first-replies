"""Conservative OOXML copy editing. No extraction to disk. Input checked before and after."""
from collections import defaultdict
from copy import copy
from io import BytesIO
from zipfile import ZipFile
from lxml import etree as ET
from archive_guard import CheckedZip
from ooxml_structure import _Package,_rel_id
from ooxml_evidence import SHEET

def check(ok,reason):
    if not ok:raise ValueError(reason)

def xml(raw):
    parser=ET.XMLParser(resolve_entities=False,no_network=True,load_dtd=False,huge_tree=False)
    r=ET.fromstring(raw,parser)
    check(not r.getroottree().docinfo.doctype,"不支持带 DTD 的文档")
    return r

def save(root):
    return ET.tostring(root,encoding='UTF-8',xml_declaration=True,standalone=True)

def pack(z,updates):
    target=BytesIO()
    with ZipFile(target,'w') as out:
        for key in z.members:
            check(not key.lower().startswith('_xmlsignatures/') and not key.lower().endswith('vbaproject.bin'),"不修改签名文件或宏")
            out.writestr(copy(z.members[key]),updates[key] if key in updates else z.read(key))
    return target.getvalue()

def workbook(raw,items):
    with CheckedZip(raw,nested=True) as z:
        pack0=_Package(z)
        main,book,ns=pack0.main('xlsx')
        names={i.get('name').casefold():pack0.linked_part(main,pack0.relations(main)[_rel_id(i)],'worksheet',SHEET+'worksheet+xml')
               for i in book.findall('.//{*}sheet')}
        roots={}
        seen={}
        for it in items:
            sheet,addr=it['cell'].rsplit('!',1)
            part=names[sheet.casefold()]
            if part not in roots:roots[part]=xml(z.read(part))
            if (part,addr) in seen:
                check(seen[(part,addr)]==it['new'],"冲突写入")
                continue
            seen[(part,addr)]=it['new']
            cell=roots[part].find(f".//{{*}}c[@r='{addr.upper()}']")
            check(cell is not None and cell.get('t','n')=='n' and cell.find('{*}f') is None,"只能改已有数值单元格")
            v=cell.find('{*}v')
            check(v is not None and v.text==it['old'],"目标单元格已变化")
            v.text=it['new']
        return pack(z,{k:save(v) for k,v in roots.items()})

def line(root,it):
    nodes=list(root.iter('{*}p'))
    p=nodes[it['paragraph']-1]
    check(not any(ET.QName(k.tag).localname in ('del','ins','fldSimple','instrText','fldChar','fld','txbxContent','drawing','br','tab','hyperlink')
                  for k in p.iter() if isinstance(k.tag,str)),"复杂段落需单独处理")
    runs=list(p.iter('{*}t'))
    old=it['old'];new=it['new']
    check(runs and ''.join(r.text or '' for r in runs)==old,"原文与定位不符")
    left=0
    while left<min(len(old),len(new)) and old[left]==new[left]:left+=1
    right=0
    while right<min(len(old),len(new))-left and old[-1-right]==new[-1-right]:right+=1
    stop=len(old)-right
    value=new[left:len(new)-right]
    cursor=0; inserted=False
    for r in runs:
        s=r.text or '';end=cursor+len(s)
        if (end>left and cursor<stop) or (stop==left and cursor<=left<=end and not inserted):
            r.text=s[:max(0,left-cursor)]+('' if inserted else value)+s[max(0,stop-cursor):]
            if r.text and r.text.strip()!=r.text:r.set('{http://www.w3.org/XML/1998/namespace}space','preserve')
            inserted=True
        cursor=end
    check(''.join(r.text or '' for r in runs)==new,'段落回读不符')

def rewrite(raw,name,items):
    if name.lower().endswith('.xlsx'):return workbook(raw,items)
    with CheckedZip(raw,office_kind=name.lower().rsplit('.',1)[-1]) as z:
        roots={};books=defaultdict(list)
        for it in items:
            part=it['part']
            if part not in roots:roots[part]=xml(z.read(part))
            if it['type']=='line':
                line(roots[part],it)
                continue
            check(it['type']=='chart','未知修复类型')
            series=list(roots[part].iter('{*}ser'))[it['series']-1]
            values=series.findall(".//{*}val/{*}numRef/{*}numCache/{*}pt[@idx='%s']/{*}v"%it['point'])
            check(len(values)==1 and values[0].text==it['oldcache'],"缓存原值不匹配")
            values[0].text=it['new']
            books[it['book']].append(it)
        updates={k:save(v) for k,v in roots.items()}
        for k,v in books.items():updates[k]=workbook(z.read(k),v)
        return pack(z,updates)
