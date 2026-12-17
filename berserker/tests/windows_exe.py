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
        assert 'Me hiciste terminar ... Bebe' in pt+warehouse and 'Proceso terminado' not in pt+warehouse
        assert 'BERSERKER_AREAS_BEGIN' in labels and '^GC' in labels
        assert (folder/'Control_resumido.pdf').exists()
        import fitz
        with fitz.open(folder/'Control_resumido.pdf') as document:
            assert 'Berserker_control_original.json' in document.embfile_names()
            assert document[0].get_images() and 'OSOSOS' in document[0].get_text()
        eshop=next(folder.glob('Eshop_*.pdf'))
        with fitz.open(eshop) as document:
            text=''.join(p.get_text() for p in document)
        assert 'RTZ5' in text and 'TMPN' not in text and 'CTP' not in text
        # El EXE real conserva decimales exactos y marca el ZIP solo al terminar.
        lib.set_rule('TMPN','Lanuevaperla 10 Toalla Pullman 60x40','0,1')
        lib.set_rule('RTZ5','1 Pieza Retazos','0.25')
        source=root/'Etiqueta MercadoEnvios prueba.zip'
        with zipfile.ZipFile(source,'w') as z:z.write(pdf,'control.pdf');z.write(txt,'guias.txt')
        original=source.read_bytes();zipout=root/'salida_zip'
        zipargs=[str(exe),'--sin-ventana','--zip',str(source),'--biblioteca',str(lib.path),'--salida',str(zipout)]
        assert subprocess.run(zipargs,timeout=90).returncode==0
        marked=source.with_name('Surtido '+source.name)
        assert not source.exists() and marked.read_bytes()==original
        zipfolder=next(p for p in zipout.iterdir() if p.is_dir())
        labels=(zipfolder/'Etiqueta_de_envio.txt').read_text(encoding='utf-8')
        assert '0.1/TMPN' in labels and '0.25/RTZ5' in labels
        assert '["TMPN", "0.1"]' in next(zipfolder.glob('PT_*.ahk')).read_text(encoding='utf-8-sig')
        with fitz.open(next(zipfolder.glob('Eshop_*.pdf'))) as document:text=''.join(p.get_text() for p in document)
        assert '0,25' in text
        # Temporales reales: sobreviven entre procesos y no duplican el mismo pedido.
        temporary_args=[str(exe),'--sin-ventana','--pdf',str(pdf),'--txt',str(txt),'--biblioteca',str(lib.path),'--guardar-temporal']
        assert subprocess.run(temporary_args,timeout=90).returncode==0
        assert subprocess.run(temporary_args,timeout=90).returncode==0
        render_pdf([Order(pack_id='2000018000000003',products=[Product('TMPN',3,'1 Pieza'),Product('CTP',2,'1 Pieza')])],pdf)
        txt.write_text(label('2000018000000003'),encoding='utf-8')
        assert subprocess.run(temporary_args,timeout=90).returncode==0
        from berserker.accumulator import Accumulator
        accumulated=Accumulator(lib.path.parent/'Solicitudes_temporales')
        assert len(accumulated.records)==3 and accumulated.request_count==2 and accumulated.totals()['PT']['TMPN']==__import__('decimal').Decimal('3.1')
        assert subprocess.run([str(exe),'--sin-ventana','--biblioteca',str(lib.path),'--reunir-temporales','--salida',str(root/'reunidos')],timeout=90).returncode==0
        combined=next((root/'reunidos').glob('Berserker_reunidos_*'))
        assert '["TMPN", "3.1"]' in next(combined.glob('PT_*.ahk')).read_text(encoding='utf-8-sig')
        assert len(list(combined.glob('*.ahk')))==2
        # Cantidad incierta: debe registrar error y no publicar un conjunto.
        render_pdf([Order(pack_id='2000018000000001',products=[Product('RTZ5',1,'5 Kilos Retazos')])],pdf)
        txt.write_text(label('2000018000000001'),encoding='utf-8')
        bad=root/'pendientes';args[-1]=str(bad)
        failed=subprocess.run(args,timeout=90)
        assert failed.returncode==1 and list(bad.glob('Error_Berserker*.txt')) and not list(bad.glob('**/*.pdf'))
        with zipfile.ZipFile(source,'w') as z:z.write(pdf,'control.pdf');z.write(txt,'guias.txt')
        assert subprocess.run(zipargs,timeout=90).returncode==1 and source.exists()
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
