import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from control import ControlError
from berserker.core import Library,rule_key,parse_multiplier


class RulesTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve();self.library=Library(self.root/'biblioteca.json')

    def test_export_and_import_preserve_decimal_sku_corrections_locations_and_other_current_rules(self):
        self.library.location('CORREGIDO','ALMACEN')
        self.library.set_rule('ORIGINAL','Presentación original','0,25','CORREGIDO')
        exported=self.library.export_rules(self.root/'Reglas_Berserker.json')
        self.assertEqual(json.loads(exported.read_text(encoding='utf-8')),self.library.data)
        destination=Library(self.root/'otro'/'biblioteca.json')
        destination.set_rule('OTRO','Regla que no se debe perder',10)
        result=destination.import_rules(exported)
        self.assertEqual(result['rules'],2)
        again=Library(destination.path)
        self.assertEqual(again.area('CORREGIDO'),'ALMACEN')
        rule=again.data['rules'][rule_key('ORIGINAL','Presentación original')]
        self.assertEqual(rule['corrected_sku'],'CORREGIDO');self.assertEqual(parse_multiplier(rule['multiplier']),parse_multiplier('0.25'))
        self.assertIn(rule_key('OTRO','Regla que no se debe perder'),again.data['rules'])

    def test_import_updates_matching_rule_and_keeps_a_recoverable_previous_backup(self):
        self.library.set_rule('TMPN','Presentación',10)
        incoming=Library(self.root/'entrada'/'biblioteca.json');incoming.set_rule('TMPN','Presentación','0.5')
        self.library.import_rules(incoming.path)
        self.assertEqual(self.library.data['rules'][rule_key('TMPN','Presentación')]['multiplier'],'0.5')
        backups=list((self.root/'Respaldos_reglas').glob('*.json'));self.assertTrue(backups)
        self.assertTrue(any(json.loads(path.read_text(encoding='utf-8'))['rules'].get(rule_key('TMPN','Presentación'),{}).get('multiplier')==10 for path in backups))

    def test_invalid_or_missing_import_does_not_change_the_current_library(self):
        self.library.set_rule('TMPN','Presentación',10);before=self.library.path.read_bytes()
        bad=self.root/'incorrecto.json';bad.write_text('{"rules": "no"}',encoding='utf-8')
        for path in (bad,self.root/'no-existe.json'):
            with self.assertRaises(ControlError):self.library.import_rules(path)
            self.assertEqual(self.library.path.read_bytes(),before)

    def test_failed_import_publication_preserves_disk_and_memory(self):
        self.library.set_rule('TMPN','Presentación',10)
        incoming=Library(self.root/'entrada'/'biblioteca.json');incoming.set_rule('NUEVO','Otra presentación',5)
        before=self.library.path.read_bytes();data=json.loads(json.dumps(self.library.data))
        with patch('berserker.core.os.replace',side_effect=PermissionError('en uso')):
            with self.assertRaises(PermissionError):self.library.import_rules(incoming.path)
        self.assertEqual(self.library.path.read_bytes(),before);self.assertEqual(self.library.data,data)


if __name__=='__main__':unittest.main()
