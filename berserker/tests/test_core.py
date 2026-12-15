from collections import Counter
from datetime import datetime
from decimal import Decimal
import json
from pathlib import Path
import re
import tempfile
import unittest
import zipfile
from unittest.mock import patch

from control import Order,Product,render_pdf,read_orders,ControlError
from etiquetas import BLOCK
from berserker.core import Library,detect_multiplier,load_batch,load_zip,generate,export_copy,read_control,parse_multiplier,quantity_text,rule_key,short_description


def label(identifier,kind='Pack ID'):
    return ('^XA\n^CI28\n^LH5,15\n'
            '^FO120,20^A0N,24,24^FH^FDRemitente #1234^FS\n'
            '^FO120,43^A0N,24,24^FB550,2,0,L^FH^FDCarr_2E prueba^FS\n'
            f'^FO120,120^A0N,24,24^FD{kind}: {identifier}^FS\n'
            '^FO100,500^BY3^BCN,160,N,N,N^FD>:48580000001^FS\n'
            '^FO100,700^BQN,2,5^FDLA,{"id":"48580000001"}^FS\n^XZ')


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve();self.lib=Library(self.root/'library.json')
        self.pdf=self.root/'control.pdf';self.txt=self.root/'guias.txt'

    def batch(self,products=None,orders=None):
        orders=orders or [Order(pack_id='2000016562178923',products=products or
                      [Product('TMPN',1,'Lanuevaperla 10 Toalla Pullman Microfibra 60x40 Color Negro')])]
        render_pdf(orders,self.pdf)
        self.txt.write_text(''.join(label(o.pack_id or o.shipping_id,'Pack ID' if o.pack_id else 'Envío') for o in orders),encoding='utf-8')
        return load_batch(self.pdf,self.txt,self.lib)

    def test_content_not_dimensions_or_percentages(self):
        cases=[('Lanuevaperla 10 Toalla Pullman 60x40',10),('Toalla Facial GT - Pack De 20 Unidades Rosa',20),
               ('Toalla Pullman 60x40 Cm, Pack Con 10 Unidades Beige',10),('15 Toalla 80% poliester',15),
               ('5 Cobija Tilma 1.10 Kg Color Gris',5),('1 Mantel 300 x 150',1),('1 Protector almohada',1)]
        for text,expected in cases:
            with self.subTest(text=text):self.assertEqual(detect_multiplier(text)[0],expected)
        for text in ('Mantel Rectangular 300 X 150','60 x 40 Toalla 80%','5 Kilos Retazos','Pack de 5 kilos retazos',
                     '10 Toallas y 2 Fundas'):
            with self.subTest(text=text):self.assertIsNone(detect_multiplier(text)[0])

    def test_compact_columns_and_multiple_products_keep_order_boundaries(self):
        orders=[Order(pack_id='2000018000000001',products=[Product('TMPN',1,'10 Toalla'),Product('TMPBL',2,'10 Toalla')]),
                Order(pack_id='2000018000000002',products=[Product('CTP',3,'5 Cobija 1.10 Kg')])]
        batch=self.batch(orders=orders)
        self.assertEqual(len(batch.orders),2)
        self.assertEqual([(p.sku,p.sold,p.total) for p in batch.items],[('TMPN',1,10),('TMPBL',2,20),('CTP',3,15)])

    def test_long_wrapped_sku_is_not_split_into_products(self):
        sku='SKU-MUY-LARGO-PARA-COMPROBAR-EL-SALTO-DE-LINEA-12345'
        b=self.batch([Product(sku,2,'10 Toalla')])
        self.assertEqual(len(b.items),1);self.assertEqual(b.items[0].sku,sku)

    def test_initial_catalog_corrections_and_default(self):
        for sku,area in [('MCC-25','PT'),('MCC100','ALMACEN'),('MCC200','ALMACEN'),('MLB170','ALMACEN'),
                         ('CMQSAC','ESHOP'),('TMB480','PT'),('NUEVO-SKU','PT')]:
            self.assertEqual(self.lib.area(sku),area)
        self.assertNotIn('MCC',self.lib.data['locations'])
        self.assertEqual(self.lib.area(' mcc100 '),'ALMACEN')

    def test_generate_totals_and_exact_areas_without_price_action(self):
        b=self.batch([Product('TMPN',1,'10 Toalla'),Product('TMPN',2,'15 Toalla'),
                      Product('CTP',3,'5 Cobija'),Product('RTZ5',1,'1 Pieza')])
        result=generate(b,self.root/'output',self.lib)
        self.assertEqual(b.totals()['PT']['TMPN'],40)
        pt=next(result.glob('PT_*.ahk')).read_text(encoding='utf-8-sig')
        warehouse=next(result.glob('ALMACEN_*.ahk')).read_text(encoding='utf-8-sig')
        self.assertEqual(pt.count('filas.Push'),1);self.assertIn('["TMPN", "40"]',pt)
        self.assertIn('["CTP", "15"]',warehouse)
        for data in (pt,warehouse):
            self.assertNotIn('F11',data);self.assertNotIn('RTZ5',data)
            self.assertIn('Send, {Down}',data);self.assertIn('F12::',data);self.assertIn('Pause::ExitApp',data)
        labels=(result/'Etiqueta_de_envio.txt').read_text(encoding='utf-8')
        for value in ('10/TMPN','30/TMPN','15/CTP','1/RTZ5'):self.assertIn(value,labels)
        parsed,_=read_control(result/'Control_resumido.pdf')
        self.assertEqual([p.quantity for o in parsed for p in o.products],[1,2,3,1])

    def test_only_nonempty_ahk_files_and_independent_sequence(self):
        b=self.batch();first=generate(b,self.root/'output',self.lib);second=generate(b,self.root/'output',self.lib)
        self.assertTrue((first/'PT_001.ahk').exists());self.assertTrue((second/'PT_002.ahk').exists())
        self.assertFalse(list(first.glob('ALMACEN_*.ahk')))
        b=self.batch([Product('RTZ5',1,'1 Pieza')]);folder=generate(b,self.root/'output',self.lib)
        self.assertFalse(list(folder.glob('*.ahk')));self.assertTrue((folder/'Etiqueta_de_envio.txt').exists())

    def test_multiplier_uses_complete_title_before_display_cut(self):
        title='Toalla Pullman '+('suave y absorbente '*5)+'Pack Con 10 Unidades'
        b=self.batch([Product('TMPN',2,title)])
        self.assertEqual(b.items[0].total,20)
        result=generate(b,self.root/'output',self.lib)
        parsed,_=read_control(result/'Control_resumido.pdf')
        self.assertEqual(parsed[0].products[0].description,title)
        import fitz
        with fitz.open(result/'Control_resumido.pdf') as doc:printed=' '.join(doc[0].get_text().split())
        self.assertIn(short_description(title),printed)
        self.assertLessEqual(len(short_description(title)),60)
        self.assertNotIn('Pack Con 10 Unidades',printed)
        self.assertIn('20/TMPN',(result/'Etiqueta_de_envio.txt').read_text(encoding='utf-8'))

    def test_pending_quantity_blocks_all_outputs_without_defaulting_to_one(self):
        b=self.batch([Product('RTZ5',1,'5 Kilos Retazos')])
        with self.assertRaises(ControlError):generate(b,self.root/'output',self.lib)
        self.assertFalse((self.root/'output').exists())

    def test_saved_rule_and_location_survive_restart_and_are_presentation_specific(self):
        self.lib.location('TMPN','ALMACEN');self.lib.set_rule('RTZ5','5 Kilos Retazos',5)
        again=Library(self.lib.path)
        self.assertEqual(again.area('TMPN'),'ALMACEN')
        b=self.batch([Product('RTZ5',1,'5 Kilos Retazos'),Product('RTZ5',1,'2 Kilos Retazos')])
        self.assertEqual(b.items[0].total,5);self.assertTrue(b.items[1].pending)

    def test_shipping_fields_survive_and_old_insertions_are_replaced_once(self):
        b=self.batch();first=generate(b,self.root/'first',self.lib)
        b.label_text=(first/'Etiqueta_de_envio.txt').read_text(encoding='utf-8')
        b.items[0].multiplier=20;second=generate(b,self.root/'second',self.lib)
        out=(second/'Etiqueta_de_envio.txt').read_text(encoding='utf-8')
        self.assertEqual(out.count('NUMERO_CONSECUTIVO'),1);self.assertEqual(out.count('DATOS_PACK'),1)
        self.assertIn('20/TMPN',out);self.assertNotIn('10/TMPN',out)
        for field in ('^BCN,160,N,N,N^FD>:48580000001^FS','^BQN,2,5^FDLA,{"id":"48580000001"}^FS'):
            self.assertIn(field,out)

    def test_wrong_or_missing_shipping_identity_never_uses_position(self):
        b=self.batch();b.label_text=label('2000018999999999')
        with self.assertRaises(ControlError):generate(b,self.root/'output',self.lib)
        self.assertFalse((self.root/'output').exists())

    def test_copy_captures_updated_library_and_uses_day_year_minutes(self):
        exe=self.root/'Berserker.exe';exe.write_bytes(b'MZ-test-executable')
        self.lib.location('NUEVO-SKU','ALMACEN');self.lib.set_rule('X','Presentacion',3)
        now=datetime(2026,12,10,15,22,59)
        output=export_copy(self.lib,exe,self.root/'copies',now)
        self.assertEqual(output.name,'Es-todo-poderOSO-A01-10-26-22.zip')
        with zipfile.ZipFile(output) as z:
            self.assertEqual(z.read('Berserker.exe'),exe.read_bytes())
            data=json.loads(z.read('biblioteca.json'))
            self.assertEqual(data['locations']['NUEVO-SKU'],'ALMACEN');self.assertTrue(data['rules'])
        second=export_copy(self.lib,exe,self.root/'copies',now)
        self.assertEqual(second.name,'Es-todo-poderOSO-A02-10-26-22.zip')
        self.assertTrue(output.exists())

    def test_eshop_pdf_groups_only_its_skus_with_multiplied_totals(self):
        import fitz
        b=self.batch([Product('RTZ5',2,'10 Piezas de retazos'),Product('RTZ5',3,'5 Piezas de retazos'),
                      Product('CMQSAC',1,'2 Protectores'),Product('CTP',2,'5 Cobija'),Product('TMPN',1,'10 Toalla')])
        folder=generate(b,self.root/'output',self.lib)
        pdfs=list(folder.glob('Eshop_*.pdf'));self.assertEqual(len(pdfs),1)
        with fitz.open(pdfs[0]) as pdf:text=''.join(p.get_text() for p in pdf)
        self.assertEqual(text.count('RTZ5'),1)
        for value in ('CMQSAC','35','2 × 10 = 20','3 × 5 = 15'):self.assertIn(value,text)
        self.assertNotIn('TMPN',text);self.assertNotIn('CTP',text)
        for ahk in folder.glob('*.ahk'):self.assertNotIn('RTZ5',ahk.read_text(encoding='utf-8-sig'))

    def test_eshop_pdf_is_absent_for_empty_area_and_sequences_preserve_previous_reports(self):
        b=self.batch();first=generate(b,self.root/'output',self.lib)
        self.assertFalse(list(first.glob('Eshop_*.pdf')))
        b=self.batch([Product('RTZ5',1,'1 Pieza Retazos')])
        second=generate(b,self.root/'output',self.lib);third=generate(b,self.root/'output',self.lib)
        self.assertTrue((second/'Eshop_001.pdf').exists());self.assertTrue((third/'Eshop_002.pdf').exists())
        self.assertFalse(list(second.glob('*.ahk')))

    def test_decimals_are_exact_and_survive_library_reload_and_portable_export(self):
        products=[Product('TMPN',1,'Toalla presentación A'),Product('TMPN',1,'Toalla presentación B'),
                  Product('CTP',3,'Cobija presentación'),Product('RTZ5',3,'Retazo presentación')]
        for p,value in zip(products,('0,1','0.2','1.25','0,1')):
            self.lib.set_rule(p.sku,p.description,value)
        self.lib=Library(self.lib.path)
        b=self.batch(products)
        folder=generate(b,self.root/'output',self.lib)
        self.assertEqual(b.totals()['PT']['TMPN'],Decimal('0.3'))
        pt=next(folder.glob('PT_*.ahk')).read_text(encoding='utf-8-sig')
        warehouse=next(folder.glob('ALMACEN_*.ahk')).read_text(encoding='utf-8-sig')
        self.assertIn('["TMPN", "0.3"]',pt);self.assertIn('["CTP", "3.75"]',warehouse)
        labels=(folder/'Etiqueta_de_envio.txt').read_text(encoding='utf-8')
        for value in ('0.1/TMPN','0.2/TMPN','3.75/CTP','0.3/RTZ5'):self.assertIn(value,labels)
        self.assertNotIn('00000000000000004',labels+pt+warehouse)
        parsed,_=read_control(folder/'Control_resumido.pdf')
        self.assertEqual([p.quantity for o in parsed for p in o.products],[1,1,3,3])
        import fitz
        with fitz.open(next(folder.glob('Eshop_*.pdf'))) as pdf:text=''.join(p.get_text() for p in pdf)
        self.assertIn('3 × 0,1 = 0,3',text)
        exe=self.root/'Berserker.exe';exe.write_bytes(b'MZ-test')
        copy=export_copy(self.lib,exe,self.root/'copies')
        with zipfile.ZipFile(copy) as z:
            portable=self.root/'portable.json';portable.write_bytes(z.read('biblioteca.json'))
        reloaded=Library(portable)
        self.assertEqual(parse_multiplier(reloaded.data['rules'][rule_key('TMPN','Toalla presentación A')]['multiplier']),Decimal('0.1'))

    def test_decimal_input_rejects_invalid_values_and_sales_remain_integer(self):
        for value in ('0','-1','NaN','Infinity','1,2.3','1e5',True):
            with self.subTest(value=value),self.assertRaises(ValueError):parse_multiplier(value)
        for value in ('0.25','0,25',Decimal('0.25')):self.assertEqual(parse_multiplier(value),Decimal('0.25'))
        self.assertEqual(quantity_text(Decimal('1E-7')),'0.0000001')
        self.assertEqual(quantity_text(Decimal('1000.2500'),grouped=True),'1.000,25')
        self.assertEqual(detect_multiplier('Pack de 2,5')[0],Decimal('2.5'))
        self.assertEqual(detect_multiplier('0.5 Piezas de prueba')[0],Decimal('0.5'))
        self.assertIsNone(detect_multiplier('2.5 Kilos Retazos')[0])
        b=self.batch();b.items[0].sold=Decimal('1.5')
        with self.assertRaisesRegex(ControlError,'unidades vendidas'):generate(b,self.root/'output',self.lib)
        self.assertFalse((self.root/'output').exists())

    def zip_batch(self,name='Etiqueta MercadoEnvios original.zip'):
        self.batch()
        source=self.root/name
        with zipfile.ZipFile(source,'w') as z:
            z.write(self.pdf,'control.pdf');z.write(self.txt,'guias.txt')
        return source,load_zip(source,self.lib)

    def test_zip_renames_only_after_success_preserves_bytes_and_never_repeats_prefix(self):
        source,b=self.zip_batch();original=source.read_bytes()
        self.assertTrue(source.exists())
        folder=generate(b,self.root/'output',self.lib)
        renamed=source.with_name('Surtido '+source.name)
        self.assertFalse(source.exists());self.assertEqual(renamed.read_bytes(),original)
        self.assertEqual(b.source_zip,renamed)
        again=generate(b,self.root/'output',self.lib)
        self.assertTrue(renamed.exists());self.assertNotEqual(folder,again)
        self.assertFalse(list(self.root.glob('Surtido Surtido*.zip')))
        self.assertIn(str(renamed),(folder/'Revision.txt').read_text(encoding='utf-8'))

    def test_failed_generation_keeps_zip_and_rename_conflicts_preserve_existing_file(self):
        source,b=self.zip_batch();b.label_text=label('2000018999999999')
        with self.assertRaises(ControlError):generate(b,self.root/'output',self.lib)
        self.assertTrue(source.exists());self.assertFalse((self.root/('Surtido '+source.name)).exists())
        b=load_zip(source,self.lib)
        conflict=source.with_name('Surtido '+source.name);conflict.write_bytes(b'no sobrescribir')
        generate(b,self.root/'output',self.lib)
        self.assertEqual(conflict.read_bytes(),b'no sobrescribir')
        self.assertEqual(b.source_zip.name,'Surtido '+source.stem+' (2).zip')

    def test_rename_failure_warns_but_keeps_generated_files_and_downloads_is_default(self):
        source,b=self.zip_batch();downloads=self.root/'Downloads'
        with patch('berserker.core.downloads_folder',return_value=downloads),patch('berserker.core.rename_processed_zip',side_effect=PermissionError('en uso')):
            folder=generate(b,None,self.lib)
        self.assertEqual(folder.parent,downloads)
        self.assertTrue((folder/'Control_resumido.pdf').is_file());self.assertTrue(source.exists())
        self.assertIn('no se pudo',b.source_warning)
        self.assertIn(b.source_warning,(folder/'Revision.txt').read_text(encoding='utf-8'))


if __name__=='__main__':unittest.main()
