"""Estilos solo para los datos de surtido añadidos a cada guía ZPL."""
import math
import re
from control import ControlError
from etiquetas import insert_label_data,zpl_field


BEGIN='^FX BERSERKER_AREAS_BEGIN ^FS'
END='^FX BERSERKER_AREAS_END ^FS'


def insert_area_data(block,number,identifier,parts):
    # Retirar exclusivamente nuestros campos al volver a generar la guía.
    block=re.sub(re.escape(BEGIN)+r'.*?'+re.escape(END)+r'(?:\r?\n)?','',block,flags=re.S)
    text=' /'.join(part['text'] for part in parts)
    plain,font=insert_label_data(block,number,identifier,text)
    if not any(part['area']!='PT' for part in parts):return plain
    field=re.search(r'\^FX DATOS_PACK[^\r\n]*(?:\r?\n)\^FO(\d+),(\d+)\^A0N,\d+,\d+\^FB650,1,0,L\^FH\^FD[^\^]*\^FS',plain)
    if not field:raise ControlError(f'Pedido {number:02d}: no se pudo ubicar la línea de surtido de la guía.')
    x,y=map(int,field.group(1,2));newline='\r\n' if '\r\n' in block else '\n'
    def widths(size):
        return [math.ceil(len(p['text'])*size*.62)+6+(max(7,round(size*.6))+4 if p['area']=='ESHOP' else 0) for p in parts]
    font=16 if y==2 else 20
    while font>=9 and sum(widths(font))+8*(len(parts)-1)>650:font-=1
    if font<9:raise ControlError(f'Pedido {number:02d}: demasiados datos para la línea de la etiqueta.')
    fields=[BEGIN,f'^FX DATOS_PACK {identifier} ^FS']
    for part,width in zip(parts,widths(font)):
        tx=x+3
        if part['area']=='ALMACEN':fields.append(f'^FO{x},{max(0,y-2)}^GB{width},{font+4},{font+4},B^FS')
        if part['area']=='ESHOP':
            diameter=max(7,round(font*.6))
            fields.append(f'^FO{x},{y+(font-diameter)//2}^GC{diameter},{diameter},B^FS')
            tx=x+diameter+4
        reverse='^FR' if part['area']=='ALMACEN' else ''
        fields.append(f'^FO{tx},{y}^A0N,{font},{font}^FB{width-(tx-x)},1,0,L{reverse}^FH^FD{zpl_field(part["text"])}^FS')
        x+=width+8
    fields.append(END)
    return plain[:field.start()]+newline.join(fields)+plain[field.end():]
