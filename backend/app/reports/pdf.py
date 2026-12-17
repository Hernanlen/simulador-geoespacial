"""Informes en PDF: uno por situación y otro completo con los tres riesgos de una zona.

Todas las cifras salen del cálculo. Lo que no sale del modelo (qué revisar en terreno, el texto de la
IA local) va en su propio apartado y lo dice.
"""

from __future__ import annotations

import io
from datetime import datetime
from functools import lru_cache
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.collections import LineCollection
from matplotlib.colors import BoundaryNorm, LightSource, ListedColormap
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import CondPageBreak, Flowable, Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import text

from ..ai.explain import narrative, where
from ..ai.interpret import describe
from ..config import settings
from ..db import engine
from ..engine.model import HAZARD_LABEL, LEVELS, LEVER_LABEL
from ..fmt import num, people
from ..scenario import Run, Scenario, execute
from ..situations import CHECKLIST, SITUATIONS, overview, scenario_for
from ..store import Store

RAMP = ["#f8e3d8", "#eba787", "#d06a41", "#a03c1e", "#5f1a0c"]  # una sola escala: «muy bajo» casi desaparece
LESS, MORE, INK, MUTED, LINE = "#257de0", "#dc3c3d", "#1b2226", "#5f6b70", "#d9dfe1"
NAVY, PLANE = "#10263f", "#eef3f6"
READING = {
    "landslide": "Este índice señala laderas donde se juntan pendiente, suelo débil, lluvia intensa y poca vegetación. Un valor alto pide revisar "
                 "drenaje y estabilidad antes de la época de lluvias; no anuncia un deslizamiento ni dice cuándo ocurriría.",
    "drought": "Este índice señala lugares donde la lluvia del año no compensa lo que el clima evapora y el suelo retiene poca agua. Un valor alto "
               "pide revisar reservas y demanda; no mide el nivel real de represas ni pozos.",
    "heat": "Este índice señala lugares donde coinciden temperatura alta, superficie construida y falta de sombra vegetal. Compara zonas entre sí: "
            "en el altiplano el calor se siente sobre todo por la radiación, que este índice no mide.",
}
CONDITIONS = {
    "landslide": (("rain_mm", "Lluvia del evento", "mm", 0), ("veg", "Cobertura vegetal", "%", 0), ("built", "Superficie construida", "%", 1)),
    "drought": (("ppt", "Lluvia del año", "mm", 0), ("pet", "Evaporación potencial", "mm", 0), ("veg", "Cobertura vegetal", "%", 0)),
    "heat": (("tmax", "Temperatura máxima", "°C", 1), ("built", "Superficie construida", "%", 1), ("veg", "Cobertura vegetal", "%", 0)),
}
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 8, "axes.edgecolor": LINE, "text.color": INK,
                     "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED, "axes.spines.top": False,
                     "axes.spines.right": False, "svg.fonttype": "none"})


@lru_cache(maxsize=2)
def _lines(_version: str, epsg: int, layer: str, kinds: tuple[str, ...]) -> list[np.ndarray]:
    """Vías en coordenadas de la rejilla, para dibujarlas sobre el mapa."""
    with engine.connect() as cx:
        rows = cx.execute(text("SELECT ST_AsGeoJSON(ST_Transform(geom, :e), 0)::json->'coordinates' AS c FROM overlays "
                               "WHERE layer = :l AND kind = ANY(:k) AND GeometryType(geom) = 'LINESTRING'"),
                          {"e": epsg, "l": layer, "k": list(kinds)}).all()
    return [np.array(r.c) for r in rows]


def _png(fig, width_mm: float) -> Image:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=190, bbox_inches="tight", facecolor="white")
    w, h = fig.get_size_inches()
    plt.close(fig)
    buf.seek(0)
    img = Image(buf)
    scale = width_mm * mm / img.imageWidth
    img.drawWidth, img.drawHeight = img.imageWidth * scale, img.imageHeight * scale
    return img


def _map(run: Run, values: np.ndarray, *, diff: bool, top: list[dict], title: str, width: float = 84, legend: bool = True) -> Image:
    from pyproj import Transformer

    g, s = run.store.grid, run.store
    shape, cell = (g["rows"], g["cols"]), g["cell_m"]
    t = Transformer.from_crs(4326, g["epsg"], always_xy=True)
    x0, y1 = g["x0"], g["y1"]
    extent = (x0, x0 + shape[1] * cell, y1 - shape[0] * cell, y1)
    # Encuadre: la zona con algo de aire alrededor, con proporción acotada para que entre en la página.
    rows, cols = np.divmod(s.pos[run.mask], shape[1])
    whole = run.mask.mean() > 0.95
    pad = 3 if whole else max(5, int(0.25 * max(np.ptp(rows), np.ptp(cols))))
    view = np.array([x0 + (cols.min() - pad) * cell, x0 + (cols.max() + pad + 1) * cell,
                     y1 - (rows.max() + pad + 1) * cell, y1 - (rows.min() - pad) * cell], "f8")
    w, h = view[1] - view[0], view[3] - view[2]
    if h < 0.8 * w:
        view[2:] += np.array([-1, 1]) * (0.8 * w - h) / 2
    elif w < 0.9 * h:
        view[:2] += np.array([-1, 1]) * (0.9 * h - w) / 2
    w, h = view[1] - view[0], view[3] - view[2]
    fig, ax = plt.subplots(figsize=(4.6, 4.6 * h / w + 0.35))
    height = s.on_grid(s.static["elevation"])
    shade = LightSource(315, 45).hillshade(np.nan_to_num(height), vert_exag=1.2, dx=cell, dy=cell)
    shade = np.where(np.isnan(height), np.nan, shade)
    ax.imshow(shade, cmap="gray", extent=extent, vmin=-0.6, vmax=1.1, alpha=0.55, interpolation="bilinear")
    img = s.on_grid(np.where(run.mask, values, np.nan))
    if diff:
        lim = max(float(np.nanmax(np.abs(img))), 1.0)
        cmap = matplotlib.colors.LinearSegmentedColormap.from_list("d", [LESS, "#efefef", MORE])
        im = ax.imshow(img, cmap=cmap, vmin=-lim, vmax=lim, extent=extent, alpha=0.8, interpolation="nearest")
        bar = fig.colorbar(im, ax=ax, orientation="horizontal", fraction=0.035, pad=0.025)
        bar.set_label("Cambio del índice (puntos)")
    else:
        im = ax.imshow(img, cmap=ListedColormap(RAMP), norm=BoundaryNorm([0, 20, 40, 60, 80, 100.01], 5), extent=extent,
                       alpha=0.8, interpolation="nearest")
        bar = fig.colorbar(im, ax=ax, orientation="horizontal", fraction=0.035, pad=0.025, ticks=[10, 30, 50, 70, 90])
        bar.ax.set_xticklabels(LEVELS)
    bar.outline.set_visible(False)
    bar.ax.tick_params(length=0)
    if not legend:
        bar.remove()
    main = ("motorway", "trunk") if whole else ("motorway", "trunk", "primary")
    roads = _lines(s.version, g["epsg"], "roads", main)
    ax.add_collection(LineCollection(roads, colors="white", linewidths=0.9, alpha=0.75))
    ax.add_collection(LineCollection(roads, colors=INK, linewidths=0.35, alpha=0.8))
    for i, p in enumerate(top[:5], 1):
        x, y = t.transform(*p["center"])
        ax.plot(x, y, "o", ms=10, mfc=INK, mec="white", mew=1.1)
        ax.annotate(str(i), (x, y), xytext=(0, -0.4), textcoords="offset points", color="white", ha="center", va="center", fontsize=6.5, fontweight="bold")
    if run.outline and not whole:
        from shapely import transform
        from shapely.geometry import shape as geo

        z = transform(geo(run.outline), lambda p: np.column_stack(t.transform(p[:, 0], p[:, 1])))
        for part in getattr(z, "geoms", [z]):
            if part.geom_type == "Polygon":
                ax.plot(*part.exterior.xy, color=INK, lw=1.4)
    ax.set_xlim(view[0], view[1])
    ax.set_ylim(view[2], view[3])
    km = next(k for k in (1, 2, 5, 10, 20, 50, 100) if k * 1000 > 0.12 * w or k == 100)
    bx, by = view[0] + 0.04 * w, view[2] + 0.035 * h
    ax.plot([bx, bx + km * 1000], [by, by], color=INK, lw=2.2, solid_capstyle="butt")
    ax.text(bx, by + 0.012 * h, f"{km} km", fontsize=7)
    ax.set_xticks([])
    ax.set_yticks([])
    for sp in ax.spines.values():
        sp.set_visible(False)
    # En un mapa pequeño la letra se reduce con él: se compensa para que el título siga legible.
    ax.set_title(title, loc="left", fontsize=9 * 84 / width, fontweight="bold")
    return _png(fig, width)


def _bars(items: list[dict], title: str, *, signed: bool) -> Image:
    items = items[::-1]
    v = [i["points"] for i in items]
    slots = max(len(items), 3)  # con una sola barra, que no salga gigante
    fig, ax = plt.subplots(figsize=(4.4, 0.45 + 0.34 * slots))
    ax.barh([i["label"] for i in items], v, height=0.55, color=[(MORE if x > 0 else LESS) if signed else RAMP[2] for x in v])
    span = max(max(map(abs, v)), 0.1)
    for y, x in enumerate(v):
        label = (("+" if x > 0 else "") if signed else "") + num(x)
        ax.text(x + (0.02 if x >= 0 else -0.02) * span, y, label, va="center", ha="left" if x >= 0 else "right", fontsize=8)
    ax.axvline(0, ymin=1 - len(items) / slots, color=MUTED, lw=0.8)
    ax.set_ylim(len(items) - slots - 0.5, len(items) - 0.5)
    ax.set_xlim(min(0, min(v)) - (0.2 * span if min(v) < 0 else 0), max(0, max(v)) + 0.2 * span)
    ax.xaxis.set_visible(False)
    ax.tick_params(axis="y", length=0)
    for side in ("bottom", "left"):
        ax.spines[side].set_visible(False)
    ax.set_title(title, loc="left", fontsize=9, fontweight="bold", x=0)
    return _png(fig, 84)


def _shifts(rows: list[dict], year: int) -> Image:
    """Las seis situaciones sobre la escala 0-100: antes, después y rango probable."""
    fig, ax = plt.subplots(figsize=(8.6, 2.5))
    for y, x in enumerate(reversed(rows)):
        lo, hi = x["range"]
        ax.plot([lo, hi], [y, y], color="#c9dbe6", lw=9, solid_capstyle="butt", zorder=1)
        ax.plot([x["base"], x["scenario"]], [y, y], color=INK, lw=1.6, zorder=2)
        ax.plot(x["base"], y, "o", ms=5.5, mfc="white", mec=INK, mew=1.4, zorder=3)
        ax.plot(x["scenario"], y, "o", ms=9, mfc=RAMP[min(int(x["scenario"] // 20), 4)], mec=INK, mew=1.2, zorder=4)
        ax.text(hi + 1.2, y, num(x["scenario"]), va="center", fontsize=8.5, fontweight="bold")
    ax.set_yticks(range(len(rows)), [SITUATIONS[x["key"]]["title"] for x in reversed(rows)])
    ax.set_xlim(0, 100)
    ax.set_ylim(-0.6, len(rows) - 0.4)
    ax.set_xticks([0, 20, 40, 60, 80, 100])
    ax.grid(axis="x", color=LINE, lw=0.6)
    ax.set_axisbelow(True)
    ax.tick_params(length=0)
    for side in ("bottom", "left"):
        ax.spines[side].set_visible(False)
    ax.set_title(f"Índice medio con las condiciones de {year} (blanco) y con cada situación (color)", loc="left", fontsize=9, fontweight="bold", x=0)
    return _png(fig, 172)


def _legend() -> Table:
    """Escala de niveles compartida por varios mapas."""
    cells = [x for c, name in zip(RAMP, LEVELS) for x in ("", Paragraph(name, SMALL))]
    marks = [("BACKGROUND", (2 * i, 0), (2 * i, 0), colors.HexColor(c)) for i, c in enumerate(RAMP)]
    return Table([cells], colWidths=[7 * mm, 18 * mm] * 5, rowHeights=[3.2 * mm], hAlign="LEFT", style=[
        *marks, ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0), ("LEFTPADDING", (0, 0), (-1, -1), 4)])


def _history(s: dict, year: int) -> Image:
    h = s["history"]
    fig, ax = plt.subplots(figsize=(4.4, 1.9))
    ax.plot(h["years"], h["values"], color=RAMP[2], lw=2, solid_joinstyle="round")
    i = h["years"].index(year)
    ax.plot(year, h["values"][i], "o", ms=7, color=RAMP[2], mec="white", mew=1.5)
    ax.annotate(f"{year}: {num(h['values'][i])}", (year, h["values"][i]), xytext=(0, 8), textcoords="offset points",
                ha="right" if i > len(h["years"]) * 0.8 else "center", fontsize=8)
    ax.grid(axis="y", color=LINE, lw=0.6)
    ax.set_axisbelow(True)
    ax.margins(y=0.25)
    ax.yaxis.set_major_formatter(lambda v, _: num(v, 0 if np.ptp(h["values"]) > 4 else 1))
    ax.spines["left"].set_visible(False)
    ax.tick_params(length=0)
    ax.set_title("Índice base por año, sin cambios simulados", loc="left", fontsize=9, fontweight="bold")
    return _png(fig, 84)


def _st(name: str, **kw) -> ParagraphStyle:
    return ParagraphStyle(name, **{"fontName": "Helvetica", "fontSize": 9.5, "leading": 13.5, "textColor": colors.HexColor(INK), **kw})


BODY, SMALL = _st("b", spaceAfter=4), _st("s", fontSize=7.5, leading=10, textColor=colors.HexColor(MUTED))
H1, H2 = _st("h1", fontName="Helvetica-Bold", fontSize=19, leading=23), _st("h2", fontName="Helvetica-Bold", fontSize=11.5, leading=15, spaceBefore=10, spaceAfter=4, keepWithNext=1)
RIGHT = _st("r", alignment=TA_RIGHT)


def _table(rows: list[list], widths: list[float], numeric: set[int]) -> Table:
    head = [Paragraph(f"<b>{escape(c)}</b>", _st("th", fontSize=8, alignment=TA_RIGHT if i in numeric else 0)) for i, c in enumerate(rows[0])]
    body = [[Paragraph(escape(str(c)), _st("td", fontSize=8.5, leading=11, alignment=TA_RIGHT if i in numeric else 0)) for i, c in enumerate(r)] for r in rows[1:]]
    t = Table([head, *body], colWidths=[w * mm for w in widths], repeatRows=1)
    t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, 0), 0.8, colors.HexColor(INK)), ("LINEBELOW", (0, 1), (-1, -1), 0.4, colors.HexColor(LINE)),
                           ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                           ("LEFTPADDING", (0, 0), (-1, -1), 2), ("RIGHTPADDING", (0, 0), (-1, -1), 4)]))
    return t


class Flag(Flowable):
    """Bandera del código marítimo con la inicial del riesgo: Delta, Sierra o Charlie."""

    BANDS = {"landslide": ("#f5c400", "#1a4f9c", "#f5c400"), "drought": ("#ffffff",),
             "heat": ("#1a4f9c", "#ffffff", "#d3222a", "#ffffff", "#1a4f9c")}

    def __init__(self, hazard: str, size: float = 26) -> None:
        super().__init__()
        self.hazard, self.width, self.height = hazard, size, size

    def draw(self) -> None:
        c, n = self.canv, self.width
        bands = self.BANDS[self.hazard]
        for i, color in enumerate(bands):
            c.setFillColor(colors.HexColor(color))
            c.rect(0, n - (i + 1) * n / len(bands), n, n / len(bands), stroke=0, fill=1)
        if self.hazard == "drought":
            c.setFillColor(colors.HexColor("#1a4f9c"))
            c.rect(n * 0.28, n * 0.28, n * 0.44, n * 0.44, stroke=0, fill=1)
        c.setStrokeColor(colors.HexColor("#b9c4cc"))
        c.setLineWidth(0.5)
        c.rect(0, 0, n, n, stroke=1, fill=0)


PLAIN = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]


def _two(a, b) -> Table:
    return Table([[a, b]], colWidths=[87 * mm, 87 * mm], style=PLAIN)


def _header(title: str, sub: str, flags: list[str]) -> Table:
    white = colors.white
    text_ = [Paragraph(escape(title).replace("La Paz", "La\u00a0Paz"), _st("ht", fontName="Helvetica-Bold", fontSize=18, leading=22, textColor=white)),
             Paragraph(escape(sub), _st("hs", fontSize=8.5, leading=12, textColor=colors.HexColor("#c9d9e4")))]
    cells = [text_, *[Flag(h) for h in flags]]
    return Table([cells], colWidths=[(174 - 13 * len(flags)) * mm, *[13 * mm] * len(flags)], style=[
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(NAVY)), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (0, 0), 12), ("LEFTPADDING", (1, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 10), ("BOTTOMPADDING", (0, 0), (-1, -1), 11)])


def _figures(items: list[tuple[str, str, str]]) -> Table:
    """Cifras principales: valor grande, qué es y con qué se compara."""
    big = _st("fb", fontName="Helvetica-Bold", fontSize=17, leading=21, textColor=colors.HexColor(NAVY))
    cells = [[Paragraph(escape(v), big), Paragraph(f"<b>{escape(k)}</b>", _st("fk", fontSize=8, leading=10.5)), Paragraph(escape(n), SMALL)] for v, k, n in items]
    return Table([cells], colWidths=[174 / len(items) * mm] * len(items), style=[
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(PLANE)), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("LINEBEFORE", (1, 0), (-1, -1), 0.6, colors.white), ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 9)])


def _conditions(run: Run) -> Table:
    r, m = run.result, run.mask
    rows = [["Condición media en la zona", "Base", "Escenario"]]
    for key, label, unit, digits in CONDITIONS[run.scenario.hazard]:
        scale = 100 if unit == "%" else 1
        rows.append([label, *[f"{num(float(getattr(st, key)[m].mean()) * scale, digits)} {unit}" for st in (r.base_state, r.state)]])
    return _table(rows, [44, 20, 20], {1, 2})


def _checklist(hazard: str, title: str = "Qué revisar en terreno") -> list:
    return [Paragraph(title, H2), *[Paragraph(escape(x), _st("li", leftIndent=10, bulletIndent=0, spaceAfter=2), bulletText="•") for x in CHECKLIST[hazard]],
            Paragraph("Lista general de buenas prácticas. No sale del modelo ni evalúa esta zona en particular.", SMALL)]


def _zones_table(run: Run, k: int = 10, name: str = "Comparación") -> list:
    label, rows = run.breakdown()
    if not rows:
        return []
    changed = np.abs(run.result.delta).max() > 0.05
    head = ["", label.capitalize(), "Índice", *(["Cambio"] if changed else []), "Área alta (km²)", "Personas en área alta"]
    body = [[i, z["name"].removeprefix("Provincia "), num(z["index"]), *([num(z["delta"])] if changed else []), num(z["high_km2"]), people(z["people"])] for i, z in enumerate(rows[:k], 1)]
    widths = [7, 63, 20, 20, 28, 36] if changed else [7, 73, 24, 32, 38]
    title = f"{name} entre {label}" + (f": los {k} más altos de {len(rows)}" if len(rows) > k else "")
    return [KeepTogether([Paragraph(title, H2), _table([head, *body], widths, set(range(2, len(head))))])]


def _sources(store: Store) -> list:
    return [Paragraph("Fuentes", H2), *[Paragraph(f"<b>{escape(x['name'])}</b>. {escape(x['provider'])}. {escape(x['license'])}. Versión {escape(x['version'])}, "
                                                  f"{escape(x['period'])}.", SMALL) for x in store.sources]]


def _render(story: list, *, title: str, foot: str) -> bytes:
    buf = io.BytesIO()

    def footer(c, doc):
        c.saveState()
        c.setFont("Helvetica", 7)
        c.setFillColor(colors.HexColor(MUTED))
        c.drawString(18 * mm, 10 * mm, foot)
        c.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Página {doc.page}")
        c.restoreState()

    SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm - 6, rightMargin=18 * mm - 6, topMargin=14 * mm, bottomMargin=18 * mm,
                      title=title, author="Observatorio de riesgos de La Paz").build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


LIMITS = "El índice ordena zonas por condiciones favorables al riesgo. No es una probabilidad ni reemplaza un estudio de campo o geotécnico."


def build(run: Run, s: dict, ai_text: str | None, situation: str | None = None) -> bytes:
    sc, r, store = run.scenario, run.result, run.store
    active = sc.levers.active()
    name, place = HAZARD_LABEL[sc.hazard], where(run)
    # El título de la situación solo vale si el escenario es de verdad ese.
    spec = SITUATIONS.get(situation or "")
    if spec and (spec["hazard"] != sc.hazard or sc.levers != scenario_for(situation, sc.year, None).levers):
        spec = None
    now = datetime.now(ZoneInfo("America/La_Paz"))
    idx, hk, pop = s["index"], s["high_km2"], s["population"]
    changes = ", ".join(describe(k, getattr(sc.levers, k)) for k in active) or "Sin cambios: condiciones observadas"
    title = f"{spec['title']}: {run.zone_name}" if spec else f"{name} en {place}"
    versus = (lambda b: f"antes {b}") if active else (lambda b: "condiciones observadas")
    story = [
        _header(title, f"{name}  ·  año base {sc.year}  ·  {changes}  ·  {now:%d/%m/%Y %H:%M}", [sc.hazard]), Spacer(1, 6),
        _figures([
            (num(idx["scenario"]), "Índice medio, de 0 a 100", f"{versus(num(idx['base']))}; rango {num(idx['range'][0])} a {num(idx['range'][1])}"),
            (f"{num(hk['scenario'], 0 if hk['scenario'] >= 100 else 1)} km²", "En nivel alto o muy alto", f"{versus(num(hk['base'], 0 if hk['base'] >= 100 else 1) + ' km²')}"),
            (people(pop["high"]), "Personas en esa área", f"{versus(people(pop['high_base']))}; de {people(pop['total'])} en la zona"),
            (s["confidence"]["level"], "Confianza", "motivos al final"),
        ]),
        Paragraph("Hallazgos", H2), *[Paragraph(escape(p), BODY) for p in ([spec["text"]] if spec else []) + narrative(run, s)],
        Paragraph(READING[sc.hazard], _st("rd", fontSize=8.5, leading=12, textColor=colors.HexColor(MUTED), spaceBefore=3)),
    ]
    if ai_text:
        story += [Paragraph("Resumen redactado por la IA local", H2), Paragraph(escape(ai_text), BODY),
                  Paragraph(f"Modelo {escape(settings.ollama_model)}. Texto generado a partir de los hallazgos anteriores; puede tener errores de redacción: si difieren, valen los hallazgos.", SMALL)]
    shifted = bool(active) and np.abs(r.delta).max() > 0.05
    maps = _map(run, r.index, diff=False, top=s["top"], title="Índice del escenario" if active else "Índice")
    story += [Spacer(1, 6), KeepTogether([_two(maps, _map(run, r.delta, diff=True, top=[], title="Cambio frente a la base") if shifted else [_history(s, sc.year), Spacer(1, 8), _conditions(run)])])]
    effects = [e for e in s["effects"] if abs(e["points"]) >= 0.05]
    factors = _bars(s["factors"], "Puntos que aporta cada factor", signed=False)
    if effects:
        story += [KeepTogether([Paragraph("Por qué este resultado", H2), _two(factors, _bars(effects, "Puntos que cambió cada variable", signed=True))])]
        story += [KeepTogether([Paragraph("Condiciones e historia", H2), _two(_conditions(run), _history(s, sc.year))])]
    else:
        story += [KeepTogether([Paragraph("Por qué este resultado", H2), factors])]
    story += _zones_table(run)
    if s["top"]:
        rows = [["", "Lugar", "Municipio", "Índice", "Cambio", "Prioridad", "Personas", "Factor principal"]]
        for i, t in enumerate(s["top"], 1):
            rows.append([i, t["place"], t["municipality"], num(t["index"], 0), num(t["delta"]), num(t["priority"], 0),
                         people(t["population"]), t["factors"][0]["label"]])
        story += [KeepTogether([Paragraph("Puntos críticos", H2), _table(rows, [7, 37, 32, 15, 16, 17, 17, 33], {3, 4, 5, 6}),
                                Paragraph("La prioridad combina el índice con la población y el tiempo al hospital más cercano. Cada fila es una celda de 500 m.", SMALL)])]
    story += [KeepTogether(_checklist(sc.hazard)),
              KeepTogether([Paragraph("Confianza y límites", H2), Paragraph(f"Confianza {s['confidence']['level'].lower()}. " + " ".join(map(escape, s["confidence"]["reasons"])), BODY),
                            Paragraph(LIMITS, BODY)]),
              KeepTogether([Paragraph("Trazabilidad", H2),
                            _table([["Dato", "Valor"], ["Ejecución", run.id], ["Versión de datos", store.version], ["Huella del resultado", run.result_hash[:32]],
                                    *[[LEVER_LABEL[k], describe(k, getattr(sc.levers, k)).removeprefix(LEVER_LABEL[k]).strip()] for k in type(sc.levers).model_fields]], [50, 124], set())]),
              *_sources(store)]
    return _render(story, title=title, foot=f"Ejecución {run.id}  ·  datos {store.version}")


def build_full(store: Store, year: int, zone) -> tuple[str, bytes]:
    """(nombre de archivo, PDF) con los tres riesgos y las seis situaciones de una zona."""
    table = overview(store, year, zone)
    now = datetime.now(ZoneInfo("America/La_Paz"))
    base = {h: execute(store, Scenario(hazard=h, year=year, zone=zone)) for h in HAZARD_LABEL}
    run0, s0 = base["landslide"]
    place = run0.zone_name
    worst = max(table["rows"], key=lambda x: x["scenario"] - x["base"])
    story = [
        _header(f"Informe de riesgos: {place}", f"Tres riesgos y seis situaciones  ·  año base {year}  ·  {num(table['zone']['km2'], 0)} km²  ·  "
                f"{people(s0['population']['total'])} habitantes  ·  {now:%d/%m/%Y %H:%M}", list(HAZARD_LABEL)), Spacer(1, 6),
        _figures([(num(s["index"]["scenario"]), f"{HAZARD_LABEL[h]}, índice medio", f"rango {num(s['index']['range'][0])} a {num(s['index']['range'][1])}; confianza {s['confidence']['level'].lower()}")
                  for h, (_, s) in base.items()]),
        Paragraph("Qué cambia en cada situación", H2),
        _table([["Situación", "Riesgo", "Base", "Índice", "Cambio", "Área alta (km²)", "Personas"],
                *[[SITUATIONS[x["key"]]["title"], HAZARD_LABEL[x["hazard"]], num(x["base"]), num(x["scenario"]), ("+" if x["scenario"] > x["base"] else "") + num(x["scenario"] - x["base"]),
                   num(x["high_km2"]), people(x["people"])] for x in table["rows"]]], [58, 28, 15, 16, 17, 21, 19], {2, 3, 4, 5, 6}),
        Paragraph(f"La situación que más mueve el índice aquí es «{SITUATIONS[worst['key']]['title']}». Los índices de riesgos distintos no se comparan entre sí: cada uno tiene su propia escala de factores. "
                  "Las situaciones son supuestos para explorar, no pronósticos.", _st("nt", fontSize=8.5, leading=12, spaceBefore=4)),
        Spacer(1, 8), _shifts(table["rows"], year), Spacer(1, 10),
        Table([[_map(run, run.result.index, diff=False, top=[], title=HAZARD_LABEL[h], width=56, legend=False) for h, (run, _) in base.items()]], colWidths=[58 * mm] * 3, style=PLAIN),
        Spacer(1, 4), _legend(),
    ]
    for h, (run, s) in base.items():
        rows = [x for x in table["rows"] if x["hazard"] == h]
        story += [PageBreak(), Table([[Flag(h, 20), Paragraph(HAZARD_LABEL[h], H1)]], colWidths=[10 * mm, 164 * mm], style=[*PLAIN, ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]),
                  Spacer(1, 4), Paragraph(READING[h], BODY), *[Paragraph(escape(p), BODY) for p in narrative(run, s)], Spacer(1, 4),
                  KeepTogether([_two(_map(run, run.result.index, diff=False, top=s["top"], title=f"Índice en {year}"),
                                     [_history(s, year), Spacer(1, 6), _bars(s["factors"], "Puntos que aporta cada factor", signed=False)])])]
        for x in rows:
            spec = SITUATIONS[x["key"]]
            sit_run, sit = execute(store, scenario_for(x["key"], year, zone))
            story += [KeepTogether([Paragraph(escape(spec["title"]), H2), Paragraph(escape(spec["text"]), BODY),
                                    *[Paragraph(escape(p), BODY) for p in narrative(sit_run, sit)[:2]]])]
    tables = [t for h, (run, _) in base.items() for t in _zones_table(run, 8, HAZARD_LABEL[h])]
    if tables:
        story += [PageBreak(), Paragraph("Comparación dentro de la zona", H1), Paragraph(f"Índice medio con las condiciones de {year}.", BODY), *tables]
    story += [PageBreak(), Paragraph("Qué revisar en terreno", H1), *[KeepTogether(_checklist(h, HAZARD_LABEL[h])) for h in HAZARD_LABEL],
              CondPageBreak(60 * mm), Paragraph("Confianza y límites", H2),
              *[Paragraph(f"<b>{HAZARD_LABEL[h]}</b>: confianza {s['confidence']['level'].lower()}. " + " ".join(map(escape, s["confidence"]["reasons"])), BODY) for h, (_, s) in base.items()],
              Paragraph(LIMITS, BODY),
              KeepTogether([Paragraph("Trazabilidad", H2),
                            _table([["Cálculo", "Ejecución"], *[[f"{HAZARD_LABEL[h]}, condiciones de {year}", run.id] for h, (run, _) in base.items()],
                                    *[[SITUATIONS[x["key"]]["title"], x["run_id"]] for x in table["rows"]], ["Versión de datos", store.version]], [90, 84], set())]),
              *_sources(store)]
    pdf = _render(story, title=f"Informe de riesgos: {place}", foot=f"Informe completo  ·  datos {store.version}")
    return f"informe_completo_{year}_{run0.id}.pdf", pdf
