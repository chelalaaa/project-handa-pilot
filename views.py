"""Project HANDA — server-rendered dashboard views."""
from pathlib import Path
from urllib.parse import parse_qs, urlparse, urlencode, quote
from html import escape
import json, csv, io, datetime, math
BASE=Path(__file__).resolve().parent
SCHEMA=json.loads((BASE/'schema.json').read_text(encoding='utf-8'))
SECTIONS={s['id']:s for s in SCHEMA}
FIELDS={f['id']:f for s in SCHEMA for f in s['fields']}
AREAS=[s for s in SCHEMA if s['id'] in 'ABCDEFG']
TA={'A':'207','B':'290','C':'392','D':'494','E':'604','F':'713','G':'803'}
REQUIRED={'school','school_id','sdo','year','period','date'}
def e(x):return escape(str(x if x is not None else ''),quote=True)
def h(x):return e(x)
def key(a):return (str(a.get('school_id','')).strip().casefold(),str(a.get('year','')).replace('–','-'),a.get('period'))
def getv(r,k):return r['answers'].get(k)
def has(v):return v is not None and v!='' and (not isinstance(v,list) or any(has(x) for x in v))
def numeric(v):
    try:
        if not has(v):return None
        f=float(v)
        return f if math.isfinite(f) else None
    except (ValueError,TypeError):return None
def total(vs):
    vs=[v for x in vs if (v:=numeric(x)) is not None]
    return sum(vs) if vs else None
def su(rs,id):return total(getv(r,id) for r in rs)
def nanswer(rs,id):return sum(has(getv(r,id)) for r in rs)
def cnt(rs,id,options):return sum(getv(r,id) in options for r in rs)
def need(rs,id,options):return cnt(rs,id,options) if nanswer(rs,id) else None
def fmt(v):
    if v is None:return '—'
    return f'{v:,.2f}'.rstrip('0').rstrip('.') if not float(v).is_integer() else f'{int(v):,}'
def peso(v):return '—' if v is None else '₱'+fmt(v)
def latest(rs):
    by={}
    for r in rs:
        k=str(getv(r,'school_id')).casefold().strip()
        if k not in by or (str(getv(r,'date')),r.get('updated',''))>(str(getv(by[k],'date')),by[k].get('updated','')):by[k]=r
    return list(by.values())
def filter_rows(rs,q):
    return [r for r in rs if all(not q.get(k) or str(getv(r,k if k!='type' else 'school_type'))==q[k] for k in ('sdo','district','year','period','type','priority')) and (not q.get('search') or any(q['search'].casefold() in str(getv(r,k) or '').casefold() for k in ('school','school_id','district','sdo')))]
def appropriate(rs,id):return [r for r in rs if (id!='D' or getv(r,'410')=='Yes') and (id!='E' or getv(r,'514')=='Yes')]
def mult(rs,id,opt):return sum(opt in (getv(r,id) or []) for r in rs if isinstance(getv(r,id),list))
def ta_count(rs,id):return sum(has(getv(r,TA[id])) for r in appropriate(rs,id))
def card(title,desc,body):return f'<section class="card"><div class="cardhead"><div><h2>{h(title)}</h2><p>{h(desc)}</p></div></div>{body}</section>'
def kpi(label,v,note='',cls=''):return f'<div class="kpi {cls}"><div class="key">{h(label)}</div><div class="value">{h(v)}</div><div class="note">{h(note)}</div></div>'
def kpis(items):return '<div class="kpis">'+''.join(kpi(*x) for x in items)+'</div>'
def empty(s='No school assessments recorded'):return f'<div class="empty"><strong>{h(s)}</strong><div class="sub">Enter actual assessment data to populate this view.</div></div>'
def bars(items,limit=14):
    items=[(a,v) for a,v in items if v is not None][:limit]
    if not items:return empty('No reported data for this indicator')
    mx=max(1,max(v for a,v in items))
    return '<div class="chart">'+''.join(f'<div class="barrow"><span>{h(a)}</span><div class="bartrack"><div class="barfill" style="width:{100*v/mx:.2f}%"></div></div><span class="num">{fmt(v)}</span></div>' for a,v in items)+'</div>'
def table(head,rows):
    if not rows:return empty('No matching records')
    return '<div class="tablewrap"><table><thead><tr>'+''.join(f'<th>{h(t)}</th>' for t in head)+'</tr></thead><tbody>'+''.join('<tr>'+''.join(f'<td>{v}</td>' for v in row)+'</tr>' for row in rows)+'</tbody></table></div>'
def action(url,label,primary=False):return f'<a class="btn {"primary" if primary else ""}" href="{e(url)}">{h(label)}</a>'
def schoollink(r):return f'<a class="viewlink" href="/edit?id={quote(r["id"])}">{h(getv(r,"school"))}</a>'
def top(title,sub,acts=None):return f'<header class="topbar"><div><div class="eyebrow">Project HANDA 2026 · Python dashboard</div><h1>{h(title)}</h1><div class="sub">{h(sub)}</div></div><div class="actions">{acts if acts is not None else action("/new","+ New school assessment",True)}</div></header>'
def options(opts,selected,blank='— Select / not reported —'):
    return f'<option value="">{h(blank)}</option>'+''.join(f'<option value="{e(o)}"{" selected" if str(o)==str(selected) else ""}>{h(o)}</option>' for o in opts)
def filters(q,rows,path):
    choices=[('sdo','Schools Division',FIELDS['sdo']['options']),('district','District',sorted({str(getv(r,'district')) for r in rows if has(getv(r,'district'))})),('year','School Year',sorted({str(getv(r,'year')) for r in rows if has(getv(r,'year'))},reverse=True)),('period','Reporting Period',FIELDS['period']['options']),('type','School Type',FIELDS['school_type']['options']),('priority','Validator Priority',FIELDS['priority']['options'])]
    return f'<form class="filters" method="get" action="{e(path)}">'+''.join(f'<div class="control"><label>{h(label)}</label><select name="{k}">{options(v,q.get(k),"All")}</select></div>' for k,label,v in choices)+f'<div class="control"><label>Find a school</label><input name="search" value="{e(q.get("search"))}" placeholder="School name or ID"></div><button class="btn primary" type="submit">Apply filters</button>{action(path,"Reset")}</form>'
def layout(title,path,body,user=None,csrf=""):
    nav=[('/','▥','Regional Overview'),('/records','≡','School Records'),('/new','+','Data Entry')]
    def links(items):return ''.join(f'<a class="navbtn {"active" if path==url else ""}" href="{url}"><span class="navicon">{h(icon)}</span>{h(label)}</a>' for url,icon,label in items)
    n='<div class="navlabel">MONITORING</div>'+links(nav)+'<div class="navlabel">ASSESSMENT AREAS</div>'+links([('/area/'+s['id'],s['id'],s['short']) for s in AREAS])+'<div class="navlabel">FOLLOW-UP</div>'+links([('/ta','↗','Technical Assistance'),('/backup','↓','Data & Backup'),('/password','⚿','Change password')]+([('/users','+','Manage Users')] if user and user['role']=='regional' else []))
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{h(title)} | Project HANDA</title><link rel="stylesheet" href="/style.css"></head><body><div class="app"><aside class="sidebar"><div class="brand"><div class="brand-mark">H</div><div><strong>PROJECT HANDA</strong><small>DepEd Region I · 2026</small></div></div><div class="navwrap">{n}</div><div class="sidefooter">Comprehensive School Readiness, Resource &amp; Technical Assistance Needs Assessment<br><br>Shared database · Independent portal<br><br>{h(user['email']) if user else ''}<br>{h(user['sdo'] or 'Regional Office') if user else ''}<form method="post" action="/logout"><input type="hidden" name="csrf" value="{e(csrf)}"><button class="btn small" type="submit" style="margin-top:10px">Sign out</button></form></div></aside><main class="main">{body}</main></div></body></html>'''
def note(rs):return f'<p class="statline">{len(rs):,} unique schools · Latest assessment per school after filtering. Not-reported values are kept blank.</p>'
def overview(rows,q):
    rs=latest(filter_rows(rows,q))
    m=[('Schools assessed',fmt(len(rs)),'Unique school IDs','blue'),('Learners enrolled',fmt(su(rs,'enrolment')),str(nanswer(rs,'enrolment'))+' schools reporting'),('Critical / high priority',fmt(need(rs,'priority',['Critical','High'])),'Recorded validator ratings','danger'),('Schools requesting TA',fmt(sum(any(has(getv(r,TA[s['id']])) for s in AREAS) or getv(r,'followup')=='Yes' for r in rs)),'Recorded support needs','warn')]
    intro='' if rows else '<div class="intro"><div><h2>No school assessments yet</h2><p>The database is empty. Add actual school assessment data using the Project HANDA questionnaire.</p></div>'+action('/new','Enter assessment')+'</div>'
    coverage=card('School coverage by SDO','Number of unique assessed schools',bars([(x,sum(getv(r,'sdo')==x for r in rs)) for x in FIELDS['sdo']['options'] if any(getv(r,'sdo')==x for r in rs)]))
    priorities=card('Validation priorities','Number of schools with validator ratings',bars([(x,cnt(rs,'priority',[x])) for x in FIELDS['priority']['options']]) if nanswer(rs,'priority') else empty('No priority ratings entered'))
    metas=[('A','Classroom shortage','48',None),('B','Without updated DRRM plan','230',['No']),('C','Without internet access','307',['No']),('D','Target SBFP beneficiaries','417_0',None),('E','Unplaced work immersion learners','553',None),('F','Stakeholder contributions received','643',None),('G','Insufficient / limited learning resources','735',['No','Partially'])]
    areas='<div class="domain-grid">'
    for id,label,f,opts in metas:
        rr=appropriate(rs,id);v=need(rr,f,opts) if opts else su(rr,f);t=peso(v) if id=='F' else fmt(v)
        areas+=f'<a class="domain-card" href="/area/{id}"><div class="tag">{id} · ASSESSMENT</div><h3>{h(SECTIONS[id]["short"])}</h3><div class="dv">{t}</div><div class="sub">{h(label)}</div></a>'
    areas+='</div>'
    return top('Regional Overview','School readiness, resource gaps, and technical assistance priorities')+filters(q,rows,'/')+note(rs)+intro+kpis(m)+'<div class="grid2">'+coverage+priorities+'</div>'+card('Assessment areas','Indicators directly from Sections A–G of the updated tool.',areas)+card('Technical assistance by assessment area','Schools selecting a support need',bars([(s['short'],ta_count(rs,s['id'])) for s in AREAS]) if rs else empty())+method()
def method():return '<div class="footertext">Source: Project HANDA 2026 Comprehensive School Readiness, Resource, and Technical Assistance Needs Assessment Tool. This dashboard uses reported counts, estimates and actual validator ratings. It does not assign an official readiness score.</div>'
def status(rs,id,title):
    return card(title,'Number of schools by reported response',bars([(o,cnt(rs,id,[o])) for o in FIELDS[id]['options']]) if nanswer(rs,id) else empty())
def choices(rs,id,title):
    return card(title,'Schools selecting each response (multiple responses permitted)',bars(sorted([(o,mult(rs,id,o)) for o in FIELDS[id]['options'] if mult(rs,id,o)>0],key=lambda p:-p[1])) if nanswer(rs,id) else empty())
def mcell(r,id,i,j):
    try:return getv(r,id)[i][j]
    except (IndexError,TypeError):return None
def matrix_qty(rs,id,col,title):
    return card(title,'Reported quantities by item',bars([(lab,total(mcell(r,id,i,col) for r in rs)) for i,lab in enumerate(FIELDS[id]['rows'])]))
def matrix_gap(rs,id,col,opts,title):
    return card(title,'Schools with reported gaps by item',bars([(lab,sum(mcell(r,id,i,col) in opts for r in rs)) for i,lab in enumerate(FIELDS[id]['rows']) if any(has(mcell(r,id,i,col)) for r in rs)]))
def sumitem(rs,id,label,cost=False):return (label,(peso if cost else fmt)(su(rs,id)),str(nanswer(rs,id))+' schools reporting','blue' if cost else '')
def gapitem(rs,id,label,opts):return (label,fmt(need(rs,id,opts)),str(nanswer(rs,id))+' schools reporting','warn')
def rateitem(rs,den,num,label):
    pp=[r for r in rs if numeric(getv(r,den)) is not None and numeric(getv(r,num)) is not None]
    target=su(pp,den);actual=su(pp,num)
    return (label,fmt(100*actual/target)+'%' if target and actual is not None else '—',str(len(pp))+' schools reporting both','blue')
def area(rows,q,id):
    allr=latest(filter_rows(rows,q));rs=appropriate(allr,id);s=SECTIONS[id]
    out=top(s['short'],'Section '+id+' · Assessment indicators')+filters(q,rows,'/area/'+id)+note(allr)
    if id in 'DE':out+=f'<div class="notice">{len(rs)} applicable schools reporting {"SBFP implementation" if id=="D" else "SHS offering"}. Other schools are excluded from these totals.</div>'
    m=[];charts=[]
    if id=='A':
        m=[sumitem(rs,'48','Estimated classroom shortage'),sumitem(rs,'115','Condemned building classrooms'),sumitem(rs,'116','Condemnable classrooms'),sumitem(rs,'118','Learners in affected classrooms'),sumitem(rs,'71','Additional learner seats'),sumitem(rs,'72','Furniture estimate',True),sumitem(rs,'174','WASH repair estimate',True),rateitem(rs,'194','196','LCS completion')]
        charts=[status(rs,'56','Classroom condition'),status(rs,'50','Classroom safety'),matrix_qty(rs,'62',0,'Furniture requiring replacement'),status(rs,'135','Water supply'),choices(rs,'126','Structural defects'),choices(rs,'207','Infrastructure support needs')]
    elif id=='B':
        m=[gapitem(rs,'230','Without updated DRRM plan',['No']),gapitem(rs,'238','Insufficient emergency supplies',['No','Partially']),gapitem(rs,'274','Incomplete emergency communication',['No','Partially']),sumitem(rs,'237','EduKahon units')]
        charts=[matrix_gap(rs,'226',0,['No'],'Unavailable safety facilities'),matrix_gap(rs,'226',1,['No'],'Nonfunctional safety facilities'),choices(rs,'251','Hazard exposure'),choices(rs,'239','Preparedness drills'),choices(rs,'278','Priority needs'),choices(rs,'290','DRRM technical assistance')]
    elif id=='C':
        m=[gapitem(rs,'307','No internet',['No']),gapitem(rs,'337','Insufficient learner devices',['No']),gapitem(rs,'342','Insufficient teacher devices',['No']),sumitem(rs,'390','ICT funding estimate',True)]
        charts=[status(rs,'318','Internet reliability'),status(rs,'310','Connection type'),matrix_qty(rs,'335',3,'Learner device augmentation'),matrix_qty(rs,'340',3,'Teacher device augmentation'),matrix_qty(rs,'335',2,'Learner devices for repair'),matrix_qty(rs,'340',2,'Teacher devices for repair'),choices(rs,'378','ICT resource needs'),choices(rs,'392','Digital readiness TA')]
    elif id=='D':
        m=[sumitem(rs,'417_0','Target beneficiaries'),sumitem(rs,'417_1','Actual beneficiaries served'),rateitem(rs,'417_0','417_1','Beneficiary coverage'),sumitem(rs,'492','Additional funding estimate',True)]
        charts=[status(rs,'418','Feeding schedule'),status(rs,'432','Food supply consistency'),choices(rs,'459','SBFP challenges'),choices(rs,'481','Urgent resources'),choices(rs,'447','Kitchen equipment needs'),choices(rs,'494','SBFP TA')]
    elif id=='E':
        m=[sumitem(rs,'551','Grade 12 learners requiring immersion'),sumitem(rs,'552','Learners placed'),sumitem(rs,'553','Learners unplaced'),rateitem(rs,'551','552','Placement rate'),sumitem(rs,'541','Facility / equipment estimate',True),sumitem(rs,'603','SHS/TVL total estimate',True)]
        charts=[matrix_gap(rs,'529',0,['Partially Available','Not Available'],'SHS/TVL facility gaps'),choices(rs,'554','Reasons for unplaced learners'),choices(rs,'591','SHS/TVL resource needs'),choices(rs,'604','SHS/TVL TA')]
    elif id=='F':
        m=[sumitem(rs,'643','Stakeholder contributions',True),sumitem(rs,'712','Partnership funding needs',True),sumitem(rs,'660','Brigada volunteers'),gapitem(rs,'707','No mobilization plan',['No'])]
        charts=[status(rs,'644','Committed assistance status'),matrix_gap(rs,'623',0,['Yes'],'Active stakeholder partnerships'),choices(rs,'672','Additional partners needed'),choices(rs,'686','Programs needing support'),choices(rs,'625','Committed assistance types'),choices(rs,'713','Partnership TA')]
    else:
        m=[gapitem(rs,'735','Insufficient learning resources',['No','Partially']),gapitem(rs,'760','No regular intervention schedule',['No']),gapitem(rs,'780','Inadequate remediation spaces',['No','Partially']),sumitem(rs,'779','Learning resource estimate',True)]
        dist=table(['Assessment','Low Emerging / Not Proficient','High Emerging / Low Proficient','Developing','Transitioning / Proficient','At Grade Level / Highly Proficient'],[[h(lab)]+[fmt(total(mcell(r,'749',i,j) for r in rs)) for j in range(5)] for i,lab in enumerate(FIELDS['749']['rows'])]) if rs else empty()
        out+=card('Reported learner categories','Reading and numeracy counts are presented separately.',dist)
        charts=[matrix_gap(rs,'733',0,['Limited','Not Available'],'Learning resource gaps'),matrix_qty(rs,'777',0,'Learning resources needed'),choices(rs,'785','Barriers to interventions'),choices(rs,'803','Learning readiness TA'),choices(rs,'796','Offices requested for TA'),status(rs,'751','Teacher preparedness')]
    return out+kpis(m)+''.join('<div class="grid2">'+''.join(charts[i:i+2])+'</div>' for i in range(0,len(charts),2))+method()
def records_page(rows,q):
    rs=filter_rows(rows,q)
    data=[[schoollink(r)+'<div class="sub">'+h(getv(r,'school_id'))+'</div>',h(getv(r,'sdo')),h(getv(r,'year'))+' · '+h(getv(r,'period')),h(getv(r,'date')),h(getv(r,'priority') or 'Unrated'),action('/edit?id='+quote(r['id']),'Edit')+' '+action('/delete?id='+quote(r['id']),'Delete')] for r in rs]
    return top('School Records','Add, review, edit and delete school assessments.')+filters(q,rows,'/records')+card('Assessment register',f'{len(rs)} reporting records; all matching periods are shown.',table(['School / ID','Division','School year / period','Date','Priority','Action'],data))
def ta_page(rows,q):
    rs=latest(filter_rows(rows,q))
    rr=[r for r in rs if any(has(getv(r,TA[s['id']])) for s in AREAS) or getv(r,'followup')=='Yes']
    data=[]
    for r in rr:
        needs=''.join(f'<p><strong>{h(s["short"])}</strong>: {h("; ".join(getv(r,TA[s["id"]]) or []))}</p>' for s in AREAS if r in appropriate([r],s['id']) and has(getv(r,TA[s['id']])))
        data.append([schoollink(r),h(getv(r,'priority') or 'Unrated'),needs or '—',h(getv(r,'followup_ta') or getv(r,'actions') or '—')])
    return top('Technical Assistance Priorities','Consolidated support needs and validator recommendations')+filters(q,rows,'/ta')+note(rs)+card('Requests by area','Schools selecting support needs',bars([(s['short'],ta_count(rs,s['id'])) for s in AREAS]) if rs else empty())+card('School-level TA register','School-specific requests recorded in the tool.',table(['School','Priority','Requested support','Validator recommendation'],data))
def input_field(f,name,v,required=False):
    typ=f['type'];req=' required' if required else '';attr=f'name="{e(name)}" id="{e(name)}" aria-label="{e(f["label"])}"{req}'
    if typ=='select':return f'<select {attr}>{options(f["options"],v)}</select>'
    if typ=='textarea':return f'<textarea {attr} placeholder="Enter details or leave blank">{h(v)}</textarea>'
    type_='number' if typ in ('number','decimal','currency') else typ if typ in ('date','month','email') else 'text'
    extra=(' min="0" step="'+('1' if typ=='number' else '0.01')+'" placeholder="Not reported"') if type_=='number' else ''
    return f'<input {attr} type="{type_}" value="{e(v)}"{extra}>'
def matrix_rows(f,a):
    if f.get('extend'):return max(len(f['rows']),10,len(a.get(f['id']) or []))
    return len(f['rows'])
def render_field(f,a,scope=None):
    if f['id']=='sdo' and scope: f={**f,'options':[scope]}
    id=f['id'];t=f['type'];v=a.get(id);wide=' wide' if t in ('multi','matrix','textarea','group') else ''
    out=f'<div class="field{wide}"><label class="question" for="{id}">{h(f["label"])}'+(' <span class="required">*</span>' if id in REQUIRED else '')+'</label>'
    if t=='group':
        out+='<div class="group">'+''.join(f'<div class="control"><label>{h(g["label"])}</label>{input_field(g,g["id"],a.get(g["id"]))}</div>' for g in f['fields'])+'</div>'
    elif t=='multi':
        out+='<div class="checks">'+''.join(f'<label class="choice"><input type="checkbox" name="{e(id)}" value="{e(o)}" {"checked" if o in (v or []) else ""}>{h(o)}</label>' for o in f['options'])+'</div>'
    elif t=='matrix':
        rows=[]
        for i in range(matrix_rows(f,a)):
            lab=f['rows'][i] if i<len(f['rows']) else str(i+1)
            row=[h(lab)]
            for j,col in enumerate(f['columns']):
                cv=mcell({'answers':a},id,i,j)
                row.append(input_field(col,id+'__'+str(i)+'__'+str(j),cv))
            rows.append(row)
        out+=table([f.get('rowHeader') or 'Item']+[c['label'] for c in f['columns']],rows)
    else:out+=input_field(f,id,v,id in REQUIRED)
    if f.get('other') or any(str(o).lower().startswith('other') for o in f.get('options',[])):
        out+=f'<div class="control"><label>Other (specify)</label><input name="{id}_other" value="{e(a.get(id+"_other"))}" placeholder="Specify if applicable"></div>'
    return out+'</div>'
def entry_page(r=None,error='',data=None,csrf='',scope=None):
    a=data if data is not None else r['answers'] if r else ({'sdo':scope} if scope else {})
    html=top('Edit School Assessment' if r else 'New School Assessment','Complete the updated Project HANDA questionnaire. Blank answers are not treated as zero.',action('/records','Back to records'))
    if error:html+='<div class="notice warn">'+h(error)+'</div>'
    html+='<div class="notice">Open each section to enter or revise its answers. Complete the required School Profile fields (*) and save. All sections are saved together. SBFP and SHS sections may remain blank for non-applicable schools after reporting No.</div><form method="post" action="/save"><input type="hidden" name="record_id" value="'+e(r['id'] if r else '')+'"><input type="hidden" name="csrf" value="'+e(csrf)+'"><input type="hidden" name="revision" value="'+e(r.get('revision') if r else '')+'">'
    html+='<div class="entry-toolbar"><button class="btn primary" type="submit">Save assessment</button>'+action('/records','Cancel')+'</div>'
    for s in SCHEMA:
        # Open all sections if validation fails, so the invalid field can receive focus.
        html+=f'<details class="card section-details" {"open" if s["id"]=="P" or error else ""}><summary><span class="letter">{h(s["id"])}</span><strong>{h(s["title"])}</strong><span class="countchip">{len(s["fields"])} items</span></summary><div class="formfields">'+''.join(render_field(f,a,scope) for f in s['fields'])+'</div></details>'
    html+='<div class="actions"><button class="btn primary" type="submit">Save assessment</button>'+action('/records','Cancel')+'</div></form>'
    return html
def parse_field(f,key,q):
    values=q.get(key,[]);typ=f['type'];v=values[0].strip() if values else ''
    if typ=='multi':
        invalid=[o for o in values if o not in f['options']]
        if invalid:raise ValueError('Invalid selection: '+f['label'])
        return list(dict.fromkeys(values))
    if not v:return ''
    if typ=='select' and v not in f['options']:raise ValueError('Invalid selection: '+f['label'])
    if typ in ('number','decimal','currency'):
        n=numeric(v)
        if n is None or n<0 or (typ=='number' and not n.is_integer()):raise ValueError('Invalid numeric response: '+f['label'])
        return int(n) if typ=='number' else n
    if typ=='date':
        try:datetime.date.fromisoformat(v)
        except ValueError:raise ValueError('Invalid date: '+f['label'])
    if typ=='month':
        try:datetime.datetime.strptime(v,'%Y-%m')
        except ValueError:raise ValueError('Invalid month: '+f['label'])
    return v
def parse_answers(q):
    a={}
    for f in FIELDS.values():
        id=f['id'];t=f['type']
        if t=='group':
            for g in f['fields']:a[g['id']]=parse_field(g,g['id'],q)
        elif t=='matrix':
            rows=matrix_rows(f,{})
            if f.get('extend'):
                rows=max(rows,max((int(k.split('__')[1])+1 for k in q if k.startswith(id+'__')),default=0))
            if rows>200:raise ValueError('Too many matrix rows.')
            a[id]=[[parse_field(c,id+'__'+str(i)+'__'+str(j),q) for j,c in enumerate(f['columns'])] for i in range(rows)]
        else:a[id]=parse_field(f,id,q)
        if f.get('other') or any(str(o).lower().startswith('other') for o in f.get('options',[])):a[id+'_other']=q.get(id+'_other',[''])[0].strip()
    for k in REQUIRED:
        if not has(a.get(k)):raise ValueError('Complete the required School Profile field: '+FIELDS[k]['label'])
    a['year']=a['year'].replace('–','-')
    parts=a['year'].split('-')
    if len(parts)!=2 or any(len(x)!=4 or not x.isdecimal() for x in parts) or int(parts[1])!=int(parts[0])+1:raise ValueError('Enter consecutive school years in YYYY-YYYY format.')
    if numeric(a.get('152')) is not None and numeric(a['152'])>30:raise ValueError('Water interruption days cannot exceed 30.')
    return a
def form_recover(q):
    a={}
    for f in FIELDS.values():
        id=f['id'];t=f['type']
        if t=='group':
            for g in f['fields']:a[g['id']]=q.get(g['id'],[''])[0]
        elif t=='matrix':
            rows=matrix_rows(f,{})
            if f.get('extend'):rows=max(rows,max((int(k.split('__')[1])+1 for k in q if k.startswith(id+'__')),default=0))
            a[id]=[[q.get(id+'__'+str(i)+'__'+str(j),[''])[0] for j,c in enumerate(f['columns'])] for i in range(min(rows,200))]
        else:a[id]=q.get(id,[]) if t=='multi' else q.get(id,[''])[0]
        a[id+'_other']=q.get(id+'_other',[''])[0]
    return a
def export_csv(rows):
    cols=[('Record ID',lambda r:r['id']),('Last updated',lambda r:r.get('updated'))]
    for s in SCHEMA:
        for f in s['fields']:
            id=f['id'];prefix=s['id']+' | '+f['label'];t=f['type']
            if t=='group':
                for g in f['fields']:cols.append((prefix+' — '+g['label'],lambda r,k=g['id']:getv(r,k)))
            elif t=='matrix':
                n=max([len(f['rows'])]+[len(getv(r,id) or []) for r in rows])
                for i in range(n):
                    for j,c in enumerate(f['columns']):cols.append((prefix+' | '+(f['rows'][i] if i<len(f['rows']) else str(i+1))+' | '+c['label'],lambda r,k=id,i=i,j=j:mcell(r,k,i,j)))
            else:cols.append((prefix,lambda r,k=id:getv(r,k)))
            if f.get('other') or any(str(o).lower().startswith('other') for o in f.get('options',[])):cols.append((prefix+' | Other',lambda r,k=id+'_other':getv(r,k)))
    def safe(v):
        t='; '.join(map(str,v)) if isinstance(v,list) else str(v if v is not None else '')
        return "'"+t if t.startswith(('=','+','-','@','\t','\r')) else t
    out=io.StringIO();w=csv.writer(out);w.writerow([c[0] for c in cols])
    for r in rows:w.writerow([safe(c[1](r)) for c in cols])
    return out.getvalue().encode('utf-8-sig')
def backup_page(rows):
    return top('Data & Backup','Export assessment records within your authorized division scope.')+kpis([('Assessment records',fmt(len(rows)),'All reporting periods'),('Unique schools',fmt(len(latest(rows))),'All visible records')])+card('Export records','CSV contains every questionnaire item and matrix field. JSON is a lossless export.','<div class="actions">'+action('/export.csv','Export CSV',True)+action('/backup.json','Download JSON backup')+'</div>')+card('Confidentiality','School assessment records are restricted to authorized users.','<p>Protect exported files. The server administrator must maintain regular database backups and avoid placing data in public directories.</p>')
