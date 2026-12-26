# QuantSupport · Documentos de desarrollo de modelos

**[Leer la edición consolidada en PDF](docs/QuantSupport-MDD.pdf)** · [Guía de lectura y validación](docs/MDD-00-guia.pdf) · [Resultados numéricos](evidence/examples.txt)

La edición 0.1 reúne 30 documentos técnicos en español y una guía de ocho páginas. En el PDF consolidado se puede acceder a cada documento desde el índice y volver al índice pulsando la cabecera de QuantSupport. Cada ficha también se distribuye por separado.

La fuente de referencia es [QuantSupport en la revisión 32a57a7d](https://github.com/jmelo11/quantsupport/tree/32a57a7d1b445c1809a982e68e9ef58b55e3a3fe). El inventario comprende los 20 tipos de operación de la biblioteca de Rust, la distinción entre forward con entrega y NDF, los pagos programables y los métodos comunes de mercado, valoración y riesgo. La disponibilidad de cada producto en una interfaz concreta debe comprobarse contra la versión de esa interfaz. El MDD 23 describe el registro contractual del futuro genérico y su importe nominal. El motor revisado carece de un valorador para ese producto.

## Estado y uso

Borrador para validación independiente. Los datos de los ejemplos son hipotéticos. Los controles y las actuaciones de seguimiento son propuestas. Quedan pendientes la identificación de la entidad y la jurisdicción, la asignación de responsables, la validación con datos representativos, el contraste de precios y la aprobación del uso y sus límites.

Cada documento tiene cuatro páginas y catorce secciones. El orden permite revisar la finalidad, la descripción económica, el alcance y las hipótesis antes de estudiar la formulación, el ejemplo cuantitativo, los datos de entrada, las convenciones, el cálculo y las sensibilidades. La última página recoge limitaciones, pruebas ejecutadas, seguimiento y código de referencia.

## Inventario

| MDD | Documento individual | Método o alcance |
|---|---|---|
| 01 | [Depósito a tasa fija](docs/MDD-01-deposito-a-tasa-fija.pdf) | Descuento del desembolso, los intereses y la devolución del capital |
| 02 | [Swap fijo-variable](docs/MDD-02-swap-fijo-variable.pdf) | Proyección de tasas y descuento de los flujos de ambas patas |
| 03 | [Swap de índice a un día (OIS)](docs/MDD-03-swap-de-indice-a-un-dia-ois.pdf) | Acumulación diaria de observaciones y descuento de cupones |
| 04 | [Swap de base](docs/MDD-04-swap-de-base.pdf) | Proyección de dos índices y descuento de sus flujos netos |
| 05 | [Futuro de tasa de interés](docs/MDD-05-futuro-de-tasa-de-interes.pdf) | Cotización a partir de la tasa implícita del periodo contractual |
| 06 | [Caplet y floorlet](docs/MDD-06-caplet-y-floorlet.pdf) | Black de 1976 y opciones sobre bonos en el modelo de Hull y White |
| 07 | [Cap y floor](docs/MDD-07-cap-y-floor.pdf) | Suma de opciones de periodo valoradas con Black o Hull y White |
| 08 | [Swaption europea](docs/MDD-08-swaption-europea.pdf) | Hull y White de un factor con descomposición de Jamshidian |
| 09 | [Bono a tasa fija](docs/MDD-09-bono-a-tasa-fija.pdf) | Descuento con diferencial Z y cálculo de rendimiento |
| 10 | [Bono escalonado con rescate anticipado](docs/MDD-10-bono-escalonado-con-rescate-anticipado.pdf) | Hull-White de un factor con ejercicio óptimo del emisor |
| 11 | [Nota a tasa flotante (FRN)](docs/MDD-11-nota-a-tasa-flotante-frn.pdf) | Proyección del índice y descuento de flujos de la nota |
| 12 | [Préstamo con prepago](docs/MDD-12-prestamo-con-prepago.pdf) | Proyección de cobros con amortización, prepago y recuperación |
| 13 | [Swap de incumplimiento crediticio (CDS)](docs/MDD-13-swap-de-incumplimiento-crediticio-cds.pdf) | Primas y protección con probabilidades de supervivencia |
| 14 | [Simulación conjunta con el modelo LGM](docs/MDD-14-simulacion-conjunta-con-el-modelo-lgm.pdf) | Factores gaussianos de tasas y evolución lognormal de precios |
| 15 | [Exposición, CVA, DVA, FVA y CS01](docs/MDD-15-exposicion-cva-dva-fva-y-cs01.pdf) | Revaloración por escenario y agregación de exposición neta |
| 16 | [Swap de divisas fijo contra variable](docs/MDD-16-swap-de-divisas-fijo-contra-variable.pdf) | Descuento de flujos en dos monedas con garantía común |
| 17 | [Swap de base entre divisas](docs/MDD-17-swap-de-base-entre-divisas.pdf) | Proyección de dos índices y descuento por moneda |
| 18 | [Forward de divisas con entrega](docs/MDD-18-forward-de-divisas-con-entrega.pdf) | Paridad cubierta de tasas de interés y descuento por moneda |
| 19 | [Forward sin entrega de divisas (NDF)](docs/MDD-19-forward-sin-entrega-de-divisas-ndf.pdf) | Liquidación por diferencias con fijación observada o proyectada |
| 20 | [Opción europea de divisas](docs/MDD-20-opcion-europea-de-divisas.pdf) | Garman–Kohlhagen con descuento en las dos monedas |
| 21 | [Forward de renta variable](docs/MDD-21-forward-de-renta-variable.pdf) | Precio a plazo por financiación y dividendos, con descuento al pago |
| 22 | [Opción europea de renta variable](docs/MDD-22-opcion-europea-de-renta-variable.pdf) | Fórmula de Black y Monte Carlo con trayectorias almacenadas |
| 23 | [Futuro genérico de renta variable](docs/MDD-23-futuro-generico-de-renta-variable.pdf) | Registro contractual y cálculo del nominal sin modelo de valoración |
| 24 | [Pagos contingentes programables](docs/MDD-24-pagos-contingentes-programables.pdf) | Evaluación por escenario y suavizado de pagos discontinuos |
| 25 | [Calibración de curvas de tasas](docs/MDD-25-calibracion-de-curvas-de-tasas.pdf) | Construcción multicurva por dependencias y método de Newton |
| 26 | [Calibración de Hull-White](docs/MDD-26-calibracion-de-hull-white.pdf) | Ajuste por instrumento y revaloración con volatilidad por tramos |
| 27 | [Diferenciación automática y riesgo](docs/MDD-27-diferenciacion-automatica-y-riesgo.pdf) | Derivadas directas y propagación por función implícita |
| 28 | [Curvas de supervivencia](docs/MDD-28-curvas-de-supervivencia.pdf) | Calibración secuencial de intensidades de incumplimiento a CDS |
| 29 | [Superficies y cubos de volatilidad](docs/MDD-29-superficies-y-cubos-de-volatilidad.pdf) | Interpolación lineal por coordenadas de la volatilidad cotizada |
| 30 | [Mercado proyectado a una fecha futura](docs/MDD-30-mercado-proyectado-a-una-fecha-futura.pdf) | Evolución determinista de curvas, observaciones y volatilidades |

## Reproducción de los PDF

El conjunto se construyó con Python 3.12 en Linux, XeLaTeX, Fontconfig, Open Sans, Noto Serif, DejaVu Sans Mono y Latin Modern Math. En Debian o Ubuntu se necesitan los paquetes de TeX Live para XeTeX, las fuentes recomendadas y los paquetes de fuentes correspondientes. Las fórmulas se componen con XeLaTeX y se incorporan al PDF en formato vectorial. Los ficheros JSON y la plantilla TeX son entradas de confianza del proceso de compilación.

Desde la raíz del repositorio se ejecutan estos comandos.

~~~bash
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r requirements.txt
python3 tools/examples.py
python3 tools/build.py
python3 tools/verify.py
~~~

El directorio src/ contiene el contenido técnico, las expresiones LaTeX y las referencias por documento. La plantilla tex/equations.tex define la composición matemática. El programa tools/build.py mantiene la guía y la maquetación. Los PDF se escriben en docs/. La comprobación compara cada página de las fichas con la del volumen, revisa enlaces internos y referencias al código y verifica la presencia de las fórmulas vectoriales.

## Evidencia del motor

El registro [passed.txt](evidence/passed.txt) enumera las 930 pruebas de biblioteca superadas en la revisión indicada. [references.json](evidence/references.json) relaciona cada una de las 60 pruebas citadas con su nombre completo y su línea de código. Dos pruebas por documento ilustran aspectos específicos del comportamiento. Su alcance es el descrito en cada ficha. La comprobación aritmética compara 32 resultados de los ejemplos con cálculos en Python y admite el redondeo indicado. Ambas comprobaciones son distintas de una validación independiente sobre una cartera.

Para actualizar la evidencia se necesita el repositorio de Rust en la revisión indicada, limpio y ubicado en ../quantsupport o en la ruta suministrada a la opción --engine. El directorio build/ se reserva para resultados intermedios.

~~~bash
mkdir -p build
cargo test --manifest-path ../quantsupport/Cargo.toml --locked -p quantsupport --lib > build/rust.log 2>&1
python3 tools/evidence.py --engine ../quantsupport --log build/rust.log
python3 tools/examples.py > evidence/examples.txt
python3 tools/build.py
python3 tools/verify.py
~~~

Los enlaces externos remiten a archivos y líneas en la revisión exacta de GitHub. Su consulta requiere acceso al código fuente. Para documentar otra versión se deben revisar los supuestos, los ejemplos, los productos cubiertos y las referencias antes de cambiar la revisión en el generador y renovar la evidencia.
