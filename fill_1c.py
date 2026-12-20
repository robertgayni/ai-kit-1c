# fill_1c.py — УНФ 3.0 / OData. Формат строк подтверждён логом: только *_Key, без полей типов.
import base64, json, queue, re, threading, time, traceback
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tkinter import Tk, Frame, Label, Entry, Button, Checkbutton, BooleanVar, StringVar, END, LEFT, RIGHT, BOTH, X, Y, W, DISABLED, NORMAL
from tkinter import messagebox
from tkinter.scrolledtext import ScrolledText
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen
import tkinter.ttk as ttk

BASE_DEF="https://msk1.1cfresh.com/a/sbm/4363574/odata/standard.odata"
USER_DEF="robertgayni007@gmail.com"
MARK="АИ_ДЕМО"; MONTHS=12; PAGE=500; SLEEP=0.06
REG=Path("created_objects.json"); SET=Path("fill_1c_settings.json"); LOGF=Path("odata_log.jsonl")
CLIENTS=[("ООО «СтройМонтаж»","0274123456",850_000,"partial"),("АО «БашСтрой»","0275234567",1_100_000,"unpaid1"),
         ("ООО «ЖБИ-Трейд»","0276345678",600_000,"full"),("ООО «КарьерСнаб»","0277456789",900_000,"unpaid2"),
         ("ООО «ДорСтройСервис»","0279567890",350_000,"half"),("ИП Сафин Р.Р.","027812345678",200_000,"full")]
SUP=[("ООО «Карьер-Поставка»","0275111222"),("ООО «Цемент-Трейд»","0275333444")]
SEASON=[0.6,0.7,0.8,1.0,1.2,1.3,1.3,1.2,1.0,0.9,0.7,0.5]
ITEMS=["[ДЕМО] Бетон М300","[ДЕМО] Щебень 20-40","[ДЕМО] Плита дорожная","[ДЕМО] Песок сеяный","[ДЕМО] Арматура А500"]
BAD={"ДополнительныеРеквизиты","СкидкиНаценки","СерииНоменклатуры","ДобавленныеНаборы","ШтрихкодыУпаковок",
     "СведенияПрослеживаемости","Подарки","СерииПодарков","БонусныеБаллыНачислению","ПримененныеПромокоды",
     "ВыбранныеУправленческиеСкидки","Предоплата","Расходы","МатериалыЗаказчика","КонтактнаяИнформация"}

def iso(d=None): return (d or datetime.now()).strftime("%Y-%m-%dT%H:%M:%S")
def rub(v): return f"{v:,.0f}".replace(","," ")
def mback(m):
    d=datetime.now().replace(day=1,hour=12,minute=0,second=0,microsecond=0); y,mo=d.year,d.month-m
    while mo<=0: mo+=12; y-=1
    return d.replace(year=y,month=mo)
def nz(s): return re.sub(r"[^а-яa-z0-9]","",str(s).lower().replace("ё","е"))
def dstrip(o):
    if isinstance(o,dict): return {str(k).strip():dstrip(v) for k,v in o.items()}
    if isinstance(o,list): return [dstrip(v) for v in o]
    if isinstance(o,str): return o.strip()
    return o

class Err(Exception):
    def __init__(s,st,m): super().__init__(f"HTTP {st}: {m}"); s.status,s.message=st,m
class Auth(Err):
    def __init__(s,st,m,lock=None): super().__init__(st,m); s.lock=lock

class API:
    def __init__(s,base,u,p,log):
        s.base=base.rstrip("/"); s.log=log; s.a="Basic "+base64.b64encode(f"{u}:{p}".encode()).decode()
        s.fh=open(LOGF,"a",encoding="utf-8")
    def req(s,meth,path,params=None,body=None,raw=False):
        url=s.base+"/"+path.lstrip("/")
        if params: url+="?"+urlencode(params)
        data=json.dumps(body,ensure_ascii=False).encode() if body is not None else None
        h={"Authorization":s.a,"Accept":"application/json"}
        if data is not None: h["Content-Type"]="application/json; charset=utf-8"
        for k in range(3):
            t=time.time()
            try:
                with urlopen(Request(url,data=data,method=meth,headers=h),timeout=180) as r:
                    txt=r.read().decode("utf-8","replace"); st=r.status
                s.fh.write(json.dumps({"ts":iso(),"m":meth,"u":url,"body":body,"st":st,"resp":txt[:4000]},ensure_ascii=False)+"\n"); s.fh.flush()
                s.log(f"    {meth} {path[:44]} -> {st} ({int((time.time()-t)*1000)}мс)","net")
                return txt if raw else (json.loads(txt) if txt.strip() else {})
            except HTTPError as e:
                txt=e.read().decode("utf-8","replace")
                s.fh.write(json.dumps({"ts":iso(),"m":meth,"u":url,"body":body,"st":e.code,"resp":txt[:4000]},ensure_ascii=False)+"\n"); s.fh.flush()
                try: m=json.loads(txt)["odata.error"]["message"]["value"]
                except Exception:
                    m=txt[:400]
                    if e.code in (401,402,403):
                        g=re.search(r"заблокирован до (\d{2}\.\d{2}\.\d{4} \d{2}:\d{2}:\d{2})",txt)
                        lock=datetime.strptime(g.group(1),"%d.%m.%Y %H:%M:%S").replace(tzinfo=timezone(timedelta(hours=3))).astimezone() if g else None
                        raise Auth(e.code,"Ошибка входа",lock)
                s.log(f"    {meth} {path[:44]} -> {e.code}: {m[:170]}","err")
                raise Err(e.code,m)
            except (URLError,TimeoutError,OSError) as e:
                if k==2: raise Err(0,str(e))
                time.sleep(2*(k+1))
    def md(s):
        if not hasattr(s,"_md"): s._md=s.req("GET","$metadata",raw=True)
        return s._md
    def get(s,e,sel=None,f=None,top=None,skip=None):
        p={"$format":"json"}
        if sel:p["$select"]=sel
        if f:p["$filter"]=f
        if top is not None:p["$top"]=top
        if skip:p["$skip"]=skip
        return s.req("GET",quote(e,safe=""),params=p).get("value",[])
    def all(s,e,sel=None):
        out,sk=[],0
        while True:
            pg=s.get(e,sel,None,PAGE,sk); out+=pg
            if len(pg)<PAGE: return out
            sk+=PAGE
    def one(s,e,r): return s.req("GET",f"{quote(e,safe='')}(guid'{r}')",params={"$format":"json"})
    def nav(s,e,r,n): return s.req("GET",f"{quote(e,safe='')}(guid'{r}')/{quote(n,safe='')}",params={"$format":"json"}).get("value",[])
    def post(s,e,b): return s.req("POST",quote(e,safe=""),params={"$format":"json"},body=b)
    def patch(s,e,r,b): return s.req("PATCH",f"{quote(e,safe='')}(guid'{r}')",params={"$format":"json"},body=b)
    def dele(s,e,r): return s.req("DELETE",f"{quote(e,safe='')}(guid'{r}')")

class Sch:
    def __init__(s,xml):
        s.sets={}; s.t={}
        for m in re.finditer(r'<EntityType\s+Name="([^"]+)"[^>]*>(.*?)</EntityType>',xml,re.S):
            n,b=m.group(1),m.group(2); pr={}
            for p in re.finditer(r'<Property\s+([^>]+?)/>',b):
                a=dict(re.findall(r'(\w+)="([^"]*)"',p.group(1)))
                if "Name" in a: pr[a["Name"]]=a.get("Type","Edm.String")
            s.t[n]=pr
        for m in re.finditer(r'<EntitySet\s+([^>]+?)/?>',xml):
            a=dict(re.findall(r'(\w+)="([^"]*)"',m.group(1)))
            if "Name" in a and "EntityType" in a: s.sets[a["Name"]]=a["EntityType"].split(".")[-1]
    def props(s,e): return s.t.get(s.sets.get(e,e),{}) or s.t.get(e,{})
    def navs(s,e):
        p=e+"_"
        return [k[len(p):] for k in s.sets if k.startswith(p) and not k.endswith(("_RowType","_RecordType"))]

class Work:
    def __init__(s,log,prog):
        s.log=log; s.prog=prog; s.api=None; s.s=None; s.cat={}; s.doc={}; s.r={}; s.reg=s._ld()
    def _ld(s):
        b={"counterparties":{},"items":[],"catalogs":{},"documents":{}}
        if REG.exists():
            try:
                x=dstrip(json.loads(REG.read_text(encoding="utf-8")))
                for k in b:
                    if k in x: b[k]=x[k]
            except Exception: pass
        return b
    def _sv(s): REG.write_text(json.dumps(s.reg,ensure_ascii=False,indent=1),encoding="utf-8")
    def _rd(s,e,r,d,a,c,p):
        s.reg["documents"].setdefault(e,[]).append({"ref":r,"date":d,"amount":a,"client":c,"posted":p}); s._sv()
    def _rc(s,e,r): s.reg["catalogs"].setdefault(e,[]).append(r); s._sv()

    def discover(s):
        if s.s is None: s.s=Sch(s.api.md())
        Path("entities.txt").write_text("\n".join(sorted(s.s.sets)),encoding="utf-8")
        cats=[n for n in s.s.sets if n.startswith("Catalog_")]
        keys={"org":["Организации"],"bank":["БанковскиеСчета"],"sklad":["СтруктурныеЕдиницы","Склады"],
              "cash":["Кассы"],"client":["Контрагенты"],"item":["Номенклатура"],"dds":["СтатьиДвиженияДенежныхСредств"]}
        ex={"cash":["ордер","ккм","смен"],"item":["серии","штрихкод","виды","группы","наборы"]}
        for k,pats in keys.items():
            found=None
            for pat in pats:
                for n in sorted(cats,key=len):
                    ln=nz(n)
                    if nz(pat) in ln and not any(x in ln for x in ex.get(k,[])):
                        try: s.api.get(n,top=1); found=n; break
                        except Err: continue
                if found: break
            s.cat[k]=found; s.log(f"  {k}: {found or '—'}","ok" if found else "warn")
        for k,n in [("sale","Document_РасходнаяНакладная"),("pay","Document_ПоступлениеНаСчет"),
                    ("purchase","Document_ПриходнаяНакладная"),("act","Document_АктВыполненныхРабот"),
                    ("order","Document_ЗаказПокупателя"),("init","Document_ВводНачальныхОстатков")]:
            ok=False
            if n in s.s.sets:
                try: s.api.get(n,top=1); ok=True
                except Err: pass
            s.doc[k]=n if ok else None
            s.log(f"  {k}: {n if ok else '—'}","ok" if ok else "warn")
    def refs(s):
        for k,pref in [("org",None),("sklad",None),("cash",None),("bank",None),("dds","оплатаотпокупателей")]:
            if s.r.get(k): continue
            e=s.cat.get(k)
            if not e: continue
            try: rows=s.api.get(e,top=50)
            except Err: continue
            good=[x for x in rows if not x.get("DeletionMark") and not x.get("IsFolder")]
            hit=next((x for x in good if pref and pref in nz(x.get("Description",""))),None) or (good[0] if good else None)
            if hit: s.r[k]=hit["Ref_Key"]; s.log(f"  {k} = {hit.get('Description')}","ok")
        for nm,inn in [(n,i) for n,i,_,_ in CLIENTS]+SUP:
            if nm in s.reg["counterparties"]: continue
            try:
                r=s.api.post(s.cat["client"],{"Description":nm,"ИНН":inn,"Комментарий":MARK})["Ref_Key"]
                s.reg["counterparties"][nm]=r; s._rc(s.cat["client"],r); s.log(f"  контрагент {nm}","ok")
            except Err as e: s.log(f"  контрагент {nm}: {e.message[:110]}","err")
            s._sv()
        if not s.reg["items"] and s.cat.get("item"):
            for nm in ITEMS:
                try:
                    r=s.api.post(s.cat["item"],{"Description":nm,"Комментарий":MARK})["Ref_Key"]
                    s.reg["items"].append(r); s._rc(s.cat["item"],r); s.log(f"  номенклатура {nm}","ok")
                except Err as e: s.log(f"  номенклатура: {e.message[:110]}","warn")
                s._sv()
        if s.reg["items"]: s.r["item"]=s.reg["items"][0]
        else:
            try:
                rows=s.api.get(s.cat["item"],top=20)
                g=[x for x in rows if not x.get("IsFolder") and not x.get("DeletionMark")]
                if g: s.r["item"]=g[0]["Ref_Key"]
            except Err: pass

    def nav_of(s,e,kind):
        navs=[x for x in s.s.navs(e) if x not in BAD]
        pref=("РаботыИУслуги","Услуги","Работы") if kind=="act" else ("Запасы","Товары")
        return next((x for x in pref if x in navs),navs[0] if navs else None)
    def row(s,kind,amt,item=None):
        # ФОРМАТ ИЗ УСПЕШНОГО ЗАПРОСА В ЛОГЕ: только *_Key, без полей типов
        r={"LineNumber":1,"Количество":1,"Цена":amt,"Сумма":amt}
        it=item or s.r.get("item")
        if it: r["Номенклатура_Key"]=it
        if kind=="act": r["Содержание"]="[ДЕМО] услуга"
        return r
    def header(s,kind,d,client,amt):
        b={"Date":iso(d),"Контрагент_Key":client,"СуммаДокумента":amt,"Комментарий":MARK}
        if kind!="pay": b["СуммаВключаетНДС"]=False
        if s.r.get("org"): b["Организация_Key"]=s.r["org"]
        if kind=="pay":
            if s.r.get("bank"): b["БанковскийСчет_Key"]=s.r["bank"]
            if s.r.get("dds"): b["Статья_Key"]=s.r["dds"]
        return b
    def make(s,kind,d,client,amt,name,post=True,item=None):
        e=s.doc[kind]
        ref=s.api.post(e,s.header(kind,d,client,amt))["Ref_Key"]
        s._rd(e,ref,iso(d),amt,name,False)
        if kind!="pay":
            nav=s.nav_of(e,kind)
            if nav:
                try: s.api.patch(e,ref,{nav:[s.row(kind,amt,item)]})
                except Err as ex: s.log(f"    строки {nav}: {ex.message[:150]}","warn")
        p=False; real=0.0
        if post:
            try:
                s.api.patch(e,ref,{"Posted":True}); o=s.api.one(e,ref)
                p=bool(o.get("Posted")); real=float(o.get("СуммаДокумента",0) or 0)
                if p and not real:
                    s.api.patch(e,ref,{"Posted":False}); s.api.patch(e,ref,{"СуммаДокумента":amt})
                    s.api.patch(e,ref,{"Posted":True}); o=s.api.one(e,ref)
                    p=bool(o.get("Posted")); real=float(o.get("СуммаДокумента",0) or 0)
            except Err as ex: s.log(f"    проведение: {ex.message[:150]}","warn")
        for r in s.reg["documents"].get(e,[]):
            if r["ref"]==ref: r["posted"]=p
        s._sv(); return ref,p,real

    def step0(s):
        s.log("=== ВХОД ===","head"); s.s=Sch(s.api.md()); s.log(f"OK, {len(s.s.sets)} сущностей","ok")
    def step1(s):
        s.log("=== ШАГ 1: РАЗВЕДКА ===","head"); s.discover(); s.log("=== ГОТОВО ===","head")
    def step2(s):
        s.log("=== ШАГ 2: ТЕСТ (продажа + оплата) ===","head")
        if not s.cat: s.discover()
        s.refs()
        nm=CLIENTS[0][0]; c=s.reg["counterparties"].get(nm)
        if not c or not s.doc.get("sale"): s.log("нет контрагента/продаж","err"); return
        d=datetime.now()-timedelta(days=25)
        try:
            ref,p,real=s.make("sale",d,c,500_000,nm)
            s.log(f"  продажа 500 000 -> {'ПРОВЕДЕНА' if p else 'черновик'}, сумма в базе {rub(real)}","ok" if p and real else "warn")
        except Err as e: s.log(f"  продажа: {e.message[:180]}","err")
        if s.doc.get("pay"):
            try:
                ref,p,_=s.make("pay",d+timedelta(days=10),c,500_000,nm)
                s.log(f"  оплата 500 000 -> {'ПРОВЕДЕНА' if p else 'черновик'}","ok" if p else "warn")
            except Err as e: s.log(f"  оплата: {e.message[:180]}","err")
        s.log("=== ГОТОВО ===","head")
    def step7(s):
        s.log("=== ШАГ 7: НАЧАЛЬНЫЕ ОСТАТКИ ===","head")
        if not s.cat: s.discover()
        s.refs(); e=s.doc.get("init")
        if not e: s.log("нет документа ввода остатков","warn"); return
        b={"Date":iso(),"Комментарий":MARK}
        if s.r.get("org"): b["Организация_Key"]=s.r["org"]
        ref=s.api.post(e,b)["Ref_Key"]; s._rd(e,ref,iso(),0,"ДЕМО",False); cnt=0
        for nav in s.s.navs(e):
            if nav in BAD: continue
            n=nz(nav); r=None
            if "денеж" in n or "деньг" in n:
                r={"LineNumber":1,"Сумма":5_000_000}
                if s.r.get("bank"): r["БанковскийСчет_Key"]=s.r["bank"]
                if s.r.get("cash"): r["Касса_Key"]=s.r["cash"]
            elif n=="запасы":
                r=s.row("sale",1_500_000); r.update(Количество=1000,Цена=1500)
            elif "покупател" in n:
                r={"LineNumber":1,"Контрагент_Key":s.reg["counterparties"].get(CLIENTS[3][0]),"Сумма":1_780_000,"СуммаВзаиморасчетов":1_780_000}
            elif "поставщик" in n:
                r={"LineNumber":1,"Контрагент_Key":s.reg["counterparties"].get(SUP[0][0]),"Сумма":900_000,"СуммаВзаиморасчетов":900_000}
            if not r: continue
            try: s.api.patch(e,ref,{nav:[r]}); cnt+=1
            except Err as ex: s.log(f"    {nav}: {ex.message[:130]}","warn")
        p=False
        try: s.api.patch(e,ref,{"Posted":True}); p=bool(s.api.one(e,ref).get("Posted"))
        except Err as ex: s.log(f"  проведение: {ex.message[:150]}","warn")
        for r in s.reg["documents"].get(e,[]):
            if r["ref"]==ref: r["posted"]=p
        s._sv(); s.log(f"  остатки: {'ПРОВЕДЕНЫ' if p else 'черновик'}, частей {cnt}","ok" if p else "warn")
        s.log("=== ГОТОВО ===","head")
    def plan(s):
        t=[]
        for m in range(MONTHS-1,-1,-1):
            bd=mback(m); f=SEASON[(MONTHS-1-m)%12]
            for ci,(nm,inn,base,rule) in enumerate(CLIENTS):
                d=bd.replace(day=8+ci); a1=round(base*f/1000)*1000; a2=round(base*f*0.6/1000)*1000
                t.append(("sale",d,nm,a1,0)); t.append(("sale",d+timedelta(days=3),nm,a2,1))
                fr={"full":1.0,"partial":0.4 if m==0 else 1.0,"half":0.5 if m==0 else 1.0,
                    "unpaid1":0.0 if m==0 else 1.0,"unpaid2":0.0 if m<=1 else 1.0}[rule]
                if fr>0: t.append(("pay",min(d+timedelta(days=20),datetime.now()),nm,round(a1*fr/1000)*1000,0))
                t.append(("pay",min(d+timedelta(days=25),datetime.now()),nm,round(a2*0.5/1000)*1000,1))
                if ci%2==0: t.append(("pay",max(d-timedelta(days=5),bd),nm,round(a1*0.3/1000)*1000,2))
            t.append(("purchase",bd.replace(day=5),SUP[m%2][0],round(400_000*f/1000)*1000,2))
            t.append(("act",bd.replace(day=20),CLIENTS[0][0],round(120_000*f/1000)*1000,3))
            t.append(("order",bd.replace(day=22),CLIENTS[1][0],round(300_000*f/1000)*1000,4))
        return [x for x in t if s.doc.get(x[0])]
    def step3(s):
        s.log("=== ШАГ 3: ВСЕ ОПЕРАЦИИ (12 мес) ===","head")
        if not s.cat: s.discover()
        if not s.doc.get("sale"): s.log("нет продаж","err"); return
        s.refs(); T=s.plan(); tot=len(T); done=bad=0; s.prog(0,tot)
        lbl={"sale":"продажа","pay":"оплата","purchase":"закупка","act":"акт","order":"заявка"}
        items=s.reg["items"] or [s.r.get("item")]
        for kind,d,nm,a,ix in T:
            c=s.reg["counterparties"].get(nm)
            if not c: continue
            it=items[ix%len(items)] if items and items[0] else None
            try:
                ref,p,real=s.make(kind,d,c,a,nm,post=(kind!="order"),item=it)
                bad+=0 if p else 1
                ex=f" сумма={rub(real)}" if kind in ("sale","purchase","act") else ""
                s.log(f"  [{done+1}/{tot}] {lbl[kind]} {d:%d.%m.%Y} {nm} {rub(a)} -> {'проведён' if p else 'ЧЕРНОВИК'}{ex}","ok" if p else "warn")
            except Err as e: s.log(f"  {lbl[kind]} {d:%d.%m.%Y}: {e.message[:150]}","err")
            done+=1; s.prog(done,tot); time.sleep(SLEEP)
        s.log(f"=== ГОТОВО: {done}, черновиков {bad} ===","head")
    def step4(s):
        s.log("=== ШАГ 4: ИТОГИ ===","head")
        if not s.cat: s.discover()
        nm={v:k for k,v in s.reg["counterparties"].items()}
        sr={r["ref"] for r in s.reg["documents"].get(s.doc["sale"],[])}
        pr={r["ref"] for r in s.reg["documents"].get(s.doc["pay"],[])}
        sales=[r for r in s.api.all(s.doc["sale"],"Ref_Key,Date,СуммаДокумента,Контрагент_Key,Posted") if r["Ref_Key"] in sr and r.get("Posted")]
        pays=[r for r in s.api.all(s.doc["pay"],"Ref_Key,СуммаДокумента,Контрагент_Key,Posted") if r["Ref_Key"] in pr and r.get("Posted")]
        rev,paid,sh=defaultdict(float),defaultdict(float),defaultdict(list); zero=0
        for r in sales:
            a=float(r.get("СуммаДокумента",0) or 0)
            if not a:
                zero+=1
                for nv in s.s.navs(s.doc["sale"]):
                    if nv in BAD: continue
                    try: rows=s.api.nav(s.doc["sale"],r["Ref_Key"],nv)
                    except Err: continue
                    v=sum(float(x.get("Сумма",0) or 0) for x in rows)
                    if v: a=v; break
            dt=datetime.fromisoformat(r["Date"]); rev[dt.strftime("%Y-%m")]+=a; sh[r["Контрагент_Key"]].append((dt,a))
        for r in pays: paid[r["Контрагент_Key"]]+=float(r["СуммаДокумента"])
        tr=sum(a for v in sh.values() for _,a in v); tp=sum(float(r["СуммаДокумента"]) for r in pays)
        s.log(f"  продаж: {len(sales)} на {rub(tr)} ₽ (нулевых {zero})","ok" if tr else "warn")
        s.log(f"  оплат: {len(pays)} на {rub(tp)} ₽","ok")
        for m,v in sorted(rev.items()): s.log(f"    {m}: {rub(v)} ₽")
        deb=[]
        for ref,x in sh.items():
            x.sort(); tot=sum(a for _,a in x); pd=paid.get(ref,0.0); debt=tot-pd
            if debt<=0: continue
            rest,fu=pd,x[-1][0]
            for dt,a in x:
                if rest>=a: rest-=a
                else: fu=dt; break
            deb.append({"client":nm.get(ref,ref[:8]),"debt":round(debt,2),"days":(datetime.now()-fu).days})
        deb.sort(key=lambda z:-z["debt"])
        for d in deb: s.log(f"    {d['client']}: {rub(d['debt'])} ₽ / {d['days']} дн.","warn" if d["days"]>30 else "ok")
        Path("totals.json").write_text(json.dumps({"total_revenue":tr,"total_paid":tp,"total_debt":sum(d["debt"] for d in deb),
            "revenue_monthly":dict(sorted(rev.items())),"debtors":deb,"as_of":iso()},ensure_ascii=False,indent=1),encoding="utf-8")
        s.log("=== ГОТОВО ===","head")
    def step5(s):
        s.log("=== ШАГ 5: ОЧИСТКА ===","head")
        if not s.cat: s.discover()
        tot=sum(len(v) for v in s.reg["documents"].values())+sum(len(v) for v in s.reg["catalogs"].values())
        n=0; s.prog(0,max(tot,1))
        for e,rs in s.reg["documents"].items():
            for r in rs:
                try:
                    if r["posted"]: s.api.patch(e,r["ref"],{"Posted":False})
                    s.api.dele(e,r["ref"])
                except Err:
                    try: s.api.patch(e,r["ref"],{"DeletionMark":True})
                    except Err: pass
                n+=1; s.prog(n,tot); time.sleep(SLEEP)
        for e,rs in s.reg["catalogs"].items():
            for r in rs:
                try: s.api.patch(e,r,{"DeletionMark":True})
                except Err: pass
                n+=1; s.prog(n,tot); time.sleep(SLEEP)
        REG.with_suffix(".bak.json").write_text(json.dumps(s.reg,ensure_ascii=False,indent=1),encoding="utf-8")
        s.reg={"counterparties":{},"items":[],"catalogs":{},"documents":{}}; s._sv()
        s.log("=== ГОТОВО ===","head")

class GUI:
    def __init__(s,root):
        s.root=root; root.title("Заполнение 1С УНФ (OData)"); root.geometry("1180x720")
        s.q=queue.Queue(); s.busy=False; s.w=None; s.lock=None; s.cr=None
        t=Frame(root); t.pack(fill=X,padx=8,pady=6)
        Label(t,text="URL:").grid(row=0,column=0,sticky=W); s.url=Entry(t,width=95); s.url.grid(row=0,column=1,columnspan=6,sticky=W)
        Label(t,text="Логин:").grid(row=1,column=0,sticky=W); s.u=Entry(t,width=30); s.u.grid(row=1,column=1,sticky=W)
        Label(t,text="Пароль:").grid(row=1,column=2,sticky=W); s.p=Entry(t,width=28,show="*"); s.p.grid(row=1,column=3,sticky=W)
        s.sv=BooleanVar(); Checkbutton(t,text="сохранить",variable=s.sv).grid(row=1,column=4,sticky=W)
        s.sh=BooleanVar(); Checkbutton(t,text="показать",variable=s.sh,command=lambda:s.p.configure(show="" if s.sh.get() else "*")).grid(row=1,column=5,sticky=W)
        Button(t,text="Сохранить",command=s.save).grid(row=1,column=6,padx=6)
        s.url.insert(0,BASE_DEF); s.u.insert(0,USER_DEF); s.load()
        b=Frame(root); b.pack(fill=BOTH,expand=True,padx=8,pady=4)
        L=Frame(b,width=250); L.pack(side=LEFT,fill=Y); L.pack_propagate(False); s.bs=[]
        def sec(x): Label(L,text=x,fg="#0a7a2f" if "БЕЗ" in x else "#b00020",font=("Segoe UI",10,"bold")).pack(anchor=W,pady=(10,2))
        def bt(x,f):
            z=Button(L,text=x,width=32,command=lambda:s.run(f)); z.pack(pady=2); s.bs.append(z)
        sec("БЕЗ ЗАПИСИ"); bt("0. Проверить вход","step0"); bt("1. Разведка","step1"); bt("4. Итоги","step4")
        sec("ЗАПИСЬ"); bt("2. ТЕСТ: продажа + оплата","step2"); bt("7. Начальные остатки","step7"); bt("3. ВСЕ ОПЕРАЦИИ (12 мес)","step3"); bt("5. Очистить","step5")
        Label(L,text="Порядок: 5→1→2→7→3→4\n\nШаг 2 покажет сумму в базе.\nЕсли она ≠ 0 — запускайте 3.",justify=LEFT,fg="#555").pack(anchor=W,pady=12)
        R=Frame(b); R.pack(side=RIGHT,fill=BOTH,expand=True)
        s.txt=ScrolledText(R,font=("Consolas",9),state=DISABLED,wrap="word"); s.txt.pack(fill=BOTH,expand=True)
        for k,c in [("net","#8a8a8a"),("ok","#0a7a2f"),("warn","#b07000"),("err","#b00020"),("head","#003399")]: s.txt.tag_config(k,foreground=c)
        bo=Frame(root); bo.pack(fill=X,padx=8,pady=4)
        s.pb=ttk.Progressbar(bo,mode="determinate"); s.pb.pack(fill=X)
        s.st=StringVar(value="готово"); Label(bo,textvariable=s.st,anchor=W).pack(fill=X)
        root.protocol("WM_DELETE_WINDOW",s.close); root.after(100,s.poll)
    def load(s):
        if SET.exists():
            try:
                j=json.loads(SET.read_text(encoding="utf-8"))
                s.url.delete(0,END); s.url.insert(0,j.get("url",BASE_DEF))
                s.u.delete(0,END); s.u.insert(0,j.get("user",USER_DEF))
                s.p.insert(0,j.get("pwd","")); s.sv.set(bool(j.get("pwd")))
            except Exception: pass
    def save(s):
        j={"url":s.url.get().strip(),"user":s.u.get().strip()}
        if s.sv.get(): j["pwd"]=s.p.get()
        SET.write_text(json.dumps(j,ensure_ascii=False,indent=1),encoding="utf-8"); s.log("Сохранено.","ok")
    def log(s,m,t="net"): s.q.put(("l",f"[{datetime.now():%H:%M:%S}] {m}",t))
    def prog(s,d,t): s.q.put(("p",d,t))
    def poll(s):
        try:
            while True:
                i=s.q.get_nowait()
                if i[0]=="l":
                    s.txt.configure(state=NORMAL); s.txt.insert(END,i[1]+"\n",i[2]); s.txt.see(END); s.txt.configure(state=DISABLED)
                elif i[0]=="p": s.pb["maximum"]=max(i[2],1); s.pb["value"]=i[1]; s.st.set(f"{i[1]} / {i[2]}")
                elif i[0]=="k": s.lock=i[1]; s.cr=i[2]
                elif i[0]=="d":
                    s.busy=False
                    for x in s.bs: x.configure(state=NORMAL)
                    s.st.set("готово")
        except queue.Empty: pass
        s.root.after(100,s.poll)
    def run(s,step):
        if s.busy: return
        u,us,p=s.url.get().strip(),s.u.get().strip(),s.p.get()
        if not u or not us or not p: messagebox.showwarning("","URL / логин / пароль"); return
        cr=(u,us,p); now=datetime.now().astimezone()
        if s.lock and now<s.lock and cr==s.cr:
            messagebox.showerror("Блокировка",f"~{int((s.lock-now).total_seconds())} с"); return
        if step in ("step2","step3","step5","step7") and not messagebox.askyesno("","Запись в 1С. Продолжить?"): return
        s.busy=True
        for x in s.bs: x.configure(state=DISABLED)
        s.pb["value"]=0
        def w():
            try:
                if s.w is None: s.w=Work(s.log,s.prog)
                s.w.api=API(u,us,p,s.log); s.w.log(f"Подключение: {us}","head")
                getattr(s.w,step)(); s.q.put(("k",None,None))
            except Auth as e:
                s.log(f"ВХОД: {e.message}","err"); s.q.put(("k",e.lock,cr))
            except Err as e: s.log(f"ОШИБКА: {e}","err")
            except Exception: s.log("СБОЙ:\n"+traceback.format_exc(),"err")
            finally: s.q.put(("d",))
        threading.Thread(target=w,daemon=True).start()
    def close(s):
        if s.busy and not messagebox.askyesno("","Идёт операция. Выйти?"): return
        s.root.destroy()

if __name__=="__main__":
    r=Tk(); GUI(r); r.mainloop()