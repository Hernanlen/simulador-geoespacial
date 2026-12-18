# Publicarlo en un dominio propio

La aplicación completa corre en Docker: base de datos, caché, API y web. Los datos ya procesados caben en un solo archivo,
así que el servidor no tiene que volver a descargarlos.

| | Oracle Cloud «Always Free» | Otro servidor en la nube | Tu computadora con un túnel |
|---|---|---|---|
| Coste al mes | 0 | Desde unos 6 € (4 GB) | La luz |
| Disponible | Siempre, salvo que Oracle la detenga | Siempre | Solo con la computadora encendida |
| Procesador | ARM: usa `docker-compose.arm.yml` | Intel/AMD: tal cual | Tal cual |
| Sirve para | Uso real sin presupuesto | Uso real | Demostraciones |

## Riesgos y costes

**Tu computadora con un túnel.**

- *Coste:* solo la luz. Una portátil como la de desarrollo (Ryzen de 15 W) gasta entre 8 y 20 W encendida con la pantalla
  apagada: de 6 a 15 kWh al mes. Multiplícalo por la tarifa de tu factura.
- *Disponibilidad:* la página cae si la computadora se apaga, se suspende o se queda sin luz o internet.
- *Seguridad:* el túnel no abre puertos del router ni muestra tu IP. Aun así, si alguien encontrara un fallo en la aplicación,
  estaría en la misma máquina que tus archivos y tus sesiones abiertas.
- *Desgaste:* una portátil enchufada todo el día a carga completa envejece la batería más rápido. Si la BIOS lo permite,
  limita la carga al 80 %.
- *Rendimiento:* cada simulación de un visitante usa tu procesador y hasta 2 GB de memoria mientras trabajas.

**Servidor en Oracle Cloud.**

- *Coste:* 0 mientras uses solo recursos «Always Free». El dominio puede salir gratis el primer año con el paquete de
  estudiante de GitHub; después se renueva a precio normal.
- *Detención por inactividad:* Oracle puede detener las máquinas gratuitas que pasan una semana con poco uso de procesador,
  red y memoria, y un observatorio con pocas visitas puede parecer así. Se vuelve a encender desde la consola y los
  contenedores arrancan solos. Las cuentas de pago por uso no tienen esa regla.
- *Cambios de condiciones:* el nivel gratuito no tiene garantía ni soporte. Según un artículo de julio de 2026, Oracle redujo
  el límite gratuito de ARM de 4 núcleos y 24 GB a 2 núcleos y 12 GB. Usa 2 núcleos y 12 GB y quedas dentro en los dos
  casos: si te pasas del límite, Oracle desactiva las máquinas.
- *Cobros:* sin pasar a pago por uso no te pueden cobrar. Si pasas, crea una alerta de presupuesto de 1 dólar (Billing,
  Budgets) para enterarte de cualquier gasto.
- *Seguridad:* el servidor está expuesto a internet y recibe intentos de entrada automáticos todo el día. Se contiene con
  entrada solo por clave SSH, solo los puertos 22, 80 y 443 abiertos, y actualizaciones automáticas, que Ubuntu ya trae.
  Si algo fallara, afectaría al servidor, no a tus archivos personales.
- *Datos:* es una sola máquina sin copia automática. Guarda la copia de los datos y, de vez en cuando, un respaldo completo
  en tu computadora (ver Mantenimiento).

## Antes de empezar

**Guarda los datos.** En la computadora donde ya funciona:

```bash
make copia        # crea data/observatorio.dump, sin cuentas ni escenarios de usuarios
```

Ocupa unos 320 MB. No se sube a GitHub; se copia aparte al servidor.

**Consigue un dominio.** Con correo de una universidad, el [paquete de estudiante de GitHub](https://education.github.com/pack)
incluye un dominio gratis por un año. También se compra en un registrador (Cloudflare, Namecheap, Porkbun…); los `.bo` los
gestiona [NIC Bolivia](https://nic.bo).

## Opción A. Oracle Cloud «Always Free»

1. **Crea la cuenta** en [oracle.com/cloud/free](https://www.oracle.com/cloud/free/). La región de origen no se puede cambiar
   después: elige una cercana, como São Paulo o Santiago. Pide una tarjeta solo para verificar; las prepagas o virtuales
   suelen ser rechazadas. Los primeros 30 días incluyen crédito de prueba: no crees nada que no diga «Always Free».
2. **Crea una clave SSH** en tu computadora, si no tienes una:

   ```bash
   ssh-keygen -t ed25519 -f ~/.ssh/oracle
   ```

3. **Crea la máquina** en Compute, Instances, Create instance:
   - Imagen: Canonical Ubuntu 24.04.
   - Forma (shape): Ampere, `VM.Standard.A1.Flex`, con 2 OCPU y 12 GB. Debe decir «Always Free-eligible».
   - Red: deja que cree una red virtual con subred pública y una dirección IPv4 pública.
   - Claves SSH: sube `~/.ssh/oracle.pub`.
   - Disco de arranque: el tamaño por defecto alcanza (el límite gratuito es de 200 GB en total).

   Si dice «Out of capacity», prueba otro dominio de disponibilidad o vuelve a intentarlo más tarde.
4. **Abre los puertos.** En Networking, Virtual cloud networks, tu red, la subred y su *Default Security List*, añade dos
   reglas de entrada: origen `0.0.0.0/0`, protocolo TCP, puerto 80; y lo mismo con el 443.
5. **Entra y abre también el cortafuegos de Ubuntu**, que en las imágenes de Oracle solo deja pasar SSH:

   ```bash
   ssh -i ~/.ssh/oracle ubuntu@IP
   sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
   sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
   sudo netfilter-persistent save
   ```

6. Sigue con **Instalar en el servidor**, usando la línea `COMPOSE_FILE` con `docker-compose.arm.yml`. La primera
   construcción tarda unos minutos más que en un equipo de escritorio.

## Opción B. Otro servidor en la nube

Un servidor Linux con 2 núcleos, 4 GB de memoria y 20 GB de disco alcanza sin la IA local (la API usa cerca de 2 GB). Con
ella, calcula 8 GB o más. Abre los puertos 80 y 443 en el cortafuegos del proveedor, además del 22 para SSH, y sigue con
**Instalar en el servidor**.

## Instalar en el servidor

1. **Apunta el dominio.** En el panel DNS del registrador crea un registro `A` con nombre `@` y la IP pública del servidor.
   Si quieres `www`, añade un `CNAME` hacia el dominio. Puede tardar desde minutos hasta unas horas.
2. **Instala Docker:**

   ```bash
   curl -fsSL https://get.docker.com | sh
   sudo usermod -aG docker $USER      # después sal con exit y vuelve a entrar
   sudo apt install -y make git
   ```

3. **Trae el proyecto con una clave de solo lectura.** Así el servidor puede descargar este repositorio y nada más:

   ```bash
   ssh-keygen -t ed25519 -f ~/.ssh/github -N ""
   cat ~/.ssh/github.pub
   ```

   Pega esa línea en GitHub, en el repositorio: Settings, Deploy keys, Add deploy key, sin marcar *Allow write access*.

   ```bash
   git clone -c core.sshCommand="ssh -i ~/.ssh/github" git@github.com:Hernanlen/simulador-geoespacial.git
   cd simulador-geoespacial
   ```

4. **Crea el archivo `.env`** con tu dominio; la contraseña se genera sola:

   ```bash
   cat > .env <<EOF
   SITE_ADDRESS=midominio.com
   PUBLIC_URL=https://midominio.com
   POSTGRES_PASSWORD=$(openssl rand -hex 24)
   COMPOSE_FILE=docker-compose.yml:docker-compose.prod.yml:docker-compose.arm.yml
   EOF
   ```

   En un servidor Intel/AMD quita `:docker-compose.arm.yml`. La contraseña se fija en el primer arranque: cámbiala antes,
   no después.

5. **Copia los datos** desde tu computadora y arranca:

   ```bash
   scp -i ~/.ssh/oracle data/observatorio.dump ubuntu@IP:simulador-geoespacial/data/   # en tu computadora
   make restaurar && make docker                                                       # en el servidor
   ```

Al abrir `https://midominio.com`, Caddy ya habrá pedido el certificado HTTPS y lo renovará solo. Si no aparece, casi siempre
es que el dominio aún no apunta al servidor: `docker compose logs web` lo dice.

## Opción C. Tu computadora con un túnel de Cloudflare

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

En un servidor sin tarjeta gráfica cada respuesta libre tarda alrededor de un minuto y ocupa todo el procesador. En la
máquina gratuita de Oracle, con 2 núcleos, frenaría las simulaciones de los demás visitantes: mejor dejarla apagada.

## Mantenimiento

```bash
git pull && make docker                # actualizar
docker compose logs -f api             # ver qué pasa
make restaurar && docker compose restart api    # cargar una copia de datos más nueva
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB"' > respaldo.dump   # todo, con las cuentas
```

Ese último archivo contiene correos y contraseñas cifradas: bájalo a tu computadora con `scp` y guárdalo en un lugar privado.

Si Oracle detiene la máquina, enciéndela desde Compute, Instances, Start. Docker y los contenedores arrancan solos.

## Antes de abrirlo al público

- **Licencias.** La imagen satelital de EOX no permite uso comercial y las capas municipales de La Paz no declaran licencia. Está
  detallado en [DATOS.md](DATOS.md).
- **Cuentas.** Cualquiera puede registrarse y no se verifica el correo. Hay un tope de intentos por minuto, pero no recuperación de
  contraseña.
- **Alcance.** Mantén visible que el índice no es una alerta oficial. Alguien puede tomar una decisión sobre su casa mirando el mapa.
