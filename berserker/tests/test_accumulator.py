from decimal import Decimal
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from control import ControlError,Order,Product,render_pdf
from berserker.core import Library,load_batch,correct_item,read_control,generate
from berserker.accumulator import Accumulator
from berserker.tests.test_core import label


class AccumulatorTests(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory();self.addCleanup(temporary.cleanup)
        self.root=Path(temporary.name).resolve();self.library=Library(self.root/'biblioteca.json')
        self.accumulator=Accumulator(self.root/'temporales')

    def batch(self,identifier,products):
        pdf=self.root/'control.pdf';txt=self.root/'guias.txt'
        render_pdf([Order(pack_id=identifier,products=products)],pdf)
        txt.write_text(label(identifier),encoding='utf-8')
        return load_batch(pdf,txt,self.library,identifier)

    def test_two_requests_merge_exact_totals_with_single_extra_script_per_area(self):
        first=self.batch('2000018000000001',[Product('TMPN',1,'10 Toalla'),Product('CTP',2,'5 Cobija'),Product('RTZ5',1,'1 Pieza')])
        second=self.batch('2000018000000002',[Product('TMPN',2,'15 Toalla'),Product('CTP',1,'2.5 Piezas'),Product('RTZ5',2,'1 Pieza')])
        self.accumulator.add(first);self.accumulator.add(second)
        reloaded=self.accumulator
        self.assertEqual(reloaded.totals()['PT'],{'TMPN':Decimal(40)})
        self.assertEqual(reloaded.totals()['ALMACEN']['CTP'],Decimal('12.5'))
        self.assertFalse(self.accumulator.folder.exists())
        output=reloaded.export(self.root/'salida')
        pt=next(output.glob('PT_*.ahk')).read_text(encoding='utf-8-sig')
        warehouse=next(output.glob('ALMACEN_*.ahk')).read_text(encoding='utf-8-sig')
        self.assertNotIn('F11',pt+warehouse);self.assertNotIn('RTZ5',pt+warehouse)
        self.assertIn('["TMPN", "40"]',pt);self.assertEqual(pt.count('filas.Push'),1)
        self.assertIn('["CTP", "12.5"]',warehouse);self.assertEqual(warehouse.count('filas.Push'),1)
        self.assertTrue(next(output.glob('Eshop_*.pdf')).is_file())
        self.assertEqual(len(reloaded.records),2)
        again=reloaded.export(self.root/'salida');self.assertNotEqual(output,again)

    def test_duplicate_order_updates_instead_of_adding_and_can_be_removed_or_restored(self):
        first=self.batch('2000018000000001',[Product('TMPN',1,'10 Toalla')])
        self.assertEqual(self.accumulator.add(first)['added'],1)
        self.assertEqual(self.accumulator.add(first)['unchanged'],1)
        first.items[0].multiplier=Decimal('0.25')
        self.assertEqual(self.accumulator.add(first)['updated'],1)
        self.assertEqual(self.accumulator.totals()['PT']['TMPN'],Decimal('0.25'))
        key=self.accumulator.records[0]['key'];self.accumulator.remove([key])
        self.assertFalse(self.accumulator.records)
        self.assertFalse(self.accumulator.folder.exists())
        self.accumulator.restore_previous()
        self.assertEqual(self.accumulator.totals()['PT']['TMPN'],Decimal('0.25'))

    def test_pending_product_or_bad_labels_keeps_current_session_unchanged(self):
        first=self.batch('2000018000000001',[Product('TMPN',1,'10 Toalla')]);self.accumulator.add(first)
        second=self.batch('2000018000000002',[Product('TMPN',1,'10 Toalla')])
        text=second.label_text;second.label_text=label('2000018999999999')
        with self.assertRaises(ControlError):self.accumulator.add(second)
        self.assertEqual(len(self.accumulator.records),1)
        second.label_text=text
        second.items[0].multiplier=None
        with self.assertRaises(ControlError):self.accumulator.add(second)
        self.assertEqual(len(self.accumulator.records),1)

    def test_sku_correction_is_remembered_and_applied_to_all_outputs_and_accumulation(self):
        batch=self.batch('2000018000000001',[Product('TMPN',1,'10 Toalla')])
        correct_item(batch,0,' corregido-25 ',1,'0,5','ALMACEN',self.library)
        self.assertEqual(batch.items[0].sku,'CORREGIDO-25')
        self.library=Library(self.library.path)
        reloaded=self.batch('2000018000000001',[Product('TMPN',1,'10 Toalla')])
        self.assertEqual(reloaded.items[0].sku,'CORREGIDO-25');self.assertEqual(reloaded.items[0].area,'ALMACEN')
        folder=generate(reloaded,self.root/'salida',self.library)
        self.assertIn('0.5/CORREGIDO-25',(folder/'Etiqueta_de_envio.txt').read_text(encoding='utf-8'))
        orders,_=read_control(folder/'Control_resumido.pdf');self.assertEqual(orders[0].products[0].sku,'TMPN')
        self.accumulator.add(reloaded)
        self.assertEqual(self.accumulator.totals()['ALMACEN'],{'CORREGIDO-25':Decimal('0.5')})

    def test_close_forgets_temporaries_but_preserves_individual_outputs_merged_outputs_and_rules(self):
        self.library.set_rule('TMPN','10 Toalla',10)
        batch=self.batch('2000018000000001',[Product('TMPN',1,'10 Toalla')])
        individual=generate(batch,self.root/'salida',self.library)
        self.accumulator.add(batch);merged=self.accumulator.export(self.root/'salida')
        before={path:path.read_bytes() for folder in (individual,merged) for path in folder.iterdir() if path.is_file()}
        library_before=self.library.path.read_bytes()
        self.accumulator.close()
        self.assertEqual(self.accumulator.request_count,0)
        self.assertEqual(Accumulator(self.accumulator.folder).request_count,0)
        self.assertEqual(self.library.path.read_bytes(),library_before)
        for path,data in before.items():self.assertEqual(path.read_bytes(),data)
        with self.assertRaises(ControlError):self.accumulator.restore_previous()

    def test_clear_is_immediate_and_next_request_does_not_include_previous_quantities(self):
        first=self.batch('2000018000000001',[Product('TMPN',1,'10 Toalla')])
        second=self.batch('2000018000000002',[Product('TMPN',2,'15 Toalla')])
        self.accumulator.add(first);self.accumulator.add(second)
        self.assertEqual(self.accumulator.totals()['PT']['TMPN'],40)
        self.accumulator.clear();self.assertEqual(self.accumulator.request_count,0)
        with self.assertRaises(ControlError):self.accumulator.restore_previous()
        self.accumulator.add(second)
        self.assertEqual(self.accumulator.request_count,1);self.assertEqual(self.accumulator.totals()['PT']['TMPN'],30)

    def test_counter_counts_files_with_many_orders_and_outputs_sum_only_skus_per_area(self):
        def many(first,count,source,sold,multiplier):
            orders=[Order(pack_id=str(first+i),products=[Product('TMPN',sold,f'{multiplier} Toalla')]) for i in range(count)]
            orders[0].products.extend([Product('CTP',2,'1.25 Piezas'),Product('RTZ5',1,'2 Piezas')])
            pdf=self.root/'entrada.pdf';txt=self.root/'guias.txt'
            render_pdf(orders,pdf);txt.write_text(''.join(label(o.pack_id) for o in orders),encoding='utf-8')
            return load_batch(pdf,txt,self.library,source)
        # El mismo nombre de archivo no debe colapsar dos capturas distintas.
        first=many(2000018000000001,12,'Etiqueta',1,10)
        second=many(2000018000000101,8,'Etiqueta',2,5)
        self.assertEqual(self.accumulator.add(first)['requests'],1)
        self.assertEqual(len(self.accumulator.requests()),1);self.assertEqual(self.accumulator.requests()[0]['orders'],12)
        self.assertEqual(self.accumulator.add(second)['requests'],2)
        self.assertEqual(self.accumulator.add(first)['requests'],2)
        self.assertEqual(len(self.accumulator.records),20)
        reloaded=self.accumulator;self.assertEqual(reloaded.request_count,2)
        self.assertEqual(reloaded.totals()['PT']['TMPN'],200)
        self.assertEqual(reloaded.totals()['ALMACEN']['CTP'],5)
        self.assertEqual(reloaded.totals()['ESHOP']['RTZ5'],4)
        out=reloaded.export(self.root/'salida')
        for pattern,expected in [('PT_*.ahk','["TMPN", "200"]'),('ALMACEN_*.ahk','["CTP", "5"]')]:
            script=next(out.glob(pattern)).read_text(encoding='utf-8-sig')
            self.assertEqual(script.count('filas.Push'),1);self.assertIn(expected,script)
        reloaded.remove_requests([reloaded.requests()[0]['key']]);self.assertEqual(reloaded.request_count,1)
        self.assertEqual(len(reloaded.records),8)
        reloaded.restore_previous();self.assertEqual(reloaded.request_count,2)

    def test_previous_version_disk_cache_is_deleted_and_never_loaded_again(self):
        folder=self.accumulator.folder;folder.mkdir()
        snapshot=folder/('lote_'+'a'*32);snapshot.mkdir()
        (snapshot/'estado.json').write_text('estado antiguo',encoding='utf-8')
        (snapshot/'PT_temporal.ahk').write_text('archivo antiguo',encoding='utf-8')
        (folder/'actual.json').write_text('incluso si la caché está dañada',encoding='utf-8')
        restarted=Accumulator(folder)
        self.assertEqual(restarted.request_count,0);self.assertFalse(folder.exists())


if __name__=='__main__':unittest.main()
