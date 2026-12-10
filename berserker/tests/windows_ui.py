"""Prueba de ventana real, corrección, biblioteca y generación sin enviar teclas."""
from pathlib import Path
import sys,tempfile,time,tkinter as tk,zipfile
from decimal import Decimal
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from PIL import ImageGrab
from control import Order,Product,render_pdf
from berserker.core import Library,load_batch,downloads_folder,parse_multiplier,rule_key
from berserker.ui import App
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
    try:
        app.batch=load_batch(pdf,txt,lib);app.pdf=pdf;app.txt=txt;app.pdf_name.set(pdf.name);app.txt_name.set(txt.name);app.refresh();root.update()
        assert len(app.tree.get_children())==3
        assert sum(p.pending for p in app.batch.items)==1
        app.show_page('library');app.location_sku.set('TMPN');app.location_area.set('ALMACEN');app.save_location()
        assert Library(lib.path).area('TMPN')=='ALMACEN'
        app.location_area.set('PT');app.save_location();app.show_page('process')
        app.tree.selection_set('2');app.edit_selected();root.update()
        dialogs=[w for w in root.winfo_children() if isinstance(w,tk.Toplevel)]
        assert len(dialogs)==1
        dialog=dialogs[0];entries=[w for w in descendants(dialog) if w.winfo_class()=='TEntry']
        assert len(entries)==3
        entries[2].insert(0,'0,25')
        save=next(w for w in descendants(dialog) if w.winfo_class()=='Button' and w.cget('text')=='GUARDAR CORRECCIÓN')
        save.invoke();root.update()
        assert not any(p.pending for p in app.batch.items)
        assert Library(lib.path).data['rules']
        assert app.batch.items[2].total==Decimal('0.25')
        assert parse_multiplier(Library(lib.path).data['rules'][rule_key('MT145X300LG-18','Mantel Rectangular 300 X 150')]['multiplier'])==Decimal('0.25')
        with patch('berserker.ui.filedialog.askdirectory',return_value=str(folder/'salida')) as chooser,patch('berserker.ui.open_path'):
            app.generate();deadline=time.monotonic()+15
            while app.busy and time.monotonic()<deadline:root.update();time.sleep(.01)
            assert not app.busy and app.result and (app.result/'Control_resumido.pdf').exists()
            assert len(list(app.result.glob('*.ahk')))==2
            assert chooser.call_args.kwargs['initialdir']==str(downloads_folder())
            assert '0.25/MT145X300LG-18' in (app.result/'Etiqueta_de_envio.txt').read_text(encoding='utf-8')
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
        for page in ('library','copies','process'):
            app.show_page(page);root.update();assert app.pages[page].winfo_ismapped()
        root.maxsize(2560,1600)
        for width,height in ((1280,860),(1100,760),(984,668)):
            root.geometry(f'{width}x{height}');root.update()
            print('Geometry',width,height,'button',app.generate_button.winfo_ismapped(),app.generate_button.winfo_y(),'tree',app.tree.winfo_height())
            assert app.generate_button.winfo_ismapped()
            assert app.generate_button.winfo_rooty()+app.generate_button.winfo_height()<=root.winfo_rooty()+root.winfo_height()
            assert app.tree.winfo_height()>60
        root.geometry('984x668+20+10');root.update()
        bounds=(root.winfo_rootx(),root.winfo_rooty(),root.winfo_rootx()+root.winfo_width(),root.winfo_rooty()+root.winfo_height())
        ImageGrab.grab(window=root.winfo_id()).save('Berserker_interfaz.png')
        print('Interfaz real: navegación, revisión, persistencia y generación correctas.')
    finally:
        try:
            root.update()
            bounds=(root.winfo_rootx(),root.winfo_rooty(),root.winfo_rootx()+root.winfo_width(),root.winfo_rooty()+root.winfo_height())
            ImageGrab.grab(window=root.winfo_id()).save('Berserker_interfaz.png')
        finally:root.destroy()
