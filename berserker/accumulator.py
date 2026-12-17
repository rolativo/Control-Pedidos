"""Solicitudes persistentes y AHK reunidos, sin ejecutar ningún script."""
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
import json
import hashlib
import os
from pathlib import Path
import re
import shutil
import tempfile
from uuid import uuid4

from control import ControlError,Order,Product,order_ids,order_identity
from berserker import VERSION
from berserker.core import (AREAS,Batch,Item,ahk_text,canonical_sku,downloads_folder,
                            parse_multiplier,quantity_text,render_eshop,transform,validate_items)


class Accumulator:
    def __init__(self,folder):
        self.folder=Path(folder);self.records=[];self.snapshot=None
        pointer=self.folder/'actual.json'
        if pointer.exists():
            try:
                name=json.loads(pointer.read_text(encoding='utf-8'))['snapshot']
                if not re.fullmatch(r'lote_[0-9a-f]{32}',name):raise ValueError('Referencia no válida')
                snapshot=self.folder/name
                data=json.loads((snapshot/'estado.json').read_text(encoding='utf-8'))
                if data.get('schema')!=1 or not isinstance(data.get('records'),list):raise ValueError('Estructura no válida')
                records=self._with_requests(data['records'])
                self._validate(records);self.records=records;self.snapshot=snapshot
                if data.get('version')!=VERSION or records!=data['records']:self._commit(self.records)
            except (ValueError,KeyError,TypeError,OSError) as exc:
                raise ControlError('No se pudieron leer las solicitudes temporales. Tus archivos se conservan en '+str(self.folder)+'\n'+str(exc)) from exc

    @staticmethod
    def _request_id(orders):
        identifiers=sorted(tuple(sorted(order_ids(order))) for order in orders)
        return hashlib.sha256(json.dumps(identifiers).encode('utf-8')).hexdigest()

    @classmethod
    def _with_requests(cls,records):
        """Agrupar los temporales de versiones anteriores por archivo, sin perder pedidos."""
        result=json.loads(json.dumps(records));by_source=defaultdict(list)
        for record in result:
            if not record.get('request_id'):by_source[record['source']].append(record)
        for rows in by_source.values():
            request_id=cls._request_id([Order(**row['order']) for row in rows])
            for row in rows:row['request_id']=request_id
        return result

    @staticmethod
    def _validate(records):
        identifiers=set();keys=set()
        for record in records:
            if not re.fullmatch(r'[0-9a-f]{32}',record['key']) or record['key'] in keys:raise ValueError('Pedido temporal no válido')
            keys.add(record['key'])
            if not re.fullmatch(r'[0-9a-f]{64}',record['request_id']):raise ValueError('Archivo temporal no válido')
            order=Order(**record['order']);ids=set(order_ids(order))
            if not ids or identifiers&ids:raise ValueError('Pedidos temporales con identificadores repetidos')
            identifiers.update(ids)
            if not isinstance(record['source'],str) or not isinstance(record['items'],list) or not record['items']:
                raise ValueError('Solicitud temporal incompleta')
            for item in record['items']:
                canonical_sku(item['sku']);parse_multiplier(item['multiplier'])
                if type(item['sold']) is not int or item['sold']<=0 or item['area'] not in AREAS:raise ValueError('Cantidad o ubicación no válida')
                if not isinstance(item['description'],str):raise ValueError('Descripción no válida')

    def as_batch(self,records=None):
        orders=[];items=[]
        for n,record in enumerate(self.records if records is None else records):
            order=Order(**record['order']);orders.append(order)
            for j,row in enumerate(record['items']):
                product=Product(row['sku'],row['sold'],row['description'])
                order.products.append(product)
                items.append(Item(n,j,product,row['sku'],parse_multiplier(row['multiplier']),row['area'],'Solicitud temporal',row['sold']))
        return Batch(orders,items,'','Solicitudes reunidas',0)

    def totals(self):return self.as_batch().totals()

    def requests(self):
        """Una fila y un contador por archivo capturado, aunque tenga muchos pedidos."""
        groups={}
        for row in self.records:
            group=groups.setdefault(row['request_id'],{'key':row['request_id'],'source':row['source'],'orders':0,'products':0,'total':Decimal(0)})
            group['orders']+=1;group['products']+=len(row['items'])
            group['total']+=sum(item['sold']*parse_multiplier(item['multiplier']) for item in row['items'])
        return list(groups.values())

    @property
    def request_count(self):return len(self.requests())

    def _commit(self,records):
        self._validate(records);self.folder.mkdir(parents=True,exist_ok=True)
        stage=Path(tempfile.mkdtemp(prefix='.solicitudes-',dir=self.folder))
        snapshot=self.folder/('lote_'+uuid4().hex);pointer_temp=None
        try:
            (stage/'estado.json').write_text(json.dumps({'schema':1,'version':VERSION,'records':records},ensure_ascii=False,indent=2),encoding='utf-8')
            totals=self.as_batch(records).totals()
            for area in ('PT','ALMACEN'):
                if totals[area]:(stage/f'{area}_temporal.ahk').write_text(ahk_text(totals[area]),encoding='utf-8-sig',newline='')
            stage.rename(snapshot)
            fd,name=tempfile.mkstemp(prefix='.actual-',dir=self.folder);pointer_temp=Path(name)
            with os.fdopen(fd,'w',encoding='utf-8') as stream:
                json.dump({'snapshot':snapshot.name},stream);stream.flush();os.fsync(stream.fileno())
            os.replace(pointer_temp,self.folder/'actual.json')
        except Exception:
            shutil.rmtree(stage,ignore_errors=True);shutil.rmtree(snapshot,ignore_errors=True);raise
        finally:
            if pointer_temp:pointer_temp.unlink(missing_ok=True)
        self.records=records;self.snapshot=snapshot
        # Conservar una versión anterior permite recuperar un lote retirado por error.
        versions=sorted((p for p in self.folder.glob('lote_*') if p.is_dir() and p!=snapshot),key=lambda p:p.stat().st_mtime,reverse=True)
        for old in versions[1:]:shutil.rmtree(old,ignore_errors=True)

    def add(self,batch):
        validate_items(batch);transform(batch)
        records=json.loads(json.dumps(self.records));added=updated=unchanged=0
        request_id=self._request_id(batch.orders)
        for n,order in enumerate(batch.orders):
            incoming={'order':{field:getattr(order,field) for field in ('sale','pack_id','shipping_id')},
                      'source':batch.source_name,'request_id':request_id,'saved_at':datetime.now().isoformat(timespec='seconds'),
                      'items':[{'sku':canonical_sku(p.sku),'sold':p.sold,'multiplier':quantity_text(p.multiplier),
                                'area':p.area,'description':p.product.description} for p in batch.items if p.order_index==n]}
            ids=set(order_ids(order));matches=[i for i,row in enumerate(records) if ids&set(order_ids(Order(**row['order'])))]
            if len(matches)>1:raise ControlError('El pedido coincide con dos solicitudes temporales distintas:\n'+order_identity(order))
            if matches:
                index=matches[0];old=records[index]
                for field,value in old['order'].items():
                    if incoming['order'][field] is None:incoming['order'][field]=value
                    elif value and incoming['order'][field]!=value:
                        raise ControlError('Un pedido temporal tiene identificadores incompatibles:\n'+order_identity(order))
                if old['order']==incoming['order'] and old['items']==incoming['items'] and old['request_id']==request_id:
                    unchanged+=1;continue
                incoming['key']=old['key'];records[index]=incoming;updated+=1
            else:
                incoming['key']=uuid4().hex;records.append(incoming);added+=1
        if added or updated:self._commit(records)
        return {'added':added,'updated':updated,'unchanged':unchanged,'requests':self.request_count}

    def remove(self,keys):
        keys=set(keys);records=[row for row in self.records if row['key'] not in keys]
        if len(records)!=len(self.records):self._commit(records)

    def remove_requests(self,keys):
        keys=set(keys)
        self.remove([row['key'] for row in self.records if row['request_id'] in keys])

    def restore_previous(self):
        versions=sorted((p for p in self.folder.glob('lote_*') if p.is_dir() and p!=self.snapshot),key=lambda p:p.stat().st_mtime,reverse=True)
        if not versions:raise ControlError('Todavía no hay una versión anterior de la agrupación.')
        data=json.loads((versions[0]/'estado.json').read_text(encoding='utf-8'));self._commit(self._with_requests(data['records']))

    def export(self,output_root=None):
        if not self.records:raise ControlError('Primero guarda una solicitud temporal.')
        root=Path(output_root) if output_root is not None else downloads_folder();root.mkdir(parents=True,exist_ok=True)
        existing=[int(m[1]) for p in root.glob('Berserker_reunidos_*') if (m:=re.fullmatch(r'Berserker_reunidos_(\d+)',p.name))]
        sequence=max(existing,default=0)+1
        destination=root/f'Berserker_reunidos_{sequence:03d}'
        stage=Path(tempfile.mkdtemp(prefix='.reunidos-',dir=root));totals=self.totals()
        try:
            for area in ('PT','ALMACEN'):
                if totals[area]:(stage/f'{area}_reunido_{sequence:03d}.ahk').write_text(ahk_text(totals[area]),encoding='utf-8-sig',newline='')
            if totals['ESHOP']:render_eshop(self.as_batch(),stage/f'Eshop_reunido_{sequence:03d}.pdf')
            report=['SOLICITUDES REUNIDAS',f'Solicitudes guardadas: {self.request_count}',f'Pedidos: {len(self.records)}','TOTAL GENERAL: '+quantity_text(sum(sum(rows.values()) for rows in totals.values()))]
            for area,rows in totals.items():
                report.append(area);report.extend(f'{sku}\t{quantity_text(value)}' for sku,value in rows.items())
            report.append('\nPEDIDOS INCLUIDOS')
            report.extend(row['source']+' | '+order_identity(Order(**row['order'])) for row in self.records)
            (stage/'Resumen_reunido.txt').write_text('\n'.join(report),encoding='utf-8')
            stage.rename(destination)
        except Exception:
            shutil.rmtree(stage,ignore_errors=True);raise
        return destination
