# Metodología

Versión del modelo: 1.1.0. El código está en `backend/app/engine/model.py`.

## Unidad de análisis

513.744 celdas de 500 × 500 m (128.436 km²) en UTM 19S, dentro de una rejilla de 1.382 × 641. Se excluyen las que caen fuera
del departamento de La Paz y las que son casi todo agua. Todas las fuentes se reproyectan a esa rejilla. Años base: 2001-2025. Climatología de referencia: 1991-2020.

## Índice

`índice = 100 · compuerta · Σ peso · factor`, con cada factor entre 0 y 1.

Como es una suma, los puntos de cada factor suman exactamente el índice. El efecto de cada cambio simulado se reparte con
valores de Shapley exactos, que suman el cambio total.

| Riesgo | Factor | Peso | De 0 a 1 cuando… |
|---|---|---|---|
| Deslizamiento | Pendiente y tipo de suelo | 50 % | tan(pendiente) / tan(fricción del suelo) va de 0,2 a 1 |
| | Lluvia acumulada | 25 % | la lluvia del evento va de 0,5 a 4 veces el umbral de Guzzetti et al. (2008) |
| | Falta de vegetación | 15 % | la cobertura vegetal baja de 100 % a 0 % |
| | Urbanización en ladera | 10 % | la superficie construida sube de 0 % a 100 % |
| Sequía | Déficit de lluvia | 45 % | lluvia / evapotranspiración baja de 1 a 0,2 |
| | Demanda de evaporación | 20 % | la evapotranspiración va de 800 a 1.600 mm |
| | Poca retención de agua | 20 % | faltan vegetación y humedales |
| | Consumo urbano | 15 % | la población va de 0 a 3.000 personas por celda (escala logarítmica) |
| Calor urbano | Temperatura máxima | 50 % | va de 8 a 30 °C |
| | Superficie construida | 25 % | sube de 0 % a 100 % |
| | Falta de vegetación | 25 % | la cobertura vegetal baja de 100 % a 0 % |

- **Compuerta.** Es 0 en el agua. En deslizamiento también es 0 por debajo de 2° de pendiente y llega a 1 a los 8°.
- **Evento de lluvia.** Es el máximo anual mediano para la duración elegida, ajustado por lo húmedo del año base.
- **Temperatura y evaporación.** La evapotranspiración crece en proporción a (T + 17,8), según Hargreaves-Samani.
- **Expansión urbana.** Crece junto a la ciudad existente, reemplaza vegetación y trae población.
- **Niveles.** Muy bajo, bajo, medio, alto y muy alto, con cortes en 20, 40, 60 y 80.
- **Prioridad.** `índice · (0,75 · población expuesta + 0,25 · aislamiento)`. El aislamiento es el tiempo en vehículo o a pie al
  hospital más cercano, de 5 a 60 min.

Los pesos, los rangos y los ángulos de fricción son criterio experto apoyado en literatura. **No están calibrados con un
inventario de eventos fechados**, porque no encontré uno abierto y utilizable para la zona.

## Incertidumbre y confianza

Cada escenario se repite 80 veces variando a la vez los pesos (±20 %), la lluvia (±15 %), la temperatura (±0,8 °C), la
evapotranspiración (±8 %), el NDVI (±0,03) y la resistencia del suelo (±15 %). La semilla es fija, así que el resultado es
reproducible. El «rango probable» es el intervalo entre los percentiles 10 y 90 de la media de la zona.

La confianza baja cuando esa variación es grande, cuando la lluvia simulada sale de lo registrado, cuando la temperatura
cambia más de 3 °C, cuando falta mapa geológico, cuando la zona tiene menos de 8 celdas o cuando queda lejos de la ciudad y
el índice de deslizamiento casi no se puede comprobar. La aplicación muestra el motivo.

## Situaciones

Son seis combinaciones fijas de cambios, dos por riesgo, definidas en `backend/app/situations.py`. Son supuestos para explorar:
no tienen probabilidad asociada ni salen de un pronóstico. La lista «Qué revisar en terreno» de los informes es una guía
general de buenas prácticas, no un resultado del modelo.

## Validación

| Riesgo | Referencia | Resultado | Comparación |
|---|---|---|---|
| Deslizamiento | Mapa municipal de amenaza | AUC 0,72 (0,66-0,78) | solo pendiente: 0,52 |
| Deslizamiento | Deslizamientos activos, entorno de la ciudad | AUC 0,60 (0,53-0,68) | solo pendiente: 0,42 |
| Deslizamiento | Deslizamientos activos, todo el municipio | **AUC 0,49 (0,40-0,60)** | solo pendiente: 0,20 |
| Deslizamiento (prioridad) | Mapa municipal de riesgos 2025 | AUC 0,82 (0,76-0,87) | solo población: 0,80 |
| Sequía | Humedad del suelo MERRA-2, 25 años | Spearman 0,53 (p = 0,006) | azar: 0 |
| Sequía | Índice de Palmer, 25 años | Spearman 0,26 (p = 0,20) | azar: 0 |
| Calor | Temperatura superficial nocturna | Spearman 0,77 (0,76-0,78) | **solo altitud: 0,94** |
| Calor | Temperatura nocturna, solo zonas urbanas | Spearman 0,46 (0,39-0,52) | **solo altitud: 0,66** |
| Calor | Temperatura superficial diurna | Spearman 0,47 (0,45-0,48) | solo altitud: 0,12 |
| Calor | Temperatura diurna, solo zonas urbanas | **Spearman −0,03 (−0,10-0,05)** | solo altitud: 0,06 |

Las referencias de deslizamiento solo existen en el municipio de La Paz y las de sequía describen el entorno de la ciudad.
**En el resto del departamento esos dos índices no se han comprobado.**

AUC: 0,5 es azar y 1 es perfecto. Los intervalos salen de remuestrear bloques del mapa, para no contar celdas vecinas como
pruebas independientes.

### Cómo leerla

Estas pruebas no son a ciegas. Se hicieron mientras se construía el modelo, y conviene saberlo:

- **Deslizamiento.** La primera versión, basada en la pendiente, acertaba como el azar. Al ver el mapa de amenaza se cambió el
  factor por la relación entre pendiente y resistencia del suelo. La mejora es físicamente razonable, pero ese mapa ya no es
  una prueba independiente. En la de deslizamientos activos se ocultaron esos depósitos al modelo, y el acierto es **modesto**.
- **Ciudad frente a cordillera.** Al juntar la ciudad con Zongo y Hampaturi el índice acierta como el azar: da valores altos a
  montañas empinadas y lluviosas donde el mapa solo registra 12 celdas con deslizamientos, frente a 155 en el entorno de la
  ciudad. Puede que allí falte cartografiarlos, pero no está comprobado. **Sirve para comparar laderas cercanas, no la ciudad con
  la cordillera**, y lo mismo vale para el orden entre municipios.
- **Prioridad.** La población sola acierta casi lo mismo (0,80), así que el 0,82 dice poco a favor del modelo.
- **Sequía.** Con Palmer la relación no es clara. La humedad del suelo se añadió *después* de ver ese resultado, es un solo
  punto y los años vecinos no son del todo independientes. En el entorno de la ciudad, de los cinco años más secos del índice (2004, 2005, 2016, 2022 y
  2023), solo 2005 y 2023 lo son también en MERRA-2.
- **Calor.** En un departamento que va de los 140 a los 6.300 m manda la altitud, que por sí sola predice la temperatura nocturna
  **mejor que este índice**, también dentro de la ciudad. El índice orienta sobre dónde hay construcción sin sombra; no es un mapa
  de temperatura. Al pasar de la zona del lago y los Yungas a todo el departamento las cifras de calor subieron, pero el modelo es el
  mismo: solo hay más contraste entre la cordillera fría y los llanos cálidos. **Dentro de las ciudades el índice no coincide con el
  calor diurno del suelo.** La referencia nocturna se eligió después de ver que la diurna no coincidía.

La prueba que falta es comparar con eventos reales fechados, por ejemplo un registro municipal de emergencias.

## Límites

- Solo el 2,5 % del área tiene mapa geológico, casi todo en el municipio de La Paz. En el resto, El Alto incluido, se supone
  un suelo medio (28° de fricción) y el índice de deslizamiento es menos fiable.
- El modelo se diseñó para la ciudad y su entorno. En los llanos amazónicos la temperatura máxima supera los 30 °C en el 27 % del
  departamento, que es el tope del factor: allí el índice de calor ya no distingue entre un lugar cálido y otro aún más cálido.
- La lluvia por evento sale de 52 puntos de ERA5, uno cada medio grado: suaviza las tormentas locales.
- El tiempo al hospital solo cuenta carreteras y caminos del mapa, no ríos ni avionetas, que en el norte también se usan.
- Una celda de 500 m promedia laderas y terrazas: no sirve para decidir sobre un predio.
- No se modelan agua subterránea, alcantarillado, cortes de ladera ni obras de estabilización, que en La Paz son decisivos.
- La población es una estimación de alrededor de 2020, no un censo.
- La superficie urbana de 2024 y 2025 se mantiene igual a la de 2023.
- La velocidad vial solo cambia la prioridad, no el índice.

## Añadir otro riesgo

La inundación quedó fuera del alcance. Para añadir un riesgo hay que definir en `model.py` sus pesos, etiquetas, palancas
relevantes y factores, y en `pipeline/build.py` su validación. La interfaz toma la lista desde `/api/meta`.
