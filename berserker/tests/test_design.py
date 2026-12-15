from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
import re
import tempfile
import unittest

import fitz
from control import Order,Product,render_pdf
from berserker.core import Library,correct_item,generate,load_batch,read_control,short_description,transform
from berserker.core import asset
from berserker.control_design import render_control
from berserker.tests.test_core import label


class DesignTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve();self.library=Library(self.root/'biblioteca.json')
        self.pdf=self.root/'control.pdf';self.txt=self.root/'guias.txt'

    def batch(self,orders):
        render_pdf(orders,self.pdf)
        self.txt.write_text(''.join(label(order.pack_id) for order in orders),encoding='utf-8')
        return load_batch(self.pdf,self.txt,self.library)

    def test_mixed_guide_only_inverts_warehouse_and_places_solid_circle_before_eshop(self):
        batch=self.batch([Order(pack_id='2000018000000001',products=[Product('TMPN',1,'10 Toalla'),Product('CTP',1,'5 Cobija'),Product('RTZ5',1,'5 Piezas')])])
        delivery='^FO310,150^GB490,45,3^FS\n^FO330,164^A0N,27,27^FB460,1,0,C^FR^FH^FDEntregar: jueves 10/dic^FS\n'
        batch.label_text=batch.label_text.replace('^XZ',delivery+'^XZ')
        output=transform(batch)
        fields=re.findall(r'\^FO\d+,\d+\^A0N,[^\^]+\^FB[^\^]+(\^FR)?\^FH\^FD([^\^]+)\^FS',output)
        by_text={text:reverse for reverse,text in fields}
        self.assertEqual(by_text['10/TMPN'],'');self.assertEqual(by_text['5/CTP'],'^FR');self.assertEqual(by_text['5/RTZ5'],'')
        self.assertEqual(output.count('^GC'),1)
        circle=re.search(r'\^FO(\d+),(\d+)\^GC(\d+),\3,B\^FS',output);self.assertIsNotNone(circle)
        eshop=re.search(r'\^FO(\d+),\d+\^A0N[^\n]*\^FD5/RTZ5\^FS',output);self.assertLess(int(circle[1]),int(eshop[1]))
        for field in (delivery,'^BCN,160,N,N,N^FD>:48580000001^FS','^BQN,2,5^FDLA,{"id":"48580000001"}^FS'):self.assertIn(field,output)
        self.assertNotIn('^GFA',output);self.assertNotIn('^LR',output)
        batch.label_text=output;again=transform(batch)
        self.assertEqual(again,output)
        for item in batch.items:item.area='PT'
        normal=transform(batch)
        self.assertNotIn('BERSERKER_AREAS',normal);self.assertNotIn('^GC',normal);self.assertIn(delivery,normal)

    def test_control_keeps_all_original_fields_while_guides_and_ahk_use_edits(self):
        title='Toalla '+('suave y absorbente '*5)+'Pack Con 10 Unidades'
        batch=self.batch([Order(pack_id='2000018000000001',products=[Product('TMPN',2,title,[('Color','Negro')])])])
        original=deepcopy(batch.orders)
        correct_item(batch,0,'OTRO-SKU',3,'0.5','ALMACEN',self.library)
        output=generate(batch,self.root/'salida',self.library)
        parsed,_=read_control(output/'Control_resumido.pdf')
        self.assertEqual([asdict(o) for o in parsed],[asdict(o) for o in original])
        with fitz.open(output/'Control_resumido.pdf') as document:
            printed=' '.join(document[0].get_text().split())
            self.assertIn('TMPN',printed);self.assertIn('×2',printed);self.assertNotIn('OTRO-SKU',printed)
            self.assertIn(short_description(title),printed)
            drawings=document[0].get_drawings()
            self.assertTrue(any(d.get('fill')==(0.,0.,0.) for d in drawings))
            spans=[s for block in document[0].get_text('dict')['blocks'] for line in block.get('lines',[]) for s in line['spans']]
            self.assertTrue(any('TMPN' in s['text'] and s['color']==16777215 for s in spans))
        self.assertIn('1.5/OTRO-SKU',(output/'Etiqueta_de_envio.txt').read_text(encoding='utf-8'))
        ahk=next(output.glob('ALMACEN_*.ahk')).read_text(encoding='utf-8-sig')
        self.assertIn('["OTRO-SKU", "1.5"]',ahk);self.assertIn('Me hiciste terminar ... Bebe',ahk);self.assertNotIn('Proceso terminado',ahk)

    def test_eshop_control_has_bear_os_frame_and_mixed_colors_apply_only_to_its_product(self):
        batch=self.batch([Order(pack_id='2000018000000001',products=[Product('RTZ5',1,'5 Piezas')]),
                          Order(pack_id='2000018000000002',products=[Product('TMPN',1,'10 Toalla'),Product('CTP',1,'5 Cobija'),Product('RTZ5',1,'5 Piezas')])])
        output=generate(batch,self.root/'salida',self.library)
        with fitz.open(output/'Control_resumido.pdf') as doc:
            page=doc[0];text=page.get_text()
            self.assertIn('OSOSOS',text);self.assertTrue(page.get_images())
            spans=[s for block in page.get_text('dict')['blocks'] for line in block.get('lines',[]) for s in line['spans']]
            for sku,color in [('TMPN',0),('CTP',16777215),('RTZ5',0)]:
                matched=[s for s in spans if s['text']==sku]
                self.assertTrue(matched);self.assertTrue(all(s['color']==color for s in matched))
        parsed,_=read_control(output/'Control_resumido.pdf')
        self.assertEqual([asdict(o) for o in parsed],[asdict(o) for o in batch.orders])

    def test_pagination_keeps_one_number_for_a_large_mixed_order_and_all_source_products(self):
        products=[Product('CTP' if i%2 else 'TMPN',1,'5 Piezas de prueba',[('Color','Gris')]) for i in range(36)]
        batch=self.batch([Order(pack_id='2000018000000001',products=products),Order(pack_id='2000018000000002',products=[Product('RTZ5',1,'1 Pieza')])])
        output=self.root/'Control_resumido.pdf'
        render_control(batch,output,asset('oso.png'),short_description)
        parsed,pages=read_control(output)
        self.assertEqual(len(parsed),2);self.assertEqual(len(parsed[0].products),36)
        with fitz.open(output) as doc:
            text='\n'.join(page.get_text() for page in doc)
            self.assertGreaterEqual(text.count('01'),2);self.assertIn('02',text);self.assertNotIn('\n03\n',text)


if __name__=='__main__':unittest.main()
