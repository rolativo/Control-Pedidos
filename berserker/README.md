# Berserker

Programa de Windows independiente, preparado para incorporarse posteriormente a El todo poderOSO.

## Uso

Abre `Berserker.exe`. Selecciona el PDF de control y el TXT de guías, o un ZIP que contenga ambos. Se admiten el control original y el formato compacto de El todo poderOSO. Abre los productos marcados REVISAR, confirma el contenido de cada presentación y genera los archivos.

La cantidad se calcula a partir de unidades vendidas por contenido indicado en la descripción completa. Las medidas y porcentajes no se usan como contenido. Pesos y descripciones ambiguas requieren confirmación. Las reglas se guardan por SKU y presentación.

Las unidades vendidas siguen siendo enteras. El contenido por presentación admite decimales con punto o coma, por ejemplo `0.25` o `0,25`. Los cálculos y sumas usan decimales exactos; guías y AHK conservan la parte decimal y no agregan ceros innecesarios. Estas reglas también se conservan en la biblioteca y las copias portables.

Al generar, el selector propone Descargas del usuario (incluidas ubicaciones redirigidas de Windows). Dentro se crea la carpeta `Berserker_...` como antes; puedes elegir otra ubicación. Al terminar correctamente, el ZIP original se renombra agregando `Surtido ` al principio, conservando su nombre y contenido. No repite el prefijo ni sobrescribe archivos existentes: si hay una colisión agrega un consecutivo. Si el proceso falla, conserva el nombre original. Si solo falla el renombrado, mantiene las salidas y muestra un aviso.

Las guías muestran cantidades calculadas; el control conserva las unidades vendidas y limita las descripciones a 60 caracteres. La identificación se realiza por Venta, Pack ID o Envío. La numeración del pedido se comparte entre ambos documentos. Se conservan los campos de envío, códigos de barras y QR.

La hoja de control conserva siempre el SKU, las unidades vendidas, los colores/variantes y los identificadores originales, aunque se corrijan SKU o cantidades para las guías. ALMACEN se imprime en negro con texto blanco. Eshop lleva una cara de osito bajo el consecutivo y un marco de letras OS. En pedidos mixtos, cada tratamiento se limita al producto correspondiente: el osito acompaña al SKU Eshop y el consecutivo permanece único. No hay separadores horizontales adicionales entre productos. Los datos originales completos también se conservan dentro del PDF para poder procesarlo nuevamente sin perder la descripción completa.

En las guías, únicamente los datos añadidos de ALMACEN llevan fondo negro y texto blanco. Los datos Eshop llevan un círculo negro antes de cantidad/SKU; el osito se usa solamente en el control. Ejemplo de la línea: `10/TMPN`, `5/CTP` invertido y `● 5/RTZ5`. La fecha de entrega, remitente, destinatario, identificadores y códigos de barras/QR se conservan; nunca se invierte toda la guía.

## Biblioteca

La biblioteca inicial incluye 487 ubicaciones y las correcciones confirmadas. MCC-25 pertenece a PT; MCC100, MCC200 y MLB170 a ALMACEN; CMQSAC a Eshop; TMB480 a PT. MCC se eliminó. Los SKU nuevos pertenecen a PT. La sección Biblioteca permite cambiar ubicaciones y eliminar reglas de cantidad; estas últimas se crean o corrigen abriendo el producto en Procesar pedidos.

Los cambios se conservan al reiniciar. En una instalación normal la biblioteca se guarda en el perfil del usuario. Una copia portable utiliza el archivo `biblioteca.json` situado junto al ejecutable.

Biblioteca muestra cuántas reglas de cantidad y ubicaciones están cargadas, así como el archivo activo. EXPORTAR REGLAS crea un respaldo JSON con todas las reglas, correcciones de SKU y ubicaciones. IMPORTAR REGLAS agrega las del respaldo y actualiza coincidencias, sin eliminar las demás reglas actuales. Antes de modificar una biblioteca existente, el programa conserva la versión anterior en `Respaldos_reglas`, dentro de CARPETA DE REGLAS. Se pueden importar también archivos `biblioteca.json` de copias portables anteriores. El contador permite comprobar qué biblioteca está utilizando el equipo; no implica que las reglas de otra ubicación se hayan borrado.

Puedes editar también el SKU de un producto mediante doble clic. Si guardas la regla, la corrección se aplica a esa presentación al volver a cargarla. Se refleja en guías, totales y archivos por área. La hoja de control mantiene el SKU original del PDF.

## Totales y orden

La tabla principal muestra el total general de cantidades calculadas y el total de unidades vendidas. Los productos pendientes no se suman al total calculado y se indican por separado. La ventana Totales por SKU incluye una fila de total general. Presiona los encabezados SKU, VENDIDOS, CONTENIDO o TOTAL para alternar orden ascendente/descendente. El orden numérico respeta decimales; ordenar la vista no cambia los consecutivos originales de los pedidos.

## Agrupar solicitudes

1. Carga y revisa un archivo en Procesar pedidos. El filtro POR CONFIRMAR muestra solo productos cuya cantidad necesita revisión.
2. Presiona GUARDAR SOLICITUD TEMPORAL. Inmediatamente a su lado el contador indica «Solicitudes guardadas: 1», aunque el archivo incluya muchos pedidos. Permaneces en Procesar pedidos para cargar el siguiente archivo. No ejecuta el AHK ni marca el ZIP como Surtido; eso sigue ocurriendo al generar las guías.
3. Carga el siguiente archivo y vuelve a guardar: el contador cambia a 2. La lista existe solo en la memoria de esta ventana abierta. BORRAR TEMPORALES la vacía de inmediato y regresa el contador a cero.
4. GENERAR ARCHIVOS sigue creando las guías, hoja de control y salidas individuales de cada archivo. ARROJAR SOLICITUDES crea salidas adicionales sumadas: un único AHK de PT y otro de ALMACEN cuando correspondan, agrupando los SKU repetidos y sumando solo sus cantidades. Eshop se reúne en PDF.

La lista muestra una sola fila por archivo con el número de pedidos, productos y total. Cargar otra vez el mismo archivo actualiza sus datos y no aumenta el contador ni duplica las cantidades. Los archivos distintos se reconocen por sus pedidos, incluso si tienen el mismo nombre. Un pedido ya guardado se actualiza mediante Venta, Pack ID o Envío y no se suma dos veces. Puedes quitar archivos seleccionados (Ctrl+A selecciona todos) y recuperar el estado anterior con DESHACER durante la sesión. BORRAR TEMPORALES elimina también ese historial. Al cerrar la ventana se olvida toda la agrupación y la siguiente apertura empieza en cero; no se guardan estados de sesión en disco. La caché de temporales de versiones anteriores se elimina al iniciar y nunca se carga. Las reglas y todos los archivos individuales o sumados que ya se generaron se conservan. Si cierras mientras se genera un archivo, termina esa operación y después descarta los temporales. Las copias portables incluyen la biblioteca, sin solicitudes temporales.

## Salidas

- `Control_resumido.pdf` y `Etiqueta_de_envio.txt`.
- `PT_001.ahk` y/o `ALMACEN_001.ahk`, solo cuando el área contiene productos. Los consecutivos evitan sobrescribir otros archivos de cada familia en la carpeta de salida.
- `Eshop_001.pdf`, cuando haya productos Eshop: SKU agrupados, total calculado y presentaciones con su cálculo.
- `Revision.txt`, con cantidades originales, multiplicadores, totales y área.

Eshop permanece en guías y control y genera un resumen PDF independiente cuando hay productos de esa área. No genera AHK. Los archivos AHK son compatibles con AutoHotkey v1, incluyen SKU y cantidad mediante F5, avanzan automáticamente, pausan con F12 y terminan con Pause. No incluyen F11 ni precios. Generarlos no los ejecuta.

Al finalizar, los AHK muestran: `Me hiciste terminar ... Bebe`. Se aplica a las salidas individuales y a las reunidas.

## Copias actualizadas

La sección Copias actualizadas exporta un ZIP portable que contiene el ejecutable, la biblioteca actualizada y una nota de uso. Ejemplo: `Es-todo-poderOSO-A01-10-26-22.zip`. A01 es el consecutivo de copia; 10 el día; 26 el año; 22 los minutos. Extrae el ZIP completo antes de abrirlo en otro equipo. El formato ZIP permite llevar las modificaciones sin recompilar el programa.

## Desarrollo y comprobación

Desde la raíz del repositorio:

```bash
python berserker_app.py
python -m unittest discover -s berserker/tests -v
```

El flujo `Berserker para Windows` prueba el motor, la interfaz real, el ejecutable empaquetado y la exportación de una copia con la biblioteca modificada. El programa existente El todo poderOSO conserva su entrada y diseño actuales.
