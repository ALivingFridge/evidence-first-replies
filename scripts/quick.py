"""Shortcuts for source-aware checks. No implicit writes or internet access."""
from pathlib import Path
import argparse,sys,json,re
sys.path.insert(0,str(Path(__file__).resolve().parent))
import delivery as d

def build(a):
    r=d.Review(a.root)
    checks=[]
    if a.cmd=='chart':
        where={}
        for s in a.where:
            k,sep,v=s.partition('=')
            d.need(sep and k and v and k not in where,'--where expects unique FIELD=VALUE')
            where[k]=v
        c=dict(kind='chart',file=a.file,source=a.csv,key=a.key,column=a.value,
               slide=a.slide,series=a.series,where=where,op=a.op)
        if a.part:c['part']=a.part
        checks.append(c)
    elif a.cmd=='form':
        data=d.decode(r.data(a.fields))
        d.need(isinstance(data,dict),'字段来源需为 JSON 对象')
        ext=Path(a.template).suffix.lower()
        d.need(ext in ('.docx','.pptx') and ext==Path(a.file).suffix.lower(),'只核对同格式 Word 或 PPT 模板')
        _,tracks,e=d._office_evidence(r.data(a.template),ext[1:])
        d.need(not any(e.omitted[k] for k in ('body','deep')),'模板过大')
        for row in e.body+e.deep:
            if row['track'] not in ('headers','footers','body','slides','notes','textboxes','footnotes','endnotes'):continue
            def fill(m):
                key=m[1].strip()
                d.need(key in data and '{{' not in str(data[key]),'字段缺失或含未展开标记 '+key)
                return d.scalar(data[key])
            txt,repl=re.subn(r'\{\{([^{}\r\n]{1,96})\}\}',fill,row['text'])
            if not repl:continue
            d.need(row['track'] not in ('textboxes','footnotes','endnotes'),'嵌套位置需用明示清单单独核对')
            checks.append(dict(kind='text',file=a.file,part=row['part'],track=row['track'],paragraph=row['text_index'],expect=txt))
        d.need(checks,'未发现可映射的模板段落')
    elif a.cmd=='copies':
        head,rows=d.decoded_table(r.data(a.manifest))
        d.need({'path','source'}<=set(head) and rows,'CSV needs path,source')
        keys=[d.safe_key(row['path']) for row in rows]
        d.need(len(set(keys))==len(keys),'路径重复')
        if a.exact:checks.append(dict(kind='inventory',file=a.file,members=keys))
        sep='!' if a.file.lower().endswith('.zip') else '/'
        for path,row in zip(keys,rows):
            checks.append(dict(kind='copy',file=a.file.rstrip('/')+sep+path,source=row['source']))
    return {'checks':checks},r.reads

def main():
    parser=argparse.ArgumentParser(description='Inspect by default. Use relative file paths. See references/checks.md.')
    sub=parser.add_subparsers(dest='cmd',required=True)
    ch=sub.add_parser('chart',help='check editable PPT chart against category and value columns in CSV')
    ch.add_argument('file');ch.add_argument('csv');ch.add_argument('key');ch.add_argument('value')
    ch.add_argument('--slide',type=int,required=True)
    ch.add_argument('--series',type=int,default=1)
    ch.add_argument('--part')
    ch.add_argument('--where',action='append',default=[])
    ch.add_argument('--op',choices=['unique','sum','count'],default='unique')
    f=sub.add_parser('form',help='compare a filled Word/PPT to a stable {{field}} template and JSON object')
    f.add_argument('file');f.add_argument('template');f.add_argument('fields')
    z=sub.add_parser('copies',help='verify originals via manifest CSV with path,source headers')
    z.add_argument('file');z.add_argument('manifest')
    z.add_argument('--exact',action='store_true')
    for p in (ch,f,z):
        p.add_argument('--root',default='.');p.add_argument('--html')
        p.add_argument('--redact',action='store_true');p.add_argument('--json',action='store_true')
        if p is not z:p.add_argument('--write-new',help='one new Office file, never overwrite')
    a=parser.parse_args()
    try:
        plan,inputs=build(a)
        flags=['-', '--root',a.root]
        for key in ('write_new','html','redact','json'):
            v=getattr(a,key,None)
            if v:flags.extend(['--'+key.replace('_','-')]+([] if v is True else [str(v)]))
        return d.main(plan,flags,source_pins=inputs)
    except Exception as exc:
        print(json.dumps({'status':'unknown','error':str(exc)},ensure_ascii=False))
        return 2
if __name__=='__main__':sys.exit(main())
