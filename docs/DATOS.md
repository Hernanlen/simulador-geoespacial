# Datos

Todo se descarga con `make datos`. Cada fuente guarda su fecha de descarga y su huella SHA-256, visibles en «Método y datos»
y en las exportaciones. La versión del conjunto es una huella de los valores ya procesados: si un dato cambia, la versión cambia.

| Fuente | Uso | Resolución | Licencia |
|---|---|---|---|
| Copernicus DEM GLO-30 | Elevación y pendiente | 30 m | Uso libre con atribución |
| CHIRPS v3.0 | Lluvia anual y de diciembre a marzo | ~5 km | CC BY 4.0 |
| ERA5 vía Open-Meteo | Lluvia por evento, corregida con CHIRPS | ~25 km | CC BY 4.0 |
| TerraClimate | Temperatura y evapotranspiración | ~4 km | CC0 1.0 |
| MODIS MOD13Q1 | Vegetación (NDVI) | 250 m | Dominio público |
| ESA WorldCover 2021 | Cobertura del suelo | 10 m | CC BY 4.0 |
| World Settlement Footprint, IO-LULC | Superficie urbana 2001-2023 | 10-30 m | CC BY 4.0 |
| High Resolution Settlement Layer | Población | 30 m | CC BY 4.0 |
| OpenStreetMap (extracto de Bolivia de Geofabrik) | Vías, ríos, hospitales, lugares, barrios y distritos | vectorial | ODbL 1.0 |
| GeoBolivia vía geoBoundaries | Provincias y municipios, límites de 2015 | vectorial | Dominio público |
| Geología, Gobierno Municipal de La Paz | Resistencia del suelo | vectorial | **Sin licencia explícita** |
| Mapas municipales de amenaza y riesgo | Solo validación | vectorial | **Sin licencia explícita** |
| MODIS MYD11A2 | Solo validación (calor, de día y de noche) | 1 km | Dominio público |
| MERRA-2 vía NASA POWER, PDSI de TerraClimate | Solo validación (sequía) | ~50 km, ~4 km | Dominio público, CC0 1.0 |
| Open-Meteo | Pronóstico para alertas | en línea | CC BY 4.0 |
| EOX Sentinel-2 cloudless 2024 | Imagen de fondo | 10 m | **CC BY-NC-SA 4.0: no comercial** |
| OpenFreeMap, Terrain Tiles | Mapa base y relieve | en línea | ODbL y fuentes abiertas |

## Decisiones

- **Lluvia de CHIRPS y no de TerraClimate.** TerraClimate daba unos 1.074 mm al año en La Paz, frente a 446-669 mm en la
  estación de El Alto. CHIRPS se aparta un 12 % de media de la estación en los cuatro años comparables (1981, 1988, 1991 y
  1997), que son pocos y casi todos anteriores al periodo del simulador.
- **ERA5 y no ERA5-Land.** Open-Meteo devolvía vacía la lluvia diaria de ERA5-Land para la zona. El proceso se detiene si falta
  más del 1 % de los datos, para no confundir un hueco con un día sin lluvia.
- **OpenStreetMap desde un extracto.** El servicio de consultas Overpass no respondía, así que se usa el archivo de Bolivia de
  Geofabrik (176 MB). Son los mismos datos y la descarga es más estable.
- **Límites municipales.** A OpenStreetMap le faltan varios, entre ellos el de Copacabana. Se usan los de GeoBolivia, que son de
  2015: no sirven para resolver disputas de límites. El límite del departamento es el de OpenStreetMap; algunas franjas
  del borde y parte del lago quedan sin municipio asignado.
- **Huecos.** CHIRPS y TerraClimate no tienen datos sobre el lago. Las celdas de la orilla toman el valor válido más cercano. Si a
  CHIRPS le falta más del 15 %, el proceso se detiene.
- **Fuentes descartadas.** WorldPop, GHSL y el catálogo de deslizamientos de la NASA no estaban accesibles al construir el
  proyecto.
- **Privacidad.** El servicio municipal publica una capa de casos con nombres de usuario y texto libre. No se descarga.
- **Certificado municipal.** Ese servidor no envía su certificado intermedio. El proyecto incluye el de GlobalSign y mantiene
  activa la verificación TLS.

## Antes de redistribuir

1. Pedir al Gobierno Municipal de La Paz las condiciones de uso de sus capas.
2. Para un uso comercial, cambiar la imagen satelital en `frontend/src/map/mapStyle.ts`.
3. Mantener visibles las atribuciones del mapa y de los informes.
