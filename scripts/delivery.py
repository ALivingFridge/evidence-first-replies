"""Compare a delivery to declared requirements and independent sources, without a service.

Use Python 3.10+. Reads use the standard library; --write-new needs lxml.
Only explicit, unambiguous edits to a new file are supported. See references/checks.md.
"""
from __future__ import annotations

import argparse
import csv
from decimal import Decimal
from hashlib import sha256
from html import escape
import io
import json
import os
from pathlib import Path
import re
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from archive_guard import CheckedZip, ArchiveIssue, MAX_MEMBER_BYTES
from ooxml_probe import _raw_input, _office_evidence
from ooxml_structure import _ProbeIssue, _Package
from ooxml_evidence import _source_vector, _workbook_sheets, _number, Evidence

class Gap(Exception):
    """Insufficient or ambiguous evidence. Never interpreted as a successful check."""

def need(condition, message):
    if not condition:
        raise Gap(message)

def unique(pairs):
    out = {}
    for k, v in pairs:
        need(k not in out, "JSON 键重复")
        out[k] = v
    return out

def decode(raw):
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique,
                      parse_float=Decimal, parse_constant=lambda _: need(False, "数值非法"))

def safe_key(key):
    need(isinstance(key, str) and key and not any(c in key for c in ("\\", "\0", "!", ":"))
         and all(p and p not in (".", "..") for p in key.split("/")), "限根目录内的相对路径")
    return key

def check_path(root, name):
    p = root
    for part in safe_key(name).split("/"):
        p = p / part
        need(not p.is_symlink(), "不跟随符号链接")
    return p

def output(path, data):
    p = Path(path).absolute()
    need(p.parent.is_dir() and p.parent.resolve() == p.parent, "输出目录必须存在，不能经过链接或 ..")
    with os.fdopen(os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'wb') as f:
        f.write(data)

def scalar(n):
    need(isinstance(n, (int,str,Decimal,float)) and not isinstance(n,bool) and str(n).strip(), "需要非空单值")
    return str(n)

def number(n):
    x=_number(str(n))
    need(x is not None and x.is_finite() and abs(x.adjusted())<100, "需要有限十进制数")
    return x

def at(name):
    need(isinstance(name,str) and "!" in name, "位置需要表名!单元格")
    tab, cell = name.rsplit("!",1)
    need(tab and re.fullmatch(r"[A-Za-z]{1,3}[1-9][0-9]{0,6}",cell), "单元格位置不合法")
    return tab.casefold(), cell.upper()

def grid(data):
    with CheckedZip(data,nested=True) as z:
        e=Evidence()
        result=_workbook_sheets(_Package(z),e)
    need(not e.unverified, "工作表提取不完整")
    return result

def decoded_table(data):
    need(len(data) < 8*1024*1024,"表格超出读取上限")
    stream=csv.reader(io.StringIO(data.decode("utf-8-sig"),newline=""),strict=True)
    head=next(stream,[])
    need(len(head)>0 and len(head)==len(set(head)) and all(k.strip() for k in head), "表头为空或重复")
    rows=[]
    for i,row in enumerate(stream,2):
        if not row:continue
        need(len(row)==len(head) and i<=50001, "表格行长不符或记录过多")
        rows.append(dict(zip(head,row)))
    return head,rows

def selected(data, spec):
    head,rows=decoded_table(data)
    filters=spec.get("where",{})
    need(isinstance(filters,dict) and all(k in head for k in filters),"筛选字段不存在")
    return [r for r in rows if all(r[k]==scalar(v) for k,v in filters.items())]

def source_text(spec):
    if isinstance(spec,dict):
        return str(spec.get('source',''))+' '+str(spec.get('key', spec.get('cell',spec.get('column',''))))
    return "清单明示值"

def hash_data(data):
    return sha256(data).hexdigest()

def cell_value(data, where):
    tab,addr=at(where)
    books=grid(data)
    need(tab in books, "数据表不存在")
    kind,v,calc=books[tab].get(addr,(None,None,False))
    need(not calc and kind!='e' and v is not None,"不能把公式缓存、错误值或空值当来源")
    return v

def ledger(data,c):
    src=selected(data,c)
    need(src,"来源没有符合条件的记录")
    op=c.get('op','unique')
    need(op in ['unique','sum','count'], "不支持的台账汇总")
    key=c['key']; col=c.get('column')
    out={}
    for row in src:
        label=scalar(row[key])
        val=1 if op=='count' else number(row[col])
        need(op!='unique' or label not in out, "来源分类重复，需指定汇总口径")
        out[label]=out.get(label,0)+val
    return out

def line_get(e,tracks,c):
    group=c['track']
    need(group in ['headers','footers','body','textboxes','footnotes','endnotes','notes','slides','plain'], "未支持的文本位置")
    rows=[r for r in e.body+e.deep if r["track"]==group]
    if c.get('part'):
        rows=[r for r in rows if r['part']==c['part']]
    if 'slide' in c:
        sp=[r['part'] for r in tracks.get('slides',[]) if r['order']==c['slide']]
        need(len(sp)==1, "目标幻灯片不存在")
        rows=[r for r in rows if r.get('owner_part',r['part'])==sp[0]]
    if 'paragraph' in c:
        rows=[r for r in rows if r.get('text_index')==c['paragraph']]
    return rows

class Review:
    def __init__(self, root, overlay=None):
        self.root = Path(root).resolve(strict=True)
        self.store = dict(overlay or {})
        self.reads = {}
        self.reports = {}
        self.edits = []
        self.items = []
        self.total = 0
        self.parsed = {}

    def path(self,key):
        return check_path(self.root,key)

    def data(self,key):
        need(isinstance(key,str),"需要文件名")
        if key not in self.store:
            if '!' in key:
                base,name=key.split('!',1)
                need(base.lower().endswith('.zip'),"只读一层 ZIP 成员")
                safe_key(name)
                with CheckedZip(self.data(base)) as z:
                    if name not in z.members:raise FileNotFoundError(name)
                    raw=z.read(name,limit=MAX_MEMBER_BYTES)
            else:
                p=self.path(key)
                if not p.exists():raise FileNotFoundError(key)
                raw=_raw_input(p)
            self.total+=len(raw)
            need(self.total <= 128*1024*1024,"总读取量超出上限")
            self.store[key]=raw
        raw=self.store[key]
        if key not in self.reads:self.reads[key]=hash_data(raw)
        return raw

    def expect(self,spec):
        if not isinstance(spec,dict):return scalar(spec)
        allowed={'source','cell','key','column','where','op'}
        need(set(spec)<=allowed, "取值字段未知")
        key=spec["source"]
        raw=self.data(key)
        if key.lower().endswith('.json'):
            need(set(spec)=={'source','key'}, "JSON 需要唯一键")
            return scalar(decode(raw)[spec['key']])
        if key.lower().endswith('.xlsx'):
            need(set(spec)=={'source','cell'}, "Excel 需要明确单元格")
            return scalar(cell_value(raw,spec['cell']))
        need(key.lower().endswith('.csv') and 'cell' not in spec and 'key' not in spec, "不支持的来源")
        rows=selected(raw,spec)
        need(rows,"没有匹配的台账行")
        op=spec.get('op','unique')
        if op=='count':return str(len(rows))
        col=spec['column']
        if op=='sum':return str(sum(number(r[col]) for r in rows))
        need(op=='unique' and len(rows)==1,"台账没有唯一匹配行")
        return scalar(rows[0][col])

    def add(self,status,location,message,actual=None,want=None,repair=None):
        row={'check':self.index,'file':self.file,'kind':self.kind,'status':status,
             'at':location,'why':message}
        if actual is not None:row['actual']=actual
        if want is not None:row['expect']=want
        if repair is not None and status=='mismatch' and '!' not in self.file:
            self.edits.append(dict(file=self.file,**repair))
            row['can_patch']=True
        self.items.append(row)

    def compare(self,ok,*args,**kwargs):
        self.add('match' if ok else 'mismatch',*args,**kwargs)

    def document(self):
        if self.file in self.parsed:return self.parsed[self.file]
        ext=self.file.lower().rsplit('.',1)[-1]
        if ext in ('md','txt'):
            e=Evidence()
            for i,text in enumerate(self.raw.decode('utf-8-sig').splitlines(),1):
                e.add('body','plain',self.file,f'line[{i}]',text,text_index=i)
            tracks={}
        else:
            need(ext in ['docx','pptx','xlsx'],"需要 Office、Markdown 或 TXT 文件")
            _,tracks,e=_office_evidence(self.raw,ext)
        need(not any(e.omitted[k] for k in ('body','deep')), "内容提取不完整")
        self.parsed[self.file]=(tracks,e)
        return tracks,e

    def text(self,c):
        tracks,e=self.document()
        exp=self.expect(c["expect"])
        prefix=scalar(c['prefix']) if c.get('prefix') not in (None,'') else ''
        suffix=scalar(c['suffix']) if c.get('suffix') not in (None,'') else ''
        rows=line_get(e,tracks,c)
        location=c.get('part',c['track'])+(' / '+str(c['slide']) if 'slide' in c else '')
        target=prefix+exp+suffix
        mode=c.get('match','exact')
        need(mode in ('exact','contains'),"未知文本匹配方式")
        selected_rows=[r for r in rows if r['text'].startswith(prefix) and r['text'].endswith(suffix)]
        bound=bool(prefix or suffix or 'paragraph' in c)
        matches=[r for r in selected_rows if (target in r['text'] if mode=='contains' else r['text']==target)]
        if bound and len(selected_rows)>1 and len(matches)!=len(selected_rows):
            self.add('unknown',location,'有多处同名字段且值不同，需指定部件或段落',len(selected_rows),target)
            return
        if matches:
            r=matches[0]
            self.compare(True,r['part']+' '+r['location'],'已找到要求的内容',r['text'],target)
            return
        if len(selected_rows)==1 and bound:
            r=selected_rows[0]
            repair=None
            if c['track'] not in ('plain','textboxes','footnotes','endnotes') and mode=='exact':
                repair=dict(type='line',part=r['part'],paragraph=r['text_index'],old=r['text'],new=target)
            self.compare(False,r['part']+' '+r['location'],'字段内容不符',r['text'],target,repair)
        else:
            self.compare(False,location,'指定位置缺少必要文字',None,target)

    def cell(self,c):
        tab,addr=at(c['cell'])
        want=self.expect(c['expect'])
        f=c.get('type','text')
        need(f in ('number','text','formula'),"未知单元格类型")
        need(self.file.lower().endswith('.xlsx'),"需要 xlsx 文件")
        if self.file not in self.reports:self.reports[self.file]=grid(self.raw)
        book=self.reports[self.file]
        if tab not in book or addr not in book[tab]:
            self.compare(False,c['cell'],'缺少指定表或单元格',None,want)
            return
        kind,actual,formula=book[tab][addr]
        if f=='formula':
            need(want.startswith('='),"请提供带等号的公式")
            if not formula:
                self.compare(False,c['cell'],'公式缺失或已被写成常数',actual,want)
                return
            with CheckedZip(self.raw,nested=True) as z:
                pack=_Package(z)
                _,workbook,ns=pack.main('xlsx')
                from ooxml_structure import _rel_id
                sheet=next(x for x in workbook.findall('.//{*}sheet') if x.get('name','').casefold()==tab)
                # Use the relationship resolved by the structural validator.
                rel=pack.relations(pack.main('xlsx')[0])[_rel_id(sheet)]
                from ooxml_evidence import SHEET
                part=pack.linked_part(pack.main('xlsx')[0],rel,'worksheet',SHEET+'worksheet+xml')
                formula_text=pack.xml(part).find(f".//{{*}}c[@r='{addr}']/{{*}}f")
                need(formula_text is not None and formula_text.text, "共享公式或无法定位")
                actual='='+formula_text.text
                self.compare(actual==want,c['cell'],'核对公式文本，未重算',actual,want)
                return
        need(not formula and kind!='e', "不能使用公式缓存或错误值")
        same=actual==want
        patch=None
        if f=='number':
            y=number(want)
            try:same=kind=='n' and number(actual)==y
            except Gap:same=False
            if kind=='n' and actual is not None:
                patch=dict(type='cell',cell=c['cell'],old=actual,new=str(y))
        self.compare(same,c['cell'],'按工作表与单元格核对',actual,want,patch)

    def chart(self,c):
        tracks,e=self.document()
        need(self.file.lower().endswith('.pptx'),"需要 PPTX")
        need(c['source'].lower().endswith('.csv'), "图表按 CSV 核对")
        expected=ledger(self.data(c['source']),c)
        slide=[r['part'] for r in tracks['slides'] if r['order']==c['slide']]
        if not slide:
            self.compare(False,str(c['slide']),'未找到指定页')
            return
        parts={r['part'] for r in e.chart_checks if r['owner_part']==slide[0]}
        if 'part' in c:parts&={c['part']}
        if not parts:
            self.compare(False,slide[0],'缺少原生图表或未找到指定图表')
            return
        need(len(parts)==1,"同页有多个图表，请指定 part")
        part=next(iter(parts));series=c.get('series',1)
        pairs={p['point_index']:p for p in e.numeric_pairs if p['part']==part and p['series']==series and p['role']=='val'}
        cats=[r for r in e.deep if r['part']==part and r.get('series')==series and r.get('role')=='cat' and 'point_index' in r]
        if not cats or not pairs:
            self.add('unknown',part,'分类、缓存与内嵌工作簿无法可靠配对')
            return
        need(not e.unverified and not e.omitted['unverified'], "存在未配对的图表或单元格，需独立核验")
        labels={r['point_index']:r for r in cats}
        need(len(cats)==len(labels)==len(pairs) and set(pairs)==set(labels)==set(range(len(labels))),"图表分类与数值点数量不一致")
        need(len({r['text'] for r in cats})==len(cats),"图表分类有重名")
        found=set()
        for index in sorted(pairs):
            p=pairs[index];tag=labels[index];label=tag['text']
            cell=p['sheet']+'!'+p['cell']
            loc=part+' / '+label+' / '+cell
            cat_cells=_source_vector(tag['formula'])
            need(cat_cells and len(cat_cells[1])==len(labels), "分类引用无法定位")
            label_cell=cat_cells[1][index]
            check=[r for r in e.deep if r['track']=='embedded_workbook' and r.get('sheet','').casefold()==cat_cells[0].casefold() and
                   r['part'].startswith(p['workbook_part']+'!/') and r.get('address')==label_cell]
            if len(check)!=1 or 'formula' in check[0]:
                self.add('unknown',loc,'无法读取内嵌分类的原始值')
                continue
            if check[0]['text']!=label:
                self.compare(False,loc,'图表的分类名称与底表不一致',check[0]['text'],label)
                continue
            found.add(label)
            if label not in expected:
                self.compare(False,loc,'分类在指定台账中不存在',label,None)
                continue
            actual=[p['cached_value'],p['workbook_value']]
            want=str(expected[label])
            same=all(number(v)==number(want) for v in actual)
            patch=dict(type='chart',part=part,book=p['workbook_part'],series=series,point=index,
                       cell=cell,oldcache=actual[0],old=actual[1],new=want)
            self.compare(same,loc,'按分类对照图表、内嵌表和台账',actual,want,patch)
        for key in sorted(expected.keys()-found):
            self.compare(False,part+' / '+key,'台账分类缺失或没有可靠对应',None,str(expected[key]))

    def table(self,c):
        key,col=c['key'],c['column']
        target=ledger(self.data(c['source']),c)
        got=ledger(self.raw,dict(key=key,column=col))
        for label in sorted(set(target)|set(got)):
            self.compare(label in target and label in got and target[label]==got[label],
                         label+' / '+col,'按键核对汇总',str(got.get(label)),str(target.get(label)))


    def inventory(self,c):
        entries=c['members']
        need(isinstance(entries,list) and all(safe_key(x) for x in entries) and len(set(entries))==len(entries),"清单格式或重复路径异常")
        required=set(entries)
        if self.file.lower().endswith('.zip'):
            with CheckedZip(self.data(self.file)) as z:
                got=set(z.members)
                for key in got:z.read(key)
        else:
            folder=self.path(self.file)
            if not folder.is_dir():
                self.compare(False,self.file,'没有交付目录')
                return
            got=set()
            for base,dirs,files in os.walk(folder,onerror=lambda err: (_ for _ in ()).throw(err)):
                for n in dirs+files:
                    p=Path(base)/n
                    need(not p.is_symlink() and (p.is_dir() or p.is_file()),"目录有链接或特殊文件")
                    if p.is_file():got.add(str(p.relative_to(folder)))
                    need(len(got)<8192,"交付目录过大")
        self.compare(got==required,self.file,'逐件核对清单',{'extra':sorted(got-required),'missing':sorted(required-got)},sorted(required))

    def receipt(self,c):
        got=decode(self.data(c['source']))
        field=c['where']
        need(isinstance(got,list) and isinstance(field,dict) and field,"需要回执数组和生效条件")
        records=[r for r in got if isinstance(r,dict) and all(r.get(k)==v for k,v in field.items()) and r.get('sha256')==hash_data(self.raw)]
        need(len(records)==1,"没有唯一的同版本、同环境、同文件回执")
        self.compare(records[0].get('result')==c['expect'],self.file,
                     '按文件指纹和指定条件匹配回执',records[0].get('result'),c['expect'])

    def assess(self,c):
        schemas={'cell':'cell type expect','text':'track part slide paragraph match prefix suffix expect',
            'chart':'slide part series source key column where op','table':'source key column where op',
            'copy':'source','receipt':'source where expect','exists':'','inventory':'members'}
        need(self.kind in schemas and set(c)<={'kind','file','name',*schemas[self.kind].split()}, "未知检查类型或参数")
        if self.kind in ('chart','copy','table','receipt'):
            need(self.file!=c['source'], '不得用成品自身作为独立来源')
        if self.kind in ('text','cell') and isinstance(c.get('expect'),dict):
            need(self.file!=c['expect'].get('source'), '不得用成品自身作为独立来源')
        if self.kind=='inventory':
            return self.inventory(c)
        try:self.raw=self.data(self.file)
        except FileNotFoundError:
            self.compare(False,self.file,'缺少交付文件')
            return
        if self.kind=='exists':
            self.compare(bool(self.raw),self.file,'仅核对非空文件',len(self.raw))
        elif self.kind=='copy':
            need(self.file!=c['source'],"原件与副本需分开")
            source=hash_data(self.data(c['source']))
            self.compare(hash_data(self.raw)==source,self.file,'与原件逐字节比对',hash_data(self.raw),source)
        else:
            getattr(self,self.kind)(c)

    def run(self,plan):
        need(isinstance(plan,dict) and set(plan)<={'checks','version'} and plan.get('version',1)==1, "清单格式或版本不支持")
        checks=plan["checks"]
        need(isinstance(checks,list) and 1<=len(checks)<=512, "需要 1 到 512 项检查")
        for i,c in enumerate(checks,1):
            need(isinstance(c,dict) and isinstance(c.get('file'),str) and isinstance(c.get('kind'),str),"检查项需有 file、kind")
            self.file,self.kind,self.index=c['file'],c['kind'],i
            old_len=len(self.items)
            try:self.assess(c)
            except FileNotFoundError as exc:
                self.add('unknown',self.file,'缺少依据文件 '+str(exc))
            except (Gap,ArchiveIssue,_ProbeIssue,ValueError,KeyError,TypeError,OSError,AttributeError,StopIteration,ArithmeticError,csv.Error) as exc:
                self.add('unknown',self.file,'不能核验 '+str(exc))
                if isinstance(exc, ArchiveIssue) and exc.limit_info:
                    self.items[-1]['limit_info'] = exc.limit_info
            if len(self.items)==old_len:self.add('unknown',self.file,'没有有效检查点')
            for r in self.items[old_len:]:
                r['basis']=c.get('source',source_text(c.get('expect'))) if self.kind not in ('exists','inventory') else '交付清单'
                if 'name' in c:r['name']=str(c['name'])
        return self.result()

    def result(self):
        counts={k:sum(r['status']==k for r in self.items) for k in ('match','mismatch','unknown')}
        outcome='mismatch' if counts['mismatch'] else 'unknown' if counts['unknown'] else 'match'
        return dict(schema=1,scope='仅按明示清单核验。不推断其他要求、公式重算结果、实际渲染或外部提交。',status=outcome,
                    counts=counts,files_sha256=self.reads,items=self.items)

    def repair(self,plan):
        from delivery_patch import rewrite
        result=self.result()
        need(not result['counts']['unknown'] and result['counts']['mismatch']>0,"修复要求存在明确错项且没有未核验项")
        need(all(x.get('can_patch') for x in self.items if x['status']=='mismatch'),"包含不可安全自动修复的项目")
        targets={x['file'] for x in self.edits}
        need(len(targets)==1,'每次只对一个文件执行另存修复')
        name=next(iter(targets))
        updated=rewrite(self.data(name),name,self.edits)
        revised=Review(self.root,{name:updated}).run(plan)
        need(revised['status']=='match' and revised['counts']['match']==len(self.items),'修复后未通过清单，未输出')
        return name,updated

def status_label(s):
    return {'match':'符合','mismatch':'不符','unknown':'待核'}[s]

def view(r,redact):
    def h(s):
        if isinstance(s,(list,dict)):s=json.dumps(s,ensure_ascii=False)
        return escape(str(s if s is not None else '—'),quote=True)
    def counts(a):
        return ''.join(f'<span>{status_label(s)} <b>{n}</b></span>' for s,n in a['counts'].items())
    display='<p>'+counts(r)+'</p>'
    if 'recheck' in r:display+='<h2>新文件复查</h2><p>'+counts(r['recheck'])+'</p>'
    if redact:
        display+='<p>共享摘要仅保留汇总数量。</p>'
    else:
        def row(x):
            return ('<tr><td class="'+x['status']+'">'+status_label(x['status'])+'</td><td>'+h(x['file'])+
                '<br>'+h(x['at'])+'</td><td>'+h(x['actual'] if 'actual' in x else None)+'</td><td>'+
                h(x.get('expect'))+'<br><small>'+h(x['basis'])+'</small></td><td>'+h(x['why'])+'</td></tr>')
        display+='<p>仅限本地复核。图表实值依次为图表缓存和内嵌表。</p>'
        display+='<table><tr><th>结论</th><th>文件与位置</th><th>实值</th><th>应有值与来源</th><th>依据</th></tr>'
        display+=''.join(row(i) for i in sorted(r['items'],key=lambda x:x['status']=='match'))+'</table>'
        display+='<details><summary>SHA-256</summary><pre>'+h(r['files_sha256'])+'</pre></details>'
    return """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline';base-uri 'none'">
<title>交付核验</title><style>body{background:#f3f7f7;color:#12344a;font:17px/1.65 system-ui;
max-width:1160px;margin:5vh auto;padding:0 3vw}h1{font-size:34px;margin:8px 0}span{display:inline-block;
margin-right:2em}b{font-size:30px}table{width:100%;background:white;border-collapse:collapse}
td,th{padding:14px 12px;border-bottom:1px solid #cedde3;overflow-wrap:anywhere;text-align:left}
pre{white-space:pre-wrap;overflow-wrap:anywhere}.mismatch{color:#a73b04;font-weight:700}.unknown{color:#91600c;font-weight:700}
th,small{color:#4a6879}details{margin:18px 0}td:first-child{white-space:nowrap}</style><main>
<small>EFR　 /　 EVIDENCE-FIRST REPLIES</small><h1>交付核验</h1>"""+display+'<p>'+h(r['scope'])+'</p></main></html>'

def main(plan_override=None, flags=None, source_pins=None):
    ap=argparse.ArgumentParser(description="Check explicit delivery requirements. Default read-only; see references/checks.md.")
    ap.add_argument("plan",help="UTF-8 JSON file or - for stdin")
    ap.add_argument("--root",default=".",help="base of all paths in the plan (default cwd)")
    ap.add_argument("--write-new",help="explicitly request a new corrected copy of one file, never overwrite")
    ap.add_argument("--html")
    ap.add_argument("--redact",action="store_true",help="counts-only HTML. stdout is still private.")
    ap.add_argument("--json",action="store_true",help="include matching rows in stdout")
    args=ap.parse_args(flags)
    try:
        need(not args.redact or args.html,"--redact 需要 --html")
        raw=(sys.stdin.buffer.read(2_000_001) if args.plan=="-" else _raw_input(Path(args.plan))) if plan_override is None else json.dumps(plan_override,ensure_ascii=False).encode()
        need(len(raw)<=2_000_000,"清单过大")
        plan=decode(raw)
        review=Review(args.root)
        if source_pins:
            for key,pin in source_pins.items():
                need(hash_data(review.data(key))==pin,'依据文件在核验前变动')
        r=review.run(plan)
        r['plan_sha256']=hash_data(raw)
    except (KeyError,TypeError,ValueError,OSError,Gap,ArchiveIssue,RecursionError) as e:
        print(json.dumps({'status':'unknown','error':str(e)},ensure_ascii=False))
        return 2
    final=r
    if args.write_new:
        try:
            if r['status']=='match':
                targets={x['file'] for x in review.items}
                need(len(targets)==1 and '!' not in next(iter(targets)) and all(x['kind'] in {'chart','cell','text'} for x in review.items), '只允许一个原始 Office 文件')
                name=next(iter(targets))
                need(name.lower().endswith(('.pptx','.docx','.xlsx')), '只允许另存 Office 文件')
                raw=review.data(name)
            else:name,raw=review.repair(plan)
            dest=Path(args.write_new)
            need(dest.suffix.lower()==Path(name).suffix.lower(),"副本格式必须与原稿相同")
            need(all(('!' in k) or hash_data(_raw_input(review.path(k)))==d for k,d in review.reads.items()),
                "核验后源文件已变更")
            output(dest,raw)
            saved=_raw_input(dest)
            need(hash_data(saved)==hash_data(raw),"落盘字节不符")
            final=Review(args.root,{name:saved}).run(plan)
            need(final['status']=='match','存盘后复查未通过')
            r['recheck']={'output':str(dest),'sha256':hash_data(saved),'counts':final['counts'],'status':final['status'],'replaces_in_review':name}
        except Exception as exc:
            r['copy_issue']=str(exc)
    if args.html:
        try:
            need(Path(args.html).suffix.lower()=='.html','输出需要 .html')
            output(args.html,view(r,args.redact).encode('utf-8'))
        except (Gap,OSError) as e:r['html_issue']=str(e)
    if not args.json:
        r['items']=[x for x in r['items'] if x['status']!='match']
    print(json.dumps(r,ensure_ascii=False,default=str,indent=2 if args.json else None))
    if 'copy_issue' in r:return 4
    if final['status']=='mismatch':return 1
    if final['status']=='unknown':return 2
    return 3 if 'html_issue' in r else 0

if __name__=='__main__':
    sys.exit(main())
