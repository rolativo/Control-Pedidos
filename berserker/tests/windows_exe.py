"""Prueba del EXE real, sus áreas, revisión y exportación portable."""
from pathlib import Path
import json,subprocess,sys,tempfile,zipfile
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from control import Order,Product,render_pdf
from berserker.core import Library
from berserker.tests.test_core import label


def main():
    exe=Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory() as d:
        root=Path(d);pdf=root/'control.pdf';txt=root/'guias.txt';lib=Library(root/'biblioteca.json')
        render_pdf([Order(pack_id='2000018000000001',products=[Product('TMPN',1,'Lanuevaperla 10 Toalla Pullman 60x40'),
                    Product('CTP',2,'5 Cobija Tilma 1.10 Kg'),Product('RTZ5',1,'1 Pieza Retazos')]),
                    Order(shipping_id='48580000002',products=[Product('TMFRO',2,'15 Toalla Facial 30x30')])],pdf)
        txt.write_text(label('2000018000000001')+label('48580000002','Envío'),encoding='utf-8')
        output=root/'salida'
        args=[str(exe),'--sin-ventana','--pdf',str(pdf),'--txt',str(txt),'--biblioteca',str(lib.path),'--salida',str(output)]
        result=subprocess.run(args,timeout=90)
        assert result.returncode==0,'El ejecutable no pudo generar.'
        folder=next(p for p in output.iterdir() if p.is_dir())
        labels=(folder/'Etiqueta_de_envio.txt').read_text(encoding='utf-8')
        assert all(value in labels for value in ('10/TMPN','10/CTP','1/RTZ5','30/TMFRO','NUMERO_CONSECUTIVO 02'))
        pt=next(folder.glob('PT_*.ahk')).read_text(encoding='utf-8-sig');warehouse=next(folder.glob('ALMACEN_*.ahk')).read_text(encoding='utf-8-sig')
        assert 'F11' not in pt+warehouse and 'RTZ5' not in pt+warehouse
        assert '["TMPN", "10"]' in pt and '["TMFRO", "30"]' in pt and '["CTP", "10"]' in warehouse
        assert (folder/'Control_resumido.pdf').exists()
        import fitz
        eshop=next(folder.glob('Eshop_*.pdf'))
        with fitz.open(eshop) as document:
            text=''.join(p.get_text() for p in document)
        assert 'RTZ5' in text and 'TMPN' not in text and 'CTP' not in text
        # Cantidad incierta: debe registrar error y no publicar un conjunto.
        render_pdf([Order(pack_id='2000018000000001',products=[Product('RTZ5',1,'5 Kilos Retazos')])],pdf)
        bad=root/'pendientes';args[-1]=str(bad)
        failed=subprocess.run(args,timeout=90)
        assert failed.returncode==1 and list(bad.glob('Error_Berserker*.txt')) and not list(bad.glob('**/*.pdf'))
        # Una copia de verdad contiene el EXE y la biblioteca actualizada.
        lib.location('PERSONALIZADO','ALMACEN')
        copy_result=subprocess.run([str(exe),'--sin-ventana','--biblioteca',str(lib.path),'--exportar-copia','--salida',str(root/'copias')],timeout=120)
        assert copy_result.returncode==0
        zipped=next((root/'copias').glob('Es-todo-poderOSO-A01-*.zip'))
        with zipfile.ZipFile(zipped) as z:
            data=json.loads(z.read('biblioteca.json'));assert data['locations']['PERSONALIZADO']=='ALMACEN'
            assert z.getinfo('Berserker.exe').file_size==exe.stat().st_size
        print('EXE verificado: control, guías, dos AHK, pendientes y copia actualizada.')


if __name__=='__main__':main()
