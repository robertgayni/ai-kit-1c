#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AI-Kit v5.1 — агент по 1С + дашборд. Python 3.8+, только стандартная библиотека.
Запуск: python app.py
Все обращения к 1С — только чтение (GET).
"""
import base64
import csv
import io
import json
import os
import queue
import re
import ssl
import threading
import time
import webbrowser
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse, quote
from urllib.request import Request, urlopen

APP_DIR = os.path.dirname(os.path.abspath(__file__))
SETTINGS_FILE = os.path.join(APP_DIR, "settings.json")

DEFAULTS = {
    "odata_url": "https://msk1.1cfresh.com/a/sbm/4363574/odata/standard.odata",
    "odata_user": "odata_integration",
    "odata_pass": "Odata2026test",
    "llm_provider": "yandex",
    "yandex_api_key": "AQVNwMgNret0hes9e4tH5c1nKRdrqyMhXT6IQ3Qu",
    "yandex_folder_id": "b1gnse1iv5kcrk19f74s",
    "yandex_model": "yandexgpt-lite/latest",
    "llm_base_url": "https://ai.api.cloud.yandex.net/v1",
    "llm_api_key": "",
    "llm_model": "gpt-4o-mini",
    "mode": "auto",
    "date_from": "2026-01-01",
    "date_to": "",
    "debt_source": "auto",
    "include_acts": True,
    "include_cash": True,
    "use_tabular": True,
    "allowed_only": True,
    "insecure_ssl": False,
    "cache_ttl": 300,
    "company": "ГК Аврора",
    "llm_timeout": 120,
    "llm_max_steps": 10,
    "memory_messages": 12,
    "port": 8000,
    "row_limit": 30000,
    "entity_counterparties": "",
    "entity_sales": "",
    "entity_payments": "",
    "entity_register": "",
    "sales_amount_field": "",
    "sales_cp_field": "",
    "sales_operation": "",
    "payments_amount_field": "",
    "payments_cp_field": "",
    "payments_operation": "",
}
CFG = dict(DEFAULTS)

METRICS_DEFAULT = [
    {"label": "Заказы покупателей, шт", "entity": "Document_ЗаказПокупателя",
     "field": "", "agg": "count", "filter": "", "group_by": ""},
    {"label": "Сумма заказов", "entity": "Document_ЗаказПокупателя",
     "field": "СуммаДокумента", "agg": "sum", "filter": "", "group_by": ""},
]
METRICS = [dict(m) for m in METRICS_DEFAULT]

PRESETS = {
    "УНФ 3.0": {
        "entities": {"entity_sales": "Document_РасходнаяНакладная",
                     "entity_payments": "Document_ПоступлениеНаСчет",
                     "entity_register": "AccumulationRegister_РасчетыСПокупателями"},
        "metrics": [
            {"label": "Заказы покупателей, шт", "entity": "Document_ЗаказПокупателя", "field": "", "agg": "count", "filter": "", "group_by": ""},
            {"label": "Сумма заказов", "entity": "Document_ЗаказПокупателя", "field": "СуммаДокумента", "agg": "sum", "filter": "", "group_by": ""},
            {"label": "Акты выполненных работ", "entity": "Document_АктВыполненныхРабот", "field": "СуммаДокумента", "agg": "sum", "filter": "", "group_by": ""},
            {"label": "Долг по регистру расчётов", "entity": "AccumulationRegister_РасчетыСПокупателями", "field": "СуммаBalance", "agg": "balance", "filter": "", "group_by": ""},
        ]},
    "УТ 11 / ERP": {
        "entities": {"entity_sales": "Document_РеализацияТоваровУслуг",
                     "entity_payments": "Document_ПоступлениеБезналичныхДенежныхСредств",
                     "entity_register": "AccumulationRegister_РасчетыСКлиентами"},
        "metrics": [
            {"label": "Заказы клиентов, шт", "entity": "Document_ЗаказКлиента", "field": "", "agg": "count", "filter": "", "group_by": ""},
            {"label": "Сумма заказов клиентов", "entity": "Document_ЗаказКлиента", "field": "СуммаДокумента", "agg": "sum", "filter": "", "group_by": ""},
            {"label": "Реализации, сумма", "entity": "Document_РеализацияТоваровУслуг", "field": "СуммаДокумента", "agg": "sum", "filter": "", "group_by": ""},
            {"label": "Возвраты товаров", "entity": "Document_ВозвратТоваровОтКлиента", "field": "СуммаДокумента", "agg": "sum", "filter": "", "group_by": ""},
        ]},
    "Бухгалтерия 3.0": {
        "entities": {"entity_sales": "Document_РеализацияТоваровУслуг",
                     "entity_payments": "Document_ПоступлениеНаРасчетныйСчет", "entity_register": ""},
        "metrics": [
            {"label": "Реализации, сумма", "entity": "Document_РеализацияТоваровУслуг", "field": "СуммаДокумента", "agg": "sum", "filter": "", "group_by": ""},
            {"label": "Поступления на р/с", "entity": "Document_ПоступлениеНаРасчетныйСчет", "field": "СуммаДокумента", "agg": "sum", "filter": "", "group_by": ""},
            {"label": "Списания с р/с", "entity": "Document_СписаниеСРасчетногоСчета", "field": "СуммаДокумента", "agg": "sum", "filter": "", "group_by": ""},
        ]},
    "Универсальный": {"entities": {}, "metrics": [
        {"label": "Контрагентов, шт", "entity": "Catalog_Контрагенты", "field": "", "agg": "count", "filter": "DeletionMark eq false", "group_by": ""},
        {"label": "Номенклатура, шт", "entity": "Catalog_Номенклатура", "field": "", "agg": "count", "filter": "DeletionMark eq false", "group_by": ""}]},
}

REQ_1C = ["odata_url", "odata_user", "odata_pass"]
REQ_YANDEX = ["yandex_api_key", "yandex_folder_id"]
REQ_OPENAI = ["llm_api_key", "llm_base_url", "llm_model"]
TODAY = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
FENCE = chr(96) * 3
LOGQ = queue.Queue()
RESULTQ = queue.Queue()

EXACT_CAT = ["Catalog_Контрагенты", "Catalog_Покупатели", "Catalog_Клиенты"]
EXACT_SALES = ["Document_РасходнаяНакладная", "Document_РеализацияТоваровУслуг", "Document_РеализацияТоваров"]
EXACT_PAY = ["Document_ПоступлениеНаСчет", "Document_ПоступлениеБезналичныхДенежныхСредств",
             "Document_ПоступлениеНаРасчетныйСчет"]
ACT_NAMES = ["Document_АктВыполненныхРабот", "Document_АктНаПередачуПрав", "Document_ЗаказНаряд"]
CASH_NAMES = ["Document_ПоступлениеВКассу", "Document_ПриходныйКассовыйОрдер"]
CAT_NOISE = ("сегмент", "виды", "групп", "категор", "тип", "состоян", "причин", "шаблон",
             "настройк", "правил", "вариант", "классиф", "статус", "роль", "тег", "свойств",
             "значени", "контакт", "договор", "банковск", "источник", "привлечен")
NUM_HINTS = ("сумма", "итого", "amount", "всего")
AMT_PRIORITY = {"sales": ("СуммаДокумента", "СуммаОбщая", "СуммаИтого", "Итого", "Сумма"),
                "payments": ("СуммаДокумента", "СуммаПоступления", "СуммаОплаты", "Сумма")}
AMT_EXCLUDE = {"sales": ("ндс", "скидк", "наценк", "оплат", "зачет", "аванс", "себестоим", "долг", "взаиморасчет"),
               "payments": ("ндс", "скидк", "зачет", "себестоим")}
SALES_OP_PREF = ("продажапокупателю", "реализация", "продаж")
PAY_OP_PREF = ("оплатаотпокупателя", "отпокупателя", "оплатаотклиента", "отклиента", "покупател", "клиент")
AGING = [("0-7", 0, 7), ("8-15", 8, 15), ("16-30", 16, 30), ("31-60", 31, 60), ("60+", 61, 10 ** 6)]


def log(msg):
    line = f"[{datetime.now():%H:%M:%S}] {msg}"
    print(line, flush=True)
    LOGQ.put(line)


def friendly_error(e):
    if isinstance(e, HTTPError):
        if e.code in (401, 403):
            return f"HTTP {e.code}: неверный логин/пароль или нет прав (роль УдаленныйДоступOData)"
        if e.code == 404:
            return "HTTP 404: неверный адрес базы или объект не опубликован в OData"
        if e.code == 400:
            return "HTTP 400: ошибка в $filter/$select/$orderby — имена полей берите из describe_entity"
        if e.code == 429:
            return "HTTP 429: превышена квота"
        return f"HTTP {e.code}: {e.reason}"
    if isinstance(e, URLError):
        return f"Сеть/адрес/SSL: {e.reason}"
    return str(e)


def missing_fields():
    return [] if CFG["mode"] == "demo" else [k for k in REQ_1C if not str(CFG.get(k, "")).strip()]


def llm_required():
    return REQ_YANDEX if CFG["llm_provider"] == "yandex" else REQ_OPENAI


def llm_configured():
    return all(str(CFG.get(k, "")).strip() for k in llm_required())


def llm_model_name():
    if CFG["llm_provider"] == "yandex":
        m = CFG["yandex_model"].strip()
        return m if m.startswith("gpt://") else f"gpt://{CFG['yandex_folder_id']}/{m}"
    return CFG["llm_model"]


def money(v):
    try:
        return f"{float(v):,.0f}".replace(",", " ") + " руб."
    except Exception:
        return str(v)


def fmt_val(v):
    if isinstance(v, float):
        return round(v, 2)
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False)[:80]
    return v


class OData:
    def __init__(self, base, user, password, insecure=False, timeout=120):
        self.base = (base or "").rstrip("/")
        self.user, self.password, self.timeout = user, password, timeout
        self.ctx = ssl._create_unverified_context() if insecure else None

    def get(self, path):
        headers = {"Accept": "application/json"}
        if self.user:
            token = base64.b64encode(f"{self.user}:{self.password}".encode()).decode()
            headers["Authorization"] = "Basic " + token
        return urlopen(Request(self.base + "/" + path, headers=headers),
                       timeout=self.timeout, context=self.ctx).read()

    def schema(self):
        root = ET.fromstring(self.get("$metadata"))
        sets, types = {}, {}
        for e in root.iter():
            tag = e.tag.split("}")[-1]
            if tag == "EntitySet" and "Name" in e.attrib:
                sets[e.attrib["Name"]] = e.attrib.get("EntityType", "").split(".")[-1]
            elif tag == "EntityType" and "Name" in e.attrib:
                types[e.attrib["Name"]] = [(p.attrib.get("Name", ""), p.attrib.get("Type", ""))
                                           for p in e if p.tag.split("}")[-1] == "Property"]
        return sets, types

    def count(self, entity, filt=None):
        q = quote(entity) + "/$count"
        p = []
        if filt:
            p.append("$filter=" + quote(filt))
        if CFG["allowed_only"]:
            p.append("allowedOnly=true")
        if p:
            q += "?" + "&".join(p)
        try:
            return int(self.get(q).decode("utf-8").strip())
        except Exception:
            return None

    def _func(self, entity, func, params=""):
        q = f"{quote(entity)}/{func}({params})?$format=json"
        if CFG["allowed_only"]:
            q += "&allowedOnly=true"
        log(f"1С GET {entity}/{func}({params})")
        return json.loads(self.get(q)).get("value", [])

    def balance(self, entity, params=""):
        return self._func(entity, "Balance", params)

    def turnovers(self, entity, params=""):
        return self._func(entity, "Turnovers", params)

    def rows(self, entity, select=None, filt=None, page=1000, limit=None, orderby="Ref_Key"):
        limit = int(CFG["row_limit"]) if limit is None else int(limit)
        out, skip = [], 0
        while len(out) < limit:
            q = f"{quote(entity)}?$format=json&$top={min(page, limit - len(out))}&$skip={skip}"
            if orderby:
                q += "&$orderby=" + quote(orderby)
            if select:
                q += "&$select=" + quote(select)
            if filt:
                q += "&$filter=" + quote(filt)
            if CFG["allowed_only"]:
                q += "&allowedOnly=true"
            batch = None
            for attempt in range(3):
                try:
                    log(f"1С GET {entity} skip={skip}")
                    batch = json.loads(self.get(q)).get("value", [])
                    break
                except Exception as e:
                    if attempt == 2:
                        raise
                    log("  сбой: " + friendly_error(e) + " — пауза 2 с")
                    time.sleep(2)
            out.extend(batch)
            if len(batch) < page:
                break
            skip += page
        return out[:limit]


SCHEMA_CACHE = {"key": None, "ts": 0, "od": None, "sets": {}, "types": {}}
NAMES_CACHE = {"key": None, "ts": 0, "names": {}}


def get_schema(force=False):
    key = (CFG["odata_url"], CFG["odata_user"], CFG["odata_pass"], CFG["insecure_ssl"])
    if (not force and SCHEMA_CACHE["od"] and SCHEMA_CACHE["key"] == key
            and time.time() - SCHEMA_CACHE["ts"] < int(CFG["cache_ttl"])):
        return SCHEMA_CACHE["od"], SCHEMA_CACHE["sets"], SCHEMA_CACHE["types"]
    od = OData(CFG["odata_url"], CFG["odata_user"], CFG["odata_pass"], CFG["insecure_ssl"])
    sets, types = od.schema()
    log(f"Метаданные: сущностей {len(sets)}")
    SCHEMA_CACHE.update(key=key, ts=time.time(), od=od, sets=sets, types=types)
    return od, sets, types


def role_candidates(sets, role):
    if role == "counterparties":
        prefix, exact, banned = "Catalog_", EXACT_CAT, CAT_NOISE
        weighted = [("контрагент", 10), ("покупател", 6), ("клиент", 5)]
    elif role == "sales":
        prefix, exact = "Document_", EXACT_SALES
        banned = ("возврат", "корректировк", "заказ", "план", "списан", "счетнаоплату",
                  "перемещ", "комисси", "передач", "книг", "формирован")
        weighted = [("реализациятоваровуслуг", 20), ("расходнаянакладная", 18), ("реализац", 10), ("отгрузк", 6)]
    else:
        prefix, exact = "Document_", EXACT_PAY
        banned = ("списан", "расход", "возврат", "заявк", "план", "перемещ", "зачет", "касс")
        weighted = [("поступлениебезналичных", 20), ("поступлениенасчет", 18),
                    ("поступлениенарасчетныйсчет", 18), ("поступлениеденежных", 12),
                    ("платежноепоручениевходящее", 10), ("поступление", 5)]
    scored = []
    for name in sets:
        if not name.startswith(prefix) or "_" in name[len(prefix):]:
            continue
        low = name.lower()
        if any(b in low for b in banned):
            continue
        score = sum(w for kw, w in weighted if kw in low)
        if score <= 0:
            continue
        if name in exact:
            score += 1000 - exact.index(name) * 10
        scored.append((-score, len(name), name))
    scored.sort()
    return [n for _, _, n in scored]


def find_prop(props, exact=(), contains=(), ends=(), type_hint=None):
    names = [n for n, _ in props]
    for want in exact:
        for n in names:
            if n.lower() == want.lower():
                return n
    for kw in contains:
        for n in names:
            if kw in n.lower() and (ends == () or n.endswith(ends)):
                return n
    if type_hint:
        for n, t in props:
            if type_hint in t:
                return n
    return ""


def numeric_totals(rows):
    tot = {}
    for r in rows:
        for k, v in r.items():
            if v is None or isinstance(v, bool):
                continue
            if isinstance(v, (int, float)):
                tot[k] = tot.get(k, 0.0) + abs(float(v))
            elif isinstance(v, str):
                s = v.strip().replace(" ", "")
                if s and re.fullmatch(r"-?\d+(\.\d+)?", s):
                    tot[k] = tot.get(k, 0.0) + abs(float(s))
    return tot


def pick_amount_field(totals, role):
    ban = AMT_EXCLUDE.get(role, ())
    cands = [k for k, v in totals.items() if v > 0 and any(h in k.lower() for h in NUM_HINTS)
             and not any(b in k.lower() for b in ban)]
    if not cands:
        return ""
    for pref in AMT_PRIORITY.get(role, ()):
        for k in cands:
            if k.lower() == pref.lower():
                return k
    return max(cands, key=lambda k: totals[k])


def pick_balance_field(totals):
    bal = [k for k, v in totals.items() if v > 0 and k.lower().endswith("balance")
           and "количеств" not in k.lower() and "ндс" not in k.lower()]
    if not bal:
        return ""
    return next((k for k in bal if "сумма" in k.lower()), max(bal, key=lambda k: totals[k]))


def pick_cp_field(rows, keys):
    keys = set(keys)
    best, hits_best = "", 0
    for f in {k for r in rows for k in r if k.endswith("_Key")}:
        hits = sum(1 for r in rows if r.get(f) in keys)
        if hits > hits_best:
            best, hits_best = f, hits
    return best, hits_best


def get_names(force=False):
    key = (CFG["odata_url"], CFG["odata_user"])
    if (not force and NAMES_CACHE["names"] and NAMES_CACHE["key"] == key
            and time.time() - NAMES_CACHE["ts"] < int(CFG["cache_ttl"])):
        return NAMES_CACHE["names"]
    names = {}
    try:
        od, sets, types = get_schema()
        cand = role_candidates(sets, "counterparties")
        cat = CFG["entity_counterparties"] or (cand[0] if cand else "")
        if cat:
            props = types.get(sets.get(cat, ""), [])
            ck = find_prop(props, exact=("Ref_Key",)) or "Ref_Key"
            cn = find_prop(props, exact=("Description", "Наименование"), contains=("наименование",))
            if cn:
                for r in od.rows(cat, select=ck + "," + cn, limit=20000):
                    names[r.get(ck)] = r.get(cn)
    except Exception as e:
        log("Справочник имён: " + friendly_error(e))
    NAMES_CACHE.update(key=key, ts=time.time(), names=names)
    return names


def detect_operation(rows, override="", prefer=SALES_OP_PREF):
    field = ""
    for r in rows:
        for k in r:
            if k.lower() in ("операция", "видоперации", "хозяйственнаяоперация"):
                field = k
                break
        if field:
            break
    if not field:
        return "", "", {}
    dist = {}
    for r in rows:
        v = str(r.get(field) or "")
        dist[v] = dist.get(v, 0) + 1
    if override:
        return field, override, dist
    for p in prefer:
        for v in dist:
            if p in v.lower():
                return field, v, dist
    return field, "", dist


def date_filters(props, dfrom=None, dto=None):
    f = find_prop(props, exact=("Date", "Дата", "Period", "Период"), contains=("дата",), type_hint="DateTime")
    if not f:
        return "", []
    out = []
    a = str(dfrom if dfrom is not None else CFG["date_from"]).strip()
    b = str(dto if dto is not None else CFG["date_to"]).strip()
    if a:
        out.append(f"{f} ge datetime'{a}T00:00:00'")
    if b:
        out.append(f"{f} le datetime'{b}T23:59:59'")
    return f, out


def tabular_sums(od, sets, doc_entity):
    parts = [s for s in sets if s.startswith(doc_entity + "_") and not s.endswith(("_RowType", "_RecordType"))]
    sums, used = defaultdict(float), []
    for p in parts:
        low = p.lower()
        if any(x in low for x in ("скидк", "наценк", "предоплат", "бонус", "промокод", "штрихкод",
                                  "сери", "прослежива", "подарк", "дополнительн", "набор", "упаковк")):
            continue
        try:
            sample = od.rows(p, limit=20, page=20)
        except Exception:
            continue
        f = pick_amount_field(numeric_totals(sample), "sales")
        if not f:
            continue
        try:
            rows = od.rows(p, select="Ref_Key," + f, limit=60000)
        except Exception:
            continue
        for r in rows:
            try:
                sums[r.get("Ref_Key")] += float(r.get(f) or 0)
            except Exception:
                pass
        used.append(p + "." + f)
    return sums, used


def register_debt(od, sets, names):
    if CFG["entity_register"]:
        cands = [CFG["entity_register"]]
    else:
        cands = sorted([s for s in sets if s.startswith("AccumulationRegister_") and "расчет" in s.lower()
                        and ("покупател" in s.lower() or "клиент" in s.lower())], key=len)
    for reg in cands:
        try:
            rows = od.balance(reg)
        except Exception as e:
            log(f"  регистр {reg}: " + friendly_error(e))
            continue
        if not rows:
            continue
        cpf, _ = pick_cp_field(rows, names.keys())
        amt = pick_balance_field(numeric_totals(rows))
        if not cpf or not amt:
            continue
        agg = defaultdict(float)
        for r in rows:
            agg[names.get(r.get(cpf), "Неизвестный контрагент")] += float(r.get(amt) or 0)
        log(f"  дебиторка из регистра {reg}: поле {amt}, должников {sum(1 for v in agg.values() if v > 0)}")
        return {"entity": reg, "cp": cpf, "amount": amt,
                "by_client": {k: round(v, 2) for k, v in agg.items()}}
    return None


DEMO_CLIENTS = [("ООО СтройМонтаж", "0274123456"), ("АО БашСтрой", "0275234567"),
                ("ООО ЖБИ-Трейд", "0276345678"), ("ООО КарьерСнаб", "0277456789"),
                ("ИП Сафин Р.Р.", "027812345678"), ("ООО ДорСтройСервис", "0279567890")]
DEMO_SHIPMENTS = [("ООО СтройМонтаж", 150, 1250000, "УТ-000101"), ("ООО СтройМонтаж", 75, 830000, "УТ-000142"),
                  ("ООО СтройМонтаж", 20, 460000, "УТ-000187"), ("АО БашСтрой", 120, 2150000, "УТ-000118"),
                  ("АО БашСтрой", 40, 940000, "УТ-000171"), ("ООО ЖБИ-Трейд", 95, 680000, "УТ-000129"),
                  ("ООО ЖБИ-Трейд", 30, 510000, "УТ-000165"), ("ООО КарьерСнаб", 60, 1780000, "УТ-000150"),
                  ("ООО ДорСтройСервис", 45, 350000, "УТ-000160"), ("ООО ДорСтройСервис", 12, 275000, "УТ-000190"),
                  ("ИП Сафин Р.Р.", 10, 190000, "УТ-000195")]
DEMO_PAYMENTS = [("ООО СтройМонтаж", 140, 1250000, "БН-000045"), ("ООО СтройМонтаж", 60, 500000, "БН-000078"),
                 ("АО БашСтрой", 100, 2150000, "БН-000052"), ("ООО ЖБИ-Трейд", 80, 680000, "БН-000061"),
                 ("ООО ЖБИ-Трейд", 25, 510000, "БН-000090"), ("ООО ДорСтройСервис", 30, 350000, "БН-000083"),
                 ("ИП Сафин Р.Р.", 5, 190000, "БН-000095")]


def demo_payload():
    cats = [{"key": n, "name": n, "inn": i} for n, i in DEMO_CLIENTS]
    ships = [{"key": num, "client": c, "date": TODAY - timedelta(days=d), "amount": float(a), "number": num}
             for c, d, a, num in DEMO_SHIPMENTS]
    pays = [{"key": num, "client": c, "date": TODAY - timedelta(days=d), "amount": float(a), "number": num}
            for c, d, a, num in DEMO_PAYMENTS]
    return cats, ships, pays, {"source": "демо-данные", "error": "", "mapping": None, "register": None,
                               "debt_source": "documents",
                               "counts": {"counterparties": len(cats), "sales": len(ships), "payments": len(pays)}}


def load_documents(od, sets, types, role, ent, names):
    props = types.get(sets.get(ent, ""), [])
    key = find_prop(props, exact=("Ref_Key",)) or "Ref_Key"
    date = find_prop(props, exact=("Date", "Дата"), contains=("дата",), type_hint="DateTime")
    num = find_prop(props, exact=("Number", "Номер"), contains=("номер",))
    posted = bool(find_prop(props, exact=("Posted",)))
    dele = bool(find_prop(props, exact=("DeletionMark",)))
    base = []
    if dele:
        base.append("DeletionMark eq false")
    if posted:
        base.append("Posted eq true")
    try:
        sample = od.rows(ent, select="**", filt=" and ".join(base) or None, limit=25, page=25)
    except Exception:
        sample = od.rows(ent, limit=25, page=25)
    totals = numeric_totals(sample)
    amt_ov = CFG["sales_amount_field"] if role == "sales" else CFG["payments_amount_field"]
    amt = amt_ov or find_prop(props, exact=("СуммаДокумента",), contains=("сумма",), type_hint="Decimal")
    if not amt_ov and totals.get(amt, 0) <= 0:
        better = pick_amount_field(totals, role)
        if better:
            amt = better
    cp_ov = CFG["sales_cp_field"] if role == "sales" else CFG["payments_cp_field"]
    cpf = cp_ov or find_prop(props, contains=("контрагент", "покупател", "клиент", "плательщик"), ends="_Key")
    if not cp_ov:
        guess, hits = pick_cp_field(sample, names.keys())
        if hits and (not cpf or sum(1 for r in sample if r.get(cpf) in names) < hits):
            cpf = guess
    ov = CFG["sales_operation"] if role == "sales" else CFG["payments_operation"]
    opf, opv, dist = detect_operation(sample, ov, SALES_OP_PREF if role == "sales" else PAY_OP_PREF)
    filters = list(base)
    _, df = date_filters(props)
    filters += df
    if opf and opv:
        filters.append(f"{opf} eq '{opv}'")
    sel = ",".join(x for x in (key, date, num, amt, cpf) if x)
    out = []
    for r in od.rows(ent, sel, " and ".join(filters) or None):
        try:
            out.append({"key": r.get(key), "number": r.get(num, ""),
                        "date": datetime.fromisoformat(str(r.get(date))[:19]),
                        "amount": float(r.get(amt) or 0),
                        "client": names.get(r.get(cpf), "Неизвестный контрагент")})
        except Exception as ex:
            log(f"пропуск {ent}: {ex}")
    used = []
    if role == "sales" and out and sum(x["amount"] for x in out) == 0 and CFG["use_tabular"]:
        log(f"  {ent}: суммы в шапке нулевые — беру из табличных частей")
        sums, used = tabular_sums(od, sets, ent)
        if sums:
            for x in out:
                x["amount"] = round(sums.get(x["key"], 0.0), 2)
    info = {"entity": ent, "amount": amt, "cp": cpf, "count": len(out),
            "sum": round(sum(x["amount"] for x in out), 2), "tabular": used}
    log(f"{role}: {ent} — {info['count']} док., сумма={info['sum']}")
    return out, info


def load_1c():
    od, sets, types = get_schema(force=True)
    if not sets:
        raise RuntimeError("состав OData пуст — включите объекты в настройках интерфейса OData")
    cand = role_candidates(sets, "counterparties")
    cat = CFG["entity_counterparties"] or (cand[0] if cand else "")
    if not cat:
        raise RuntimeError("не найден справочник контрагентов")
    cp = types.get(sets.get(cat, ""), [])
    ck = find_prop(cp, exact=("Ref_Key",)) or "Ref_Key"
    cn = find_prop(cp, exact=("Description", "Наименование"), contains=("наименование",))
    ci = find_prop(cp, exact=("ИНН",), contains=("инн",))
    cdel = bool(find_prop(cp, exact=("DeletionMark",)))
    raw = od.rows(cat, ",".join(x for x in (ck, cn, ci) if x), "DeletionMark eq false" if cdel else None)
    cats = [{"key": r.get(ck), "name": r.get(cn, "?"), "inn": r.get(ci, "")} for r in raw]
    names = {c["key"]: c["name"] for c in cats}
    NAMES_CACHE.update(key=(CFG["odata_url"], CFG["odata_user"]), ts=time.time(), names=names)
    log(f"Контрагенты: {cat} — {len(cats)}")

    def pick(role, override):
        if override:
            return override
        for e in role_candidates(sets, role)[:6]:
            try:
                if od.rows(e, select="Ref_Key", limit=1, page=1):
                    return e
            except Exception:
                continue
        c = role_candidates(sets, role)
        return c[0] if c else ""

    s_list = [pick("sales", CFG["entity_sales"])]
    p_list = [pick("payments", CFG["entity_payments"])]
    if CFG["include_acts"]:
        s_list += [a for a in ACT_NAMES if a in sets][:1]
    if CFG["include_cash"]:
        p_list += [a for a in CASH_NAMES if a in sets][:1]
    ships, pays, mapping = [], [], {"counterparties": {"entity": cat}}
    for ent in dict.fromkeys([x for x in s_list if x]):
        try:
            rows, info = load_documents(od, sets, types, "sales", ent, names)
            ships += rows
            mapping.setdefault("sales_all", []).append(info)
        except Exception as e:
            log(f"  {ent}: " + friendly_error(e))
    for ent in dict.fromkeys([x for x in p_list if x]):
        try:
            rows, info = load_documents(od, sets, types, "payments", ent, names)
            pays += rows
            mapping.setdefault("payments_all", []).append(info)
        except Exception as e:
            log(f"  {ent}: " + friendly_error(e))
    reg = register_debt(od, sets, names) if CFG["debt_source"] in ("auto", "register") else None
    if not reg:
        log("  дебиторка по документам (отгрузки минус оплаты)")
    return cats, ships, pays, {"source": "1С OData", "error": "", "mapping": mapping, "register": reg,
                               "debt_source": "register" if reg else "documents",
                               "counts": {"counterparties": len(cats), "sales": len(ships), "payments": len(pays)}}


def top_groups(rows, gfield, vfield=None, names=None, top=8):
    agg, cnt = defaultdict(float), defaultdict(int)
    for r in rows:
        raw = r.get(gfield)
        k = (names or {}).get(raw, str(raw if raw not in (None, "") else "—"))
        cnt[k] += 1
        if vfield:
            try:
                agg[k] += float(r.get(vfield) or 0)
            except Exception:
                pass
    items = agg if vfield else cnt
    return {k: round(v, 2) for k, v in sorted(items.items(), key=lambda x: -x[1])[:top]}


def compute_metrics(od, sets, types, metrics, names=None):
    out = []
    for m in metrics:
        ent = str(m.get("entity", "")).strip()
        agg = (m.get("agg") or "sum").lower()
        field = str(m.get("field", "")).strip()
        gfield = str(m.get("group_by", "")).strip()
        if not ent or ent not in sets:
            out.append({**m, "ok": False, "value": None, "note": "сущность не найдена"})
            continue
        props = types.get(sets.get(ent, ""), [])
        _, df = date_filters(props)
        flt = " and ".join([f for f in [str(m.get("filter", "")).strip()] if f] + df) or None
        try:
            if agg == "count":
                val = od.count(ent, flt)
                if val is None:
                    val = len(od.rows(ent, select="Ref_Key", filt=flt))
                groups = top_groups(od.rows(ent, select=gfield, filt=flt), gfield, None, names) if gfield else {}
                out.append({**m, "ok": True, "value": val, "groups": groups, "unit": "шт"})
                continue
            if agg == "balance":
                rows = od.balance(ent)
                field = field or pick_balance_field(numeric_totals(rows))
                vals = [float(r.get(field) or 0) for r in rows]
            else:
                if not field:
                    s = od.rows(ent, select="**", filt=flt, limit=20, page=20)
                    field = pick_amount_field(numeric_totals(s), "sales")
                    if not field:
                        out.append({**m, "ok": False, "value": None, "note": "не указано поле"})
                        continue
                rows = od.rows(ent, select=field + ("," + gfield if gfield else ""), filt=flt)
                vals = [float(r.get(field) or 0) for r in rows]
            if not vals:
                out.append({**m, "ok": True, "value": 0, "field": field, "groups": {}, "unit": "руб"})
                continue
            v = {"sum": sum(vals), "avg": sum(vals) / len(vals), "min": min(vals),
                 "max": max(vals)}.get(agg, sum(vals))
            groups = top_groups(rows, gfield, field, names) if gfield else {}
            out.append({**m, "ok": True, "value": round(v, 2), "field": field, "count": len(vals),
                        "groups": groups, "unit": "руб"})
        except Exception as e:
            out.append({**m, "ok": False, "value": None, "note": friendly_error(e)})
    return out


STATE = {"ts": 0, "payload": None, "metrics": []}
_LOCK = threading.Lock()


def get_payload(force=False):
    with _LOCK:
        if not force and STATE["payload"] and time.time() - STATE["ts"] < int(CFG["cache_ttl"]):
            return STATE["payload"]
        if CFG["mode"] == "demo" or not str(CFG["odata_url"]).strip():
            data = demo_payload()
        else:
            try:
                data = load_1c()
            except Exception as e:
                err = friendly_error(e)
                log("ОШИБКА 1С: " + err)
                cats, ships, pays, meta = demo_payload()
                meta["source"], meta["error"] = "демо (1С недоступна)", err
                data = (cats, ships, pays, meta)
        STATE.update(ts=time.time(), payload=data)
        log(f"Источник: {data[3]['source']}; {data[3]['counts']}")
        return data


def refresh_metrics():
    if CFG["mode"] == "demo" or not str(CFG["odata_url"]).strip():
        STATE["metrics"] = [{**m, "ok": False, "value": None, "note": "нужно подключение к 1С"} for m in METRICS]
        return STATE["metrics"]
    od, sets, types = get_schema()
    STATE["metrics"] = compute_metrics(od, sets, types, METRICS, get_names())
    log(f"Метрик: {sum(1 for m in STATE['metrics'] if m.get('ok'))}/{len(METRICS)}")
    return STATE["metrics"]


def fifo_days(ss, paid):
    if not ss:
        return 0
    rest, first = paid, ss[-1]["date"]
    for s in ss:
        if rest >= s["amount"]:
            rest -= s["amount"]
        else:
            first = s["date"]
            break
    return (TODAY - first).days


def compute(cats, ships, pays, meta):
    inn_by = {c["name"]: c["inn"] for c in cats}
    paid_by = defaultdict(float)
    for p in pays:
        paid_by[p["client"]] += p["amount"]
    by_client = defaultdict(list)
    for s in ships:
        by_client[s["client"]].append(s)
    for ss in by_client.values():
        ss.sort(key=lambda s: s["date"])
    reg, debtors = meta.get("register"), []
    if reg and reg.get("by_client"):
        for client, debt in reg["by_client"].items():
            if debt <= 0:
                continue
            ss = by_client.get(client, [])
            shipped = sum(s["amount"] for s in ss)
            paid_est = max(shipped - debt, 0.0)
            debtors.append({"client": client, "inn": inn_by.get(client, ""), "shipped": round(shipped, 2),
                            "paid": round(paid_est, 2), "debt": round(debt, 2),
                            "days_overdue": fifo_days(ss, paid_est), "docs": len(ss)})
    else:
        for client, ss in by_client.items():
            shipped = sum(s["amount"] for s in ss)
            paid = paid_by.get(client, 0.0)
            if shipped - paid <= 0:
                continue
            debtors.append({"client": client, "inn": inn_by.get(client, ""), "shipped": round(shipped, 2),
                            "paid": round(paid, 2), "debt": round(shipped - paid, 2),
                            "days_overdue": fifo_days(ss, paid), "docs": len(ss)})
    debtors.sort(key=lambda d: -d["debt"])
    rev = defaultdict(float)
    for s in ships:
        rev[s["date"].strftime("%Y-%m")] += s["amount"]
    revenue = [{"month": k, "revenue": round(v, 2)} for k, v in sorted(rev.items())]
    kpi = {"company": CFG["company"], "total_revenue": round(sum(s["amount"] for s in ships), 2),
           "total_paid": round(sum(p["amount"] for p in pays), 2),
           "total_debt": round(sum(d["debt"] for d in debtors), 2), "debtors_count": len(debtors),
           "as_of": TODAY.strftime("%Y-%m-%d"), "source": meta["source"],
           "debt_source": meta.get("debt_source", "documents")}
    return kpi, revenue, debtors, meta


def analytics():
    cats, ships, pays, meta = get_payload()
    kpi, revenue, debtors, _ = compute(cats, ships, pays, meta)
    pm, rm = defaultdict(float), defaultdict(float)
    for p in pays:
        pm[p["date"].strftime("%Y-%m")] += p["amount"]
    for s in ships:
        rm[s["date"].strftime("%Y-%m")] += s["amount"]
    series = [{"month": m, "revenue": round(rm.get(m, 0), 2), "payments": round(pm.get(m, 0), 2)}
              for m in sorted(set(rm) | set(pm))]
    aging = []
    for label, lo, hi in AGING:
        sel = [d for d in debtors if lo <= d["days_overdue"] <= hi]
        aging.append({"bucket": label, "amount": round(sum(d["debt"] for d in sel), 2), "count": len(sel)})
    rev_by, cnt_by = defaultdict(float), defaultdict(int)
    for s in ships:
        rev_by[s["client"]] += s["amount"]
        cnt_by[s["client"]] += 1
    top_clients = [{"client": k, "revenue": round(v, 2), "docs": cnt_by[k]}
                   for k, v in sorted(rev_by.items(), key=lambda x: -x[1])[:10]]
    total = kpi["total_debt"] or 1
    top5 = round(sum(d["debt"] for d in debtors[:5]), 2)
    reg = meta.get("register")
    if reg and reg.get("by_client"):
        advances = round(sum(-v for v in reg["by_client"].values() if v < 0), 2)
    else:
        pb = defaultdict(float)
        for p in pays:
            pb[p["client"]] += p["amount"]
        advances = round(sum(max(v - rev_by.get(c, 0), 0) for c, v in pb.items()), 2)
    days = max((TODAY - min([s["date"] for s in ships])).days, 1) if ships else 30
    extra = {"overdue30": round(sum(d["debt"] for d in debtors if d["days_overdue"] > 30), 2),
             "advances": advances, "avg_debt": round(total / len(debtors), 2) if debtors else 0,
             "max_debt": debtors[0]["debt"] if debtors else 0,
             "top5_share": round(top5 / total * 100, 1) if debtors else 0, "top5_sum": top5,
             "dso": round(kpi["total_debt"] / (kpi["total_revenue"] / days), 1) if kpi["total_revenue"] else 0,
             "period_days": days, "avg_check": round(kpi["total_revenue"] / len(ships), 2) if ships else 0}
    return {"kpi": kpi, "extra": extra, "series": series, "aging": aging, "debtors": debtors,
            "top_clients": top_clients, "meta": meta, "metrics": STATE["metrics"],
            "ships": ships, "pays": pays}


def selftest():
    kpi, _, debtors, _ = compute(*demo_payload())
    d = {x["client"]: x for x in debtors}
    checks = [("выручка", 9415000, kpi["total_revenue"]), ("оплачено", 5630000, kpi["total_paid"]),
              ("дебиторка", 3785000, kpi["total_debt"]), ("должников", 4, kpi["debtors_count"]),
              ("КарьерСнаб долг", 1780000, d.get("ООО КарьерСнаб", {}).get("debt")),
              ("КарьерСнаб дней", 60, d.get("ООО КарьерСнаб", {}).get("days_overdue")),
              ("СтройМонтаж долг", 790000, d.get("ООО СтройМонтаж", {}).get("debt")),
              ("СтройМонтаж дней", 75, d.get("ООО СтройМонтаж", {}).get("days_overdue")),
              ("БашСтрой дней", 40, d.get("АО БашСтрой", {}).get("days_overdue")),
              ("ДорСтройСервис долг", 275000, d.get("ООО ДорСтройСервис", {}).get("debt"))]
    res = [{"check": n, "expected": e, "actual": a, "ok": a == e} for n, e, a in checks]
    return {"passed": sum(r["ok"] for r in res), "total": len(res), "results": res}


def audit(control=None):
    a = analytics()
    k = a["kpi"]
    facts = {"revenue_total": k["total_revenue"], "paid_total": k["total_paid"],
             "debt_total": k["total_debt"], "debtors_count": k["debtors_count"]}
    cmp_ = {}
    for kk, ref in (control or {}).items():
        if ref in (None, ""):
            continue
        ref = float(ref)
        cmp_[kk] = {"otchet_1c": ref, "vitrina": facts[kk], "delta": round(facts[kk] - ref, 2),
                    "ok": abs(facts[kk] - ref) < 0.01}
    issues = []
    for label, rows in (("отгрузка", a["ships"]), ("поступление", a["pays"])):
        bad = [r for r in rows if r["client"] == "Неизвестный контрагент"]
        if bad:
            issues.append(f"{label}: не сопоставлен контрагент — {len(bad)}")
    return {"facts": facts, "control": cmp_, "issues": issues, "aging": a["aging"],
            "debt_source": k["debt_source"]}


def export_csv(kind):
    a = analytics()
    table = {"debtors": a["debtors"], "aging": a["aging"], "top_clients": a["top_clients"],
             "monthly": a["series"],
             "metrics": [{"label": m["label"], "entity": m.get("entity"), "value": m.get("value"),
                          "ok": m.get("ok"), "note": m.get("note", "")} for m in a["metrics"]],
             "shipments": [{**s, "date": s["date"].strftime("%Y-%m-%d")} for s in a["ships"]],
             "payments": [{**p, "date": p["date"].strftime("%Y-%m-%d")} for p in a["pays"]],
             "counterparties": get_payload()[0]}
    rows = table.get(kind)
    if not rows:
        return "" if kind in table else None
    keys = list(dict.fromkeys(k for r in rows for k in r))
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=keys)
    w.writeheader()
    w.writerows(rows)
    return "\ufeff" + buf.getvalue()


def diagnose():
    od, sets, types = get_schema(force=True)
    rep = {"сущностей": len(sets), "кандидаты": {}, "регистры": [], "детали": {}}
    for role in ("counterparties", "sales", "payments"):
        cands = role_candidates(sets, role)
        rep["кандидаты"][role] = cands[:8]
        for ent in cands[:2]:
            info = {}
            try:
                props = types.get(sets.get(ent, ""), [])
                f = []
                if find_prop(props, exact=("DeletionMark",)):
                    f.append("DeletionMark eq false")
                if find_prop(props, exact=("Posted",)):
                    f.append("Posted eq true")
                info["всего"] = od.count(ent)
                rows = od.rows(ent, select="**", filt=" and ".join(f) or None, limit=10, page=10)
                info["числовые поля"] = {k: round(v, 2) for k, v in
                                         sorted(numeric_totals(rows).items(), key=lambda x: -x[1])[:12]}
                _, _, dist = detect_operation(rows)
                if dist:
                    info["операции"] = dist
                if rows:
                    info["поля"] = sorted(rows[0].keys())[:60]
            except Exception as e:
                info["ошибка"] = friendly_error(e)
            rep["детали"][ent] = info
    regs = sorted([s for s in sets if s.startswith("AccumulationRegister_") and "расчет" in s.lower()], key=len)
    rep["регистры"] = regs[:10]
    for reg in regs[:3]:
        try:
            rows = od.balance(reg)
            rep["детали"][reg + "/Balance()"] = {"строк": len(rows),
                                                 "поля": sorted(rows[0].keys())[:40] if rows else []}
        except Exception as e:
            rep["детали"][reg + "/Balance()"] = {"ошибка": friendly_error(e)}
    return rep


def _table(artifacts, title, rows, maxrows=1000):
    if not rows:
        if artifacts is not None:
            artifacts.append({"kind": "table", "title": title, "columns": ["результат"],
                              "rows": [["нет данных"]]})
        return {"columns": [], "rows": []}
    cols = list(dict.fromkeys(k for r in rows[:50] for k in r))
    data = [[fmt_val(r.get(c)) for c in cols] for r in rows[:maxrows]]
    if artifacts is not None:
        artifacts.append({"kind": "table", "title": title, "columns": cols, "rows": data})
    return {"columns": cols, "rows": data}


def _chart(artifacts, title, labels, values, kind="bar"):
    if artifacts is not None and labels:
        artifacts.append({"kind": "chart", "title": title, "chart": kind,
                          "labels": [str(x) for x in labels], "values": [float(v) for v in values]})


TOOLS = [
    {"name": "find_entities", "args": {"keyword": "слово в имени объекта", "kind": "справочник/документ/регистр"},
     "desc": "Найти объекты базы по слову. Первый шаг, если не знаешь точное имя"},
    {"name": "describe_entity", "args": {"entity": "точное имя объекта"},
     "desc": "Поля объекта, типы, заполненные числовые поля, пример записи"},
    {"name": "count_records", "args": {"entity": "имя", "filter": "условие OData"},
     "desc": "Количество записей"},
    {"name": "query_records", "args": {"entity": "имя", "select": "поля через запятую",
                                       "filter": "условие OData", "orderby": "поле asc/desc", "limit": "число"},
     "desc": "Прочитать записи таблицей"},
    {"name": "aggregate", "args": {"entity": "имя", "field": "поле суммы", "agg": "sum/count/avg/min/max",
                                   "filter": "условие OData", "group_by": "поле разреза",
                                   "period": "day/month/year", "date_from": "YYYY-MM-DD", "date_to": "YYYY-MM-DD"},
     "desc": "Посчитать показатель, при разрезе строит таблицу и график"},
    {"name": "register_balance", "args": {"entity": "регистр", "dimensions": "измерения через запятую",
                                          "condition": "условие", "period": "YYYY-MM-DD"},
     "desc": "Остатки регистра накопления (Balance)"},
    {"name": "register_turnovers", "args": {"entity": "регистр", "start": "YYYY-MM-DD", "end": "YYYY-MM-DD",
                                            "dimensions": "измерения", "condition": "условие"},
     "desc": "Обороты регистра накопления (Turnovers)"},
    {"name": "add_metric", "args": {"label": "название", "entity": "имя", "field": "поле",
                                    "agg": "агрегат", "filter": "условие", "group_by": "разрез"},
     "desc": "Добавить показатель на постоянный дашборд"},
    {"name": "get_kpi", "args": {}, "desc": "KPI витрины: выручка, поступления, долг, просрочка, авансы"},
    {"name": "get_debtors", "args": {"limit": "число", "min_days": "дней"}, "desc": "Должники"},
    {"name": "get_aging", "args": {}, "desc": "Старение дебиторки по корзинам дней"},
    {"name": "get_top_clients", "args": {}, "desc": "Топ-10 клиентов по выручке"},
    {"name": "get_revenue", "args": {}, "desc": "Выручка и поступления по месяцам"},
    {"name": "get_metrics", "args": {}, "desc": "Показатели из конструктора метрик"},
    {"name": "get_client_documents", "args": {"client": "часть названия"}, "desc": "Документы клиента"},
]
TOOL_NAMES = [t["name"] for t in TOOLS]


def tools_text():
    out = []
    for t in TOOLS:
        a = "; ".join(f"{k} — {v}" for k, v in t["args"].items())
        out.append(f'- {t["name"]} — {t["desc"]}' + (f". Аргументы: {a}" if a else ". Аргументов нет"))
    return "\n".join(out)


def system_prompt():
    return (
        f"Ты — агент-аналитик по базе 1С компании {CFG['company']}. Сегодня {TODAY:%Y-%m-%d}. "
        "Ты работаешь с реальной базой через стандартный OData 1С (только чтение).\n"
        "Инструменты:\n" + tools_text() + "\n"
        "ПОРЯДОК РАБОТЫ:\n"
        "1. Не знаешь точное имя объекта — вызови find_entities со словом (например заказ, склад).\n"
        "2. Не знаешь поля — вызови describe_entity, там видно заполненные числовые поля.\n"
        "3. Считай через aggregate (для графиков укажи period=month или group_by), "
        "читай записи через query_records, остатки регистров через register_balance.\n"
        "4. Когда данных достаточно — верни answer: короткий вывод с цифрами. "
        "Таблица и график уже показаны пользователю, дублировать их в тексте не нужно.\n"
        "Правила OData 1С: имена объектов вида Catalog_Контрагенты, Document_РасходнаяНакладная, "
        "AccumulationRegister_РасчетыСПокупателями. Ссылочные поля имеют суффикс _Key. "
        "Фильтры: eq, ne, gt, ge, lt, le, and, or, not; даты datetime'2026-01-01T00:00:00'; "
        "ссылки guid'...'; поиск подстроки substringof('текст', Поле) eq true. "
        "Проведённые документы: Posted eq true, не удалённые: DeletionMark eq false.\n"
        "ФОРМАТ ОТВЕТА — строго один JSON без markdown:\n"
        '{"tool": "aggregate", "args": {"entity": "Document_РасходнаяНакладная", "agg": "sum", "period": "month"}}\n'
        '{"answer": "текст вывода"}\n'
        'В "tool" — только имя без скобок. Один шаг — один инструмент. '
        "Не повторяй вызов с теми же аргументами. Пустой результат = данных нет, верни answer. "
        "Суммы в ответе пиши в рублях с разделителями тысяч. Никогда не выдумывай цифры.")


def run_tool(name, args, artifacts=None):
    if name == "get_kpi":
        a = analytics()
        data = {**a["kpi"], **a["extra"]}
        _table(artifacts, "KPI", [{"показатель": k, "значение": v} for k, v in data.items()])
        return data
    if name == "get_debtors":
        a = analytics()
        md = int(args.get("min_days") or 0)
        lim = int(args.get("limit") or 10)
        rows = [d for d in a["debtors"] if d["days_overdue"] >= md][:lim]
        _table(artifacts, "Должники", rows)
        _chart(artifacts, "Топ должников", [d["client"] for d in rows], [d["debt"] for d in rows], "hbar")
        return rows
    if name == "get_aging":
        a = analytics()
        _table(artifacts, "Старение дебиторки", a["aging"])
        _chart(artifacts, "Старение дебиторки", [b["bucket"] for b in a["aging"]],
               [b["amount"] for b in a["aging"]], "bar")
        return a["aging"]
    if name == "get_top_clients":
        a = analytics()
        _table(artifacts, "Топ клиентов", a["top_clients"])
        _chart(artifacts, "Топ клиентов по выручке", [c["client"] for c in a["top_clients"]],
               [c["revenue"] for c in a["top_clients"]], "hbar")
        return a["top_clients"]
    if name == "get_revenue":
        a = analytics()
        _table(artifacts, "Выручка и поступления", a["series"])
        _chart(artifacts, "Выручка по месяцам", [r["month"] for r in a["series"]],
               [r["revenue"] for r in a["series"]], "bar")
        return a["series"]
    if name == "get_metrics":
        ms = STATE["metrics"] or refresh_metrics()
        rows = [{"показатель": m["label"], "значение": m.get("value"),
                 "единица": m.get("unit", ""), "статус": "ok" if m.get("ok") else m.get("note", "")} for m in ms]
        _table(artifacts, "Метрики", rows)
        return rows
    if name == "get_client_documents":
        a = analytics()
        needle = str(args.get("client", "")).lower()
        res = {"shipments": [{"date": s["date"].strftime("%Y-%m-%d"), "number": s.get("number", ""),
                              "amount": s["amount"]} for s in a["ships"] if needle in s["client"].lower()][:100],
               "payments": [{"date": p["date"].strftime("%Y-%m-%d"), "amount": p["amount"]}
                            for p in a["pays"] if needle in p["client"].lower()][:100]}
        _table(artifacts, "Отгрузки: " + needle, res["shipments"])
        _table(artifacts, "Поступления: " + needle, res["payments"])
        return res
    if name == "find_entities":
        od, sets, types = get_schema()
        kw = str(args.get("keyword", "")).lower()
        kind = str(args.get("kind", "")).lower()
        pref = {"справочник": "Catalog_", "документ": "Document_", "регистр": "AccumulationRegister_",
                "catalog": "Catalog_", "document": "Document_", "register": "AccumulationRegister_"}.get(kind, "")
        names = sorted([n for n in sets if (not kw or kw in n.lower()) and (not pref or n.startswith(pref))])
        _table(artifacts, "Объекты базы: " + (kw or "все"),
               [{"тип": n.split("_")[0], "имя": n} for n in names[:400]])
        return {"найдено": len(names), "имена": names[:40]}
    if name == "describe_entity":
        od, sets, types = get_schema()
        ent = str(args.get("entity", ""))
        if ent not in sets:
            return {"error": f"объект {ent} не найден, вызови find_entities"}
        props = types.get(sets[ent], [])
        _table(artifacts, "Поля " + ent, [{"поле": n, "тип": t} for n, t in props])
        sample = od.rows(ent, select="**", limit=3, page=3)
        nums = {k: round(v, 2) for k, v in sorted(numeric_totals(sample).items(), key=lambda x: -x[1])[:15]}
        return {"объект": ent, "полей": len(props), "поля": [n for n, _ in props][:80],
                "числовые_поля_с_данными": nums,
                "пример": {k: fmt_val(v) for k, v in (sample[0].items() if sample else [])}}
    if name == "count_records":
        od, sets, types = get_schema()
        ent = str(args.get("entity", ""))
        if ent not in sets:
            return {"error": "объект не найден"}
        flt = str(args.get("filter") or "") or None
        v = od.count(ent, flt)
        if v is None:
            v = len(od.rows(ent, select="Ref_Key", filt=flt))
        _table(artifacts, "Количество " + ent, [{"объект": ent, "фильтр": flt or "—", "количество": v}])
        return {"объект": ent, "количество": v}
    if name == "query_records":
        od, sets, types = get_schema()
        ent = str(args.get("entity", ""))
        if ent not in sets:
            return {"error": "объект не найден"}
        lim = min(int(args.get("limit") or 50), 1000)
        rows = od.rows(ent, select=args.get("select") or None, filt=args.get("filter") or None,
                       orderby=args.get("orderby") or "Ref_Key", limit=lim, page=min(lim, 1000))
        names = get_names()
        disp = [{k: (names.get(v) if isinstance(v, str) and v in names else fmt_val(v)) for k, v in r.items()}
                for r in rows]
        _table(artifacts, ent, disp)
        return {"строк": len(rows), "примеры": disp[:12]}
    if name == "aggregate":
        od, sets, types = get_schema()
        ent = str(args.get("entity", ""))
        if ent not in sets:
            return {"error": f"объект {ent} не найден, вызови find_entities"}
        agg = (args.get("agg") or "sum").lower()
        field = str(args.get("field") or "").strip()
        gfield = str(args.get("group_by") or "").strip()
        period = (args.get("period") or "").lower()
        props = types.get(sets.get(ent, ""), [])
        datef, _ = date_filters(props, args.get("date_from"), args.get("date_to"))
        filters = [f for f in [str(args.get("filter") or "").strip()] if f]
        dfrom = str(args.get("date_from") or CFG["date_from"]).strip()
        dto = str(args.get("date_to") or CFG["date_to"]).strip()
        if datef and dfrom:
            filters.append(f"{datef} ge datetime'{dfrom}T00:00:00'")
        if datef and dto:
            filters.append(f"{datef} le datetime'{dto}T23:59:59'")
        flt = " and ".join(filters) or None
        if agg == "count" and not gfield and not period:
            v = od.count(ent, flt)
            if v is None:
                v = len(od.rows(ent, select="Ref_Key", filt=flt))
            _table(artifacts, "Количество " + ent, [{"объект": ent, "количество": v}])
            return {"агрегат": "count", "значение": v}
        if not field and agg != "count":
            s = od.rows(ent, select="**", filt=flt, limit=20, page=20)
            field = pick_amount_field(numeric_totals(s), "sales")
            if not field:
                return {"error": "не определилось поле суммы — укажи field из describe_entity"}
        sel = ",".join(dict.fromkeys([x for x in [field, gfield, datef if period else ""] if x])) or None
        rows = od.rows(ent, select=sel, filt=flt, limit=int(args.get("limit") or 30000))
        names = get_names() if gfield.endswith("_Key") else {}
        vals, groups, cnt = [], defaultdict(float), defaultdict(int)
        for r in rows:
            try:
                v = float(r.get(field) or 0) if field else 1.0
            except Exception:
                v = 0.0
            vals.append(v)
            k = None
            if period and datef:
                try:
                    d = datetime.fromisoformat(str(r.get(datef))[:19])
                    k = {"day": d.strftime("%Y-%m-%d"), "month": d.strftime("%Y-%m"),
                         "year": d.strftime("%Y")}.get(period, d.strftime("%Y-%m"))
                except Exception:
                    k = "—"
            elif gfield:
                raw = r.get(gfield)
                k = names.get(raw, str(raw if raw not in (None, "") else "—"))
            if k is not None:
                groups[k] += v
                cnt[k] += 1
        if not vals:
            value = 0
        elif agg == "avg":
            value = sum(vals) / len(vals)
        elif agg == "min":
            value = min(vals)
        elif agg == "max":
            value = max(vals)
        elif agg == "count":
            value = len(vals)
        else:
            value = sum(vals)
        out = {"агрегат": agg, "поле": field, "значение": round(value, 2), "записей": len(vals)}
        if groups:
            items = sorted(groups.items()) if period else sorted(groups.items(), key=lambda x: -x[1])[:20]
            grows = [{"группа": k, "значение": round(v, 2), "записей": cnt[k]} for k, v in items]
            _table(artifacts, ent + ": " + agg + " " + (field or ""), grows)
            _chart(artifacts, ent + " — " + agg, [k for k, _ in items], [round(v, 2) for _, v in items],
                   "bar" if period else "hbar")
            out["группы"] = {k: round(v, 2) for k, v in items[:15]}
        else:
            _table(artifacts, ent + ": " + agg, [{"объект": ent, "поле": field, "агрегат": agg,
                                                  "значение": round(value, 2), "записей": len(vals)}])
        return out
    if name in ("register_balance", "register_turnovers"):
        od, sets, types = get_schema()
        ent = str(args.get("entity", ""))
        params = []
        if args.get("dimensions"):
            params.append("Dimensions='" + str(args["dimensions"]) + "'")
        if args.get("condition"):
            params.append("Condition='" + str(args["condition"]) + "'")
        if name == "register_balance":
            if args.get("period"):
                params.append("Period=datetime'" + str(args["period"]) + "T23:59:59'")
            rows = od.balance(ent, ",".join(params))
        else:
            if args.get("start"):
                params.append("StartPeriod=datetime'" + str(args["start"]) + "T00:00:00'")
            if args.get("end"):
                params.append("EndPeriod=datetime'" + str(args["end"]) + "T23:59:59'")
            rows = od.turnovers(ent, ",".join(params))
        names = get_names()
        disp = [{k: (names.get(v) if isinstance(v, str) and v in names else fmt_val(v)) for k, v in r.items()}
                for r in rows]
        _table(artifacts, ent, disp)
        tot = {k: round(v, 2) for k, v in sorted(numeric_totals(rows).items(), key=lambda x: -x[1])[:8]}
        return {"строк": len(rows), "итоги": tot, "примеры": disp[:12]}
    if name == "add_metric":
        m = {"label": args.get("label") or args.get("entity", "Метрика"),
             "entity": args.get("entity", ""), "field": args.get("field", ""),
             "agg": args.get("agg", "sum"), "filter": args.get("filter", ""),
             "group_by": args.get("group_by", "")}
        METRICS.append(m)
        try:
            refresh_metrics()
        except Exception as e:
            log("Метрики: " + friendly_error(e))
        return {"добавлено": m["label"], "всего_метрик": len(METRICS)}
    return {"error": "неизвестный инструмент. Допустимые: " + ", ".join(TOOL_NAMES)}


def normalize_action(action):
    raw = action.get("tool") or action.get("name") or action.get("function") or ""
    args = action.get("args") or action.get("arguments") or action.get("parameters") or {}
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except Exception:
            args = {}
    if not isinstance(args, dict):
        args = {}
    name = str(raw).strip().strip('"').strip("'")
    inline = {}
    if "(" in name:
        inside = name[name.find("(") + 1:]
        if ")" in inside:
            inside = inside[:inside.rfind(")")]
        name = name[:name.find("(")].strip()
        for part in inside.split(","):
            sep = ":" if ":" in part else ("=" if "=" in part else None)
            if not sep:
                continue
            k, v = part.split(sep, 1)
            k, v = k.strip().strip('"'), v.strip().strip('"').strip("'")
            if not k or v.lower() in ("integer", "string", "number", "число", ""):
                continue
            try:
                inline[k] = int(v)
            except ValueError:
                inline[k] = v
    name = name.replace(" ", "").replace(chr(96), "")
    for c in TOOL_NAMES:
        if name.lower() == c.lower():
            name = c
            break
    merged = dict(inline)
    merged.update(args)
    return name, merged


def call_llm(messages):
    body = json.dumps({"model": llm_model_name(), "messages": messages, "temperature": 0.1,
                       "max_tokens": 2000, "stream": False}).encode()
    if CFG["llm_provider"] == "yandex":
        headers = {"Content-Type": "application/json",
                   "Authorization": "Api-Key " + CFG["yandex_api_key"],
                   "OpenAI-Project": CFG["yandex_folder_id"]}
        bases = [CFG["llm_base_url"], "https://llm.api.cloud.yandex.net/v1"]
    else:
        headers = {"Content-Type": "application/json", "Authorization": "Bearer " + CFG["llm_api_key"]}
        bases = [CFG["llm_base_url"]]
    seen, last = set(), None
    for base in bases:
        if not base or base in seen:
            continue
        seen.add(base)
        url = base.rstrip("/") + "/chat/completions"
        try:
            ctx = ssl._create_unverified_context() if CFG["insecure_ssl"] else None
            log("LLM POST " + url)
            with urlopen(Request(url, data=body, headers=headers),
                         timeout=int(CFG["llm_timeout"]), context=ctx) as r:
                data = json.load(r)
            return data["choices"][0]["message"].get("content") or ""
        except Exception as e:
            last = e
            log("  LLM сбой: " + friendly_error(e))
    raise last if last else RuntimeError("LLM не настроена")


def parse_action(text):
    t = (text or "").strip()
    if t.startswith(FENCE):
        t = re.sub("^" + FENCE + r"[a-zA-Z]*\s*", "", t).rstrip(chr(96)).strip()
    try:
        obj = json.loads(t)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass
    dec = json.JSONDecoder()
    for i, ch in enumerate(t):
        if ch == "{":
            try:
                obj, _ = dec.raw_decode(t[i:])
                if isinstance(obj, dict):
                    return obj
            except Exception:
                continue
    return None


SESSIONS = {}


def session(sid):
    return SESSIONS.setdefault(sid, {"messages": [], "last_client": None})


def fallback_answer(q, s):
    a = analytics()
    k, ex, debtors = a["kpi"], a["extra"], a["debtors"]
    low = q.lower()
    if any(w in low for w in ("письм", "претенз", "напомин")):
        target = None
        for d in debtors:
            if d["client"].lower() in low or any(t.lower() in low for t in d["client"].split() if len(t) > 4):
                target = d
                break
        if target is None and s.get("last_client"):
            target = next((d for d in debtors if d["client"] == s["last_client"]), None)
        target = target or (debtors[0] if debtors else None)
        if not target:
            return "Должников нет — задолженность не числится."
        s["last_client"] = target["client"]
        return ("Кому: " + target["client"] + " (ИНН " + str(target["inn"]) + ")\n"
                "Тема: Погашение задолженности\n\nУважаемые коллеги!\n"
                "На " + k["as_of"] + " за вашей организацией числится задолженность "
                + money(target["debt"]) + ", просрочка " + str(target["days_overdue"]) + " дней.\n"
                "Просим погасить в течение 5 банковских дней либо направить график платежей и акт сверки.\n"
                "С уважением, " + k["company"])
    if any(w in low for w in ("старени", "корзин", "просрочк")):
        return "Старение дебиторки:\n" + "\n".join(
            "  " + b["bucket"] + " дн.: " + money(b["amount"]) + " (" + str(b["count"]) + " кл.)"
            for b in a["aging"])
    if any(w in low for w in ("топ клиент", "крупнейш клиент")):
        return "Топ клиентов:\n" + "\n".join(
            "  " + str(i) + ". " + c["client"] + " — " + money(c["revenue"])
            for i, c in enumerate(a["top_clients"], 1))
    if any(w in low for w in ("выручк", "месяц", "динамик")):
        return "По месяцам (выручка / поступления):\n" + "\n".join(
            "  " + r["month"] + ": " + money(r["revenue"]) + " / " + money(r["payments"]) for r in a["series"])
    if any(w in low for w in ("должник", "дебитор", "долг")):
        if not debtors:
            return "Должников нет."
        s["last_client"] = debtors[0]["client"]
        return "Топ должников:\n" + "\n".join(
            "  " + str(i) + ". " + d["client"] + " — " + money(d["debt"]) + ", " + str(d["days_overdue"]) + " дн."
            for i, d in enumerate(debtors[:5], 1))
    return ("Сводка на " + k["as_of"] + ":\nВыручка: " + money(k["total_revenue"]) + "\n"
            "  Поступления: " + money(k["total_paid"]) + "\nДебиторка: " + money(k["total_debt"]) + "\n"
            "  Просрочка >30: " + money(ex["overdue30"]) + "\nДолжников: " + str(k["debtors_count"]) + "\n"
            "Для произвольных запросов к 1С нужен ключ LLM.")


def remember_client(text, s):
    for d in analytics()["debtors"]:
        if d["client"].lower() in (text or "").lower():
            s["last_client"] = d["client"]
            return


def ask(question, sid="gui"):
    s = session(sid)
    artifacts = []
    if not llm_configured():
        ans = fallback_answer(question, s)
        remember_client(ans, s)
        return {"answer": ans, "mode": "fallback (LLM не настроена)", "tools": [], "artifacts": artifacts}
    messages = ([{"role": "system", "content": system_prompt()}] + s["messages"]
                + [{"role": "user", "content": question}])
    used, answer, calls = [], "", {}
    try:
        for _ in range(int(CFG["llm_max_steps"])):
            text = call_llm(messages)
            action = parse_action(text)
            if action is None:
                answer = text.strip() or "(пустой ответ)"
                break
            if "answer" in action and not action.get("tool"):
                answer = str(action["answer"])
                break
            name, args = normalize_action(action)
            if not name:
                answer = str(action.get("answer") or text).strip()
                break
            sig = name + "|" + json.dumps(args, sort_keys=True, ensure_ascii=False)
            calls[sig] = calls.get(sig, 0) + 1
            if calls[sig] > 2:
                log("  повтор вызова — завершаю")
                answer = answer or "Новых данных нет. Смотрите результаты в панели справа."
                break
            log("агент -> " + name + " " + json.dumps(args, ensure_ascii=False))
            used.append({"tool": name, "args": args})
            try:
                result = run_tool(name, args, artifacts)
            except Exception as e:
                result = {"error": friendly_error(e)}
                log("  инструмент: " + friendly_error(e))
            messages.append({"role": "assistant", "content": text})
            payload = json.dumps(result, ensure_ascii=False)
            if len(payload) > 6000:
                payload = payload[:6000] + "...(обрезано)"
            empty = (isinstance(result, list) and not result) or (
                isinstance(result, dict) and result.get("строк") == 0)
            hint = ("\nРезультат ПУСТОЙ. Верни answer с пояснением, не повторяй вызов."
                    if empty else '\nЕсли данных достаточно — верни {"answer": "..."} с кратким выводом.')
            messages.append({"role": "user", "content": "Результат " + name + ":\n" + payload + hint})
        else:
            answer = "Достигнут лимит шагов. Результаты показаны в панели справа."
        s["messages"] = (s["messages"] + [{"role": "user", "content": question},
                                          {"role": "assistant", "content": answer}])[-int(CFG["memory_messages"]):]
        remember_client(answer, s)
        return {"answer": answer, "mode": "LLM (" + llm_model_name() + ")", "tools": used, "artifacts": artifacts}
    except Exception as e:
        log("LLM недоступна: " + friendly_error(e))
        ans = fallback_answer(question, s)
        return {"answer": ans + "\n[LLM недоступна: " + friendly_error(e) + "]", "mode": "fallback",
                "tools": used, "artifacts": artifacts}


def test_1c():
    miss = missing_fields()
    if miss:
        return {"ok": False, "error": "Не заполнены поля: " + ", ".join(miss)}
    try:
        od, sets, types = get_schema(force=True)
        cats, ships, pays, meta = load_1c()
        kpi = compute(cats, ships, pays, meta)[0]
        return {"ok": True, "entities": len(sets), "counts": meta["counts"], "kpi": kpi,
                "debt_source": meta["debt_source"]}
    except Exception as e:
        return {"ok": False, "error": friendly_error(e)}


def test_llm():
    if not llm_configured():
        return {"ok": False, "error": "Не заполнены поля LLM: " + ", ".join(llm_required())}
    try:
        reply = call_llm([{"role": "user", "content": "Ответь одним словом: работает"}])
        return {"ok": True, "model": llm_model_name(), "reply": reply.strip()[:200]}
    except Exception as e:
        return {"ok": False, "error": friendly_error(e)}


WEB = {"server": None}
CSS = ("body{font-family:Segoe UI,Arial,sans-serif;margin:22px;background:#f6f7fb;color:#1c2333}"
       "h1{font-size:22px;margin:0 0 4px}h2{font-size:15px;margin:0 0 10px}"
       ".sub{color:#6b7280;font-size:13px;margin-bottom:16px}"
       ".cards{display:flex;gap:12px;flex-wrap:wrap;margin-bottom:18px}"
       ".card{background:#fff;border-radius:12px;padding:12px 18px;box-shadow:0 1px 4px rgba(0,0,0,.08);min-width:150px}"
       ".card .v{font-size:20px;font-weight:700;margin-top:4px}.card .l{color:#6b7280;font-size:12px}"
       ".red{color:#c0392b}.green{color:#166534}"
       ".grid{display:flex;gap:16px;flex-wrap:wrap}.panel{background:#fff;border-radius:12px;padding:16px;"
       "box-shadow:0 1px 4px rgba(0,0,0,.08);margin-bottom:16px;flex:1;min-width:340px}"
       ".bars{display:flex;gap:10px;align-items:flex-end;height:170px}"
       ".bw{display:flex;flex-direction:column;justify-content:flex-end;align-items:center;flex:1}"
       ".pair{display:flex;gap:3px;align-items:flex-end;height:150px}"
       ".b1{width:14px;background:#3b82f6;border-radius:4px 4px 0 0}"
       ".b2{width:14px;background:#22c55e;border-radius:4px 4px 0 0}"
       ".bl{font-size:11px;color:#6b7280;margin-top:5px}"
       ".hb{margin:6px 0}.hb .t{font-size:12px;display:flex;justify-content:space-between}"
       ".hb .r{height:12px;background:#3b82f6;border-radius:6px;margin-top:3px}"
       "table{border-collapse:collapse;width:100%}th,td{padding:7px 10px;border-bottom:1px solid #eef0f4;font-size:13px;text-align:left}"
       "th{color:#6b7280;font-size:11px;text-transform:uppercase}.num{text-align:right}"
       ".over{color:#c0392b;font-weight:700}")


def dashboard_html():
    a = analytics()
    k, ex = a["kpi"], a["extra"]
    mx = max([max(r["revenue"], r["payments"]) for r in a["series"]] + [1])
    bars = "".join(
        '<div class="bw"><div class="pair">'
        '<div class="b1" style="height:%dpx"></div>'
        '<div class="b2" style="height:%dpx"></div>'
        '</div><div class="bl">%s</div></div>'
        % (max(2, r["revenue"] / mx * 150), max(2, r["payments"] / mx * 150), r["month"][2:])
        for r in a["series"])
    amx = max([b["amount"] for b in a["aging"]] + [1])
    abars = "".join(
        '<div class="bw"><div class="b1" style="height:%dpx;width:34px"></div><div class="bl">%s</div></div>'
        % (max(2, b["amount"] / amx * 150), b["bucket"]) for b in a["aging"])
    dmx = max([d["debt"] for d in a["debtors"][:10]] + [1])
    hbd = "".join(
        '<div class="hb"><div class="t"><span>%s</span><span>%s · %d дн</span></div>'
        '<div class="r" style="width:%.1f%%"></div></div>'
        % (d["client"], money(d["debt"]), d["days_overdue"], max(2, d["debt"] / dmx * 100))
        for d in a["debtors"][:10])
    cmx = max([c["revenue"] for c in a["top_clients"]] + [1])
    hbc = "".join(
        '<div class="hb"><div class="t"><span>%s</span><span>%s</span></div>'
        '<div class="r" style="width:%.1f%%;background:#22c55e"></div></div>'
        % (c["client"], money(c["revenue"]), max(2, c["revenue"] / cmx * 100)) for c in a["top_clients"])
    rows = "".join(
        '<tr><td>%s</td><td>%s</td><td class="num">%s</td><td class="num">%s</td>'
        '<td class="num"><b>%s</b></td><td class="num %s">%d</td></tr>'
        % (d["client"], d["inn"], money(d["shipped"]), money(d["paid"]), money(d["debt"]),
           "over" if d["days_overdue"] > 30 else "", d["days_overdue"]) for d in a["debtors"][:100])
    mrows = "".join(
        "<tr><td>%s</td><td class='num'>%s</td></tr>"
        % (m["label"], (money(m["value"]) if m.get("ok") and m.get("unit") == "руб"
                        else str(m.get("value")) if m.get("ok") else "ошибка")) for m in a["metrics"])
    cards = [("Выручка", money(k["total_revenue"]), ""), ("Поступления", money(k["total_paid"]), ""),
             ("Дебиторка", money(k["total_debt"]), "red"), ("Просрочка >30", money(ex["overdue30"]), "red"),
             ("Авансы", money(ex["advances"]), "green"), ("Должников", str(k["debtors_count"]), ""),
             ("Средний долг", money(ex["avg_debt"]), ""), ("Оборачиваемость", str(ex["dso"]) + " дн.", ""),
             ("Средний чек", money(ex["avg_check"]), ""), ("Топ-5 доля", str(ex["top5_share"]) + "%", "")]
    cardhtml = "".join('<div class="card"><div class="l">%s</div><div class="v %s">%s</div></div>' % (l, c, v)
                       for l, v, c in cards)
    src = "регистр расчётов 1С" if k["debt_source"] == "register" else "документы"
    head = ("<!doctype html><html lang='ru'><head><meta charset='utf-8'>"
            "<meta http-equiv='refresh' content='120'><title>Дашборд</title><style>" + CSS + "</style></head><body>")
    body = ("<h1>" + CFG["company"] + ": выручка, деньги, дебиторка</h1>"
            "<div class='sub'>на " + k["as_of"] + " · " + k["source"] + " · дебиторка: " + src + "</div>"
            "<div class='cards'>" + cardhtml + "</div><div class='grid'>"
            "<div class='panel'><h2>Выручка и поступления по месяцам</h2><div class='bars'>" + bars + "</div></div>"
            "<div class='panel'><h2>Старение дебиторки, дней</h2><div class='bars'>" + abars + "</div></div></div>"
            "<div class='grid'><div class='panel'><h2>Топ-10 должников</h2>" + hbd + "</div>"
            "<div class='panel'><h2>Топ-10 клиентов по выручке</h2>" + hbc + "</div></div>")
    if mrows:
        body += "<div class='panel'><h2>Метрики</h2><table>" + mrows + "</table></div>"
    body += ("<div class='panel'><h2>Должники</h2><table><tr><th>Клиент</th><th>ИНН</th><th>Отгружено</th>"
             "<th>Оплачено</th><th>Долг</th><th>Дней</th></tr>" + rows + "</table></div></body></html>")
    return head + body


class WebHandler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        data = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        p = urlparse(self.path).path
        try:
            if p == "/":
                return self._send(200, dashboard_html(), "text/html")
            a = analytics()
            routes = {"/api/kpi": {**a["kpi"], **a["extra"]}, "/api/debtors": a["debtors"],
                      "/api/aging": a["aging"], "/api/metrics": a["metrics"], "/api/audit": audit()}
            if p in routes:
                return self._send(200, json.dumps(routes[p], ensure_ascii=False, indent=2))
            return self._send(404, json.dumps({"error": "not found"}))
        except Exception as e:
            return self._send(500, json.dumps({"error": friendly_error(e)}, ensure_ascii=False))

    def log_message(self, *a):
        pass


def start_web():
    if WEB["server"]:
        return int(CFG["port"])
    port = int(CFG["port"])
    WEB["server"] = ThreadingHTTPServer(("127.0.0.1", port), WebHandler)
    threading.Thread(target=WEB["server"].serve_forever, daemon=True).start()
    log("Веб-дашборд: http://localhost:" + str(port))
    return port


def run_gui():
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox, scrolledtext

    REQ, OPT, ERR = "#fff8e1", "#ffffff", "#ffd9d9"

    def vbars(c, items, keys, colors, legend):
        c.delete("all")
        w, h = c.winfo_width(), c.winfo_height()
        if w < 60:
            return
        if not items:
            c.create_text(w / 2, h / 2, text="нет данных", fill="#9aa1ad")
            return
        mx = max([max(it.get(k, 0) for k in keys) for it in items] + [1])
        gap = (w - 70) / max(len(items), 1)
        bw = max(4, min(18, gap / (len(keys) + 1)))
        for i, it in enumerate(items):
            x0 = 45 + gap * i + gap / 2 - (bw * len(keys)) / 2
            for j, k in enumerate(keys):
                bh = (h - 46) * it.get(k, 0) / mx
                c.create_rectangle(x0 + j * bw, h - 26 - bh, x0 + j * bw + bw - 1, h - 26, fill=colors[j], width=0)
            c.create_text(45 + gap * i + gap / 2, h - 12,
                          text=str(it.get("month", it.get("bucket", "")))[-5:], fill="#6b7280", font=("Segoe UI", 8))
        for j, lg in enumerate(legend):
            c.create_rectangle(45 + j * 130, 6, 57 + j * 130, 16, fill=colors[j], width=0)
            c.create_text(62 + j * 130, 11, text=lg, anchor="w", fill="#374151", font=("Segoe UI", 8))
        c.create_line(40, h - 26, w - 10, h - 26, fill="#e5e7eb")

    def hbars(c, items, color):
        c.delete("all")
        w, h = c.winfo_width(), c.winfo_height()
        if w < 60:
            return
        if not items:
            c.create_text(w / 2, h / 2, text="нет данных", fill="#9aa1ad")
            return
        mx = max(v for _, v in items) or 1
        rows = min(len(items), max(1, (h - 10) // 26))
        for i, (label, val) in enumerate(items[:rows]):
            y = 8 + i * 26
            c.create_text(8, y + 7, text=str(label)[:34], anchor="w", fill="#374151", font=("Segoe UI", 8))
            c.create_text(w - 8, y + 7, text=money(val), anchor="e", fill="#111827", font=("Segoe UI", 8))
            c.create_rectangle(8, y + 15, 8 + max(2, (w - 20) * val / mx), y + 21, fill=color, width=0)

    def simple_bars(c, labels, values, color="#3b82f6"):
        c.delete("all")
        w, h = c.winfo_width(), c.winfo_height()
        if w < 60 or not labels:
            return
        mx = max(values) or 1
        gap = (w - 60) / max(len(labels), 1)
        bw = max(4, min(40, gap * 0.7))
        for i, (lb, v) in enumerate(zip(labels, values)):
            x = 45 + gap * i + gap / 2
            bh = (h - 50) * v / mx
            c.create_rectangle(x - bw / 2, h - 28 - bh, x + bw / 2, h - 28, fill=color, width=0)
            c.create_text(x, h - 14, text=str(lb)[-7:], fill="#6b7280", font=("Segoe UI", 8))
        c.create_line(40, h - 28, w - 10, h - 28, fill="#e5e7eb")

    class App(tk.Tk):
        def __init__(self):
            super().__init__()
            self.title("AI-Kit v5.1: агент по 1С + дашборд")
            self.geometry("1400x900")
            self.minsize(1100, 720)
            self.busy = False
            self.vars, self.widgets, self.charts = {}, {}, []
            self.cache = None
            self.artifacts = []
            self.sort_col, self.sort_desc = "debt", True
            self._canvases = []
            self._load_settings()
            try:
                ttk.Style().theme_use("clam")
            except Exception:
                pass
            self._build()
            self.after(120, self._poll)
            log("Готово. Вкладка Агент 1С: проверьте подключение и давайте команды словами.")

        def _load_settings(self):
            global METRICS
            if os.path.exists(SETTINGS_FILE):
                try:
                    with open(SETTINGS_FILE, encoding="utf-8") as f:
                        saved = json.load(f)
                    for k in DEFAULTS:
                        if k in saved:
                            CFG[k] = saved[k]
                    if isinstance(saved.get("metrics"), list):
                        METRICS = saved["metrics"]
                except Exception as e:
                    log("Настройки: " + str(e))

        def apply_cfg(self):
            for k, var in self.vars.items():
                v = var.get()
                if isinstance(var, tk.BooleanVar):
                    CFG[k] = bool(v)
                elif k in ("cache_ttl", "port", "llm_timeout", "llm_max_steps", "memory_messages", "row_limit"):
                    try:
                        CFG[k] = int(str(v).strip() or DEFAULTS[k])
                    except ValueError:
                        CFG[k] = DEFAULTS[k]
                else:
                    CFG[k] = str(v).strip()
            self._highlight()
            self._agent_status()

        def _highlight(self):
            need = set(REQ_1C) if CFG["mode"] != "demo" else set()
            need |= set(llm_required())
            for k, w in self.widgets.items():
                if w is None or k not in need:
                    continue
                w.configure(bg=ERR if not str(CFG.get(k, "")).strip() else REQ)

        def save_settings(self):
            self.apply_cfg()
            p = filedialog.asksaveasfilename(defaultextension=".json", initialfile="settings.json",
                                             filetypes=[("JSON", "*.json")])
            if p:
                with open(p, "w", encoding="utf-8") as f:
                    json.dump({**CFG, "metrics": METRICS}, f, ensure_ascii=False, indent=2)
                log("Сохранено: " + p)

        def load_settings(self):
            global METRICS
            p = filedialog.askopenfilename(filetypes=[("JSON", "*.json")])
            if not p:
                return
            with open(p, encoding="utf-8") as f:
                saved = json.load(f)
            for k in DEFAULTS:
                if k in saved:
                    CFG[k] = saved[k]
            if isinstance(saved.get("metrics"), list):
                METRICS = saved["metrics"]
            for k, var in self.vars.items():
                var.set(CFG.get(k, ""))
            self._fill_metrics()
            self._highlight()

        def reset_settings(self):
            global METRICS
            CFG.clear()
            CFG.update(DEFAULTS)
            METRICS = [dict(m) for m in METRICS_DEFAULT]
            for k, var in self.vars.items():
                var.set(CFG.get(k, ""))
            self._fill_metrics()
            self._highlight()

        def _field(self, parent, row, key, label, required=False, secret=False, choices=None, width=58):
            tk.Label(parent, text=label + (" *" if required else ""), anchor="w",
                     fg="#b91c1c" if required else "#374151").grid(row=row, column=0, sticky="w", padx=(8, 10), pady=3)
            var = tk.BooleanVar(value=bool(CFG.get(key))) if isinstance(DEFAULTS.get(key), bool) \
                else tk.StringVar(value=str(CFG.get(key, "")))
            self.vars[key] = var
            if isinstance(var, tk.BooleanVar):
                ttk.Checkbutton(parent, variable=var).grid(row=row, column=1, sticky="w", pady=3)
                self.widgets[key] = None
            elif choices:
                ttk.Combobox(parent, textvariable=var, values=choices, width=width - 3,
                             state="readonly").grid(row=row, column=1, sticky="w", pady=3)
                self.widgets[key] = None
            else:
                w = tk.Entry(parent, textvariable=var, width=width, relief="solid", bd=1,
                             bg=REQ if required else OPT, show="*" if secret else "")
                w.grid(row=row, column=1, sticky="we", pady=3, padx=(0, 8))
                self.widgets[key] = w
                if secret:
                    show = tk.BooleanVar(value=False)
                    ttk.Checkbutton(parent, text="показать", variable=show,
                                    command=lambda ww=w, s=show: ww.configure(show="" if s.get() else "*"))\
                        .grid(row=row, column=2, sticky="w")
            return row + 1

        def _group(self, parent, title):
            f = ttk.LabelFrame(parent, text=title)
            f.pack(fill="x", padx=10, pady=6)
            f.columnconfigure(1, weight=1)
            return f

        def _scroll(self, nb, title):
            tab = ttk.Frame(nb)
            nb.add(tab, text=title)
            cv = tk.Canvas(tab, highlightthickness=0)
            sb = ttk.Scrollbar(tab, orient="vertical", command=cv.yview)
            inner = ttk.Frame(cv)
            inner.bind("<Configure>", lambda e, c=cv: c.configure(scrollregion=c.bbox("all")))
            win = cv.create_window((0, 0), window=inner, anchor="nw")
            cv.bind("<Configure>", lambda e, c=cv, w=win: c.itemconfigure(w, width=e.width))
            cv.configure(yscrollcommand=sb.set)
            cv.pack(side="left", fill="both", expand=True)
            sb.pack(side="right", fill="y")
            self._canvases.append(cv)
            return inner

        def _build(self):
            nb = ttk.Notebook(self)
            nb.pack(fill="both", expand=True)
            self.nb = nb
            inner = self._scroll(nb, "  Подключение  ")
            g = self._group(inner, "1С — ОБЯЗАТЕЛЬНО")
            r = 0
            r = self._field(g, r, "odata_url", "Адрес OData (без /ru_RU/)", required=True, width=80)
            r = self._field(g, r, "odata_user", "Пользователь 1С", required=True)
            r = self._field(g, r, "odata_pass", "Пароль 1С", required=True, secret=True)
            g = self._group(inner, "LLM — ОБЯЗАТЕЛЬНО для агента")
            r = 0
            r = self._field(g, r, "llm_provider", "Провайдер", choices=["yandex", "openai"])
            r = self._field(g, r, "yandex_api_key", "Yandex API-ключ", required=True, secret=True)
            r = self._field(g, r, "yandex_folder_id", "Yandex folder_id", required=True)
            r = self._field(g, r, "yandex_model", "Модель Yandex", width=40)
            r = self._field(g, r, "llm_base_url", "Адрес API", width=80)
            r = self._field(g, r, "llm_api_key", "Ключ OpenAI-совместимого", secret=True)
            r = self._field(g, r, "llm_model", "Модель OpenAI-совместимого", width=40)
            g = self._group(inner, "Витрина и период")
            r = 0
            r = self._field(g, r, "debt_source", "Источник дебиторки", choices=["auto", "register", "documents"])
            r = self._field(g, r, "mode", "Режим данных", choices=["auto", "demo"])
            for key, lab in (("include_acts", "Акты работ в выручке"), ("include_cash", "Касса в оплатах"),
                             ("use_tabular", "Суммы из табличных частей"), ("allowed_only", "allowedOnly=true"),
                             ("insecure_ssl", "Не проверять SSL")):
                r = self._field(g, r, key, lab)
            for key, lab, wd in (("date_from", "Период с", 20), ("date_to", "Период по", 20),
                                 ("company", "Компания", 40), ("row_limit", "Лимит строк", 12),
                                 ("cache_ttl", "Кэш, сек", 12), ("port", "Порт веб", 12),
                                 ("llm_timeout", "Таймаут LLM", 12), ("llm_max_steps", "Шагов агента", 12),
                                 ("memory_messages", "Память диалога", 12)):
                r = self._field(g, r, key, lab, width=wd)
            g = self._group(inner, "Переопределения (если автоопределение ошиблось)")
            r = 0
            for key, lab in (("entity_counterparties", "Справочник контрагентов"),
                             ("entity_sales", "Документ продаж"), ("entity_payments", "Документ оплаты"),
                             ("entity_register", "Регистр расчётов"),
                             ("sales_amount_field", "Поле суммы продаж"),
                             ("sales_cp_field", "Поле контрагента в продажах"),
                             ("sales_operation", "Вид операции продаж"),
                             ("payments_amount_field", "Поле суммы оплат"),
                             ("payments_cp_field", "Поле контрагента в оплатах"),
                             ("payments_operation", "Вид операции оплат")):
                r = self._field(g, r, key, lab, width=48)
            bar = ttk.Frame(inner)
            bar.pack(fill="x", pady=8, padx=10)
            for t, c in (("Проверить 1С", self.do_test_1c), ("Проверить LLM", self.do_test_llm),
                         ("Диагностика 1С", self.do_diagnose), ("Загрузить витрину", self.do_load),
                         ("Сохранить", self.save_settings), ("Загрузить...", self.load_settings),
                         ("Сбросить", self.reset_settings)):
                ttk.Button(bar, text=t, command=c).pack(side="left", padx=4)
            self._build_agent(nb)
            di = self._scroll(nb, "  Дашборд  ")
            top = ttk.Frame(di)
            top.pack(fill="x", padx=10, pady=8)
            self.kpi = {}
            for key, cap in (("total_revenue", "Выручка"), ("total_paid", "Поступления"),
                             ("total_debt", "Дебиторка"), ("overdue30", "Просрочка >30"),
                             ("advances", "Авансы"), ("debtors_count", "Должников"),
                             ("avg_debt", "Средний долг"), ("dso", "Оборачиваемость")):
                box = tk.Frame(top, bg="white", bd=1, relief="solid")
                box.pack(side="left", padx=4, ipadx=12, ipady=6)
                tk.Label(box, text=cap, bg="white", fg="#6b7280", font=("Segoe UI", 8)).pack(anchor="w")
                v = tk.Label(box, text="—", bg="white", font=("Segoe UI", 14, "bold"),
                             fg="#c0392b" if key in ("total_debt", "overdue30") else "#111827")
                v.pack(anchor="w")
                self.kpi[key] = v
            row1 = ttk.Frame(di)
            row1.pack(fill="x", padx=10)
            self.c_month = tk.Canvas(row1, height=210, bg="white", highlightthickness=1, highlightbackground="#e5e7eb")
            self.c_month.pack(side="left", fill="both", expand=True, padx=(0, 6))
            self.c_aging = tk.Canvas(row1, height=210, bg="white", highlightthickness=1, highlightbackground="#e5e7eb")
            self.c_aging.pack(side="left", fill="both", expand=True)
            row2 = ttk.Frame(di)
            row2.pack(fill="x", padx=10, pady=8)
            self.c_debt = tk.Canvas(row2, height=290, bg="white", highlightthickness=1, highlightbackground="#e5e7eb")
            self.c_debt.pack(side="left", fill="both", expand=True, padx=(0, 6))
            self.c_clients = tk.Canvas(row2, height=290, bg="white", highlightthickness=1, highlightbackground="#e5e7eb")
            self.c_clients.pack(side="left", fill="both", expand=True)
            self.charts = [(self.c_month, "month"), (self.c_aging, "aging"),
                           (self.c_debt, "debt"), (self.c_clients, "clients")]
            for c, kind in self.charts:
                c.bind("<Configure>", lambda e, cc=c, kk=kind: self._draw(cc, kk))
            mf = ttk.LabelFrame(di, text="Пользовательские метрики")
            mf.pack(fill="x", padx=10, pady=6)
            self.mlabel = tk.Label(mf, text="Не заданы.", anchor="w", justify="left", wraplength=1300)
            self.mlabel.pack(fill="x", padx=8, pady=6)
            self.conc = tk.Label(di, text="", anchor="w", fg="#374151")
            self.conc.pack(fill="x", padx=12, pady=(0, 6))
            bd = ttk.Frame(di)
            bd.pack(fill="x", padx=10, pady=8)
            for t, c in (("Загрузить из 1С", self.do_load), ("Пересчитать метрики", self.do_metrics),
                         ("Экспорт CSV...", self.do_export), ("Сверка с отчётом 1С...", self.do_audit_dialog),
                         ("Автотест", self.do_selftest), ("Веб-дашборд", self.do_web)):
                ttk.Button(bd, text=t, command=c).pack(side="left", padx=4)
            tab_m = ttk.Frame(nb)
            nb.add(tab_m, text="  Метрики  ")
            ttk.Label(tab_m, text="Любая сущность + поле + агрегат + фильтр + разрез. Агент тоже умеет добавлять метрики.",
                      anchor="w").pack(fill="x", padx=12, pady=(10, 4))
            cols = ("label", "entity", "field", "agg", "filter", "group_by")
            heads = ("Название", "Сущность", "Поле", "Агрегат", "Фильтр", "Разрез")
            widths = (240, 260, 150, 90, 240, 140)
            fr = ttk.Frame(tab_m)
            fr.pack(fill="both", expand=True, padx=12)
            self.mtree = ttk.Treeview(fr, columns=cols, show="headings", height=12)
            for c, h, w in zip(cols, heads, widths):
                self.mtree.heading(c, text=h)
                self.mtree.column(c, width=w, anchor="w")
            msb = ttk.Scrollbar(fr, orient="vertical", command=self.mtree.yview)
            self.mtree.configure(yscrollcommand=msb.set)
            self.mtree.pack(side="left", fill="both", expand=True)
            msb.pack(side="right", fill="y")
            self.mtree.bind("<Double-1>", lambda e: self.metric_edit())
            bm = ttk.Frame(tab_m)
            bm.pack(fill="x", padx=12, pady=8)
            for t, c in (("Добавить", self.metric_add), ("Изменить", self.metric_edit),
                         ("Удалить", self.metric_del), ("Пересчитать", self.do_metrics)):
                ttk.Button(bm, text=t, command=c).pack(side="left", padx=4)
            ttk.Label(bm, text="Пресет:").pack(side="left", padx=(16, 4))
            self.preset_var = tk.StringVar(value="УНФ 3.0")
            ttk.Combobox(bm, textvariable=self.preset_var, values=list(PRESETS), width=18,
                         state="readonly").pack(side="left")
            ttk.Button(bm, text="Применить", command=self.apply_preset).pack(side="left", padx=4)
            self._fill_metrics()
            tab_t = ttk.Frame(nb)
            nb.add(tab_t, text="  Должники  ")
            ft = ttk.Frame(tab_t)
            ft.pack(fill="x", padx=12, pady=8)
            ttk.Label(ft, text="Поиск:").pack(side="left")
            self.f_search = tk.StringVar()
            e = ttk.Entry(ft, textvariable=self.f_search, width=28)
            e.pack(side="left", padx=6)
            e.bind("<KeyRelease>", lambda ev: self._fill_table())
            ttk.Label(ft, text="Мин. долг:").pack(side="left", padx=(12, 0))
            self.f_min = tk.StringVar(value="0")
            ttk.Entry(ft, textvariable=self.f_min, width=12).pack(side="left", padx=6)
            ttk.Label(ft, text="Мин. дней:").pack(side="left", padx=(12, 0))
            self.f_days = tk.StringVar(value="0")
            ttk.Entry(ft, textvariable=self.f_days, width=8).pack(side="left", padx=6)
            ttk.Button(ft, text="Применить", command=self._fill_table).pack(side="left", padx=6)
            ttk.Label(ft, text="двойной клик — документы клиента").pack(side="left", padx=12)
            cols2 = ("client", "inn", "shipped", "paid", "debt", "days", "docs")
            heads2 = ("Клиент", "ИНН", "Отгружено", "Оплачено", "Долг", "Дней", "Документов")
            widths2 = (300, 120, 130, 130, 130, 70, 100)
            fr2 = ttk.Frame(tab_t)
            fr2.pack(fill="both", expand=True, padx=12, pady=(0, 12))
            self.tree = ttk.Treeview(fr2, columns=cols2, show="headings")
            for c, h, w in zip(cols2, heads2, widths2):
                self.tree.heading(c, text=h, command=lambda cc=c: self._sort(cc))
                self.tree.column(c, width=w, anchor="e" if c in ("shipped", "paid", "debt", "days", "docs") else "w")
            vs = ttk.Scrollbar(fr2, orient="vertical", command=self.tree.yview)
            self.tree.configure(yscrollcommand=vs.set)
            self.tree.pack(side="left", fill="both", expand=True)
            vs.pack(side="right", fill="y")
            self.tree.tag_configure("over", foreground="#c0392b")
            self.tree.bind("<Double-1>", self._drill)
            tab_l = ttk.Frame(nb)
            nb.add(tab_l, text="  Журнал  ")
            self.logbox = scrolledtext.ScrolledText(tab_l, wrap="word", state="disabled", font=("Consolas", 9))
            self.logbox.pack(fill="both", expand=True, padx=10, pady=8)
            bl = ttk.Frame(tab_l)
            bl.pack(fill="x", pady=6, padx=10)
            ttk.Button(bl, text="Очистить", command=self._clear_log).pack(side="left", padx=4)
            ttk.Button(bl, text="Сохранить лог...", command=self._save_log).pack(side="left", padx=4)
            self.status = tk.StringVar(value="Готово")
            tk.Label(self, textvariable=self.status, anchor="w", bd=1, relief="sunken",
                     bg="#f3f4f6").pack(side="bottom", fill="x")
            self._highlight()
            self._agent_status()

            def wheel(e):
                idx = self.nb.index(self.nb.select())
                if idx == 0 and self._canvases:
                    self._canvases[0].yview_scroll(int(-e.delta / 120), "units")
                elif idx == 2 and len(self._canvases) > 1:
                    self._canvases[1].yview_scroll(int(-e.delta / 120), "units")

            self.bind_all("<MouseWheel>", wheel)

        def _build_agent(self, nb):
            tab = ttk.Frame(nb)
            nb.add(tab, text="  Агент 1С  ")
            self.agent_status = tk.Label(tab, text="", anchor="w", fg="#374151")
            self.agent_status.pack(fill="x", padx=12, pady=(8, 2))
            pan = ttk.PanedWindow(tab, orient="horizontal")
            pan.pack(fill="both", expand=True, padx=10, pady=6)
            left = ttk.Frame(pan)
            right = ttk.Frame(pan)
            pan.add(left, weight=1)
            pan.add(right, weight=1)
            self.chat = scrolledtext.ScrolledText(left, wrap="word", state="disabled", font=("Segoe UI", 10))
            self.chat.pack(fill="both", expand=True)
            self.chat.tag_configure("u", foreground="#1d4ed8", font=("Segoe UI", 10, "bold"))
            self.chat.tag_configure("a", foreground="#111827")
            self.chat.tag_configure("m", foreground="#6b7280", font=("Segoe UI", 8))
            qf = ttk.Frame(left)
            qf.pack(fill="x", pady=4)
            for q in ("Какие объекты есть в базе?", "Топ-10 должников", "Выручка по месяцам графиком",
                      "Старение дебиторки", "Сколько проведённых накладных", "Напиши письмо должнику"):
                ttk.Button(qf, text=q, command=lambda t=q: self.do_ask(t)).pack(side="left", padx=2, pady=2)
            rr = ttk.Frame(left)
            rr.pack(fill="x", pady=6)
            self.qvar = tk.StringVar()
            en = ttk.Entry(rr, textvariable=self.qvar)
            en.pack(side="left", fill="x", expand=True, ipady=6)
            en.bind("<Return>", lambda ev: self.do_ask())
            ttk.Button(rr, text="Отправить", command=lambda: self.do_ask()).pack(side="left", padx=4)
            ttk.Button(rr, text="Проверить подключение", command=self.do_check_all).pack(side="left")
            ttk.Label(right, text="Результаты агента (таблицы и графики)", anchor="w").pack(fill="x")
            self.art_list = tk.Listbox(right, height=6, font=("Segoe UI", 9))
            self.art_list.pack(fill="x", pady=4)
            self.art_list.bind("<<ListboxSelect>>", self._art_select)
            self.art_tree = ttk.Treeview(right, show="headings", height=10)
            self.art_tree.pack(fill="both", expand=True)
            self.art_canvas = tk.Canvas(right, height=230, bg="white", highlightthickness=1,
                                        highlightbackground="#e5e7eb")
            self.art_canvas.pack(fill="x", pady=6)
            self.art_canvas.bind("<Configure>", lambda e: self._art_select(None))
            ab = ttk.Frame(right)
            ab.pack(fill="x")
            ttk.Button(ab, text="Сохранить таблицу в CSV...", command=self._art_csv).pack(side="left", pady=4)
            self._append_chat("Введите команду словами: покажи заказы покупателей за март, "
                              "выручка по месяцам графиком, остатки по складу. "
                              "Агент сам найдёт объекты и поля.", "a")

        def _agent_status(self):
            if hasattr(self, "agent_status"):
                self.agent_status.configure(
                    text="1С: " + (CFG["odata_url"] or "не задан") + "   |   LLM: "
                         + (llm_model_name() if llm_configured() else "не настроена (fallback)"))

        def _append_chat(self, text, tag, meta=None):
            self.chat.configure(state="normal")
            self.chat.insert("end", text + "\n", tag)
            if meta:
                self.chat.insert("end", meta + "\n", "m")
            self.chat.insert("end", "\n")
            self.chat.see("end")
            self.chat.configure(state="disabled")

        def _poll(self):
            try:
                while True:
                    line = LOGQ.get_nowait()
                    self.logbox.configure(state="normal")
                    self.logbox.insert("end", line + "\n")
                    self.logbox.see("end")
                    self.logbox.configure(state="disabled")
            except queue.Empty:
                pass
            try:
                while True:
                    done, res, err = RESULTQ.get_nowait()
                    self.busy = False
                    self.status.set("Готово")
                    if err:
                        log("ОШИБКА: " + err)
                        messagebox.showerror("Ошибка", err)
                    if done:
                        done(res)
            except queue.Empty:
                pass
            self.after(120, self._poll)

        def run_bg(self, work, done=None, busy="Выполняется..."):
            if self.busy:
                messagebox.showinfo("Подождите", "Идёт другая операция.")
                return
            self.busy = True
            self.status.set(busy)

            def runner():
                try:
                    res, err = work(), None
                except Exception as e:
                    res, err = None, friendly_error(e)
                RESULTQ.put((done, res, err))

            threading.Thread(target=runner, daemon=True).start()

        def do_check_all(self):
            self.apply_cfg()
            self.run_bg(lambda: (test_1c(), test_llm()), lambda r: messagebox.showinfo(
                "Проверка",
                "1С: " + ("OK, объектов " + str(r[0].get("entities")) if r[0]["ok"] else r[0]["error"])
                + "\nLLM: " + ("OK" if r[1]["ok"] else r[1]["error"])), "Проверяю...")

        def do_ask(self, preset=None):
            self.apply_cfg()
            q = preset or self.qvar.get().strip()
            if not q:
                return
            self.qvar.set("")
            self._append_chat("Вы: " + q, "u")
            self.chat.configure(state="normal")
            self.chat.mark_set("pending", "end-1c")
            self.chat.mark_gravity("pending", "left")
            self.chat.configure(state="disabled")
            self._append_chat("думаю...", "m")
            self.nb.select(1)
            self.run_bg(lambda: ask(q), self._show_answer, "Агент работает...")

        def _show_answer(self, res):
            self.chat.configure(state="normal")
            try:
                self.chat.delete("pending", "end-1c")
            except Exception:
                pass
            self.chat.configure(state="disabled")
            tools = ", ".join(t["tool"] for t in res["tools"]) or "нет"
            self._append_chat(res["answer"], "a", meta="режим: " + res["mode"] + " | инструменты: " + tools)
            self.artifacts = res.get("artifacts") or []
            self.art_list.delete(0, "end")
            for a in self.artifacts:
                mark = "[график] " if a["kind"] == "chart" else "[таблица] "
                self.art_list.insert("end", mark + a["title"])
            if self.artifacts:
                self.art_list.selection_set(0)
                self._art_select(None)

        def _art_select(self, _e):
            sel = self.art_list.curselection()
            if not sel or not self.artifacts:
                return
            a = self.artifacts[sel[0]]
            if a["kind"] == "table":
                cols = a["columns"]
                self.art_tree["columns"] = cols
                for c in cols:
                    self.art_tree.heading(c, text=c)
                    self.art_tree.column(c, width=max(90, min(260, 12 * len(str(c)) + 60)), anchor="w")
                self.art_tree.delete(*self.art_tree.get_children())
                for r in a["rows"][:500]:
                    self.art_tree.insert("", "end", values=r)
            else:
                if a.get("chart") == "hbar":
                    hbars(self.art_canvas, list(zip(a["labels"], a["values"])), "#3b82f6")
                else:
                    simple_bars(self.art_canvas, a["labels"], a["values"])

        def _art_csv(self):
            sel = self.art_list.curselection()
            if not sel:
                return
            a = self.artifacts[sel[0]]
            if a["kind"] != "table":
                messagebox.showinfo("CSV", "Выберите таблицу")
                return
            p = filedialog.asksaveasfilename(defaultextension=".csv", initialfile="result.csv")
            if not p:
                return
            with open(p, "w", encoding="utf-8", newline="") as f:
                w = csv.writer(f)
                w.writerow(a["columns"])
                w.writerows(a["rows"])
            log("CSV: " + p)

        def do_load(self):
            self.apply_cfg()

            def work():
                get_payload(force=True)
                try:
                    refresh_metrics()
                except Exception as e:
                    log("Метрики: " + friendly_error(e))
                return analytics()

            self.run_bg(work, self._show_dashboard, "Загружаю витрину...")

        def do_metrics(self):
            self.apply_cfg()
            self.run_bg(lambda: (refresh_metrics(), analytics())[1], self._show_dashboard, "Считаю метрики...")

        def _show_dashboard(self, a):
            self.cache = a
            vals = {**a["kpi"], **a["extra"]}
            for key, lbl in self.kpi.items():
                v = vals.get(key, 0)
                lbl.configure(text=(str(v) if key == "debtors_count"
                                    else str(v) + " дн." if key == "dso" else money(v)))
            for c, kind in self.charts:
                self._draw(c, kind)
            if a["metrics"]:
                lines = []
                for m in a["metrics"]:
                    if m.get("ok"):
                        val = money(m["value"]) if m.get("unit") == "руб" else str(m["value"]) + " шт"
                        g = ""
                        if m.get("groups"):
                            g = "  |  " + "; ".join(str(k) + ": " + str(v)
                                                    for k, v in list(m["groups"].items())[:4])
                        lines.append("- " + m["label"] + ": " + val + g)
                    else:
                        lines.append("- " + m["label"] + ": ошибка — " + str(m.get("note", "")))
                self.mlabel.configure(text="\n".join(lines))
            ex = a["extra"]
            self.conc.configure(text="Топ-5 должников: " + money(ex["top5_sum"]) + " (" + str(ex["top5_share"])
                                     + "%). Макс. долг: " + money(ex["max_debt"])
                                     + ". Средний чек: " + money(ex["avg_check"]))
            self._fill_table()
            k = a["kpi"]
            self.status.set(k["source"] + " | дебиторка (" + k["debt_source"] + ") " + money(k["total_debt"])
                            + " | должников " + str(k["debtors_count"]))
            if a["meta"].get("error"):
                messagebox.showwarning("1С недоступна", a["meta"]["error"])
            self.nb.select(2)

        def _draw(self, c, kind):
            a = self.cache
            if not a:
                c.delete("all")
                c.create_text(max(c.winfo_width(), 120) / 2, 100, text="Нажмите Загрузить из 1С", fill="#9aa1ad")
                return
            if kind == "month":
                vbars(c, a["series"], ["revenue", "payments"], ["#3b82f6", "#22c55e"], ["выручка", "поступления"])
            elif kind == "aging":
                vbars(c, a["aging"], ["amount"], ["#f59e0b"], ["старение, дней"])
            elif kind == "debt":
                hbars(c, [(d["client"], d["debt"]) for d in a["debtors"][:10]], "#ef4444")
            elif kind == "clients":
                hbars(c, [(x["client"], x["revenue"]) for x in a["top_clients"]], "#22c55e")

        def _sort(self, col):
            self.sort_desc = not self.sort_desc if self.sort_col == col else True
            self.sort_col = col
            self._fill_table()

        def _fill_table(self):
            if not self.cache:
                return
            try:
                mn = float(self.f_min.get() or 0)
                md = int(self.f_days.get() or 0)
            except ValueError:
                mn, md = 0, 0
            q = self.f_search.get().lower().strip()
            rows = [d for d in self.cache["debtors"] if d["debt"] >= mn and d["days_overdue"] >= md
                    and (not q or q in d["client"].lower() or q in str(d["inn"]))]
            key = "days_overdue" if self.sort_col == "days" else self.sort_col
            rows.sort(key=lambda d: d.get(key, 0), reverse=self.sort_desc)
            self.tree.delete(*self.tree.get_children())
            for d in rows:
                self.tree.insert("", "end", values=(d["client"], d["inn"], money(d["shipped"]), money(d["paid"]),
                                                    money(d["debt"]), d["days_overdue"], d.get("docs", 0)),
                                 tags=("over",) if d["days_overdue"] > 30 else ())

        def _drill(self, _e):
            sel = self.tree.selection()
            if not sel or not self.cache:
                return
            client = self.tree.item(sel[0])["values"][0]
            docs = run_tool("get_client_documents", {"client": client})
            lines = ["Клиент: " + str(client), "", "ОТГРУЗКИ:"]
            lines += ["  " + d["date"] + "  N" + str(d["number"]) + "  " + money(d["amount"])
                      for d in docs["shipments"]]
            lines += ["", "ПОСТУПЛЕНИЯ:"]
            lines += ["  " + d["date"] + "  " + money(d["amount"]) for d in docs["payments"]]
            self._text_window("Документы клиента", "\n".join(lines))

        def _text_window(self, title, content):
            w = tk.Toplevel(self)
            w.title(title)
            w.geometry("980x700")
            b = scrolledtext.ScrolledText(w, wrap="none", font=("Consolas", 9))
            b.pack(fill="both", expand=True, padx=8, pady=8)
            b.insert("1.0", content)
            ttk.Button(w, text="Закрыть", command=w.destroy).pack(pady=6)

        def _fill_metrics(self):
            self.mtree.delete(*self.mtree.get_children())
            for i, m in enumerate(METRICS):
                self.mtree.insert("", "end", iid=str(i), values=(m.get("label", ""), m.get("entity", ""),
                                                                 m.get("field", ""), m.get("agg", "sum"),
                                                                 m.get("filter", ""), m.get("group_by", "")))

        def _metric_dialog(self, initial=None):
            w = tk.Toplevel(self)
            w.title("Метрика")
            w.geometry("640x330")
            w.transient(self)
            fields = [("label", "Название"), ("entity", "Сущность"), ("field", "Поле (пусто = авто)"),
                      ("agg", "Агрегат"), ("filter", "Фильтр OData"), ("group_by", "Разрез")]
            vs = {}
            for i, (k, lab) in enumerate(fields):
                ttk.Label(w, text=lab).grid(row=i, column=0, sticky="w", padx=10, pady=6)
                v = tk.StringVar(value=(initial or {}).get(k, "sum" if k == "agg" else ""))
                if k == "agg":
                    ttk.Combobox(w, textvariable=v, values=["sum", "count", "avg", "min", "max", "balance"],
                                 state="readonly", width=20).grid(row=i, column=1, sticky="w")
                else:
                    ttk.Entry(w, textvariable=v, width=58).grid(row=i, column=1, sticky="we", padx=8)
                vs[k] = v
            w.columnconfigure(1, weight=1)
            res = {}

            def ok():
                res.update({k: v.get().strip() for k, v in vs.items()})
                if not res["label"] or not res["entity"]:
                    messagebox.showerror("Метрика", "Название и сущность обязательны")
                    return
                w.destroy()

            ttk.Button(w, text="OK", command=ok).grid(row=len(fields), column=1, sticky="w", pady=12, padx=8)
            self.wait_window(w)
            return res or None

        def metric_add(self):
            m = self._metric_dialog()
            if m:
                METRICS.append(m)
                self._fill_metrics()

        def metric_edit(self):
            sel = self.mtree.selection()
            if not sel:
                return
            i = int(sel[0])
            m = self._metric_dialog(METRICS[i])
            if m:
                METRICS[i] = m
                self._fill_metrics()

        def metric_del(self):
            for i in sorted([int(s) for s in self.mtree.selection()], reverse=True):
                METRICS.pop(i)
            self._fill_metrics()

        def apply_preset(self):
            p = PRESETS.get(self.preset_var.get())
            if not p:
                return
            METRICS.clear()
            METRICS.extend([dict(m) for m in p["metrics"]])
            for k, v in p.get("entities", {}).items():
                if v and not str(CFG.get(k, "")).strip():
                    CFG[k] = v
                    if k in self.vars:
                        self.vars[k].set(v)
            self._fill_metrics()
            log("Пресет применён: метрик " + str(len(METRICS)))

        def do_diagnose(self):
            self.apply_cfg()
            self.run_bg(diagnose, lambda r: self._text_window("Диагностика 1С",
                                                              json.dumps(r, ensure_ascii=False, indent=2)),
                        "Диагностика...")

        def do_test_1c(self):
            self.apply_cfg()
            self.run_bg(test_1c, lambda r: messagebox.showinfo(
                "1С", ("OK. Объектов " + str(r["entities"]) + "\n" + str(r["counts"])) if r["ok"] else r["error"]),
                        "Проверяю 1С...")

        def do_test_llm(self):
            self.apply_cfg()
            self.run_bg(test_llm, lambda r: messagebox.showinfo(
                "LLM", ("OK. " + r["model"] + "\n" + r["reply"]) if r["ok"] else r["error"]), "Проверяю LLM...")

        def do_selftest(self):
            s = selftest()
            for r in s["results"]:
                log("  " + ("OK  " if r["ok"] else "FAIL ") + r["check"] + ": "
                    + str(r["expected"]) + " / " + str(r["actual"]))
            messagebox.showinfo("Автотест", str(s["passed"]) + " из " + str(s["total"]))

        def do_export(self):
            folder = filedialog.askdirectory(title="Куда сохранить CSV")
            if not folder:
                return

            def work():
                n = 0
                for kind in ("debtors", "aging", "top_clients", "monthly", "metrics",
                             "shipments", "payments", "counterparties"):
                    data = export_csv(kind)
                    if data:
                        with open(os.path.join(folder, kind + ".csv"), "w", encoding="utf-8", newline="") as f:
                            f.write(data)
                        n += 1
                return n

            self.run_bg(work, lambda n: messagebox.showinfo("Экспорт", "Файлов: " + str(n)), "Экспорт...")

        def do_audit_dialog(self):
            self.apply_cfg()
            w = tk.Toplevel(self)
            w.title("Сверка с отчётом 1С")
            w.geometry("470x270")
            w.transient(self)
            tk.Label(w, text="Итоги из отчёта 1С (пусто — не сравнивать)").pack(padx=12, pady=10)
            ent = {}
            for k, cap in (("revenue_total", "Выручка"), ("paid_total", "Поступления"),
                           ("debt_total", "Дебиторка"), ("debtors_count", "Должников")):
                fr = ttk.Frame(w)
                fr.pack(fill="x", padx=12, pady=3)
                ttk.Label(fr, text=cap, width=22).pack(side="left")
                v = tk.StringVar()
                ttk.Entry(fr, textvariable=v).pack(side="left", fill="x", expand=True)
                ent[k] = v

            def cmp_():
                try:
                    ctrl = {k: float(v.get().strip().replace(" ", "").replace(",", "."))
                            for k, v in ent.items() if v.get().strip()}
                    res = audit(ctrl)
                except Exception as ex:
                    messagebox.showerror("Сверка", str(ex))
                    return
                log("=== Сверка ===")
                for k, c in res["control"].items():
                    log("  " + k + ": 1С=" + str(c["otchet_1c"]) + " витрина=" + str(c["vitrina"])
                        + " дельта=" + str(c["delta"]))
                w.destroy()
                self.nb.select(5)

            ttk.Button(w, text="Сравнить", command=cmp_).pack(pady=12)

        def do_web(self):
            self.apply_cfg()
            try:
                webbrowser.open("http://localhost:" + str(start_web()))
            except Exception as e:
                messagebox.showerror("Веб-дашборд", friendly_error(e))

        def _clear_log(self):
            self.logbox.configure(state="normal")
            self.logbox.delete("1.0", "end")
            self.logbox.configure(state="disabled")

        def _save_log(self):
            p = filedialog.asksaveasfilename(defaultextension=".txt", initialfile="kit_log.txt")
            if p:
                with open(p, "w", encoding="utf-8") as f:
                    f.write(self.logbox.get("1.0", "end"))

    App().mainloop()


if __name__ == "__main__":
    try:
        run_gui()
    except Exception as exc:
        print("Не удалось запустить интерфейс:", exc)
        print("Проверьте tkinter: Windows/macOS — входит в Python; Linux: sudo apt install python3-tk")