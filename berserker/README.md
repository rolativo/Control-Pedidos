# Berserker

Programa de Windows independiente, preparado para incorporarse posteriormente a El todo poderOSO.

## Uso

Abre `Berserker.exe`. Selecciona el PDF de control y el TXT de guías, o un ZIP que contenga ambos. Se admiten el control original y el formato compacto de El todo poderOSO. Abre los productos marcados REVISAR, confirma el contenido de cada presentación y genera los archivos.

La cantidad se calcula a partir de unidades vendidas por contenido indicado en la descripción completa. Las medidas y porcentajes no se usan como contenido. Pesos y descripciones ambiguas requieren confirmación. Las reglas se guardan por SKU y presentación.

Las unidades vendidas siguen siendo enteras. El contenido por presentación admite decimales con punto o coma, por ejemplo `0.25` o `0,25`. Los cálculos y sumas usan decimales exactos; guías y AHK conservan la parte decimal y no agregan ceros innecesarios. Estas reglas también se conservan en la biblioteca y las copias portables.

Al generar, el selector propone Descargas del usuario (incluidas ubicaciones redirigidas de Windows). Dentro se crea la carpeta `Berserker_...` como antes; puedes elegir otra ubicación. Al terminar correctamente, el ZIP original se renombra agregando `Surtido ` al principio, conservando su nombre y contenido. No repite el prefijo ni sobrescribe archivos existentes: si hay una colisión agrega un consecutivo. Si el proceso falla, conserva el nombre original. Si solo falla el renombrado, mantiene las salidas y muestra un aviso.

Las guías muestran cantidades calculadas; el control conserva las unidades vendidas y limita las descripciones a 60 caracteres. La identificación se realiza por Venta, Pack ID o Envío. La numeración del pedido se comparte entre ambos documentos. Se conservan los campos de envío, códigos de barras y QR.

## Biblioteca

La biblioteca inicial incluye 487 ubicaciones y las correcciones confirmadas. MCC-25 pertenece a PT; MCC100, MCC200 y MLB170 a ALMACEN; CMQSAC a Eshop; TMB480 a PT. MCC se eliminó. Los SKU nuevos pertenecen a PT. La sección Biblioteca permite cambiar ubicaciones y eliminar reglas de cantidad; estas últimas se crean o corrigen abriendo el producto en Procesar pedidos.

Los cambios se conservan al reiniciar. En una instalación normal la biblioteca se guarda en el perfil del usuario. Una copia portable utiliza el archivo `biblioteca.json` situado junto al ejecutable.

## Salidas

- `Control_resumido.pdf` y `Etiqueta_de_envio.txt`.
- `PT_001.ahk` y/o `ALMACEN_001.ahk`, solo cuando el área contiene productos. Los consecutivos evitan sobrescribir otros archivos de cada familia en la carpeta de salida.
- `Eshop_001.pdf`, cuando haya productos Eshop: SKU agrupados, total calculado y presentaciones con su cálculo.
- `Revision.txt`, con cantidades originales, multiplicadores, totales y área.

Eshop permanece en guías y control y genera un resumen PDF independiente cuando hay productos de esa área. No genera AHK. Los archivos AHK son compatibles con AutoHotkey v1, incluyen SKU y cantidad mediante F5, avanzan automáticamente, pausan con F12 y terminan con Pause. No incluyen F11 ni precios. Generarlos no los ejecuta.

## Copias actualizadas

La sección Copias actualizadas exporta un ZIP portable que contiene el ejecutable, la biblioteca actualizada y una nota de uso. Ejemplo: `Es-todo-poderOSO-A01-10-26-22.zip`. A01 es el consecutivo de copia; 10 el día; 26 el año; 22 los minutos. Extrae el ZIP completo antes de abrirlo en otro equipo. El formato ZIP permite llevar las modificaciones sin recompilar el programa.

## Desarrollo y comprobación

Desde la raíz del repositorio:

```bash
python berserker_app.py
python -m unittest discover -s berserker/tests -v
```

El flujo `Berserker para Windows` prueba el motor, la interfaz real, el ejecutable empaquetado y la exportación de una copia con la biblioteca modificada. El programa existente El todo poderOSO conserva su entrada y diseño actuales.
