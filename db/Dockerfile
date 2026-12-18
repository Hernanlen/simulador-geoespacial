# PostGIS para procesadores Intel/AMD y ARM. La imagen oficial postgis/postgis solo se publica para Intel/AMD,
# así que esta parte de la imagen oficial de PostgreSQL y añade PostGIS desde los paquetes del propio proyecto PostgreSQL.
FROM postgres:17
RUN apt-get update \
 && apt-get install -y --no-install-recommends postgresql-17-postgis-3 postgresql-17-postgis-3-scripts \
 && rm -rf /var/lib/apt/lists/*
