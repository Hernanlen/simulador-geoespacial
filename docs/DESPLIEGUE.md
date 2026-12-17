# Publicarlo en un dominio propio

La aplicación completa corre en Docker: base de datos, caché, API y web. Los datos ya procesados caben en un solo archivo,
así que el servidor no tiene que volver a descargarlos.

| | Servidor en la nube (recomendado) | Tu computadora con un túnel |
|---|---|---|
| Disponible | Siempre | Solo con la computadora encendida |
| Coste | Dominio y servidor mensual | Solo el dominio |
| Puertos del router | No aplica | No hay que abrir ninguno |
| Sirve para | Uso real | Demostraciones |

En los dos casos necesitas un dominio. Se compra en un registrador (Cloudflare, Namecheap, Porkbun…); los `.bo` los gestiona
[NIC Bolivia](https://nic.bo).

## Antes de empezar: guarda los datos

En la computadora donde ya funciona:

```bash
make copia        # crea data/observatorio.dump, sin cuentas ni escenarios de usuarios
```

Ocupa unos 320 MB. No se sube a GitHub; se copia aparte al servidor.

## Opción A. Servidor en la nube

Un servidor Linux con 2 núcleos, 4 GB de memoria y 20 GB de disco alcanza sin la IA local (la API usa cerca de 2 GB). Con ella, calcula 8 GB o más.

1. **Apunta el dominio.** En el panel DNS del registrador crea un registro `A` con nombre `@` y la dirección IP del servidor. Si
   quieres `www`, añade un `CNAME` hacia el dominio. Puede tardar desde minutos hasta unas horas.
2. **Abre los puertos** 80 y 443 en el cortafuegos del proveedor, además del 22 para entrar por SSH.
3. **Instala Docker y trae el proyecto** (en un repositorio privado, `gh auth login` primero):

   ```bash
   curl -fsSL https://get.docker.com | sh
   git clone https://github.com/Hernanlen/simulador-geoespacial.git
   cd simulador-geoespacial
   ```

4. **Crea el archivo `.env`** con tu dominio y una contraseña propia:

   ```bash
   SITE_ADDRESS=midominio.com
   PUBLIC_URL=https://midominio.com
   POSTGRES_PASSWORD=        # pega aquí el resultado de: openssl rand -hex 24
   COMPOSE_FILE=docker-compose.yml:docker-compose.prod.yml
   ```

   La contraseña se fija en el primer arranque: cámbiala antes, no después.

5. **Copia los datos** desde tu computadora y cárgalos:

   ```bash
   scp data/observatorio.dump usuario@IP:simulador-geoespacial/data/    # en tu computadora
   make restaurar                                                       # en el servidor
   make docker
   ```

Al abrir `https://midominio.com`, Caddy ya habrá pedido el certificado HTTPS y lo renovará solo. Si no aparece, casi siempre es
que el dominio aún no apunta al servidor: `docker compose logs web` lo dice.

## Opción B. Tu computadora con un túnel de Cloudflare

1. Añade el dominio a una cuenta gratuita de Cloudflare y cambia los servidores de nombres por los que te indica.
2. En Cloudflare, en la sección de túneles (Zero Trust, Networks, Tunnels), crea uno y copia su token.
3. En ese túnel añade un nombre público: tu dominio, tipo `HTTP`, destino `web:80`.
4. Escribe en `.env`:

   ```bash
   TUNNEL_TOKEN=             # el token del túnel: es una contraseña, no lo compartas
   TRUSTED_PROXIES=private_ranges
   PUBLIC_URL=https://midominio.com
   COOKIE_SECURE=true
   ```

5. Arranca con `docker compose --profile tunel up -d --build`.

## La IA de Lana

Es opcional. Sin ella Lana sigue simulando, comparando zonas y explicando; solo deja de responder preguntas libres.

```bash
docker compose --profile ia up -d
docker compose exec ollama ollama pull qwen3.5:4b     # unos 3,3 GB
```

En un servidor sin tarjeta gráfica cada respuesta libre tarda alrededor de un minuto y ocupa todo el procesador.

## Mantenimiento

```bash
git pull && make docker                # actualizar
docker compose logs -f api             # ver qué pasa
make restaurar && docker compose restart api    # cargar una copia de datos más nueva
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB"' > respaldo.dump   # todo, con las cuentas
```

Ese último archivo contiene correos y contraseñas cifradas: guárdalo en un lugar privado.

## Antes de abrirlo al público

- **Licencias.** La imagen satelital de EOX no permite uso comercial y las capas municipales de La Paz no declaran licencia. Está
  detallado en [DATOS.md](DATOS.md).
- **Cuentas.** Cualquiera puede registrarse y no se verifica el correo. Hay un tope de intentos por minuto, pero no recuperación de
  contraseña.
- **Alcance.** Mantén visible que el índice no es una alerta oficial. Alguien puede tomar una decisión sobre su casa mirando el mapa.
