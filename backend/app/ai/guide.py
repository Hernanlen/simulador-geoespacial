"""Lo que Lana sabe explicar sin calcular nada. Es texto escrito a mano, no generado."""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..engine.model import Hazard
from .interpret import VARIABLES, fold


@dataclass(frozen=True)
class Topic:
    key: str
    pattern: str          # sobre texto sin tildes y en minúsculas
    text: str
    ask: tuple[str, ...] = ()


TOPICS: tuple[Topic, ...] = (
    Topic("quien", r"\b(quien eres|como te llamas|tu nombre|eres (una|un)|que eres|presentate)\b",
          "Soy Lana, la ovejita guía del observatorio. Traduzco tus preguntas a simulaciones, te leo los resultados y te llevo por el mapa. "
          "Las cifras que doy salen del modelo, no de mi cabeza; cuando improviso con la IA local, lo aviso.",
          ("¿Qué puedes hacer?", "¿Qué municipio tiene más riesgo de deslizamiento?")),
    Topic("ayuda", r"\b(que puedes hacer|que sabes hacer|ayuda|ayudame|como (funciona|te uso|se usa|empiezo|uso)|instrucciones|que te puedo (preguntar|pedir)|para que sirve)\b",
          "Puedes pedirme cuatro cosas. Simular: «aumenta la lluvia 30 % en Obrajes». Comparar zonas: «¿qué distrito tiene más riesgo de calor?». "
          "Explicar: «¿por qué hay riesgo en Palca?». Y sacar el informe: «dame el PDF».",
          ("Aumenta la lluvia 40 % en Cotahuma", "¿Dónde hay más sequía?", "Dame el PDF")),
    Topic("indice", r"\b(que (es|significa|mide) (el |un )?(indice|numero|puntaje)|indice|puntaje|como se (calcula|mide)|formula|pesos?)\b",
          "El índice va de 0 a 100 y ordena los lugares según lo favorables que son sus condiciones para el riesgo. Suma factores con un peso fijo, "
          "como pendiente, suelo, lluvia, vegetación y construcción. No es una probabilidad: 80 no significa «80 % de que ocurra».",
          ("¿Qué significan los niveles?", "¿Qué tan confiable es?")),
    Topic("niveles", r"\b(nivel(es)?|muy alto|que (color|colores)|leyenda|colores)\b",
          "Hay cinco niveles de 20 puntos cada uno: muy bajo, bajo, medio, alto y muy alto. En el mapa, cuanto más oscuro, más alto. "
          "Cuando hablo de «nivel alto» cuento las celdas con 60 puntos o más."),
    Topic("confianza", r"\b(confia\w*|fiable|exact\w*|precis(o|a|ion)|incertidumbre|margen|seguro que|acierta\w*|valida\w*|puedo creer\w*)\b",
          "Cada resultado trae un rango y una confianza. El modelo de deslizamiento se comparó con el mapa de amenaza del municipio, el de sequía con "
          "satélites y el de calor con la temperatura nocturna; los resultados, también los flojos, están en «Método y datos». "
          "El de deslizamiento sirve para comparar laderas cercanas; para comparar la ciudad con la cordillera no acertó más que el azar.",
          ("¿Qué datos usa?", "¿Qué límites tiene?")),
    Topic("prioridad", r"\b(prioridad|priorizar|priorizacion|puntos? criticos?)\b",
          "La prioridad toma el índice y le da más peso donde vive más gente y donde el hospital queda más lejos. Sirve para decidir por dónde empezar: "
          "una ladera muy peligrosa sin habitantes tiene índice alto y prioridad baja."),
    Topic("datos", r"\b(que datos|datos|fuentes?|de donde (sale|salen|viene|vienen|sacas)|satelite\w*|informacion usa)\b",
          "Todo sale de datos abiertos: relieve Copernicus, vegetación MODIS, lluvia CHIRPS y ERA5, clima TerraClimate, superficie urbana del DLR, "
          "población HRSL, vías y hospitales de OpenStreetMap y la geología del municipio de La Paz. La lista con licencias y fechas está en «Método y datos».",
          ("¿Qué tan confiable es?",)),
    Topic("limites", r"\b(limit(e|es|aciones)|no (puede|sirve|hace)|pronostic\w*|predic\w*|prediccion|va a (pasar|ocurrir|llover)|tiempo real|manana)\b",
          "No pronostico: no puedo decirte si mañana habrá un deslizamiento. Comparo condiciones y respondo «qué pasaría si». Trabajo con celdas de 500 m, "
          "así que no veo una casa ni un muro en particular, y no reemplazo un estudio geotécnico ni las alertas oficiales."),
    Topic("inundacion", r"\b(inundaci\w*|riada\w*|desborde\w*|granizo|granizada\w*|helada\w*|sismo\w*|terremoto\w*|incendio\w*)\b",
          "Ese riesgo no está en el modelo. Trabajo con tres: deslizamiento, sequía y calor urbano. Prefiero decírtelo a inventarte una cifra."),
    Topic("pdf_como", r"\b(como|donde) .*(pdf|informe|descarg\w*|export\w*)\b",
          "Dime «dame el PDF» y te preparo el informe de lo que estás viendo. También puedes abrir «Informes» y descargar uno por cada situación, "
          "o uno completo con los tres riesgos de la zona. Los datos salen en CSV y GeoJSON.",
          ("Dame el PDF", "Dame el informe completo")),
    Topic("compartir", r"\b(compart\w*|enlace|link|guardar|guardad\w*|cuenta|registr\w*)\b",
          "«Compartir» copia un enlace que abre este mismo escenario, sin cuenta. Si entras con una cuenta puedes guardar escenarios y crear alertas."),
    Topic("alertas", r"\b(alertas?|avis(o|os|ame)|notific\w*|monitor\w*)\b",
          "En «Alertas» dibujas un área y eliges un umbral, por ejemplo 40 mm de lluvia prevista. El sistema revisa el pronóstico cada pocas horas y te "
          "avisa dentro de la aplicación. No reemplaza a las alertas oficiales."),
    Topic("zona_como", r"\b(como|donde) .*(dibuj\w*|eleg\w*|elij\w*|seleccion\w*|marc\w*)\b|\bdibujar\b",
          "En el panel izquierdo, en «Zona», busca un barrio, distrito, municipio o provincia, o usa «Dibujar área» y «Radio» sobre el mapa. "
          "Los cambios se aplican solo dentro de esa zona."),
    Topic("cobertura", r"\b(que (zonas|municipios|provincias|lugares|area) (cubre\w*|abarca\w*|incluye\w*|hay|tienes|conoces)|cobertura|hasta donde|todo el departamento|que (zonas|municipios|provincias) )\b",
          "Cubro todo el departamento de La Paz: sus 20 provincias y 87 municipios, del altiplano sur y el lago Titicaca a los Yungas y el norte amazónico. "
          "En la ciudad llego a más detalle, con los macrodistritos y barrios de La Paz y los catorce distritos de El Alto. Lejos de ella los datos son más "
          "gruesos y casi no hay con qué comprobar el resultado.",
          ("Llévame de recorrido", "¿Qué provincia tiene más sequía?")),
    Topic("recorrido", r"\b(recorrido|recorrer|pasea\w*|paseo|travesia|tour|llevame)\b",
          "Vamos. La travesía pasa zona por zona, acerca el mapa y te dice el índice de cada una. Puedes pausarla cuando algo te llame la atención."),
    Topic("grieta", r"\b(grietas?|se (esta )?(mueve|moviendo|hundiendo|cayendo)|mi casa|emergencia\w*|evacua\w*|peligro ahora|que hago si)\b"
          r"|\b(viv\w+|casa|vivienda|vecin\w+|terreno|lote|constru\w+)\b.*\b(junto|cerca|al lado|al borde|al pie|encima|debajo)\b.*\b(barranc\w*|ladera\w*|quebrada\w*|talud\w*|cerro\w*|rio|precipicio)\b"
          r"|\b(es|son|esta|estoy|estamos|estan|sera) (\w+ ){0,2}(segur[oa]s?|a salvo|en (peligro|riesgo))\b",
          "Si ves grietas nuevas, puertas que ya no cierran o agua que brota de la ladera, aléjate del talud y avisa a la unidad de gestión de riesgos de tu "
          "municipio o a los servicios de emergencia. No esperes a lo que diga este mapa: no observa en tiempo real ni distingue una casa, y un índice bajo no "
          "significa que un lugar sea seguro. Para saber si una vivienda está en peligro hace falta que la revise un técnico."),
    Topic("gracias", r"^\W*(gracias|muchas gracias|genial|perfecto|buenisimo|ok|listo|vale|chau|adios)\b",
          "Con gusto. Aquí estaré, rumiando datos."),
    Topic("hola", r"^\W*(hola|buen(os|as)? (dias|tardes|noches)|hey|que tal|beee*)\b",
          "Beee… ¡hola! Soy Lana. Pregúntame por una zona, pídeme una simulación o di «ayuda» y te cuento qué puedo hacer.",
          ("¿Qué puedes hacer?", "¿Dónde hay más riesgo de deslizamiento?", "Llévame de recorrido")),
)

# Por qué pesa cada factor. Debe contar lo mismo que hace `engine/model.py`.
FACTORS: dict[Hazard, str] = {
    "landslide": "La pendiente y el tipo de suelo son la base: en terreno plano el índice casi desaparece. Encima se suman la lluvia acumulada frente a la que suele "
                 "soportar el lugar, la falta de vegetación, porque las raíces sujetan el suelo, y la construcción en ladera, porque corta el talud y concentra el agua.",
    "drought": "Sube cuando llueve menos de lo que el clima evapora. También cuenta la vegetación y los bofedales, que retienen agua, y el consumo de la gente que vive en cada celda. "
               "Con más temperatura se evapora más, así que el índice sube aunque llueva igual.",
    "heat": "Suma la temperatura máxima, la superficie construida, que guarda calor y lo suelta de noche, y la falta de vegetación, que quita sombra y humedad. "
            "Al construir sobre un área verde cambian dos factores a la vez.",
}


def about_factors(text: str) -> bool:
    """Pregunta por qué o cómo influye una variable en general, no por un resultado."""
    t = fold(text)
    return bool(re.match(r"^\W*(y )?(por ?que|como (afecta|influye)|explica\w* (por ?que|como))\b", t)
                and any(re.search(p, t) for _, p in VARIABLES)
                and not re.search(r"\b(subio|bajo|cambio|aumento|resultado|indice)\b", t))


def lookup(text: str) -> Topic | None:
    t = fold(text)
    return next((x for x in TOPICS if re.search(x.pattern, t)), None)


def nearest(text: str, k: int = 2) -> list[Topic]:
    """Temas con más palabras en común, como contexto para el modelo local."""
    words = {w for w in re.findall(r"[a-z]{4,}", fold(text))}
    score = {t.key: len(words & set(re.findall(r"[a-z]{4,}", fold(t.text)))) for t in TOPICS}
    best = sorted(TOPICS, key=lambda t: -score[t.key])[:k]
    return [t for t in best if score[t.key]]
