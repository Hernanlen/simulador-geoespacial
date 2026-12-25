# Observatorio y simulador de riesgos de La Paz

Plataforma web que une datos geoespaciales abiertos, un motor de escenarios «¿Qué pasa si…?» y una IA local
para analizar tres riesgos: **deslizamiento**, **sequía** y **calor urbano**.

![Simulación de deslizamiento con 40 % más de lluvia en el departamento de La Paz](docs/capturas/simulacion.webp)

| Portada | Comparación de escenarios | Calor urbano |
|---|---|---|
| ![Portada con el Illimani, un velero y la oveja Lana](docs/capturas/portada.webp) | ![Dos mapas lado a lado: sin cambios y con más lluvia](docs/capturas/comparacion.webp) | ![Índice de calor urbano en el municipio de La Paz](docs/capturas/calor-urbano.webp) |

**Tecnología:** React, TypeScript, MapLibre y Tailwind en el frontend; Python y FastAPI en la API; PostGIS y Redis para los
datos; Ollama para la IA local; todo empaquetado con Docker.

Cubre todo el departamento de La Paz (128.436 km² sin contar el agua abierta), del altiplano a la Amazonía: sus 20 provincias y
87 municipios y, en la ciudad, los 9 macrodistritos de La Paz, los 14 distritos de El Alto y 118 barrios. **Fuera de la ciudad los
índices casi no se han podido comprobar.**

El índice (0 a 100) señala dónde se juntan condiciones favorables al riesgo. **No es una probabilidad** y no
reemplaza un estudio geotécnico ni una alerta oficial. Cuánto acierta, y dónde no, está en
[docs/METODOLOGIA.md](docs/METODOLOGIA.md).

## Puesta en marcha con Docker

Solo hace falta Docker. Los datos procesados van aparte del código, en un archivo que se guarda con `make copia`:

```bash
make restaurar                # carga data/observatorio.dump (la primera vez)
make docker                   # construye y arranca todo: http://localhost:8088
make parar                    # lo detiene sin borrar nada
```

Para que Lana responda preguntas libres, añade la IA local: `docker compose --profile ia up -d` y
`docker compose exec ollama ollama pull qwen3.5:4b`. Si Docker Desktop está instalado pero apagado, añade
`DOCKER="docker --context default"` a los comandos `make`.

**Publicarlo en un dominio propio:** [docs/DESPLIEGUE.md](docs/DESPLIEGUE.md), con la opción gratuita de Oracle Cloud (procesador ARM).

## Desarrollo y descarga de datos

Requisitos: Docker, [uv](https://docs.astral.sh/uv/), Node 22 o superior con pnpm y, para la IA, [Ollama](https://ollama.com).

```bash
make instalar                 # dependencias
ollama pull qwen3.5:4b        # modelo local (opcional)
make datos                    # arranca PostGIS y Redis, descarga y carga los datos
make api                      # en una terminal
make web                      # en otra: http://localhost:5180
```

La primera descarga tarda entre una y tres horas, porque varios servicios limitan las peticiones, y si se corta sigue donde iba.
Después, repetir `make datos` tarda menos de dos minutos y necesita unos 4 GB de memoria libre.
Para cambiar puertos, modelo o conexión, copia `.env.example` como `.env`.

## Cómo está organizado

- **Portada.** Objetivos, indicaciones de uso, situaciones con sus informes, tabla de zonas y límites.
- **Panel del observatorio.** Se abre sobre la portada con «Abrir observatorio» o la pestaña inferior, y se cierra con
  «Cerrar», `Esc`, la flecha atrás o un clic fuera. El enlace `#observatorio` lo abre directamente.
- **Lana.** La ovejita responde preguntas, simula, compara zonas, prepara informes e inicia el recorrido.
- **Recorrido.** Visita una por una las provincias, los municipios o las zonas de La Paz y El Alto.

## Qué hace

| Área | Funciones |
|---|---|
| Mapa | Base OpenStreetMap o satélite, relieve 3D, 10 capas con opacidad y leyenda, línea de tiempo 2001-2025 |
| Consulta | Clic en una celda, polígono, radio o búsqueda de barrio: área, media, tendencia y puntos críticos |
| Situaciones | Seis casos preparados, dos por riesgo, para cualquier zona: antes, después y rango probable |
| Simulación | Lluvia, duración, temperatura, vegetación, expansión urbana y velocidad vial, solo en la zona elegida |
| Comparación | A y B lado a lado, o mapa de diferencia |
| Explicación | Puntos exactos por factor y por cada cambio, rango de incertidumbre y nivel de confianza con motivos |
| IA | Frases en español a parámetros; resumen de los hallazgos con Ollama |
| Trazabilidad | Cada ejecución guarda fecha, versión de datos, versión del modelo y parámetros, y se puede repetir y verificar |
| Salidas | PDF por situación, PDF completo de una zona (tres riesgos y seis situaciones), CSV, GeoJSON y enlaces para compartir |
| Cuentas | Escenarios guardados, zonas de interés y alertas con el pronóstico de Open-Meteo |

### Papel de la IA

Lana responde, en este orden, con el cálculo, con una guía escrita a mano y, solo si no queda otra, con el modelo local.
Cada respuesta dice de dónde sale. Sin Ollama sigue funcionando todo salvo las preguntas libres.

Si alguien pregunta por su casa, por grietas o por si un lugar es seguro, contesta siempre la guía, no el modelo: un índice
bajo no demuestra que un sitio sea seguro. En una prueba el modelo llegó a tranquilizar a quien vive junto a un barranco; ahora
esa frase se detecta y se corrige a la vista. La detección es por palabras y puede fallar con otras formas de decirlo.

El texto de «Hallazgos» sale del cálculo, no de la IA. El resumen de la IA es opcional y pasa una revisión que marca las
cifras que no están en el cálculo. Esa revisión **no detecta errores de sentido**: si el resumen y los hallazgos difieren,
valen los hallazgos. En CPU tarda alrededor de un minuto.

## Estructura

```
regions/la_paz.yaml    zona de estudio, fuentes municipales y resistencia de cada suelo
backend/pipeline/      descarga, limpieza, reproyección, validación y carga
backend/app/engine/    modelo y simulación (funciones puras)
backend/app/ai/        conversación, guía, interpretación y redacción
backend/app/reports/   informes PDF
backend/app/api/       endpoints; documentación interactiva en http://localhost:8010/docs
frontend/src/home/     portada
frontend/src/          panel, mapa y Lana (React, MapLibre y Tailwind)
docker-compose.yml     aplicación completa; docker-compose.prod.yml añade dominio y HTTPS
```

`make pruebas` ejecuta las pruebas, el revisor de código y los tipos. Las de integración necesitan los datos cargados;
sin ellos se omiten.

## Antes de publicarlo en internet

[docs/DESPLIEGUE.md](docs/DESPLIEGUE.md) explica los pasos. Quedan dos licencias por confirmar: las capas municipales, que no
declaran ninguna, y la imagen satelital de EOX, que prohíbe el uso comercial (ver [docs/DATOS.md](docs/DATOS.md)). Este
repositorio todavía no declara licencia para su propio código.
