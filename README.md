# Eficiencia energética y rendimiento de clústeres HA con K3s y MicroK8s

Proyecto de título — Ingeniería Civil Informática, Universidad Católica de Temuco.
Autor: José Ignacio Delpino Muñoz.

Comparo K3s y MicroK8s en Alta Disponibilidad (3 nodos) sobre un único host físico con recursos limitados. Mido la potencia del paquete del procesador según RAPL (con Scaphandre como contraste) y el rendimiento de cada plataforma bajo carga controlada. Solo corre un clúster a la vez, para no mezclar la energía de ambas en una medición.

**Pregunta de investigación:** ¿cómo difieren K3s y MicroK8s en HA en la energía contabilizada por el host y en su rendimiento bajo carga controlada, y qué compromisos entre eficiencia y resiliencia se observan?

## Estado

- Etapas 1 (problema), 2 (diseño) y 3 (implementación) entregadas. Resultados y anomalías de la Etapa 3 en [`docs/evidencia/`](docs/evidencia/), en especial [`evidencia_T-20.md`](docs/evidencia/evidencia_T-20.md) y [`evidencia_T-22.md`](docs/evidencia/evidencia_T-22.md).
- Etapa 4: campaña pre-registrada [`plan-campana-v1`](docs/preregistro/plan-campana-v1.md) ejecutada (8 bloques pareados, 96 corridas normales y 16 con fallo, todas válidas) y analizada.
  - Resultados: [`resultados_campana.md`](docs/evidencia/resultados_campana.md). Desviaciones: [`desviaciones.md`](docs/preregistro/desviaciones.md).
  - Complementarios (fallo con el pod en el nodo caído y capacidad máxima): [`evidencia_E9.md`](docs/evidencia/evidencia_E9.md). Diagnóstico del desfase de ≈ 1 W: [`evidencia_E6.md`](docs/evidencia/evidencia_E6.md).
  - Incorporación de la retroalimentación de la Etapa 3: [`retroalimentacion_incorporada.md`](docs/evidencia/retroalimentacion_incorporada.md).
  - Matriz de requisitos: [`matriz_requisitos.md`](docs/matriz_requisitos.md). Reproducibilidad desde un clon limpio: [`reproducibilidad.md`](docs/reproducibilidad.md).

## Arquitectura

![Arquitectura](docs/img/arquitectura.png)

Cada nodo corre kube-vip como DaemonSet en modo ARP. El pod que gana el *lease* asume la VIP `.100` (plano de control) y la `.150` (Service LoadBalancer de NGINX). El puerto de la API depende de la distribución: `6443` en K3s, `16443` en MicroK8s.

### Topología de red

![Topología de red](docs/img/topologia.png)

### Observabilidad

![Observabilidad](docs/img/observabilidad.png)

Los objetivos de Prometheus y su etiqueta `distribution` viven en `/etc/prometheus/objetivos/*.json`; entre tramos se cambia con `python3 -m k6.operacion.etiqueta` (ver «Preparar el host»).

## Laboratorio

| Componente | Valor |
|---|---|
| Host | ThinkPad T14 Gen 2, Ryzen 7 PRO 5850U (8 núcleos / 16 hilos), 16 GB, NVMe 512 GB, Ubuntu 24.04 |
| Virtualización | QEMU/KVM + libvirt, Terraform (`dmacvicar/libvirt` 0.7.6) y Ansible |
| VMs | 3 por clúster, Ubuntu Server 24.04, 2 vCPU / 4 GB / 50 GB; cada VM fijada (`vcpupin`) a 2 hilos del host; k6 usa las CPU 0 y 1 |
| Red | libvirt NAT `192.168.100.0/24`: host `.1`, nodos `.11`–`.13` (IP por MAC), VIP plano de control `.100`, VIP del Service `.150` |
| K3s | `v1.36.3+k3s1`, etcd embebido |
| MicroK8s | canal `1.36/stable` con `snap refresh --hold`, Dqlite |
| kube-vip | `v1.2.4`, ARP, `svc_election: "false"` |
| App de referencia | `nginx:1.30.6` con njs: SHA-256 repetido 300 veces por solicitud, 1 réplica, CPU request `500m` / límite `2000m`, `.150:80` |
| Scaphandre | `v1.0.3` en el host, exportador Prometheus en `127.0.0.1:8080`, dominio `package` |
| Node Exporter | `1.12.1` en host y VMs, 6 colectores, puerto 9100 |
| Prometheus | `3.15.0` nativo en el host (systemd), scrape 10 s, objetivos por `file_sd_configs` con etiqueta `distribution` |
| kube-state-metrics | `v2.20.0`, NodePort 30080/30081 |
| k6 | `v2.3.0` en el host, ejecutor `ramping-arrival-rate` |
| chrony | host como servidor NTP, VMs como clientes solo de `192.168.100.1` |

## Estructura del repositorio

```
├── k3sHA/ , microk8sHA/   Terraform + Ansible de cada clúster (misma estructura; ver su README)
├── ansible/               Playbook del host: scaphandre, node_exporter, prometheus, k6, chrony,
│                          operador_host, host_mediciones (modo medición)
├── k8s/                   Plantillas de NGINX, Service y kube-state-metrics
├── k6/                    Paquete Python y scripts, por función:
│     escenarios/ (k6 JS)  lib/ (módulos compartidos)  medicion/ (orquestador, plan, pilotos)
│     calibracion/  diagnostico/ (reposo del host, desfase de potencia)  operacion/ (despliegue, etiqueta de Prometheus, fallo manual)
├── analysis/verificacion/ Scripts de verificación sobre Prometheus
├── data/                  Resultados versionados (ver data/README.md)
└── docs/                  Entregables, evidencias (docs/evidencia/) y diagramas (docs/img/)
```

## Cómo funciona el laboratorio

### 1. Levantar y destruir un clúster

```bash
k6/operacion/despliegue.sh <k3s|microk8s> construir <ciclo>
k6/operacion/despliegue.sh <k3s|microk8s> destruir <ciclo>
```

`despliegue.sh` encadena `terraform apply`, `limpia_fingerprint.sh` y el playbook del clúster, y registra los tiempos por fase en `data/despliegue/despliegue_<distribución>.jsonl` (o en `$DESPLIEGUE_REGISTRO` si está definida, como en la campaña y las pruebas). Los pasos manuales equivalentes están en el README de cada distribución.

Requisitos (versiones con las que se probó):
- Ubuntu 24.04 con libvirt 10.0, Terraform 1.16 y Ansible (paquete completo, core 2.21; usa `community.general`). Python 3.12 para `k6/` y `analysis/`, con las versiones de `analysis/requirements.txt`, que son las de los paquetes `python3-*` de Ubuntu 24.04: `sudo apt install python3-matplotlib python3-numpy python3-pandas python3-scipy python3-statsmodels`.
- Imagen cloud de Ubuntu 24.04: `https://cloud-images.ubuntu.com/noble/current/noble-server-cloudimg-amd64.img`. La usada en la campaña tiene SHA-256 `6a81c37564db9b1ee84e141922625e1d7c5b389b99bb3c572e0243607d5bb4d2`; `current` cambia con el tiempo.
- En cada `<dist>HA/`, la llave `keys/key` y un `terraform/terraform.tfvars` propio con `base_image` y `cluster_user` (ver el README de cada distribución). Llaves, `tfvars`, `tfstate` e `inventory.ini` no se versionan.

### 2. Preparar el host

```bash
cd ansible
ansible-playbook playbook.yml --ask-become-pass
```

Instala Scaphandre, Node Exporter, Prometheus, k6 y chrony en el host. Los objetivos de Prometheus quedan en `/etc/prometheus/objetivos/*.json` (`file_sd_configs`), que el operador puede escribir. La etiqueta `distribution` se cambia sin playbook ni reinicio, y el comando espera a que Prometheus la muestre en todos los objetivos:

```bash
python3 -m k6.operacion.etiqueta --distribucion <k3s|microk8s>
```

El playbook también instala dos ayudantes de root con su regla de `sudo` sin contraseña y sin argumentos: `tesis-preparar-memoria` (libera el swap y vacía la caché de páginas) y `tesis-kvm-stats` (estadísticas de KVM en debugfs, solo lectura). También instala `tesis-modo-medicion`, que deja al host en estado de medición: sin sesión gráfica, solo las unidades permitidas, sin contenedores de incus (los detiene y `salir` los vuelve a iniciar), perfil `balanced` y CPU boost apagado. El estado vive en `/run`, así que se pierde al reiniciar. Tras cada corrida del playbook hay que repetir `salir` y `entrar`:

```bash
sudo /usr/local/sbin/tesis-modo-medicion entrar      # y `salir` al terminar
```

### 3. Calibrar y medir

```bash
# desde la raíz del repositorio
python3 -m k6.calibracion.calibrar --distribucion <dist> --tasas 100,200,400,800,1200,1600,1800,2000,2400 --seguir
k6/medicion/secuencia_piloto.sh <dist> <tasa_media> <tasa_alta> [repeticiones]
```

- `calibrar.py` sube la tasa por escalones hasta encontrar la última sostenible (≥99 % aplicada, ≤0,1 % fallidas, pod con throttling de CFS ≤1 % de los periodos, k6 con CPU <85 %). Resultado actual: techo de ≈1100 rps en K3s y ≈1000 rps en MicroK8s; ahí satura el nodo, no el generador.
- `secuencia_piloto.sh` corre `idle`, `media` y `alta` con 3 repeticiones cada una (tasas fijadas con la aplicación actual: `media` 450 y `alta` 900 rps, iguales en ambas distribuciones; los pilotos ya hechos usaron NGINX estático y 900/1600 rps). Cada repetición pasa por `python3 -m k6.medicion.orquestador`: espera a que los relojes converjan, lanza k6, lee RAPL antes y después de la fase estable, consulta Prometheus y escribe los metadatos.
- Las corridas de medición las lanzo desde la consola de texto, con la sesión gráfica cerrada.
- Fallo controlado: `python3 -m k6.medicion.orquestador --fallo` mata el proceso de orquestación (`k3s` o `snap.microk8s.daemon-kubelite`) en el nodo que sostiene las VIP, durante carga media.

### 4. Campaña

El ejecutor recorre los tramos de una jornada según el plan fijado. En cada tramo:

1. Cambia la etiqueta de Prometheus y libera la memoria.
2. Mide la ventana de referencia sin VMs.
3. Construye el clúster midiendo energía y red, y lo verifica.
4. Mide el RTT y lista los procesos del plano de control.
5. Hace las 6 corridas y repite una vez las no válidas.
6. Mide el almacenamiento y hace la corrida con fallo.
7. Destruye el clúster y respalda los datos fuera del repositorio.

Todo queda en `data/campana/diario/`.

Se lanza desde la consola de texto, con el modo medición activo, dentro de `tmux` para que sobreviva al cierre de la consola:

```bash
tmux new -s campana
python3 -m k6.medicion.campana --plan data/campana/plan_campana_v1.json --jornada <n> --bloques <i>-<j>
# Ctrl+B y luego D para dejarlo corriendo; `tmux attach -t campana` para volver
cat data/campana/diario/estado_actual.json                # avance sin entrar a tmux
```

- `--simulacro` hace lo mismo con ventanas cortas, sin exigir el modo medición, y escribe en `data/campana_simulacro/` (no versionado).
- `--reanudar` retoma desde el inicio del tramo interrumpido, según el diario. Un bloque que quedó a medias en otra jornada se rehace desde su primer tramo.
- Ctrl+C detiene k6 y restaura el fallo si estaba inyectado. No borra datos ni destruye el clúster: antes de `--reanudar` hay que destruirlo con `DESPLIEGUE_REGISTRO=data/campana/despliegue_<dist>.jsonl k6/operacion/despliegue.sh <dist> destruir <ciclo>`, donde el ciclo es 100 + bloque. El ejecutor no arranca si hay VMs encendidas.

Análisis pre-registrado (`docs/preregistro/plan-campana-v1.md`): `python3 -m analysis.campana.todo --datos data/campana --salida analysis/salidas/<fecha>_campana`.

Los resultados crudos de k6 (`data/k6-crudo/`) no se versionan por tamaño. La latencia de cada corrida se reproduce desde la caché versionada: hay que copiar `analysis/salidas/2026-11-22_campana/cache_latencia.json` a la carpeta de salida antes de correr el análisis. Así, todas las salidas salen idénticas a las versionadas (ver [`reproducibilidad.md`](docs/reproducibilidad.md)).

## Protocolo experimental

- Carga abierta (`ramping-arrival-rate`) generada por k6 en el host: estabilización 120 s, ascenso 30 s, fase estable 180 s (única ventana de medición), descenso 30 s.
- Escenarios: `idle` (sin tráfico), `media` (450 rps) y `alta` (900 rps), iguales en ambas distribuciones.
- 8 bloques pareados: en cada bloque, un tramo por distribución en orden sorteado, con el clúster construido desde cero, 2 repeticiones por escenario y una corrida con fallo.
- Solo se falla 1 de 3 nodos a la vez para conservar quórum.
- Análisis: Wilcoxon exacto pareado por bloque, corrección de Holm, Hodges-Lehmann, TOST con margen de ±5 % y modelo mixto de sensibilidad. El detalle está en el pre-registro.

## Diferencias entre K3s y MicroK8s

| Aspecto | K3s | MicroK8s |
|---|---|---|
| Instalación | script `get.k3s.io` | snap con canal fijado |
| Unión de nodos | `--server` + token | `add-node` / `join` con token de un solo uso, un nodo a la vez |
| Manifiesto de kube-vip | auto-aplicado desde el directorio de manifiestos | `kubectl apply` explícito |
| Estabilización del arranque | sin ajustes extra | `apiserver-kicker` enmascarado, `refresh-certs` tras cada `join`, timeouts largos |
| Datastore / puerto API | etcd / `6443` | Dqlite / `16443` |

## Limitaciones conocidas

- Un único host físico; con SMT, cada VM comparte núcleo físico con su hilo hermano.
- El canal `1.36/stable` de MicroK8s no es una versión exacta; queda fija después del primer install.
- La imagen base de Ubuntu se registra solo por su SHA-256: `current` cambia y la URL no fija una versión.
- Con `svc_election: "false"` el nodo que sostiene las VIP depende de qué pod toma el *lease*; cada repetición lo registra en sus metadatos.
- El NGINX estático no exigía al nodo: con límite `500m` el techo era el estrangulamiento del pod y con `2000m` el generador k6. Apliqué la contingencia SHA-256 de la Etapa 2 (njs, N = 300, valor inicial sin otros probados); detalle en `evidencia_T-20.md`, secciones 6.5 y 6.6.
- Entre sesiones de medición distintas la potencia absoluta del host cambia en torno a 1 W con la misma carga (curvas paralelas); dentro de una sesión la desviación es ≤0,03 W. El salto está en la CPU fuera de los núcleos (L3/CCX) y aparece con eventos (`salir`/`entrar`, reinicio de las VMs, reconstrucción). El mecanismo exacto no está identificado. El diseño pareado por bloque lo neutraliza. Detalle en `evidencia_T-20.md` §7.4 y `evidencia_E6.md` §2.10.
- El contador RAPL se desborda cada ~8500 s a 7,7 W; el orquestador lo corrige, pero el análisis debe corregir también las muestras crudas de Scaphandre.
- La política de reloj acepta un desfase del host de hasta 100 ms respecto a NTP (VMs ≤5 ms respecto al host).

## Enlaces

- Backlog: <https://github.com/users/Coto2412/projects/2>
- Evidencias: [`docs/evidencia/`](docs/evidencia/)
- Informe de Etapa 1: [`docs/Entrega_1_Proyecto_de_Título.pdf`](docs/Entrega_1_Proyecto_de_Título.pdf)
- Informe de Etapa 2: [`docs/Entrega_2_Proyecto_de_Título.pdf`](docs/Entrega_2_Proyecto_de_Título.pdf)
- Informe de Etapa 3: [`docs/Entrega_3_Proyecto_de_Título.pdf`](docs/Entrega_3_Proyecto_de_Título.pdf)
- Pauta y rúbrica: [`docs/Pauta_y_Rubrica_Trabajo_de_Titulo.pdf`](docs/Pauta_y_Rubrica_Trabajo_de_Titulo.pdf)
- Diagramas fuente (PDF vectorial; los PNG de `docs/img/` se generan con `pdftoppm -png -r 220 -singlefile`): [`docs/figura_arquitectura.pdf`](docs/figura_arquitectura.pdf), [`docs/figura_topologia_red.pdf`](docs/figura_topologia_red.pdf), [`docs/figura_observabilidad.pdf`](docs/figura_observabilidad.pdf)

Cada clúster: [`k3sHA/README.md`](k3sHA/README.md) · [`microk8sHA/README.md`](microk8sHA/README.md)
