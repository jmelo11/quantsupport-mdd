"""Build the individual MDDs and the searchable, bookmarked consolidated edition."""
import json
import math
import os
import re
import subprocess
import unicodedata

import fitz
from PIL import Image, ImageChops
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from evidence import BASE, ROOT, SHA, inventory

BUILD = ROOT / "build"
BUILD.mkdir(exist_ok=True)
DOCS = ROOT / "docs"
DOCS.mkdir(exist_ok=True)
W, H = A4
L, R = 47, W - 47
WIDTH = R - L
INK, TEAL, MUTE = "#12364B", "#006E69", "#466073"
SOFT, LINE, GOLD, PAPER = "#EBF5F3", "#C7DAD8", "#955C30", "#FFFFFF"
F, B, D, M = "Open", "OpenB", "Serif", "Mono"
for name, font in [(F, "Open Sans"), (B, "Open Sans:style=Bold"),
                   (D, "Noto Serif"), (M, "DejaVu Sans Mono")]:
    path = subprocess.check_output(["fc-match", "-f", "%{file}", font], text=True)
    pdfmetrics.registerFont(TTFont(name, path))

items = inventory()
evidence = json.loads((ROOT / "evidence/references.json").read_text())
assert evidence["commit"] == SHA
refs = evidence["references"]
passed = set((ROOT / "evidence/passed.txt").read_text().splitlines())
assert len(passed) == 930 and all(v["test"] in passed for v in refs.values())


def formulas():
    equations = [eq for a in items for eq, _ in a["math"] + [[a["example"]["eq"], ""]]]
    tex = (ROOT / "tex/equations.tex").read_text().replace(
        "%FORMULAS%", "\n".join(r"\(\displaystyle " + eq + r"\)\newpage" for eq in equations))
    (BUILD / "math.tex").write_text(tex)
    subprocess.run(["xelatex", "-no-shell-escape", "-interaction=nonstopmode", "-halt-on-error",
                    "math.tex"], check=True, cwd=BUILD,
                    env=dict(os.environ, SOURCE_DATE_EPOCH="1798243200", FORCE_SOURCE_DATE="1"),
                    stdout=(BUILD / "tex-output.log").open("w"))
    assert "Missing character" not in (BUILD / "math.log").read_text()
    doc = fitz.open(BUILD / "math.pdf")
    assert len(doc) == len(equations)
    boxes = {}
    for page, eq in zip(doc, equations):
        pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), colorspace=fitz.csGRAY)
        mask = ImageChops.invert(Image.frombytes("L", (pix.width, pix.height), pix.samples))
        box = fitz.Rect(mask.getbbox()) / 2
        assert page.rect.contains(box + (-2, -2, 2, 2)), eq
        boxes[eq] = (page.number, box + (-1, -1, 1, 1))
    return doc, boxes


def span(s, font, size):
    return pdfmetrics.stringWidth(s, font, size)


def lines(s, width, font, size):
    rows = []
    line = ""
    for word in s.split():
        trial = line + " " + word if line else word
        if span(trial, font, size) > width and line:
            rows.append(line)
            line = word
        else:
            line = trial
    return rows + [line]


def draw(x, y, s, font=F, size=10, color=INK, width=None, right=False):
    if width and span(s, font, size) > width:
        size *= width / span(s, font, size)
        if size < 7:
            raise ValueError((s, size))
    pen.setFont(font, size)
    pen.setFillColor(HexColor(color))
    (pen.drawRightString if right else pen.drawString)(x, H - y - size, s)


def para(y, s, x=L, w=WIDTH, size=10.6, color=INK, font=F, lead=1.48):
    for line in lines(s, w, font, size):
        draw(x, y, line, font, size, color, w)
        y += size * lead
    return y


def rect(x, y, w, h, color):
    pen.setFillColor(HexColor(color))
    pen.rect(x, H - y - h, w, h, fill=1, stroke=0)


def rule(y, x=L, w=WIDTH, color=LINE, h=0.65):
    rect(x, y, w, h, color)


def link(x, y, s, url, w=WIDTH, size=8.6):
    draw(x, y, s, M, size, TEAL, w)
    pen.linkURL(url, (x, H-y-size-3, x+min(w, span(s, M, size)), H-y+2), relative=0)


def start(item, page, title=None, label=None):
    draw(L, 29, "QuantSupport", B, 11)
    draw(L+93, 31, " /    DOCUMENTACIÓN DE MODELOS", B, 8, TEAL)
    draw(R, 30, "MDD–" + item["id"] + "     /     " + item["family"].upper(), B, 8.3, TEAL, 250, True)
    rule(54)
    if title:
        draw(L, 76, title, D, 22.8, INK, WIDTH)
        draw(L, 114, label or item["title"], B, 9.4, TEAL, WIDTH)
    rule(782)
    draw(L, 794, "v0.1    /    Borrador para validación independiente", F, 8.4, MUTE)
    draw(R, 794, "MDD–" + item["id"] + "      •      " + str(page) + "  /  4", B, 8.4, TEAL, right=True)


def finish(y):
    assert y <= 777, (pen.getPageNumber(), y)
    pen.showPage()


def heading(y, number, title):
    draw(L, y+3, number, B, 9.6, TEAL)
    draw(L+26, y, title, B, 13.1)
    return y+26


def table(y, rows, heads, widths, size=9.35):
    assert abs(sum(widths)-WIDTH) < .1
    for i, row in enumerate([heads] + rows):
        fonts = [B if not i or j == 0 else F for j in range(len(row))]
        fs = size if i else 8.4
        height = max(len(lines(s, w-18, font, fs)) for s, w, font in zip(row, widths, fonts))*fs*1.35+13
        rect(L, y, WIDTH, height, INK if not i else "#F2F6F6" if i%2 else PAPER)
        x = L
        for s, w, font in zip(row, widths, fonts):
            para(y+5, s, x+9, w-18, fs, PAPER if not i else INK, font, 1.35)
            x += w
        y += height
        rule(y)
    return y


def equation(y, expression, index=None, height=40):
    page, clip = boxes[expression]
    factor = min(1.13, (WIDTH-72)/clip.width, height/clip.height)
    if factor < .76:
        print("Small equation", round(factor, 2), expression)
    w, h = factor*clip.width, factor*clip.height
    top = y + (height-h)/2
    x = L + (WIDTH-w)/2
    placements.append((pen.getPageNumber()-1, fitz.Rect(x, top, x+w, top+h), page, clip))
    if index:
        draw(R, y+height/2-5, f"({index})", F, 8.9, TEAL, right=True)
    return y+height


def front(a):
    start(a, 1)
    draw(L, 83, "DOCUMENTO DE DESARROLLO DE MODELO     /     " + a["id"], B, 8.7, GOLD)
    draw(L, 110, a["title"], D, 25.8, INK, WIDTH)
    draw(L, 157, a["engine"], B, 11.6, TEAL, WIDTH)
    rect(L, 198, WIDTH, 56, SOFT)
    rect(L, 198, 3, 56, TEAL)
    draw(L+14, 206, "IMPLEMENTACIÓN DE REFERENCIA", B, 8, TEAL)
    draw(L+14, 225, "   /   ".join(a["types"]), M, 9.4, INK, WIDTH-23)
    y = 282
    blocks = [("01", "Finalidad y uso previsto", "purpose"), ("02", "Descripción económica", "contract"),
              ("03", "Alcance de la implementación", "scope"), ("04", "Hipótesis del modelo", "assumptions")]
    size = 10.85
    while True:
        height = sum(len(lines(a[k], WIDTH, F, size))*size*1.49+26 for _, _, k in blocks)
        if height < 400:
            break
        size -= .15
    gap = (439-height)/3
    for num, title, key in blocks:
        y = para(heading(y, num, title), a[key], size=size, lead=1.49) + gap
    rule(743)
    draw(L, 753, "Repositorio de referencia    /    jmelo11/quantsupport", F, 8.6, MUTE)
    link(R-215, 753, SHA, BASE.replace("/blob/", "/tree/"), 215)
    finish(y-gap)


def theory(a):
    start(a, 2, "Formulación y ejemplo numérico")
    y = heading(151, "05", "Especificación matemática")
    e = a["example"]
    n = len(a["math"])
    size = 10.4 if n == 3 else 10.0
    while True:
        paragraphs = sum(len(lines(txt, WIDTH, F, size))*size*1.43 for _, txt in a["math"])
        panel = sum(len(lines(e[k], WIDTH-36, F, size))*size*1.43 for k in ("setup", "reading"))+103
        gap = (758-y-panel-paragraphs-44*n)/n
        if gap >= 10:
            break
        size -= .15
    assert size > 8.9
    for i, (eq, text) in enumerate(a["math"], 1):
        y = equation(y, eq, i, 41)
        y = para(y+3, text, size=size, lead=1.43)
        rule(y+gap*.6)
        y += gap
    rect(L, y, WIDTH, panel, SOFT)
    rect(L, y, 3, panel, TEAL)
    draw(L+18, y+12, "06     EJEMPLO ILUSTRATIVO", B, 9, TEAL)
    y = para(y+34, e["setup"], L+18, WIDTH-36, size, lead=1.43)
    y = equation(y+5, e["eq"], height=43)
    y = para(y+4, e["reading"], L+18, WIDTH-36, size, lead=1.43)
    finish(y)


def implementation(a):
    start(a, 3, "Datos, implementación y riesgo")
    y = heading(148, "07", "Datos de entrada y controles propuestos")
    size = 9.4
    widths = [108, 198, WIDTH-306]
    while True:
        height = sum(max(len(lines(s, w-18, B if j == 0 else F, size))
                         for j, (s, w) in enumerate(zip(row, widths)))*size*1.35+13 for row in a["inputs"])
        if height <= 248:
            break
        size -= .15
    assert size > 7.8, (a["id"], size)
    y = table(y, a["inputs"], ["VARIABLE", "DEFINICIÓN Y UNIDAD", "CONTROL DE CALIDAD"], widths, size)
    size = 10.15
    while True:
        height = (sum(len(lines(s, WIDTH, F, size)) for s in [a["conventions"], a["risk"]])
                  + sum(len(lines(s, WIDTH-26, F, size)) for s in a["steps"]))*size*1.4+3*26+2*6
        gap = (762-y-height)/3
        if gap > 10:
            break
        size -= .15
    assert size > 8.4, (a["id"], size)
    y = para(heading(y+gap, "08", "Convenciones"), a["conventions"], size=size, lead=1.4)
    y = heading(y+gap, "09", "Secuencia de cálculo")
    for i, text in enumerate(a["steps"], 1):
        draw(L+1, y, str(i)+".", B, size, TEAL)
        y = para(y, text, L+26, WIDTH-26, size, lead=1.4)+6
    y = para(heading(y+gap-6, "10", "Sensibilidades e interpretación"), a["risk"], size=size, lead=1.4)
    finish(y)


def controls(a):
    start(a, 4, "Limitaciones y verificación")
    y = heading(148, "11", "Riesgos del modelo y medidas propuestas")
    y = table(y, a["limits"], ["LIMITACIÓN", "IMPACTO Y MEDIDA DE CONTROL"], [207, WIDTH-207], 9.5)
    y = heading(y+20, "12", "Pruebas de implementación superadas")
    for path, name, description in a["checks"]:
        info = refs[path+"#"+name]
        link(L, y, name, BASE+path+"#L"+str(info["line"]))
        y = para(y+15, description, size=9.65, lead=1.36)+10
    y = para(heading(y+6, "13", "Seguimiento propuesto"), a["monitor"], size=10.05, lead=1.4)
    y = heading(max(y+18, 660), "14", "Código de referencia")
    for path in a["source"]:
        link(L, y, path, BASE+path)
        y += 16
    draw(L, 750, "Las pruebas verifican el código. La validación independiente y la aprobación de uso están pendientes.", F, 8.6, GOLD, WIDTH)
    finish(y)


def render():
    global pen, placements, boxes
    math_pdf, boxes = formulas()
    placements = []
    pen = Canvas(str(BUILD/"body.pdf"), pagesize=A4, invariant=True)
    for a in items:
        front(a)
        theory(a)
        implementation(a)
        controls(a)
    pen.save()
    body = fitz.open(BUILD/"body.pdf")
    for number, area, page, clip in placements:
        body[number].show_pdf_page(area, math_pdf, page, clip=clip)
    body.save(BUILD/"render.pdf", garbage=4, deflate=True)
    return body


GUIDE_SIZE = 8
EDITION = "Documentos de desarrollo de modelos"
NAV = []


def guide_start(n, title, caption):
    draw(L, 29, "QuantSupport", B, 11)
    draw(L+93, 31, " /    DOCUMENTACIÓN DE MODELOS", B, 8, TEAL)
    draw(R, 30, "MDD–00     /     GUÍA DE LECTURA", B, 8.3, TEAL, right=True)
    rule(54)
    draw(L, 76, title, D, 23.8, INK, WIDTH)
    draw(L, 117, caption, B, 9.4, TEAL, WIDTH)
    rule(782)
    draw(L, 794, "v0.1    /    Borrador para validación independiente", F, 8.4, MUTE)
    draw(R, 794, f"MDD–00      •      {n}  /  {GUIDE_SIZE}", B, 8.4, TEAL, right=True)


def cover():
    navy, light, mint = "#0C293C", "#DFEFED", "#83D7C8"
    rect(0, 0, W, H, navy)
    draw(L, 46, "QuantSupport", B, 15, PAPER)
    draw(R, 50, "FINANZAS CUANTITATIVAS      /      MDD", B, 9, mint, right=True)
    rule(87, color="#386374")
    rect(L, 133, 34, 3, "#D5A376")
    draw(L, 156, "Documentos de", D, 36, PAPER)
    draw(L, 207, "desarrollo de modelos", D, 36, PAPER, WIDTH)
    draw(L, 278, "Valoración de instrumentos financieros y medición de riesgos", F, 13.6, light, WIDTH)
    draw(L, 308, "Metodología, implementación y evidencia de pruebas", F, 13.6, light)
    for i in range(75):
        v = i/74
        pen.setLineWidth(.48 if i%7 else .96)
        pen.setStrokeColor(HexColor(("#478F95", "#69B2AC", "#78C6BC", "#8ADACE")[int(3.9*v)]))
        def curve_point(u):
            return (W*u, H-(514+58*(2*v-1)+60*math.sin(5.3*u+2.9*v)-20*math.cos(10*u-1.6*v)
                            -58*math.exp(-((u-.71+.27*v)/.19)**2)*math.sin(v*math.pi)))
        p = pen.beginPath()
        p.moveTo(*curve_point(0))
        for j in range(1, 150):
            p.lineTo(*curve_point(j/149))
        pen.drawPath(p)
    rule(674, color="#386374")
    for x, val, desc in [(L,"30","documentos técnicos"), (L+181,"60","pruebas citadas"), (L+348,"20","tipos de operación")]:
        draw(x, 691, val, D, 21, PAPER)
        draw(x, 727, desc, F, 9.5, mint)
    rule(765, color="#386374")
    draw(L, 783, "BORRADOR PARA VALIDACIÓN INDEPENDIENTE", B, 8.5, light)
    draw(R, 783, "DICIEMBRE 2026     /     v0.1", B, 8.5, mint, right=True)
    pen.showPage()


def governance():
    guide_start(2, "Alcance y estado de la revisión", "Base documental del inventario de modelos de QuantSupport")
    y = para(155, "El expediente cubre los 20 tipos de operación identificados en el motor de referencia, los pagos contingentes programables y los métodos comunes de calibración y riesgo. El forward con entrega y el NDF se documentan por separado porque difieren sus flujos y sus exposiciones.", size=11.2)
    y = table(y+22, [
        ["Versión", "0.1  /  26 de diciembre de 2026. Primera edición para revisión técnica."],
        ["Fuente primaria", "Implementación de QuantSupport y pruebas unitarias del motor de Rust. Cada documento enlaza a la revisión analizada."],
        ["Evidencia disponible", "930 pruebas de biblioteca superadas. Se citan 60 pruebas distintas y se comprueba por separado la aritmética de 32 resultados en 30 ejemplos."],
        ["Estado de uso", "Pendiente de validación independiente, asignación de responsables y aprobación en la entidad que vaya a utilizar el modelo."],
    ], ["CAMPO", "REGISTRO"], [144, WIDTH-144], 9.9)
    y = heading(y+27, "01", "Contenido de cada documento")
    for page, title in [
        ("1", "Finalidad, descripción económica, alcance de la implementación e hipótesis."),
        ("2", "Formulación matemática y ejemplo numérico con unidades e interpretación."),
        ("3", "Datos, controles propuestos, convenciones, cálculo y sensibilidades."),
        ("4", "Limitaciones, evidencia de pruebas, seguimiento y código de referencia.")]:
        draw(L, y, "Pág. "+page, B, 9.5, TEAL)
        y = para(y, title, L+50, WIDTH-50, 10.1)+8
    y = heading(y+13, "02", "Condiciones para su uso")
    y = para(y, "La entidad debe precisar jurisdicción, cartera, materialidad, calidad de datos y límites de uso. La aprobación requiere comparaciones con precios independientes, evidencia en períodos de tensión, dictamen de validación y un registro de excepciones. El documento 23 describe únicamente el contrato y el nominal de un futuro genérico.", size=10.4)
    draw(L, 737, "REVISIÓN DEL MOTOR", B, 8.3, TEAL)
    link(L+111, 737, SHA, BASE.replace("/blob/", "/tree/"), size=9.4)
    assert y <= 733
    finish(y)


def contents(page):
    guide_start(page, "Índice de documentos  /  " + ("I" if page==3 else "II"),
                "Tasas, renta fija y riesgo de contraparte" if page==3 else
                "Divisas, renta variable, productos estructurados y modelos comunes")
    draw(L, 155, "MDD", B, 8.1, MUTE)
    draw(L+43, 155, "PRODUCTO O MODELO", B, 8.1, MUTE)
    draw(R, 155, "PÁGINA", B, 8.1, MUTE, right=True)
    y = 173
    for i in range((page-3)*15, (page-2)*15):
        a = items[i]
        start_page = GUIDE_SIZE+4*i
        rule(y)
        draw(L, y+9, a["id"], B, 10.4, TEAL)
        draw(L+43, y+4, a["title"], B, 10.5, INK, WIDTH-90)
        draw(L+43, y+19, a["engine"], F, 8.8, MUTE, WIDTH-90)
        draw(R, y+10, str(start_page+1), B, 10.2, TEAL, right=True)
        NAV.append((page-1, fitz.Rect(L, y, R, y+37), start_page))
        y += 37
    rule(y)
    draw(L, 744, "La paginación del índice corresponde a la edición consolidada. Cada documento conserva su numeración interna.", F, 8.3, MUTE, WIDTH)
    finish(y)


def dependencies():
    guide_start(5, "Relación entre productos y modelos", "Aplicación de los métodos comunes según el instrumento y el objetivo de valoración")
    y = table(155, [
        ["01–05", "Tasas lineales y futuros de tasa", "25, 27, 30", "Separar descuento, proyección, fijaciones y convención de la cotización."],
        ["06–08", "Opciones sobre tasas", "25–27, 29", "Reconciliar el modelo de valoración con la convención normal o lognormal de la prima."],
        ["09–11", "Bonos y notas", "25–27", "Distinguir precio por 100, interés corrido y valor monetario. En rescates, comprobar decisiones de ejercicio."],
        ["12–13", "Préstamos y protección de crédito", "25, 27, 28", "Separar prepago voluntario, amortización contractual y probabilidad de incumplimiento."],
        ["14–15", "Simulación y ajustes de valoración", "25–29", "Alinear factores, correlaciones, garantía, compensación y entidad de referencia."],
        ["16–20", "Productos en divisas", "25, 27, 29, 30", "Confirmar orientación del par, descuento por moneda y fechas de fijación y pago. La opción exige volatilidad."],
        ["21–23", "Renta variable", "25, 27, 29, 30", "Distinguir financiación y dividendos. El futuro genérico queda fuera de los modelos de valoración."],
        ["24", "Pagos programables", "14, 15, 27", "Verificar condiciones de pago por trayectoria y cuantificar el efecto del suavizado."],
    ], ["MDD", "FAMILIA", "CONSULTAR", "PUNTO DE REVISIÓN"], [52, 124, 84, WIDTH-260], 9.1)
    y = para(heading(y+26, "03", "Uso de los documentos comunes"), "Las referencias indican los métodos que conviene consultar según el uso. Una valoración con curvas ya construidas puede omitir la calibración local. Si el cálculo incorpora riesgo de mercado, se debe conservar la relación entre las cotizaciones originales y los parámetros que recibe cada producto.", size=10.45)
    y = para(y+13, "Las fórmulas se expresan desde la perspectiva indicada en cada ficha. El signo, la moneda y la escala deben verificarse antes de agregar resultados de distintos productos. Las magnitudes ilustrativas usan datos hipotéticos.", size=10.45)
    finish(y)


def validation():
    guide_start(6, "Plan de validación independiente", "Pruebas y responsabilidades propuestas para una entidad usuaria")
    y = para(153, "Antes de evaluar el desempeño, el responsable de riesgo de modelo debe fijar la cartera de contraste, los criterios de aceptación y los umbrales de materialidad. Los resultados se deben conservar por operación y por factor de riesgo.", size=10.8)
    y = table(y+19, [
        ["Concepto y alcance", "Validación independiente", "Derivar los flujos desde las confirmaciones y justificar hipótesis, medida de valoración y exclusiones."],
        ["Comparación de precios", "Control de valoración", "Comparar con cotizaciones independientes o una segunda implementación. Informar sesgo, error absoluto y percentiles por plazo y liquidez."],
        ["Sensibilidades", "Riesgo de mercado", "Variar cada dato en ambas direcciones con varios tamaños de perturbación. Conservar los contratos y recalibrar cuando corresponda."],
        ["Estabilidad", "Desarrollo y validación", "Aumentar trayectorias o resolución de malla. Separar error de simulación, discretización y tolerancia del ajuste."],
        ["Tensión y límites", "Riesgo de modelo", "Evaluar tasas negativas, volatilidad extrema, pérdida de liquidez y datos faltantes según el modelo. Registrar fallos y usos excluidos."],
        ["Decisión", "Órgano de aprobación", "Documentar reservas, restricciones, responsables y fecha de revisión. Mantener el historial de cambios y el dictamen independiente."],
    ], ["REVISIÓN", "FUNCIÓN PROPUESTA", "EVIDENCIA REQUERIDA"], [104, 119, WIDTH-223], 9.5)
    y = para(heading(y+24, "04", "Tratamiento de incidencias"), "Si un precio supera la tolerancia aprobada, preservar el corte, aislar la operación y revisar los datos antes de modificar el modelo. Si el error persiste, cuantificar el efecto en la cartera, elevarlo al responsable de riesgo y restringir el uso hasta documentar su resolución.", size=10.5)
    y = para(y+13, "Cada cambio material de algoritmo, fuente de mercado o convención requiere una comparación entre versiones con los mismos datos, una revisión del impacto y una nueva decisión de uso.", size=10.5)
    finish(y)


def glossary():
    guide_start(7, "Convenciones de lectura", "Fechas, unidades y magnitudes de riesgo")
    y = table(154, [
        ["Cómputo de días", "Regla que convierte dos fechas en una fracción de año. ACT/360 y ACT/365 dividen los días naturales transcurridos por 360 y 365, respectivamente."],
        ["Devengo", "Período en el que se genera el interés contractual. Su fracción de año puede diferir del tiempo utilizado para descontar o modelar la volatilidad."],
        ["Fijación y pago", "La fijación determina la referencia aplicable. La fecha de pago establece cuándo se liquida. Un flujo ya fijado puede seguir expuesto a descuento."],
        ["Nominal y cotización", "El precio por 100, la prima monetaria y la cotización de un futuro tienen escalas distintas. Para pasar a moneda se debe aplicar la unidad del contrato."],
        ["Punto básico", "Una variación de 0,0001 en una tasa decimal. Un punto porcentual de volatilidad equivale a 0,01 cuando la volatilidad se expresa en decimal."],
        ["Delta y vega", "Derivadas locales del precio respecto del subyacente y de la volatilidad, respectivamente. Para comparar con escenarios se debe identificar qué parámetros permanecen fijos."],
        ["CVA, DVA y FVA", "Ajustes por crédito de contraparte, crédito propio y financiación. Confirmar el signo antes de combinar las magnitudes de pérdida, beneficio y coste."],
        ["CS01", "Cambio de valor asociado a un punto básico de prima crediticia. Deben especificarse el vencimiento perturbado, la recalibración y la convención de signo."],
        ["Garantía y compensación", "El acuerdo de garantía determina las reglas de colateral. La agregación neta exige delimitar las operaciones que pueden compensarse jurídicamente."],
    ], ["TÉRMINO", "INTERPRETACIÓN"], [136, WIDTH-136], 9.65)
    y = para(y+24, "La notación se define en cada documento. Las cifras se presentan con coma decimal y los importes ilustrativos se redondean solo al final de cada operación.", size=10.4)
    finish(y)


def sources():
    guide_start(8, "Evidencia y bibliografía técnica", "Criterios de reproducción y referencias metodológicas")
    y = para(heading(153, "05", "Alcance de las comprobaciones"), "Los nombres de las pruebas enlazan con su definición en el código de referencia. Se conservan el identificador de la revisión y el listado de las pruebas superadas en el directorio evidence. Los vínculos a GitHub requieren acceso al repositorio de origen.", size=10.45)
    y = para(y+12, "La comprobación numérica independiente de los ejemplos utiliza aritmética de Python. Para aproximaciones acepta media unidad del último decimal mostrado y un margen adicional de 0,000000001 por aritmética de coma flotante. Las pruebas no miden el desempeño de una cartera real ni la adecuación a una jurisdicción concreta.", size=10.45)
    y = heading(y+24, "06", "Referencias para el contraste metodológico")
    for group, ref in [
        ("06–08, 22", "Black, F. (1976). The pricing of commodity contracts. Journal of Financial Economics, 3, 167–179."),
        ("08, 10, 26", "Hull, J. y White, A. (1990). Pricing interest-rate-derivative securities. The Review of Financial Studies, 3(4), 573–592."),
        ("13, 28", "O’Kane, D. (2008). Modelling Single-name and Multi-name Credit Derivatives. Wiley."),
        ("14, 15, 22", "Glasserman, P. (2004). Monte Carlo Methods in Financial Engineering. Springer."),
        ("18–20", "Garman, M. B. y Kohlhagen, S. W. (1983). Foreign currency option values. Journal of International Money and Finance, 2(3), 231–237."),
        ("22", "Black, F. y Scholes, M. (1973). The Pricing of Options and Corporate Liabilities. Journal of Political Economy, 81(3), 637–654."),
        ("25–26", "Brigo, D. y Mercurio, F. (2006). Interest Rate Models — Theory and Practice. Segunda edición. Springer."),
        ("27", "Giles, M. y Glasserman, P. (2006). Smoking adjoints. Risk, 19(1), 88–92."),
    ]:
        rule(y)
        draw(L, y+8, group, B, 9.4, TEAL)
        y = para(y+7, ref, L+80, WIDTH-80, 9.45, lead=1.35)+9
    rule(y)
    y = para(y+15, "Las referencias aportan contexto teórico. La especificación operativa se basa en los archivos y pruebas identificados en cada documento.", size=9.9, color=MUTE)
    finish(y)


def write(document, path, title):
    document.set_metadata({"title": title, "author": "QuantSupport",
                           "subject": "Desarrollo de modelos financieros · v0.1",
                           "keywords": "MDD, modelos financieros, valoración, riesgos"})
    document.save(path, garbage=4, deflate=True, no_new_id=True)


def slug(title):
    plain = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    return re.sub("[^a-z0-9]+", "-", plain.lower()).strip("-")


def assemble(body):
    global pen
    assert [a["id"] for a in items] == [f"{i:02}" for i in range(1,31)]
    pen = Canvas(str(BUILD/"guide.pdf"), pagesize=A4, invariant=True)
    cover()
    governance()
    contents(3)
    contents(4)
    dependencies()
    validation()
    glossary()
    sources()
    pen.save()
    guide = fitz.open(BUILD/"guide.pdf")
    toc = [[1, "Guía e índice", 1]]
    for n, title in enumerate(["Alcance", "Índice I", "Índice II", "Relación entre productos y modelos",
                               "Plan de validación", "Convenciones de lectura", "Evidencia y bibliografía"], 2):
        toc.append([2, title, n])
    guide.set_toc(toc)
    write(guide, DOCS/"MDD-00-guia.pdf", "Guía e índice")
    master = fitz.open()
    master.insert_pdf(guide)
    master.insert_pdf(body)
    rows = []
    for i, a in enumerate(items):
        title = "MDD–" + a["id"] + "   " + a["title"]
        part = fitz.open()
        part.insert_pdf(body, from_page=4*i, to_page=4*i+3)
        titles = [a["title"], "Formulación y ejemplo", "Datos, implementación y riesgo", "Limitaciones y verificación"]
        part.set_toc([[1, t, j+1] for j,t in enumerate(titles)])
        filename = "MDD-"+a["id"]+"-"+slug(a["title"])+".pdf"
        write(part, DOCS/filename, title)
        rows.append(f'| {a["id"]} | [{a["title"]}](docs/{filename}) | {a["engine"]} |')
        offset = GUIDE_SIZE+4*i
        toc.append([1, title, offset+1])
        for j in range(1,4):
            toc.append([2, titles[j], offset+j+1])
        for j in range(4):
            NAV.append((offset+j, fitz.Rect(L, 23, L+245, 51), 2 if i<15 else 3))
    for page, area, target in NAV:
        master[page].insert_link({"kind":fitz.LINK_GOTO,"from":area,"page":target,"to":fitz.Point(0,0)})
    master.set_toc(toc)
    write(master, DOCS/"QuantSupport-MDD.pdf", EDITION)
    (BUILD/"inventory.md").write_text("\n".join(rows)+"\n")
    print(f"{len(items)} MDDs, {len(master)} pages, {len(boxes)} vector equations")


if __name__ == "__main__":
    assemble(render())
