"""Motor de Berserker. No envía teclas ni imprime durante la generación."""
from __future__ import annotations
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal, InvalidOperation
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unicodedata
import zipfile

import fitz
from control import ControlError, Order, Product, read_orders, render_pdf, order_identity, order_ids, register_fonts, wrap
from etiquetas import BLOCK, FO_FIELD, ID_VALUE, insert_label_data, label_identifiers, read_zip, rename_processed_zip
from berserker import VERSION
from berserker.control_design import ORIGINAL_DATA,render_control
from berserker.label_design import insert_area_data


AREAS = ('PT','ALMACEN','ESHOP')


def canonical_sku(value):
    sku=str(value or '').strip().upper()
    if not re.fullmatch(r'[^\s^~\x00-\x1f]+',sku):
        raise ControlError('Escribe un SKU sin espacios ni caracteres de control.')
    return sku


def parse_multiplier(value):
    """Decimal exacto: acepta punto o coma decimal, sin separadores de miles."""
    text=(format(value,'f') if isinstance(value,Decimal) else str(value)).strip().replace(',','.')
    if isinstance(value,bool) or not re.fullmatch(r'\d+(?:\.\d+)?',text):
        raise ValueError('El contenido debe ser un número positivo; puedes usar punto o coma decimal.')
    try:result=Decimal(text)
    except InvalidOperation as exc:raise ValueError('Contenido no válido.') from exc
    if not result.is_finite() or result<=0:
        raise ValueError('El contenido debe ser mayor que cero.')
    return result


def quantity_text(value,grouped=False):
    """Sin notación científica ni ceros decimales innecesarios."""
    value=Decimal(str(value))
    text=format(value,'f')
    if '.' in text:text=text.rstrip('0').rstrip('.')
    if not grouped:return text
    integer,separator,fraction=text.partition('.')
    integer=format(int(integer),',').replace(',','.')
    return integer+(','+fraction if separator else '')


def downloads_folder():
    """Ubicación real de Descargas, incluso si Windows la redirigió."""
    if sys.platform=='win32':
        import ctypes
        import uuid
        pointer=ctypes.c_wchar_p()
        identifier=(ctypes.c_byte*16).from_buffer_copy(uuid.UUID('374DE290-123F-4565-9164-39C4925E467B').bytes_le)
        shell=ctypes.windll.shell32.SHGetKnownFolderPath
        shell.argtypes=[ctypes.c_void_p,ctypes.c_uint32,ctypes.c_void_p,ctypes.POINTER(ctypes.c_wchar_p)]
        shell.restype=ctypes.c_long
        free=ctypes.windll.ole32.CoTaskMemFree;free.argtypes=[ctypes.c_void_p];free.restype=None
        try:
            if shell(ctypes.byref(identifier),0,None,ctypes.byref(pointer))==0 and pointer.value:
                return Path(pointer.value)
        finally:
            if pointer:free(ctypes.cast(pointer,ctypes.c_void_p))
    return Path.home()/'Downloads'


def asset(name):
    base=Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parents[1]))
    return base/'berserker'/'assets'/name


def normalized(text):
    text=unicodedata.normalize('NFKD',text)
    return ' '.join(''.join(c for c in text if not unicodedata.combining(c)).casefold().split())


def rule_key(sku,description):
    return hashlib.sha256((str(sku or '').strip().upper()+'\n'+normalized(description)).encode('utf-8')).hexdigest()


class Library:
    def __init__(self,path=None):
        if path is None:
            portable=Path(sys.executable).parent/'biblioteca.json'
            if getattr(sys,'frozen',False) and portable.is_file():
                path=portable
            else:
                path=Path(os.environ.get('LOCALAPPDATA',Path.home()/'.local'/'share'))/'Berserker'/'biblioteca.json'
        self.path=Path(path)
        try:
            self.data=json.loads((self.path if self.path.exists() else asset('biblioteca_inicial.json')).read_text(encoding='utf-8-sig'))
            self._validate(self.data)
        except (ValueError,OSError,TypeError,KeyError) as exc:
            raise ControlError(f'No se pudo leer tu biblioteca: {self.path}\n{exc}') from exc

    @staticmethod
    def _validate(data):
        if not isinstance(data,dict) or data.get('schema')!=1 or not isinstance(data.get('locations'),dict) or not isinstance(data.get('rules'),dict):
            raise ValueError('estructura de biblioteca no reconocida')
        for sku,area in data['locations'].items():
            if not isinstance(sku,str) or not sku.strip():raise ValueError('hay ubicaciones sin SKU')
            if area not in AREAS:raise ValueError('hay ubicaciones distintas de PT, ALMACEN y Eshop')
        for rule in data['rules'].values():
            if not isinstance(rule,dict) or not isinstance(rule.get('description'),str) or (rule.get('sku') is not None and not isinstance(rule['sku'],str)):
                raise ValueError('hay reglas de cantidad no válidas')
            parse_multiplier(rule.get('multiplier'))
            if rule.get('corrected_sku'):canonical_sku(rule['corrected_sku'])

    @staticmethod
    def _write(path,data):
        path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
        fd,temporary=tempfile.mkstemp(prefix='.biblioteca-',dir=path.parent)
        try:
            with os.fdopen(fd,'w',encoding='utf-8') as f:
                json.dump(data,f,ensure_ascii=False,indent=2,sort_keys=True);f.flush();os.fsync(f.fileno())
            os.replace(temporary,path)
        finally:
            Path(temporary).unlink(missing_ok=True)

    def save(self):
        self._validate(self.data)
        if self.path.is_file():
            old=self.path.read_bytes()
            if old==json.dumps(self.data,ensure_ascii=False,indent=2,sort_keys=True).encode('utf-8'):return
            folder=self.path.parent/'Respaldos_reglas';folder.mkdir(parents=True,exist_ok=True)
            backup=folder/('Reglas_'+datetime.now().strftime('%Y-%m-%d_%H-%M-%S_%f')+'.json')
            with backup.open('xb') as stream:stream.write(old)
        self._write(self.path,self.data)

    def export_rules(self,destination):
        destination=Path(destination)
        if destination.resolve()==self.path.resolve():raise ControlError('Elige otro nombre para exportar el respaldo de reglas.')
        self._validate(self.data);self._write(destination,self.data)
        return destination

    def import_rules(self,source):
        try:
            incoming=json.loads(Path(source).read_text(encoding='utf-8-sig'));self._validate(incoming)
        except (OSError,ValueError,TypeError,KeyError) as exc:
            raise ControlError('No se pudieron importar las reglas. Tus reglas actuales se conservan.\n'+str(exc)) from exc
        original=self.data
        merged=json.loads(json.dumps(original))
        merged['locations'].update(incoming['locations'])
        # Rehacer las claves permite importar bibliotecas antiguas sin depender del orden del JSON.
        for rule in incoming['rules'].values():
            merged['rules'][rule_key(rule.get('sku'),rule['description'])]=rule
        self.data=merged
        try:self.save()
        except Exception:self.data=original;raise
        return {'rules':len(self.data['rules']),'locations':len(self.data['locations'])}

    def area(self,sku):
        return self.data['locations'].get(str(sku or '').strip().upper(),'PT')

    def location(self,sku,area):
        sku=canonical_sku(sku)
        if area not in AREAS:
            raise ControlError('Escribe un SKU y selecciona PT, ALMACEN o Eshop.')
        self.data['locations'][sku]=area; self.save()

    def set_rule(self,sku,description,multiplier,corrected_sku=None):
        try:multiplier=parse_multiplier(multiplier)
        except ValueError as exc:raise ControlError(str(exc)) from exc
        self.data['rules'][rule_key(sku,description)]={'sku':sku,'description':description,
                            'multiplier':int(multiplier) if multiplier==multiplier.to_integral_value() else quantity_text(multiplier),
                            'corrected_sku':canonical_sku(corrected_sku or sku)}
        self.save()


def detect_multiplier(description):
    text=normalized(description)
    # El número debe preceder una unidad de contenido o un nombre de producto.
    nouns=r'(?:piezas?|pzs?\.?|unidad(?:es)?|toallas?|servilletas?|sabanas?|protector(?:es)?|fundas?|mantel(?:es)?|caminos?|cubre\s*almohadas?|cobijas?|batas?|pares?|par|juegos?|cojines?|almohadas?|cortinas?|sabanillas?)\b'
    dimensions=[m.span() for m in re.finditer(r'\b\d+(?:[.,]\d+)?\s*[x×]\s*\d+(?:[.,]\d+)?(?:\s*[x×]\s*\d+(?:[.,]\d+)?)?',text)]
    values={Decimal(m[1].replace(',','.')) for m in re.finditer(r'(?<![\d.,x×/-])(\d+(?:[.,]\d+)?)\s+'+nouns,text)
            if Decimal(m[1].replace(',','.'))>0 and not any(a<=m.start(1)<b for a,b in dimensions)}
    values.update(Decimal(m[1].replace(',','.')) for m in re.finditer(r'\b(?:pack|paquete|lote)\s+(?:(?:de|con)\s+)?(\d+(?:[.,]\d+)?)\s*$',text) if Decimal(m[1].replace(',','.'))>0)
    if len(values)==1:
        return values.pop(),'Cantidad indicada en la descripción'
    if len(values)>1:
        return None,'Hay varias cantidades posibles: '+', '.join(map(str,sorted(values)))
    if re.search(r'\b\d+(?:[.,]\d+)?\s*(?:kg|kilos?|kilogramos?|metros?|mts?)\b',text):
        return None,'Presentación por peso o medida: confirma el contenido que debe indicar la guía'
    return None,'La descripción no indica una cantidad de contenido clara'


@dataclass
class Item:
    order_index:int
    product_index:int
    product:Product
    sku:str|None
    multiplier:Decimal|int|None
    area:str
    reason:str
    sold:int|None

    @property
    def total(self):
        return self.sold*parse_multiplier(self.multiplier) if self.sold is not None and self.multiplier is not None else None

    @property
    def pending(self):
        return not self.sku or self.sold is None or self.multiplier is None


@dataclass
class Batch:
    orders:list
    items:list[Item]
    label_text:str
    source_name:str
    original_pages:int
    source_zip:Path|None=None
    source_warning:str=''

    def totals(self):
        result={a:defaultdict(int) for a in AREAS}
        for item in self.items:
            if not item.pending:
                result[item.area][item.sku.strip().upper()]+=item.total
        return {a:dict(sorted(values.items())) for a,values in result.items()}


def read_compact(source):
    records={}; pages=0
    with fitz.open(source) as doc:
        pages=len(doc)
        for page in doc:
            text_lines=[]
            for b in page.get_text('dict')['blocks']:
                for l in b.get('lines',[]):
                    spans=l.get('spans',[])
                    value=''.join(s['text'] for s in spans).strip()
                    if value:
                        text_lines.append({'text':value,'rect':fitz.Rect(l['bbox']),
                          'size':max(s['size'] for s in spans),'bold':all(s['flags']&16 for s in spans)})
            boxes=[]
            for d in page.get_drawings():
                for entry in d['items']:
                    if entry[0]=='re' and entry[1].width>160 and entry[1].height>28:
                        if not any(abs(entry[1].x0-r.x0)<1 and abs(entry[1].y0-r.y0)<1 for r in boxes):boxes.append(entry[1])
            for box in boxes:
                left=page.get_textbox(fitz.Rect(box.x0,box.y0,box.x0+40,box.y1)).strip()
                if not re.fullmatch(r'\d+',left):continue
                number=int(left)
                lines=sorted([l for l in text_lines if l['rect'].x0>=box.x0+40
                              and l['rect'].x1<=box.x1+0.7
                              and box.y0-0.5<=l['rect'].y0 and l['rect'].y1<=box.y1+0.7],key=lambda l:(round(l['rect'].y0,1),l['rect'].x0))
                order=Order()
                for l in lines:
                    for m in re.finditer(r'(Pack\s*ID|Venta|Gu[ií]a\s*/\s*Env[ií]o)\s*:\s*(\d{8,25})',l['text'],re.I):
                        kind='pack_id' if m[1].lower().startswith('pack') else 'sale' if m[1].lower()=='venta' else 'shipping_id'
                        setattr(order,kind,m[2])
                if not order_ids(order):raise ControlError(f'Consecutivo {number:02d}: el control compacto no tiene un identificador legible.')
                starts=[]
                for l in lines:
                    if l['bold'] and l['size']>=9 and not re.fullmatch(r'×\d+',l['text']):
                        # Un SKU largo puede ocupar dos líneas en el control.
                        between=[x for x in lines if starts and not x['bold']
                                 and starts[-1]['rect'].y0+2<x['rect'].y0<l['rect'].y0]
                        if starts and not between and l['rect'].y0-starts[-1]['rect'].y0>2:
                            starts[-1]=dict(starts[-1],text=starts[-1]['text']+l['text'])
                        else:starts.append(l)
                for i,l in enumerate(starts):
                    y=l['rect'].y0; end=starts[i+1]['rect'].y0-1 if i+1<len(starts) else box.y1
                    section=[x for x in lines if y-2<=x['rect'].y0<end]
                    quantity=next((int(m[1]) for x in section if (m:=re.fullmatch(r'×(\d+)',x['text']))),None)
                    descriptions=[x['text'] for x in section if not x['bold'] and x['size']>7.2 and x['size']<9]
                    variant_text=' '.join(x['text'] for x in section if not x['bold'] and x['size']<=7.2)
                    variants=[]
                    for part in variant_text.split(' · '):
                        if ':' in part:
                            key,value=part.split(':',1);variants.append((key.strip(),value.strip()))
                    title=' '.join(descriptions).strip()
                    if not title:raise ControlError(f'{order_identity(order)}\nSKU: {l["text"]}\nNo se pudo leer su descripción en el control compacto.')
                    order.products.append(Product(l['text'],quantity,title,variants))
                if not order.products:raise ControlError(f'{order_identity(order)}\nNo se pudieron separar los productos del control compacto.')
                if number in records:
                    old=records[number]
                    if set(order_ids(old))!=set(order_ids(order)):raise ControlError(f'El consecutivo {number} corresponde a identificadores distintos.')
                    old.products.extend(order.products)
                else:records[number]=order
    if sorted(records)!=list(range(1,len(records)+1)) or not records:
        raise ControlError('No se reconoce un control original ni un control compacto con consecutivos completos.')
    return [records[i] for i in sorted(records)],pages


def read_control(source):
    with fitz.open(source) as doc:
        if doc.needs_pass:raise ControlError('El PDF tiene contraseña.')
        if ORIGINAL_DATA in doc.embfile_names():
            try:
                payload=json.loads(doc.embfile_get(ORIGINAL_DATA))
                if payload.get('schema')!=1 or not isinstance(payload.get('orders'),list) or not payload['orders']:
                    raise ValueError('Formato original no válido')
                orders=[];seen=set()
                for row in payload['orders']:
                    products=[]
                    for product in row['products']:
                        if not isinstance(product['description'],str) or (product['sku'] is not None and not isinstance(product['sku'],str)):
                            raise ValueError('Producto original no válido')
                        if product['quantity'] is not None and (type(product['quantity']) is not int or product['quantity']<=0):
                            raise ValueError('Cantidad original no válida')
                        if any(not isinstance(v,(list,tuple)) or len(v)!=2 or not all(isinstance(t,str) for t in v) for v in product['variants']):
                            raise ValueError('Variante original no válida')
                        products.append(Product(**dict(product,variants=[tuple(v) for v in product['variants']])))
                    order=Order(sale=row.get('sale'),pack_id=row.get('pack_id'),shipping_id=row.get('shipping_id'),products=products)
                    identifiers=set(order_ids(order))
                    if not products or not identifiers or identifiers&seen:raise ValueError('Pedido original no válido o duplicado')
                    seen.update(identifiers);orders.append(order)
                return orders,len(doc)
            except (ValueError,TypeError,KeyError) as exc:
                raise ControlError('No se pudieron leer los datos originales de este control de Berserker: '+str(exc)) from exc
        originals=any(re.search(r'^Productos?$',p.get_text(),re.M|re.I) for p in doc)
    return read_orders(source) if originals else read_compact(source)


def load_batch(pdf,txt,library,source_name=None):
    orders,pages=read_control(Path(pdf))
    try:text=Path(txt).read_text(encoding='utf-8-sig')
    except UnicodeError as exc:raise ControlError('El TXT de las guías no se puede leer como UTF-8.') from exc
    items=[]
    for i,order in enumerate(orders):
        for j,p in enumerate(order.products):
            multiplier,reason=detect_multiplier(p.description)
            rule=library.data['rules'].get(rule_key(p.sku,p.description))
            sku=p.sku
            if rule:
                multiplier=parse_multiplier(rule['multiplier']);sku=rule.get('corrected_sku') or sku;reason='Regla guardada en biblioteca'
            items.append(Item(i,j,p,sku,multiplier,library.area(sku),reason,p.quantity))
    return Batch(orders,items,text,source_name or Path(pdf).stem,pages)


def load_zip(source,library):
    pdf,txt,_=read_zip(Path(source))
    with tempfile.TemporaryDirectory() as tmp:
        p=Path(tmp)/'control.pdf';t=Path(tmp)/'guias.txt';p.write_bytes(pdf);t.write_bytes(txt)
        batch=load_batch(p,t,library,Path(source).stem)
        batch.source_zip=Path(source).resolve()
        return batch


def ahk_text(rows):
    def quote(s):return '"'+str(s).replace('`','``').replace('"','""')+'"'
    values='\r\n'.join('filas.Push(['+quote(sku)+', '+quote(quantity_text(quantity))+'])' for sku,quantity in sorted(rows.items()))
    return '''#NoEnv
#SingleInstance Force
SendMode Input
SetWorkingDir %A_ScriptDir%
SetKeyDelay, 60, 60
SetTitleMatchMode, 2
pausado := false
filas := []
'''.replace('\n','\r\n')+values+'''

Sleep, 3000
for i, f in filas
{
    Revisar()
    SendInput % f[1]
    Esperar(150)
    Send, {Enter}
    Esperar(2000)
    if (f[2] != 1) {
        Send, {F5}
        Esperar(200)
        SendInput % f[2]
        Esperar(150)
        Send, {Enter}
        Esperar(2000)
    }
    Send, {Down}
    Esperar(100)
}
MsgBox, 64, Berserker, Me hiciste terminar ... Bebe
ExitApp

F12::
pausado := !pausado
return
Pause::ExitApp

Revisar() {
    global pausado
    while (pausado)
        Sleep, 50
}
Esperar(ms) {
    Sleep, %ms%
    Revisar()
}
'''.replace('\n','\r\n')


def transform(batch):
    index={}
    for n,o in enumerate(batch.orders):
        for value in order_ids(o):
            if value in index and index[value]!=n:raise ControlError('Un identificador aparece en pedidos distintos: '+value)
            index[value]=n
    matches=list(BLOCK.finditer(batch.label_text))
    if not matches or len(matches)!=batch.label_text.count('^XA') or len(matches)!=batch.label_text.count('^XZ'):
        raise ControlError('Las guías no contienen etiquetas completas.')
    seen=Counter();output=[];cursor=0
    for match in matches:
        output.append(batch.label_text[cursor:match.start()]);block=match[0]
        identifiers=label_identifiers(block)
        if not identifiers:
            if re.search(r'\^(?:FO|FD|GF)',block):raise ControlError('Una guía no tiene Venta, Pack ID ni Envío legibles.')
            output.append(block);cursor=match.end();continue
        priority={'Venta':0,'Pack ID':1,'Número de guía / Envío':2}
        recognized=sorted([(kind,value) for kind,value in identifiers if value in index],key=lambda x:priority[x[0]])
        if not recognized:raise ControlError('Esta guía no aparece en el control:\n'+'\n'.join(k+': '+v for k,v in identifiers))
        _,value=recognized[0];n=index[value]
        if seen[n]:raise ControlError('Hay dos guías para el mismo pedido:\n'+order_identity(batch.orders[n]))
        original_number=re.findall(r'\^FX NUMERO_CONSECUTIVO (\d+)',block)
        if original_number and any(int(v)!=n+1 for v in original_number):
            raise ControlError('El consecutivo de la guía no coincide con su pedido:\n'+order_identity(batch.orders[n]))
        parts=[{'text':f'{quantity_text(p.total)}/{p.sku}','area':p.area} for p in batch.items if p.order_index==n]
        block=insert_area_data(block,n+1,value,parts)
        output.append(block);seen[n]+=1;cursor=match.end()
    output.append(batch.label_text[cursor:])
    missing=[order_identity(o) for n,o in enumerate(batch.orders) if not seen[n]]
    if missing:raise ControlError('Faltan guías para estos pedidos:\n'+'\n'.join(missing))
    return ''.join(output)


def short_description(text,limit=60):
    if len(text)<=limit:return text
    prefix=text[:limit-3]
    if ' ' in prefix:prefix=prefix.rsplit(' ',1)[0]
    return prefix.rstrip()+'...'


def render_eshop(batch,destination):
    """Resumen de Eshop por SKU: conserva los cálculos de cada presentación."""
    from reportlab.pdfgen import canvas
    from reportlab.lib.pagesizes import A4
    register_fonts()
    totals=batch.totals()['ESHOP']
    details=defaultdict(lambda:defaultdict(int))
    for item in batch.items:
        if item.area=='ESHOP':
            details[item.sku.strip().upper()][(item.product.description,item.multiplier)]+=item.sold
    width,height=A4;left,right=31,width-31;page=1
    pdf=canvas.Canvas(str(destination),pagesize=A4,pageCompression=1)
    pdf.setTitle('Eshop - Resumen de mercancía');pdf.setAuthor('Berserker')
    def header():
        pdf.setFillColorRGB(0,0,0);pdf.setFont('ControlBold',25);pdf.drawString(left,height-48,'ESHOP')
        pdf.setFont('Control',10);pdf.drawString(left,height-65,'Resumen de mercancía por SKU')
        pdf.setFont('Control',8);pdf.drawRightString(right,height-46,datetime.now().strftime('%d/%m/%Y %H:%M'))
        pdf.drawRightString(right,height-62,'Berserker '+VERSION)
        pdf.setFont('Control',9)
        total=quantity_text(sum(totals.values()),grouped=True)
        pdf.drawString(left,height-88,f'{len(totals)} SKU | Cantidad calculada total: {total}')
        pdf.setFillColorRGB(.92,.92,.92);pdf.rect(left,height-119,right-left,22,fill=1,stroke=0)
        pdf.setFillColorRGB(0,0,0);pdf.setFont('ControlBold',8)
        pdf.drawString(left+7,height-111,'SKU');pdf.drawString(left+166,height-111,'PRESENTACIÓN Y CÁLCULO')
        pdf.drawRightString(right-7,height-111,'TOTAL')
        return height-135
    def footer():
        pdf.setFont('Control',7);pdf.setFillColorRGB(.3,.3,.3)
        pdf.drawString(left,20,'Cantidades calculadas con las reglas confirmadas del control.')
        pdf.drawRightString(right,20,f'Página {page}')
    y=header()
    for sku,quantity in totals.items():
        description=[]
        for (title,multiplier),sold in details[sku].items():
            description.extend(wrap(short_description(title),right-left-235,'Control',8))
            description.append(f'{sold} × {quantity_text(multiplier,grouped=True)} = {quantity_text(sold*parse_multiplier(multiplier),grouped=True)}')
        sku_lines=wrap(sku,148,'ControlBold',10)
        remaining=description[:]
        first=True
        while remaining or first:
            required=max(len(sku_lines)*12,min(len(remaining),4)*10)+14
            if y-required<43:
                footer();pdf.showPage();page+=1;y=header()
            available=max(1,int((y-50)/10))
            lines=remaining[:available];remaining=remaining[available:]
            row_height=max(len(sku_lines)*12,len(lines)*10)+14
            pdf.setFillColorRGB(0,0,0);pdf.setFont('ControlBold',10)
            for i,line in enumerate(sku_lines):pdf.drawString(left+7,y-i*12,line)
            pdf.setFont('ControlBold',13)
            pdf.drawRightString(right-7,y,quantity_text(quantity,grouped=True) if first else '(continúa)')
            pdf.setFont('Control',8)
            for i,line in enumerate(lines):pdf.drawString(left+166,y-i*10,line)
            y-=row_height;pdf.setStrokeColorRGB(.75,.75,.75);pdf.setLineWidth(.4);pdf.line(left,y+6,right,y+6)
            y-=8
            first=False
    footer();pdf.save()


def validate_items(batch):
    pending=[p for p in batch.items if p.pending]
    if pending:raise ControlError(f'Hay {len(pending)} productos pendientes de revisión. Confirma sus cantidades antes de generar.')
    for p in batch.items:
        if not re.fullmatch(r'[^\s^~\x00-\x1f]+',p.sku or ''):raise ControlError('SKU no admitido: '+str(p.sku))
        if type(p.sold) is not int or p.sold<=0:
            raise ControlError('Las unidades vendidas deben ser un entero positivo: '+p.sku)
        try:p.multiplier=parse_multiplier(p.multiplier)
        except ValueError as exc:raise ControlError(f'{p.sku}: {exc}') from exc
        if p.area not in AREAS:raise ControlError('Ubicación no válida: '+str(p.area))


def correct_item(batch,index,sku,sold,multiplier,area,library,remember=True):
    sku=canonical_sku(sku);multiplier=parse_multiplier(multiplier)
    if type(sold) is not int or sold<=0:raise ValueError('Las unidades vendidas deben ser enteras y mayores que cero.')
    if area not in AREAS:raise ValueError('Selecciona PT, ALMACEN o Eshop.')
    item=batch.items[index]
    library.location(sku,area)
    if remember:library.set_rule(item.product.sku,item.product.description,multiplier,sku)
    item.sold=sold;item.multiplier=multiplier;item.sku=sku;item.area=area;item.reason='Cantidad confirmada por el usuario'
    for other in batch.items:
        if remember and rule_key(other.product.sku,other.product.description)==rule_key(item.product.sku,item.product.description):
            other.multiplier=multiplier;other.sku=sku;other.reason='Regla guardada en biblioteca'
        other.area=library.area(other.sku)


def generate(batch,output_root,library):
    validate_items(batch)
    text=transform(batch)  # Todas las guías se validan antes de publicar salidas.
    root=Path(output_root) if output_root is not None else downloads_folder();root.mkdir(parents=True,exist_ok=True)
    name='Berserker_'+datetime.now().strftime('%Y-%m-%d_%H-%M-%S')
    counter=0
    while True:
        folder=root/(name+(f'_{counter:02d}' if counter else ''))
        if not folder.exists():break
        counter+=1
    stage=Path(tempfile.mkdtemp(prefix='.berserker-',dir=root))
    totals=batch.totals()
    try:
        render_control(batch,stage/'Control_resumido.pdf',asset('oso.png'),short_description)
        (stage/'Etiqueta_de_envio.txt').write_text(text,encoding='utf-8',newline='')
        # Los consecutivos son por familia de archivo dentro de la carpeta raíz.
        for area in ('PT','ALMACEN'):
            if totals[area]:
                existing=[int(m[1]) for p in root.glob(f'*/{area}_*.ahk') if (m:=re.fullmatch(area+r'_(\d+)\.ahk',p.name))]
                sequence=max(existing,default=0)+1
                (stage/f'{area}_{sequence:03d}.ahk').write_text(ahk_text(totals[area]),encoding='utf-8-sig',newline='')
        if totals['ESHOP']:
            existing=[int(m[1]) for p in root.glob('*/Eshop_*.pdf') if (m:=re.fullmatch(r'Eshop_(\d+)\.pdf',p.name))]
            sequence=max(existing,default=0)+1
            render_eshop(batch,stage/f'Eshop_{sequence:03d}.pdf')
        review=['BERSERKER '+VERSION,'Control: SKU, unidades vendidas, variantes e identificadores originales; descripción impresa hasta 60 caracteres.',
                'Guías, AHK y PDF Eshop: unidades vendidas multiplicadas por contenido confirmado.','']
        for p in batch.items:
            review.extend([order_identity(batch.orders[p.order_index]),
                          f'{p.sku}: {p.sold} × {quantity_text(p.multiplier)} = {quantity_text(p.total)} | {p.area}',p.product.description,p.reason,''])
        review.append('TOTALES POR ÁREA (Eshop genera PDF; PT y ALMACEN generan AHK)')
        for area,rows in totals.items():
            review.append(area);review.extend(f'{sku}\t{quantity_text(quantity)}' for sku,quantity in rows.items())
        (stage/'Revision.txt').write_text('\n'.join(review),encoding='utf-8')
        stage.rename(folder)
    except Exception:
        shutil.rmtree(stage,ignore_errors=True);raise
    batch.source_warning=''
    if batch.source_zip:
        try:batch.source_zip=rename_processed_zip(batch.source_zip)
        except OSError:
            batch.source_warning='Los archivos se generaron correctamente, pero no se pudo agregar Surtido al nombre del ZIP. El original conserva su nombre.'
        try:
            with (folder/'Revision.txt').open('a',encoding='utf-8') as stream:
                stream.write('\n\nZIP ORIGINAL\n'+str(batch.source_zip)+'\n'+batch.source_warning)
        except OSError:pass
    return folder


def export_copy(library,executable,destination,now=None):
    executable=Path(executable);destination=Path(destination);destination.mkdir(parents=True,exist_ok=True)
    if not executable.is_file():raise ControlError('No se encuentra el ejecutable que se debe incluir en la copia.')
    now=now or datetime.now();n=int(library.data.get('copy_counter',0))+1
    while True:
        name=f'Es-todo-poderOSO-A{n:02d}-{now:%d-%y-%M}.zip';target=destination/name
        if not target.exists():break
        n+=1
    data=dict(library.data);data['copy_counter']=n
    fd,temp=tempfile.mkstemp(prefix='.copia-',suffix='.zip',dir=destination);os.close(fd)
    try:
        with zipfile.ZipFile(temp,'w',zipfile.ZIP_DEFLATED) as z:
            z.write(executable,'Berserker.exe')
            z.writestr('biblioteca.json',json.dumps(data,ensure_ascii=False,indent=2))
            z.writestr('LEEME.txt','Extrae todo este ZIP a una carpeta. Abre Berserker.exe.\nLa biblioteca de esta carpeta contiene las modificaciones guardadas.\n')
        # Modo exclusivo evita sobrescribir una copia creada al mismo tiempo.
        with target.open('xb') as f,open(temp,'rb') as src:shutil.copyfileobj(src,f)
        library.data['copy_counter']=n;library.save()
    finally:Path(temp).unlink(missing_ok=True)
    return target
