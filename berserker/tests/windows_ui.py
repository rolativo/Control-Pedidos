"""Prueba de ventana real, corrección, biblioteca y generación sin enviar teclas."""
from pathlib import Path
import sys,tempfile,time,tkinter as tk,zipfile
from decimal import Decimal
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from PIL import ImageGrab
from control import Order,Product,render_pdf
from berserker.core import Library,load_batch,downloads_folder,parse_multiplier,rule_key
from berserker.ui import App,sort_table
from berserker.accumulator import Accumulator
from berserker.tests.test_core import label


def descendants(widget):
    result=[]
    for child in widget.winfo_children():result.append(child);result.extend(descendants(child))
    return result


with tempfile.TemporaryDirectory() as d:
    folder=Path(d).resolve();lib=Library(folder/'library.json');pdf=folder/'control.pdf';txt=folder/'guias.txt'
    render_pdf([Order(pack_id='2000018000000001',products=[Product('TMPN',1,'Lanuevaperla 10 Toalla Pullman 60x40'),
                Product('CTP',2,'5 Cobija Tilma 1.10 Kg'),Product('MT145X300LG-18',1,'Mantel Rectangular 300 X 150')])],pdf)
    txt.write_text(label('2000018000000001'),encoding='utf-8')
    root=tk.Tk();app=App(root,lib)
    captured=False
    try:
        app.batch=load_batch(pdf,txt,lib,'Solicitud_01');app.pdf=pdf;app.txt=txt;app.pdf_name.set(pdf.name);app.txt_name.set(txt.name);app.refresh();root.update()
        assert len(app.tree.get_children())==3
        assert app.pending_filter.cget('text')=='Por confirmar'
        assert sum(p.pending for p in app.batch.items)==1
        assert '20' in app.total_text.get() and '1 pendientes' in app.total_text.get()
        sort_table(app.tree,'sku')
        skus=[app.tree.set(row,'sku') for row in app.tree.get_children()]
        assert skus==sorted(skus)
        sort_table(app.tree,'sold')
        quantities=[Decimal(app.tree.set(row,'sold')) for row in app.tree.get_children()]
        assert quantities==sorted(quantities)
        app.show_page('library');app.location_sku.set('TMPN');app.location_area.set('ALMACEN');app.save_location()
        assert Library(lib.path).area('TMPN')=='ALMACEN'
        app.location_area.set('PT');app.save_location();app.show_page('process')
        app.tree.selection_set('2');app.edit_selected();root.update()
        dialogs=[w for w in root.winfo_children() if isinstance(w,tk.Toplevel)]
        assert len(dialogs)==1
        dialog=dialogs[0];entries=[w for w in descendants(dialog) if w.winfo_class()=='TEntry']
        assert len(entries)==3
        assert str(entries[0].cget('state'))=='normal'
        entries[0].delete(0,'end');entries[0].insert(0,'PRUEBA-25')
        entries[2].insert(0,'0,25')
        save=next(w for w in descendants(dialog) if w.winfo_class()=='Button' and w.cget('text')=='GUARDAR CORRECCIÓN')
        save.invoke();root.update()
        assert not any(p.pending for p in app.batch.items)
        assert Library(lib.path).data['rules']
        assert app.batch.items[2].total==Decimal('0.25')
        assert app.batch.items[2].sku=='PRUEBA-25'
        assert '20,25' in app.total_text.get()
        assert parse_multiplier(Library(lib.path).data['rules'][rule_key('MT145X300LG-18','Mantel Rectangular 300 X 150')]['multiplier'])==Decimal('0.25')
        app.show_page('library');root.update()
        assert 'guardadas: 1' in app.library_summary.get()
        for title in ('EXPORTAR REGLAS','IMPORTAR REGLAS','CARPETA DE REGLAS'):
            button=next(w for w in descendants(app.pages['library']) if w.winfo_class()=='Button' and w.cget('text')==title)
            assert button.winfo_ismapped() and button.winfo_rootx()+button.winfo_width()<=root.winfo_rootx()+root.winfo_width()
        backup=folder/'Reglas_exportadas.json'
        with patch('berserker.ui.filedialog.asksaveasfilename',return_value=str(backup)),patch('berserker.ui.messagebox.showinfo'):
            app.export_rules();deadline=time.monotonic()+15
            while app.busy and time.monotonic()<deadline:root.update();time.sleep(.01)
            assert backup.is_file() and Library(backup).data['rules']==lib.data['rules']
        imported=Library(folder/'otras_reglas.json');imported.set_rule('NUEVO','Presentación nueva','1.25')
        with patch('berserker.ui.filedialog.askopenfilename',return_value=str(imported.path)),patch('berserker.ui.messagebox.showinfo'):
            app.import_rules();deadline=time.monotonic()+15
            while app.busy and time.monotonic()<deadline:root.update();time.sleep(.01)
            assert 'guardadas: 2' in app.library_summary.get()
            assert len(lib.data['rules'])==2
            assert list((lib.path.parent/'Respaldos_reglas').glob('*.json'))
        app.show_page('process')
        with patch('berserker.ui.filedialog.askdirectory',return_value=str(folder/'salida')) as chooser,patch('berserker.ui.open_path'):
            app.generate();deadline=time.monotonic()+15
            while app.busy and time.monotonic()<deadline:root.update();time.sleep(.01)
            assert not app.busy and app.result and (app.result/'Control_resumido.pdf').exists()
            assert len(list(app.result.glob('*.ahk')))==2
            assert chooser.call_args.kwargs['initialdir']==str(downloads_folder())
            assert '0.25/PRUEBA-25' in (app.result/'Etiqueta_de_envio.txt').read_text(encoding='utf-8')
        app.show_totals();root.update()
        totals_dialog=next(w for w in root.winfo_children() if isinstance(w,tk.Toplevel))
        totals_tree=next(w for w in descendants(totals_dialog) if w.winfo_class()=='Treeview')
        sort_table(totals_tree,'quantity');sort_table(totals_tree,'quantity')
        assert totals_tree.get_children()[-1]=='total' and totals_tree.set('total','quantity')=='20.25'
        totals_dialog.destroy()
        app.add_current();deadline=time.monotonic()+15
        while app.busy and time.monotonic()<deadline:root.update();time.sleep(.01)
        assert not app.busy and len(app.accumulator.records)==1
        assert app.pages['process'].winfo_ismapped()
        assert app.session_count.get()=='Solicitudes guardadas: 1' and app.group_summary.get()=='Solicitudes guardadas: 1'
        assert len(app.group_tree.get_children())==1
        app.show_page('process')
        source=folder/'Etiqueta Original.zip'
        with zipfile.ZipFile(source,'w') as archive:
            archive.write(pdf,'control.pdf');archive.write(txt,'guias.txt')
        with patch('berserker.ui.filedialog.askopenfilename',return_value=str(source)):
            app.choose('zip');deadline=time.monotonic()+15
            while app.busy and time.monotonic()<deadline:root.update();time.sleep(.01)
            assert not app.busy and app.batch.source_zip==source
        with patch('berserker.ui.filedialog.askdirectory',return_value=str(folder/'salida')),patch('berserker.ui.open_path'):
            for attempt in range(2):
                app.generate();deadline=time.monotonic()+15
                while app.busy and time.monotonic()<deadline:root.update();time.sleep(.01)
                assert not app.busy and app.zip.name=='Surtido Etiqueta Original.zip' and app.zip.is_file()
                assert app.batch.source_zip==app.zip and not source.exists()
        app.add_current();deadline=time.monotonic()+15
        while app.busy and time.monotonic()<deadline:root.update();time.sleep(.01)
        assert len(app.accumulator.records)==1
        render_pdf([Order(pack_id='2000018000000002',products=[Product('TMPN',2,'15 Toalla'),Product('CTP',1,'2.5 Piezas')])],pdf)
        txt.write_text(label('2000018000000002'),encoding='utf-8')
        app.batch=load_batch(pdf,txt,lib,'Solicitud_02');app.zip=None;app.pdf_name.set('Solicitud_02.pdf');app.txt_name.set('Guías de Solicitud_02');app.show_page('process');app.refresh();app.add_current();deadline=time.monotonic()+15
        while app.busy and time.monotonic()<deadline:root.update();time.sleep(.01)
        assert len(app.accumulator.records)==2
        assert Accumulator(app.accumulator.folder).request_count==0
        assert app.accumulator.request_count==2 and app.group_summary.get()=='Solicitudes guardadas: 2'
        assert len(app.group_tree.get_children())==2 and 'identity' not in app.group_tree.cget('columns')
        assert app.process_export_button.cget('text')=='ARROJAR SOLICITUDES'
        assert app.accumulator.totals()['PT']['TMPN']==40
        with patch('berserker.ui.filedialog.askdirectory',return_value=str(folder/'salida')),patch('berserker.ui.open_path'):
            app.generate();deadline=time.monotonic()+15
            while app.busy and time.monotonic()<deadline:root.update();time.sleep(.01)
            assert not app.busy and (app.result/'Control_resumido.pdf').exists()
            assert app.accumulator.request_count==2
        with patch('berserker.ui.filedialog.askdirectory',return_value=str(folder/'reunidos')),patch('berserker.ui.open_path'):
            app.export_group();deadline=time.monotonic()+15
            while app.busy and time.monotonic()<deadline:root.update();time.sleep(.01)
            assert not app.busy and len(list(app.result.glob('*.ahk')))==2
            assert '["TMPN", "40"]' in next(app.result.glob('PT_*.ahk')).read_text(encoding='utf-8-sig')
        app.show_page('group');root.update()
        ImageGrab.grab(window=root.winfo_id()).save('Berserker_agrupacion.png')
        for page in ('group','library','copies','process'):
            app.show_page(page);root.update();assert app.pages[page].winfo_ismapped()
        root.maxsize(2560,1600)
        for width,height in ((1280,860),(1100,760),(984,668)):
            root.geometry(f'{width}x{height}');root.update()
            print('Geometry',width,height,'button',app.generate_button.winfo_ismapped(),app.generate_button.winfo_y(),'tree',app.tree.winfo_height())
            assert app.generate_button.winfo_ismapped()
            assert app.generate_button.winfo_rooty()+app.generate_button.winfo_height()<=root.winfo_rooty()+root.winfo_height()
            assert app.tree.winfo_height()>60
            assert app.group_add_button.winfo_ismapped()
            assert app.group_add_button.winfo_rootx()+app.group_add_button.winfo_width()<=root.winfo_rootx()+root.winfo_width()
            assert app.session_count_label.winfo_ismapped()
            assert app.session_count_label.winfo_rootx()>=app.group_add_button.winfo_rootx()+app.group_add_button.winfo_width()
            assert abs(app.session_count_label.winfo_rooty()+app.session_count_label.winfo_height()/2-app.group_add_button.winfo_rooty()-app.group_add_button.winfo_height()/2)<9
            assert app.clear_button.winfo_ismapped()
            assert app.session_count_label.winfo_rootx()+app.session_count_label.winfo_width()<=app.clear_button.winfo_rootx()
            assert app.process_export_button.winfo_ismapped()
            assert app.process_export_button.winfo_rootx()+app.process_export_button.winfo_width()<=root.winfo_rootx()+root.winfo_width()
        root.geometry('984x668+20+10');root.update()
        bounds=(root.winfo_rootx(),root.winfo_rooty(),root.winfo_rootx()+root.winfo_width(),root.winfo_rooty()+root.winfo_height())
        ImageGrab.grab(window=root.winfo_id()).save('Berserker_interfaz.png')
        captured=True
        outputs={p:p.read_bytes() for location in (folder/'salida',folder/'reunidos') for p in location.rglob('*') if p.is_file()}
        rules_before=lib.path.read_bytes()
        app.clear_button.invoke();root.update()
        assert app.session_count.get()=='Solicitudes guardadas: 0' and not app.accumulator.records
        assert not app.group_tree.get_children()
        for path,data in outputs.items():assert path.read_bytes()==data
        assert lib.path.read_bytes()==rules_before
        app.add_current();deadline=time.monotonic()+15
        while app.busy and time.monotonic()<deadline:root.update();time.sleep(.01)
        assert app.accumulator.request_count==1 and app.accumulator.totals()['PT']['TMPN']==30
        old_app=app;app.close()
        assert old_app.accumulator.request_count==0
        root=tk.Tk();app=App(root,Library(lib.path));root.update()
        assert app.session_count.get()=='Solicitudes guardadas: 0' and not app.accumulator.records
        assert len(app.library.data['rules'])==2
        app.batch=load_batch(pdf,txt,app.library,'Solicitud_nueva');app.refresh();app.add_current();deadline=time.monotonic()+15
        while app.busy and time.monotonic()<deadline:root.update();time.sleep(.01)
        assert app.accumulator.request_count==1 and app.accumulator.totals()['PT']['TMPN']==30
        for path,data in outputs.items():assert path.read_bytes()==data
        print('Interfaz real: contador al lado de Guardar, borrado, cierre/reapertura sin arrastre y salidas individuales/adicionales correctas.')
    finally:
        try:
            if root.winfo_exists():
                if not captured:
                    root.update();ImageGrab.grab(window=root.winfo_id()).save('Berserker_interfaz.png')
                app.close()
        except tk.TclError:pass
