"""Control A4 con datos originales y estilos por producto, independiente de las guías."""
from dataclasses import asdict
import json
from pathlib import Path

import fitz
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen import canvas

from control import ControlError,register_fonts,wrap

ORIGINAL_DATA='Berserker_control_original.json'


def render_control(batch,destination,bear_path,shorten):
    register_fonts();page_w,page_h=A4
    margin,gap,pad,number_w=17.,9.,7.,41.
    column_w=(page_w-2*margin-gap)/2;content_w=column_w-number_w
    available=page_h-2*margin-9
    pdf=canvas.Canvas(str(destination),pagesize=A4,pageCompression=1)
    pdf.setTitle('Control resumido');pdf.setAuthor('Berserker')
    bear=ImageReader(str(bear_path))
    column=0;top=page_h-margin;page_number=1

    def print_text(x,y,value,font='Control',size=7.4,color=0):
        if any(ord(char) not in pdfmetrics.getFont(font).face.charToGlyph for char in value):
            raise ControlError('El control contiene un carácter que no se puede imprimir: '+value)
        pdf.setFillGray(color);pdf.setFont(font,size);pdf.drawString(x,y,value)

    def os_frame(x,y,w,h):
        pdf.saveState();size=3.8;step=pdfmetrics.stringWidth('OS','ControlBold',size)
        pdf.setFillGray(0);pdf.setFont('ControlBold',size)
        horizontal='OS'*max(1,int((w-6)/step))
        pdf.drawString(x+3,y+1,horizontal);pdf.drawString(x+3,y+h-size,horizontal)
        vertical='OS'*max(1,int((h-12)/step))
        pdf.saveState();pdf.translate(x+size,y+6);pdf.rotate(90);pdf.drawString(0,0,vertical);pdf.restoreState()
        pdf.saveState();pdf.translate(x+w-size,y+h-6);pdf.rotate(270);pdf.drawString(0,0,vertical);pdf.restoreState()
        pdf.restoreState()

    def face(x,y,width):
        iw,ih=bear.getSize();pdf.drawImage(bear,x,y,width=width,height=width*ih/iw,mask='auto')

    def plan(product,area,mixed):
        marker=18 if mixed and area=='ESHOP' else 0
        width=content_w-2*pad-marker-2
        qty=f'×{product.quantity}' if product.quantity is not None else ''
        qty_width=pdfmetrics.stringWidth(qty,'ControlBold',11)+9 if qty else 0
        sku=wrap(product.sku,width-qty_width,'ControlBold',10) if product.sku else []
        variants=wrap(' · '.join(f'{k}: {v}' for k,v in product.variants),width,'Control',7.1)
        description=wrap(shorten(product.description),width,'Control',7.4)
        height=max(12,12*len(sku))+len(variants)*8.5+len(description)*8.7+12
        return dict(product=product,area=area,marker=marker,sku=sku,qty=qty,variants=variants,description=description,height=height)

    def headers(order,continuation):
        ids=[]
        if order.pack_id:ids.append('Pack ID: '+order.pack_id)
        if order.sale:ids.append('Venta: '+order.sale)
        if order.shipping_id:ids.append('Guía / Envío: '+order.shipping_id)
        combined=' | '.join(ids)
        lines=[combined] if pdfmetrics.stringWidth(combined,'Control',6.8)<=content_w-2*pad else ids
        return (['Continuación'] if continuation else [])+lines

    def height(order,plans,area,continuation):
        return max(82 if area=='ESHOP' else 36,2*pad+len(headers(order,continuation))*8.2+sum(p['height'] for p in plans)+3*max(0,len(plans)-1))

    def footer():
        pdf.setFillGray(0);pdf.setFont('Control',6.5);pdf.drawRightString(page_w-margin,10,f'Página {page_number}')

    def advance():
        nonlocal column,top,page_number
        if column==0:column=1
        else:footer();pdf.showPage();column=0;page_number+=1
        top=page_h-margin

    def draw(order,number,plans,area,continuation):
        nonlocal top
        h=height(order,plans,area,continuation)
        if h>top-margin-9:advance()
        x=margin+column*(column_w+gap);color=1 if area=='ALMACEN' else 0
        if area=='ALMACEN':pdf.setFillGray(0);pdf.rect(x,top-h,column_w,h,stroke=0,fill=1)
        pdf.setStrokeGray(color);pdf.setLineWidth(.55)
        if area=='ESHOP':os_frame(x,top-h,column_w,h)
        else:pdf.rect(x,top-h,column_w,h,stroke=1,fill=0)
        pdf.line(x+number_w,top,x+number_w,top-h)
        label=f'{number:02d}';size=25
        while pdfmetrics.stringWidth(label,'ControlBold',size)>number_w-5:size-=1
        pdf.setFillGray(color);pdf.setFont('ControlBold',size);pdf.drawCentredString(x+number_w/2,top-pad-size,label)
        if area=='ESHOP':face(x+7,top-61,27)
        y=top-pad
        for line in headers(order,continuation):y-=8.2;print_text(x+number_w+pad,y+1.6,line,size=6.8,color=color)
        y-=3
        for item in plans:
            left=x+number_w+1;w=content_w-2;ph=item['height'];mixed=area=='MIXTO'
            product_color=1 if item['area']=='ALMACEN' else 0
            if mixed and item['area']=='ALMACEN':pdf.setFillGray(0);pdf.rect(left,y-ph,w,ph,stroke=0,fill=1)
            if mixed and item['area']=='ESHOP':os_frame(left,y-ph,w,ph)
            if item['marker']:face(left+4,y-28,16)
            tx=left+pad+item['marker'];baseline=y-13
            for line in item['sku']:print_text(tx,baseline,line,'ControlBold',10,product_color);baseline-=12
            if not item['sku']:baseline-=12
            if item['qty']:
                pdf.setFillGray(product_color);pdf.setFont('ControlBold',11);pdf.drawRightString(left+w-pad,y-13,item['qty'])
            for line in item['variants']:print_text(tx,baseline,line,size=7.1,color=product_color);baseline-=8.5
            for line in item['description']:print_text(tx,baseline,line,size=7.4,color=product_color);baseline-=8.7
            y-=ph+3
        top-=h+4

    for number,order in enumerate(batch.orders,1):
        indexed={item.product_index:item.area for item in batch.items if item.order_index==number-1}
        areas=[indexed.get(index,'PT') for index in range(len(order.products))]
        area=areas[0] if len(set(areas))==1 and areas else 'MIXTO'
        plans=[plan(p,areas[index],area=='MIXTO') for index,p in enumerate(order.products)]
        part=[];continuation=False
        for product in plans:
            if height(order,part+[product],area,continuation)>available:
                if not part:raise ControlError(f'Pedido {number:02d}: un producto es demasiado largo para imprimirlo.')
                draw(order,number,part,area,continuation);part=[];continuation=True
                if height(order,[product],area,continuation)>available:raise ControlError(f'Pedido {number:02d}: un producto es demasiado largo para imprimirlo.')
            part.append(product)
        if part:draw(order,number,part,area,continuation)
    footer();pdf.save()
    # Conservar íntegros los datos originales para volver a procesar un control
    # estilizado, incluso cuando la descripción impresa se limita a 60 caracteres.
    with fitz.open(destination) as document:
        payload={'schema':1,'orders':[asdict(order) for order in batch.orders]}
        document.embfile_add(ORIGINAL_DATA,json.dumps(payload,ensure_ascii=False).encode('utf-8'),filename=ORIGINAL_DATA)
        document.saveIncr()
    return page_number
