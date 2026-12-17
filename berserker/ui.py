"""Interfaz de escritorio de Berserker, en español."""
from pathlib import Path
import copy
import os
import queue
import subprocess
import sys
import threading
from decimal import Decimal,InvalidOperation
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from PIL import Image,ImageTk
from berserker import VERSION
from berserker.core import Library,AREAS,asset,load_batch,load_zip,generate,export_copy,rule_key,detect_multiplier,parse_multiplier,quantity_text,downloads_folder,correct_item
from berserker.accumulator import Accumulator
from control import ControlError,Order,order_identity

PAPER='#f7f6f0'; INK='#151515'; WHITE='#ffffff'; MUTED='#66655f'; GRAY='#e9e8e2'


def open_path(path):
    if sys.platform=='win32':os.startfile(str(path))
    elif sys.platform=='darwin':subprocess.Popen(['open',str(path)])
    else:subprocess.Popen(['xdg-open',str(path)])


def sortable(tree,headings,numeric=()):
    tree.sort_column=None;tree.sort_descending=False;tree.sort_headings=dict(headings);tree.sort_numeric=set(numeric)
    for key,title in headings:
        tree.heading(key,text=title+' ↕',command=lambda k=key:sort_table(tree,k))


def sort_table(tree,column=None,repeat=False):
    column=column or tree.sort_column
    if not column:return
    descending=tree.sort_descending if repeat else (not tree.sort_descending if tree.sort_column==column else False)
    rows=[];missing=[];pinned=[]
    for row in tree.get_children():
        if 'total' in tree.item(row,'tags'):pinned.append(row);continue
        value=tree.set(row,column)
        if column in tree.sort_numeric:
            try:value=Decimal(value)
            except (InvalidOperation,ValueError):missing.append(row);continue
        else:value=value.casefold()
        rows.append((value,row))
    rows.sort(key=lambda pair:pair[0],reverse=descending)
    for index,row in enumerate([row for _,row in rows]+missing+pinned):tree.move(row,'',index)
    tree.sort_column=column;tree.sort_descending=descending
    for key,title in tree.sort_headings.items():tree.heading(key,text=title+(' ↓' if descending else ' ↑') if key==column else title+' ↕')


class App:
    def __init__(self,root,library=None):
        self.root=root; self.library=library or Library();self.batch=None;self.result=None
        self.pdf=None;self.txt=None;self.zip=None;self.busy=False;self.closing=False;self.events=queue.Queue()
        self.accumulator=Accumulator(self.library.path.parent/'Solicitudes_temporales')
        root.title('Berserker')
        screen_w,screen_h=root.winfo_screenwidth(),root.winfo_screenheight()
        self.compact=screen_h<900 or screen_w<1200
        width=min(1280,max(900,screen_w-40));height=min(860,max(620,screen_h-100))
        root.geometry(f'{width}x{height}+20+10');root.minsize(min(1100,width),min(760,height));root.configure(bg=PAPER)
        style=ttk.Style(root);style.theme_use('clam')
        style.configure('.',font=('Segoe UI',10),background=PAPER,foreground=INK)
        style.configure('Treeview',background=WHITE,fieldbackground=WHITE,foreground=INK,rowheight=29,borderwidth=0)
        style.configure('Treeview.Heading',background=GRAY,foreground=INK,font=('Segoe UI',9,'bold'),padding=(8,10))
        style.map('Treeview',background=[('selected',INK)],foreground=[('selected',WHITE)])
        style.configure('TCombobox',fieldbackground=WHITE,background=WHITE,foreground=INK)
        style.configure('TNotebook',background=PAPER,borderwidth=0)
        style.configure('TNotebook.Tab',padding=(18,9),background=GRAY,foreground=INK)
        style.map('TNotebook.Tab',background=[('selected',INK)],foreground=[('selected',WHITE)])
        style.configure('TCheckbutton',background=PAPER)
        self.icon=ImageTk.PhotoImage(Image.open(asset('manga.png')).resize((64,114)))
        root.iconphoto(True,self.icon)
        if sys.platform=='win32':root.iconbitmap(str(asset('berserker.ico')))
        self.side=tk.Frame(root,bg=INK,width=198 if self.compact else 218);self.side.pack(side='left',fill='y');self.side.pack_propagate(False)
        self.label(self.side,'BERSERKER',20 if self.compact else 25,True,bg=INK,fg=WHITE).pack(anchor='w',padx=18,pady=(25,2))
        self.label(self.side,'CONTROL · GUÍAS · AHK',9,bg=INK,fg='#bbbbbb').pack(anchor='w',padx=20)
        self.nav={}
        for key,title in [('process','01  PROCESAR PEDIDOS'),('group','02  SOLICITUDES'),('library','03  BIBLIOTECA'),('copies','04  COPIAS ACTUALIZADAS')]:
            button=tk.Button(self.side,text=title,command=lambda k=key:self.show_page(k),font=('Segoe UI',8 if self.compact else 9,'bold'),
                       bg=INK,fg=WHITE,activebackground=WHITE,activeforeground=INK,relief='solid',bd=1,
                       padx=8,pady=8 if self.compact else 12,anchor='w',cursor='hand2')
            button.pack(fill='x',padx=18,pady=((20 if self.compact else 30) if key=='process' else 9,0));self.nav[key]=button
        picture=Image.open(asset('manga.png')).convert('RGBA');picture.thumbnail((138,220) if self.compact else (180,290))
        self.art=ImageTk.PhotoImage(picture)
        tk.Label(self.side,image=self.art,bg=INK,bd=0).pack(pady=(14 if self.compact else 20,12))
        self.label(self.side,'TU BIBLIOTECA, TUS REGLAS.',9,True,bg=INK,fg=WHITE).pack(anchor='w',padx=18)
        self.label(self.side,'Las correcciones se conservan.',9,bg=INK,fg='#bbbbbb').pack(anchor='w',padx=18,pady=5)
        self.label(self.side,'Versión '+VERSION,9,bg=INK,fg='#bbbbbb').pack(side='bottom',anchor='w',padx=18,pady=20)
        self.main=tk.Frame(root,bg=PAPER);self.main.pack(side='left',fill='both',expand=True,padx=22 if self.compact else 28,pady=16 if self.compact else 23)
        self.pages={}
        self.make_process();self.make_group();self.make_library();self.make_copies();self.show_page('process')
        root.protocol('WM_DELETE_WINDOW',self.close)
        if self.accumulator.cleanup_warning:self.status.set(self.accumulator.cleanup_warning)
        root.after(100,self.poll)
        root.report_callback_exception=lambda kind,exc,tb:self.error(exc.with_traceback(tb))

    def label(self,parent,text='',size=10,bold=False,**kw):
        return tk.Label(parent,text=text,font=('Segoe UI',size,'bold' if bold else 'normal'),
                        bg=kw.pop('bg',PAPER),fg=kw.pop('fg',INK),anchor='w',justify='left',**kw)

    def button(self,parent,title,command,black=False):
        return tk.Button(parent,text=title,command=command,bg=INK if black else WHITE,fg=WHITE if black else INK,
                    activebackground=GRAY,activeforeground=INK,relief='solid',bd=1,padx=13,pady=6 if self.compact else 9,
                    font=('Segoe UI',9,'bold'),cursor='hand2')

    def panel(self,parent,title):
        outer=tk.Frame(parent,bg=INK,bd=0);inner=tk.Frame(outer,bg=WHITE);inner.pack(fill='both',expand=True,padx=2,pady=2)
        self.label(inner,title,10,True,bg=WHITE).pack(anchor='w',padx=13,pady=7 if self.compact else 10)
        tk.Frame(inner,bg=INK,height=2).pack(fill='x')
        body=tk.Frame(inner,bg=WHITE);body.pack(fill='both',expand=True,padx=12,pady=8 if self.compact else 12)
        return outer,body

    def header(self,parent,title,subtitle):
        self.label(parent,'DE LA VENTA AL SURTIDO',9,True).pack(anchor='w')
        self.label(parent,title,23 if self.compact else 29,True).pack(anchor='w',pady=(4,2))
        self.label(parent,subtitle,10,fg=MUTED).pack(anchor='w',pady=(0,8 if self.compact else 17))
        tk.Frame(parent,bg=INK,height=3).pack(fill='x',pady=(0,8 if self.compact else 16))

    def show_page(self,name):
        if self.busy:return
        for key,page in self.pages.items():
            page.pack_forget();self.nav[key].configure(bg=WHITE if key==name else INK,fg=INK if key==name else WHITE)
        self.pages[name].pack(fill='both',expand=True)
        if name=='library':self.refresh_library()
        if name=='group':self.refresh_group()
        if name=='process' and self.batch:
            for item in self.batch.items:
                item.area=self.library.area(item.sku)
                rule=self.library.data['rules'].get(rule_key(item.product.sku,item.product.description))
                if rule:
                    item.multiplier=parse_multiplier(rule['multiplier']);item.sku=rule.get('corrected_sku') or item.sku;item.reason='Regla guardada en biblioteca'
                elif item.reason=='Regla guardada en biblioteca':
                    item.multiplier,item.reason=detect_multiplier(item.product.description)
                item.area=self.library.area(item.sku)
            self.refresh()

    def make_process(self):
        page=tk.Frame(self.main,bg=PAPER);self.pages['process']=page
        self.header(page,'PROCESAR PEDIDOS.','Lee el control, revisa las cantidades y prepara tus archivos.')
        top,body=self.panel(page,'01 / ARCHIVOS DEL PEDIDO');top.pack(fill='x')
        self.pdf_name=tk.StringVar(value='Selecciona la hoja de control PDF')
        self.txt_name=tk.StringVar(value='Selecciona las guías TXT')
        for row,(variable,kind,title) in enumerate([(self.pdf_name,'pdf','ELEGIR PDF'),(self.txt_name,'txt','ELEGIR TXT')]):
            self.label(body,textvariable=variable,bg=WHITE,size=9,wraplength=610).grid(row=row,column=0,sticky='w',pady=3,padx=(0,10))
            self.button(body,title,lambda k=kind:self.choose(k)).grid(row=row,column=1,sticky='e',pady=3)
        body.columnconfigure(0,weight=1)
        self.button(body,'ABRIR ZIP',lambda:self.choose('zip')).grid(row=0,column=2,rowspan=2,padx=(12,0))
        self.statrow=tk.Frame(page,bg=PAPER);self.statrow.pack(fill='x',pady=(8,7))
        self.stats=[]
        for caption in ('Pedidos:','Productos:','Por confirmar:'):
            frame=tk.Frame(self.statrow,bg=PAPER);frame.pack(side='left',padx=(0,24))
            self.label(frame,caption,10,True).pack(side='left')
            value=self.label(frame,'—',10,True);value.pack(side='left',padx=(6,0));self.stats.append(value)
        session_bar=tk.Frame(page,bg=WHITE,highlightbackground=INK,highlightthickness=1,padx=9,pady=6)
        session_bar.pack(fill='x',pady=(0,9))
        self.group_add_button=self.button(session_bar,'GUARDAR SOLICITUD TEMPORAL',self.add_current,True);self.group_add_button.pack(side='left')
        self.session_count=tk.StringVar(value='Solicitudes guardadas: 0')
        self.session_count_label=self.label(session_bar,textvariable=self.session_count,size=10,bold=True,bg=WHITE)
        self.session_count_label.pack(side='left',padx=12)
        self.clear_button=self.button(session_bar,'BORRAR TEMPORALES',self.clear_temporaries);self.clear_button.pack(side='right')
        review,body=self.panel(page,'02 / REVISA ANTES DE GENERAR');review.pack(fill='both',expand=True)
        bar=tk.Frame(body,bg=WHITE);bar.pack(fill='x',pady=(0,8))
        self.pending_only=tk.BooleanVar(value=False)
        self.pending_filter=ttk.Checkbutton(bar,text='Por confirmar',variable=self.pending_only,command=self.refresh);self.pending_filter.pack(side='left')
        self.button(bar,'EDITAR PRODUCTO',self.edit_selected).pack(side='right')
        self.button(bar,'TOTALES POR SKU',self.show_totals).pack(side='right',padx=8)
        columns=('number','sku','sold','multiple','total','area','state')
        self.tree=ttk.Treeview(body,columns=columns,show='headings',height=7,selectmode='browse')
        for key,title,width in zip(columns,('PEDIDO','SKU','VENDIDOS','CONTENIDO','TOTAL','ÁREA','ESTADO'),(65,160,75,85,70,90,95)):
            self.tree.heading(key,text=title);self.tree.column(key,width=width,minwidth=50,stretch=key in ('sku','state'))
        sortable(self.tree,list(zip(columns,('PEDIDO','SKU','VENDIDOS','CONTENIDO','TOTAL','ÁREA','ESTADO'))),('number','sold','multiple','total'))
        y=ttk.Scrollbar(body,orient='vertical',command=self.tree.yview);self.tree.configure(yscrollcommand=y.set)
        y.pack(side='right',fill='y');self.tree.pack(fill='both',expand=True)
        self.tree.tag_configure('pending',background='#deddd4')
        self.tree.bind('<Double-1>',lambda event:self.edit_selected())
        self.total_text=tk.StringVar(value='TOTAL GENERAL: —')
        self.label(body,textvariable=self.total_text,size=10,bold=True,bg=WHITE).pack(anchor='w',pady=(7,0),before=self.tree)
        self.label(body,'Encabezados: ordenar ↕ · Doble clic: editar SKU y cantidad.',9,fg=MUTED,bg=WHITE).pack(anchor='w',pady=(5,0))
        self.bottom=tk.Frame(page,bg=PAPER);self.bottom.pack(side='bottom',fill='x',pady=(17,0),before=review)
        self.status=tk.StringVar(value='Selecciona el PDF y el TXT, o abre el ZIP descargado.')
        self.label(self.bottom,textvariable=self.status,size=9,fg=MUTED,wraplength=300 if self.compact else 520).pack(side='left',fill='x',expand=True)
        self.generate_button=self.button(self.bottom,'GENERAR ARCHIVOS  →',self.generate,True);self.generate_button.pack(side='right')
        self.open_button=self.button(self.bottom,'CARPETA',self.open_result);self.open_button.pack(side='right',padx=8);self.open_button.configure(state='disabled')
        self.process_export_button=self.button(self.bottom,'ARROJAR SOLICITUDES',self.export_group);self.process_export_button.pack(side='right')

    def choose(self,kind):
        if self.busy:return
        extensions=[('Archivo ZIP','*.zip')] if kind=='zip' else [('PDF','*.pdf')] if kind=='pdf' else [('Guías TXT','*.txt')]
        path=filedialog.askopenfilename(parent=self.root,title='Selecciona '+kind.upper(),filetypes=extensions)
        if not path:return
        if kind=='zip':self.zip=Path(path);self.pdf=self.txt=None;self.pdf_name.set('ZIP: '+Path(path).name);self.txt_name.set('PDF y TXT contenidos en el ZIP')
        else:
            self.zip=None;setattr(self,kind,Path(path));(self.pdf_name if kind=='pdf' else self.txt_name).set(Path(path).name)
        if self.zip or (self.pdf and self.txt):self.work(self.load,'load')

    def load(self):
        return load_zip(self.zip,self.library) if self.zip else load_batch(self.pdf,self.txt,self.library)

    def refresh(self):
        if not self.batch:return
        self.tree.delete(*self.tree.get_children())
        for i,item in enumerate(self.batch.items):
            if self.pending_only.get() and not item.pending:continue
            self.tree.insert('', 'end',iid=str(i),values=(f'{item.order_index+1:02d}',item.sku or '(sin SKU)',
                item.sold if item.sold is not None else '—',quantity_text(item.multiplier) if item.multiplier is not None else 'Confirmar',quantity_text(item.total) if item.total is not None else '—',
                'Eshop' if item.area=='ESHOP' else item.area,'REVISAR' if item.pending else 'LISTO'),tags=('pending',) if item.pending else ())
        sort_table(self.tree,repeat=True)
        total=sum((item.total for item in self.batch.items if not item.pending),Decimal(0))
        sold=sum(item.sold or 0 for item in self.batch.items)
        pending=sum(item.pending for item in self.batch.items)
        self.total_text.set('TOTAL GENERAL: '+quantity_text(total,grouped=True)+'  ·  VENDIDOS: '+quantity_text(sold,grouped=True)+(f'  ·  {pending} pendientes sin sumar' if pending else ''))
        for label,value in zip(self.stats,(len(self.batch.orders),len(self.batch.items),sum(i.pending for i in self.batch.items))):label.configure(text=str(value))
        self.status.set('Revisa los productos pendientes. Las descripciones del control se limitan a 60 caracteres.')

    def edit_selected(self):
        if self.busy or not self.batch:return
        selected=self.tree.selection()
        if not selected:return
        i=int(selected[0]);item=self.batch.items[i]
        dialog=tk.Toplevel(self.root);dialog.title('Corregir producto');dialog.configure(bg=PAPER);dialog.transient(self.root);dialog.grab_set()
        frame=tk.Frame(dialog,bg=PAPER,padx=24,pady=20);frame.pack(fill='both',expand=True)
        self.label(frame,order_identity(self.batch.orders[item.order_index]),11,True,wraplength=560).pack(anchor='w')
        self.label(frame,item.product.description,11,wraplength=560).pack(anchor='w',pady=(12,3))
        self.label(frame,item.reason,10,fg=MUTED,wraplength=560).pack(anchor='w',pady=(0,15))
        values={}
        for title,key,value in [('SKU','sku',item.sku or ''),('Unidades vendidas (enteras)','sold',item.sold or ''),('Contenido por presentación (permite decimales)','multiple',quantity_text(item.multiplier) if item.multiplier is not None else '')]:
            self.label(frame,title,10,True).pack(anchor='w',pady=(8,3));v=tk.StringVar(value=str(value));entry=ttk.Entry(frame,textvariable=v,width=42)
            entry.pack(fill='x');values[key]=v
        self.label(frame,'Ubicación: AHK para PT/ALMACEN · PDF para Eshop',10,True).pack(anchor='w',pady=(8,3))
        area=tk.StringVar(value=item.area);ttk.Combobox(frame,textvariable=area,values=AREAS,state='readonly').pack(fill='x')
        remember=tk.BooleanVar(value=True);ttk.Checkbutton(frame,text='Guardar la regla de cantidad para esta presentación',variable=remember).pack(anchor='w',pady=14)
        def save():
            try:
                sold=int(values['sold'].get());multiple=parse_multiplier(values['multiple'].get());sku=values['sku'].get().strip()
                correct_item(self.batch,i,sku,sold,multiple,area.get(),self.library,remember.get())
                dialog.destroy();self.refresh()
            except ValueError:messagebox.showerror('Revisa los datos','Escribe un SKU, unidades vendidas enteras y contenido mayor que cero. El contenido acepta punto o coma decimal.',parent=dialog)
            except Exception as exc:self.error(exc)
        self.button(frame,'GUARDAR CORRECCIÓN',save,True).pack(anchor='e')

    def show_totals(self):
        if not self.batch:return
        win=tk.Toplevel(self.root);win.title('Totales por SKU');win.geometry('640x520')
        tree=ttk.Treeview(win,columns=('sku','quantity','area'),show='headings')
        sortable(tree,[('sku','SKU'),('quantity','TOTAL CALCULADO'),('area','ÁREA')],('quantity',))
        tree.pack(fill='both',expand=True,padx=15,pady=15)
        for area,rows in self.batch.totals().items():
            for sku,quantity in rows.items():tree.insert('','end',values=(sku,quantity_text(quantity),'Eshop (PDF)' if area=='ESHOP' else area))
        total=sum(sum(rows.values()) for rows in self.batch.totals().values())
        tree.tag_configure('total',background=INK,foreground=WHITE,font=('Segoe UI',10,'bold'))
        tree.insert('','end',iid='total',values=('TOTAL GENERAL',quantity_text(total),''),tags=('total',))

    def make_group(self):
        page=tk.Frame(self.main,bg=PAPER);self.pages['group']=page
        self.header(page,'SOLICITUDES GUARDADAS.','Una fila por archivo. Al arrojar, los SKU repetidos se suman por área.')
        bar=tk.Frame(page,bg=PAPER);bar.pack(fill='x',pady=(0,10))
        self.button(bar,'GUARDAR SOLICITUD TEMPORAL',self.add_current,True).pack(side='left')
        self.group_summary=self.session_count
        self.label(bar,textvariable=self.group_summary,size=10,bold=True).pack(side='left',padx=12)
        self.group_clear_button=self.button(bar,'BORRAR TEMPORALES',self.clear_temporaries);self.group_clear_button.pack(side='right')
        self.group_details=tk.StringVar();self.label(page,textvariable=self.group_details,size=10,fg=MUTED).pack(anchor='w',pady=(0,10))
        columns=('source','orders','products','total')
        container=tk.Frame(page,bg=PAPER)
        self.group_tree=ttk.Treeview(container,columns=columns,show='headings',selectmode='extended')
        sortable(self.group_tree,[('source','ARCHIVO GUARDADO'),('orders','PEDIDOS'),('products','PRODUCTOS'),('total','TOTAL')],('orders','products','total'))
        for col,width in zip(columns,(370,90,90,110)):self.group_tree.column(col,width=width,minwidth=55,stretch=col=='source')
        scrollbar=ttk.Scrollbar(container,orient='vertical',command=self.group_tree.yview);self.group_tree.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side='right',fill='y');self.group_tree.pack(fill='both',expand=True)
        bottom=tk.Frame(page,bg=PAPER);bottom.pack(side='bottom',fill='x',pady=14)
        self.button(bottom,'QUITAR ARCHIVO',self.remove_group).pack(side='left')
        self.button(bottom,'DESHACER',self.undo_group).pack(side='left',padx=8)
        self.group_export_button=self.button(bottom,'ARROJAR SOLICITUDES',self.export_group,True);self.group_export_button.pack(side='right')
        self.label(page,'Arroja salidas adicionales: AHK de PT y ALMACEN, y PDF de Eshop cuando correspondan.\nSolo durante esta sesión: al cerrar se borran los temporales. Los archivos generados se conservan.',9,fg=MUTED,wraplength=680).pack(side='bottom',anchor='w',pady=8)
        container.pack(fill='both',expand=True)
        self.group_tree.bind('<Control-a>',lambda event:self.group_tree.selection_set(self.group_tree.get_children()))
        self.refresh_group()

    def refresh_group(self):
        self.group_tree.delete(*self.group_tree.get_children())
        for request in self.accumulator.requests():
            self.group_tree.insert('','end',iid=request['key'],values=(request['source'],request['orders'],request['products'],quantity_text(request['total'])))
        sort_table(self.group_tree,repeat=True)
        totals=self.accumulator.totals();total=sum(sum(rows.values()) for rows in totals.values())
        self.group_summary.set(f'Solicitudes guardadas: {self.accumulator.request_count}')
        self.group_details.set(f'{len(self.accumulator.records)} pedidos incluidos  ·  Total general: '+quantity_text(total,grouped=True))

    def add_current(self):
        if self.busy:return
        if not self.batch:messagebox.showinfo('Selecciona archivos','Primero carga una solicitud en Procesar pedidos.',parent=self.root);return
        if any(item.pending for item in self.batch.items):
            self.pending_only.set(True);self.refresh();messagebox.showinfo('Por confirmar','Confirma los productos marcados antes de guardar la solicitud.',parent=self.root);return
        snapshot=copy.deepcopy(self.batch)
        self.work(lambda:self.accumulator.add(snapshot),'group_add')

    def remove_group(self):
        if self.busy:return
        keys=self.group_tree.selection()
        if keys:self.work(lambda:self.accumulator.remove_requests(keys),'group_remove')

    def undo_group(self):
        if not self.busy:self.work(self.accumulator.restore_previous,'group_remove')

    def clear_temporaries(self):
        if self.busy:return
        self.accumulator.clear();self.refresh_group()
        self.status.set('Temporales borrados. Tus archivos generados y tus reglas se conservan.')

    def close(self):
        if self.busy:
            self.closing=True;self.root.withdraw();return
        self.accumulator.close();self.root.destroy()

    def export_group(self):
        if self.busy:return
        if not self.accumulator.records:messagebox.showinfo('Sin solicitudes','Guarda primero una solicitud temporal.',parent=self.root);return
        folder=filedialog.askdirectory(parent=self.root,title='Arrojar solicitudes: carpeta de salida',initialdir=str(downloads_folder()))
        if folder:self.work(lambda:self.accumulator.export(folder),'group_export')

    def make_library(self):
        page=tk.Frame(self.main,bg=PAPER);self.pages['library']=page
        self.header(page,'TU BIBLIOTECA.','Modifica las ubicaciones y las reglas que quieres conservar.')
        self.library_summary=tk.StringVar();self.label(page,textvariable=self.library_summary,size=11,bold=True).pack(anchor='w',pady=(0,7))
        backup_bar=tk.Frame(page,bg=PAPER);backup_bar.pack(fill='x',pady=(0,10))
        self.button(backup_bar,'EXPORTAR REGLAS',self.export_rules,True).pack(side='left')
        self.button(backup_bar,'IMPORTAR REGLAS',self.import_rules).pack(side='left',padx=8)
        self.button(backup_bar,'CARPETA DE REGLAS',self.open_library).pack(side='left')
        self.library_path=tk.StringVar(value='Archivo activo: '+str(self.library.path))
        self.label(page,textvariable=self.library_path,size=8,fg=MUTED,wraplength=680).pack(anchor='w',pady=(0,10))
        tabs=ttk.Notebook(page);tabs.pack(fill='both',expand=True)
        locations=tk.Frame(tabs,bg=PAPER,padx=12,pady=14);rules=tk.Frame(tabs,bg=PAPER,padx=12,pady=14)
        tabs.add(locations,text='UBICACIONES');tabs.add(rules,text='REGLAS DE CANTIDAD')
        self.search=tk.StringVar();entry=ttk.Entry(locations,textvariable=self.search);entry.pack(fill='x',pady=(0,12));self.search.trace_add('write',lambda *a:self.refresh_library())
        self.locations=ttk.Treeview(locations,columns=('sku','area'),show='headings',height=10)
        self.locations.heading('sku',text='SKU');self.locations.heading('area',text='UBICACIÓN');self.locations.pack(fill='both',expand=True)
        self.locations.bind('<<TreeviewSelect>>',self.select_location)
        edit=tk.Frame(locations,bg=PAPER);edit.pack(fill='x',pady=15)
        self.location_sku=tk.StringVar();self.location_area=tk.StringVar(value='PT')
        self.label(edit,'SKU',9,True).grid(row=0,column=0,sticky='w');ttk.Entry(edit,textvariable=self.location_sku,width=30).grid(row=1,column=0,padx=(0,12))
        self.label(edit,'Ubicación',9,True).grid(row=0,column=1,sticky='w');ttk.Combobox(edit,textvariable=self.location_area,values=AREAS,state='readonly',width=15).grid(row=1,column=1,padx=(0,12))
        self.button(edit,'GUARDAR',self.save_location,True).grid(row=1,column=2,padx=(0,8));self.button(edit,'ELIMINAR',self.delete_location).grid(row=1,column=3)
        self.label(locations,'SKU sin ubicación → PT. Eshop se entrega en un PDF independiente.',9,fg=MUTED).pack(anchor='w')
        self.rules=ttk.Treeview(rules,columns=('sku','description','multiple'),show='headings')
        for col,title,width in [('sku','SKU',140),('description','PRESENTACIÓN',500),('multiple','CONTENIDO',90)]:self.rules.heading(col,text=title);self.rules.column(col,width=width)
        self.rules.pack(fill='both',expand=True)
        self.button(rules,'ELIMINAR REGLA SELECCIONADA',self.delete_rule).pack(anchor='e',pady=12)
        self.label(rules,'Para crear o cambiar una regla, abre el producto en la pantalla de proceso.',9,fg=MUTED).pack(anchor='w')

    def refresh_library(self):
        if not hasattr(self,'locations'):return
        self.library_summary.set(f"Reglas de cantidad guardadas: {len(self.library.data['rules'])}  ·  Ubicaciones: {len(self.library.data['locations'])}")
        self.locations.delete(*self.locations.get_children())
        query=self.search.get().casefold()
        for sku,area in sorted(self.library.data['locations'].items()):
            if query in sku.casefold():self.locations.insert('','end',values=(sku,area))
        self.rules.delete(*self.rules.get_children())
        for key,rule in self.library.data['rules'].items():self.rules.insert('','end',iid=key,values=(rule.get('sku') or '(sin SKU)',rule['description'],quantity_text(parse_multiplier(rule['multiplier']))))

    def select_location(self,event=None):
        selected=self.locations.selection()
        if selected:
            sku,area=self.locations.item(selected[0],'values');self.location_sku.set(sku);self.location_area.set(area)

    def export_rules(self):
        if self.busy:return
        from datetime import datetime
        path=filedialog.asksaveasfilename(parent=self.root,title='Exportar reglas y ubicaciones',defaultextension='.json',filetypes=[('Respaldo de reglas','*.json')],initialdir=str(downloads_folder()),initialfile='Reglas_Berserker_'+datetime.now().strftime('%Y-%m-%d_%H-%M-%S')+'.json')
        if path:self.work(lambda:self.library.export_rules(path),'rules_export')

    def import_rules(self):
        if self.busy:return
        path=filedialog.askopenfilename(parent=self.root,title='Importar reglas: agregar y actualizar coincidencias',filetypes=[('Respaldo de reglas','*.json')])
        if path:self.work(lambda:self.library.import_rules(path),'rules_import')

    def open_library(self):
        self.library.path.parent.mkdir(parents=True,exist_ok=True);open_path(self.library.path.parent)

    def save_location(self):
        if self.busy:return
        try:self.library.location(self.location_sku.get(),self.location_area.get());self.refresh_library()
        except Exception as exc:self.error(exc)

    def delete_location(self):
        if self.busy:return
        self.library.data['locations'].pop(self.location_sku.get().strip().upper(),None)
        try:self.library.save();self.refresh_library()
        except Exception as exc:self.error(exc)

    def delete_rule(self):
        if self.busy:return
        selected=self.rules.selection()
        if selected:
            self.library.data['rules'].pop(selected[0],None)
            try:self.library.save();self.refresh_library()
            except Exception as exc:self.error(exc)

    def make_copies(self):
        page=tk.Frame(self.main,bg=PAPER);self.pages['copies']=page
        self.header(page,'LLEVA TUS CAMBIOS.','Exporta una copia actualizada del programa con tu biblioteca.')
        panel,body=self.panel(page,'COPIA PORTABLE');panel.pack(fill='x')
        self.label(body,'Es-todo-poderOSO-A01-dd-aa-mm.zip',18,True,bg=WHITE).pack(anchor='w',pady=(5,15))
        self.label(body,'A01: consecutivo de copia · dd: día · aa: año · mm: minutos.',11,bg=WHITE).pack(anchor='w')
        self.label(body,'La copia incluye el ejecutable y tus ubicaciones y reglas guardadas.\nExtrae el ZIP completo en otro equipo y abre Berserker.exe.',11,bg=WHITE,wraplength=760).pack(anchor='w',pady=16)
        self.export_button=self.button(body,'GENERAR COPIA ACTUALIZADA',self.export,True);self.export_button.pack(anchor='w',pady=8)
        self.copy_status=tk.StringVar(value='Tus modificaciones se guardan automáticamente en la biblioteca.')
        self.label(page,textvariable=self.copy_status,size=10,fg=MUTED,wraplength=850).pack(anchor='w',pady=18)

    def generate(self):
        if self.busy:return
        if not self.batch:messagebox.showinfo('Selecciona archivos','Primero elige tu control y tus guías.',parent=self.root);return
        pending=sum(p.pending for p in self.batch.items)
        if pending:
            self.pending_only.set(True);self.refresh();messagebox.showinfo('Revisar cantidades',f'Hay {pending} productos pendientes. Ábrelos con doble clic para confirmar sus cantidades.',parent=self.root);return
        folder=filedialog.askdirectory(parent=self.root,title='Carpeta de salida',initialdir=str(downloads_folder()))
        if folder:
            snapshot=copy.deepcopy(self.batch)
            def command():
                result=generate(snapshot,Path(folder),self.library)
                return result,snapshot.source_zip,snapshot.source_warning
            self.work(command,'generate')

    def export(self):
        if self.busy:return
        if not getattr(sys,'frozen',False):messagebox.showinfo('Copia portable','Esta función estará disponible al abrir el ejecutable de Windows.',parent=self.root);return
        folder=filedialog.askdirectory(parent=self.root,title='Guardar copia actualizada')
        if folder:self.work(lambda:export_copy(self.library,Path(sys.executable),folder),'copy')

    def open_result(self):
        if self.result:open_path(self.result)

    def work(self,command,kind):
        if self.busy:return
        self.busy=True
        for button in (self.generate_button,self.export_button,self.group_add_button,self.group_export_button,self.process_export_button,self.clear_button,self.group_clear_button):button.configure(state='disabled')
        self.status.set('Preparando archivos…');self.copy_status.set('Preparando copia…' if kind=='copy' else 'Tus cambios se conservan en la biblioteca.')
        def worker():
            try:self.events.put((kind,True,command()))
            except Exception as exc:self.events.put((kind,False,exc))
        threading.Thread(target=worker,daemon=True).start()

    def poll(self):
        try:
            kind,ok,value=self.events.get_nowait();self.busy=False
            if self.closing:self.close();return
            for button in (self.generate_button,self.export_button,self.group_add_button,self.group_export_button,self.process_export_button,self.clear_button,self.group_clear_button):button.configure(state='normal')
            if not ok:self.error(value)
            elif kind=='load':self.batch=value;self.result=None;self.open_button.configure(state='disabled');self.refresh()
            elif kind=='generate':
                self.result,source_zip,warning=value
                if source_zip:
                    self.zip=source_zip;self.batch.source_zip=source_zip;self.pdf_name.set('ZIP: '+source_zip.name)
                self.open_button.configure(state='normal');self.status.set('Archivos listos. '+str(self.result));open_path(self.result)
                if warning:messagebox.showwarning('Archivos generados',warning,parent=self.root)
            elif kind=='copy':self.copy_status.set('Copia guardada: '+str(value));open_path(value.parent)
            elif kind=='group_add':
                self.refresh_group()
                self.status.set(f"Solicitudes guardadas: {value['requests']}. Carga el siguiente archivo o presiona Arrojar solicitudes.")
            elif kind=='group_remove':self.refresh_group()
            elif kind=='group_export':self.result=value;self.open_button.configure(state='normal');self.status.set('Reunidos guardados: '+str(value));open_path(value)
            elif kind=='rules_export':
                self.refresh_library();messagebox.showinfo('Reglas exportadas',f"Reglas guardadas: {len(self.library.data['rules'])}\nUbicaciones: {len(self.library.data['locations'])}\nRespaldo: {value}",parent=self.root)
            elif kind=='rules_import':
                self.refresh_library();messagebox.showinfo('Reglas importadas',f"Reglas guardadas: {value['rules']}\nUbicaciones: {value['locations']}\nSe conservaron las reglas que no estaban en el respaldo importado.",parent=self.root)
        except queue.Empty:pass
        self.root.after(100,self.poll)

    def error(self,exc):
        import traceback
        from datetime import datetime
        folder=self.library.path.parent/'Errores';log=None
        try:
            folder.mkdir(parents=True,exist_ok=True)
            for n in range(1000):
                p=folder/('Error_Berserker'+(f'_{n}' if n else '')+'.txt')
                try:
                    with p.open('x',encoding='utf-8') as stream:
                        stream.write('BERSERKER '+VERSION+'\n'+datetime.now().isoformat()+'\n\n'+str(exc)+'\n\n'+''.join(traceback.format_exception(type(exc),exc,exc.__traceback__)))
                    log=p;break
                except FileExistsError:continue
        except OSError:pass
        self.status.set(str(exc).splitlines()[0])
        messagebox.showerror('Berserker · Revisa estos datos',str(exc)+(f'\n\nArchivo de error: {log}' if log else ''),parent=self.root)
