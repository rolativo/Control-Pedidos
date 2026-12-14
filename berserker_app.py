"""Entrada de Berserker para escritorio y verificación del ejecutable."""
import argparse
import json
import multiprocessing
from pathlib import Path
import sys
import tkinter as tk
from berserker import VERSION
from berserker.core import Library,load_batch,load_zip,generate,export_copy,downloads_folder
from berserker.accumulator import Accumulator


def main():
    parser=argparse.ArgumentParser(description='Berserker: control, guías y AHK por área')
    parser.add_argument('--version',action='version',version=VERSION)
    parser.add_argument('--sin-ventana',action='store_true')
    parser.add_argument('--pdf');parser.add_argument('--txt');parser.add_argument('--zip')
    parser.add_argument('--biblioteca');parser.add_argument('--salida');parser.add_argument('--exportar-copia',action='store_true')
    parser.add_argument('--guardar-temporal',action='store_true');parser.add_argument('--reunir-temporales',action='store_true')
    args=parser.parse_args()
    try:
        library=Library(args.biblioteca)
        if args.sin_ventana:
            if args.exportar_copia:
                if not args.salida:raise ValueError('Selecciona la carpeta de salida.')
                result=export_copy(library,Path(sys.executable),args.salida)
            elif args.reunir_temporales:
                result=Accumulator(library.path.parent/'Solicitudes_temporales').export(args.salida)
            else:
                if not (args.zip or (args.pdf and args.txt)):raise ValueError('Selecciona control PDF y guías TXT, o un ZIP.')
                batch=load_zip(args.zip,library) if args.zip else load_batch(args.pdf,args.txt,library)
                if args.guardar_temporal:
                    accumulator=Accumulator(library.path.parent/'Solicitudes_temporales');accumulator.add(batch);result=accumulator.snapshot
                else:result=generate(batch,args.salida,library)
            if sys.stdout:print(str(result))
            return 0
        from berserker.ui import App
        root=tk.Tk();App(root,library);root.mainloop();return 0
    except Exception as exc:
        if args.sin_ventana:
            folder=Path(args.salida) if args.salida else downloads_folder();folder.mkdir(parents=True,exist_ok=True)
            for n in range(1000):
                log=folder/('Error_Berserker'+(f'_{n}' if n else '')+'.txt')
                try:
                    with log.open('x',encoding='utf-8') as stream:stream.write('BERSERKER '+VERSION+'\n\n'+str(exc))
                    break
                except FileExistsError:continue
            if sys.stderr:print(str(exc),file=sys.stderr)
            return 1
        from tkinter import messagebox
        messagebox.showerror('No se pudo abrir Berserker',str(exc));return 1


if __name__=='__main__':
    multiprocessing.freeze_support();raise SystemExit(main())
