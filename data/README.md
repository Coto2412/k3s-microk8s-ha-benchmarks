# data/

Resultados del laboratorio, versionados como respaldo. El JSON crudo de k6 no se versiona.

## Estructura

```
data/
├── calibracion/<fecha>_<distribución>/     calib_<distribución>_<fecha>.json (una por calibración)
├── pilotos/<fecha>_<distribución>/         una carpeta por secuencia de pilotos
├── campana/plan_campana_v1.json            plan de la campaña, fijado con la etiqueta plan-campana-v1 (lo genera k6/medicion/plan_campana.py)
├── campana/bNN_<distribución>/             un tramo de la campaña (k6/medicion/campana.py): las carpetas de una sesión,
│                                           más tramo.json (mediciones del tramo) y registros/ (logs del orquestador y del despliegue);
│                                           bNNr_ en el día de reserva; <sesión>_interrumpido_<hora> si se reanudó
├── campana/diario/                         jornada_<n>.jsonl y .log (un paso por línea) y estado_actual.json
├── campana/despliegue_<distribución>.jsonl registro de despliegue de la campaña (ciclo = 100 + bloque; 200 + bloque en la reserva)
├── campana_descartada/<fecha>_intento<n>/   lanzamientos de la campaña descartados y apartados (desviaciones.md, entrada 1)
├── complementarios/<fecha>_<distribución>_fallo-pod[b]/  fallo con el pod de NGINX en el nodo caído (E9.7); se analizan las
│                                           sesiones fallo-podb; la r01 suelta de 2026-11-26_k3s_fallo-pod queda fuera (evidencia_E9.md §4b);
│                                           despliegue_<distribución>.jsonl con su registro de despliegue
├── complementarios_descartados/<sesión>/   mediciones complementarias descartadas, con el motivo en evidencia_E9.md §4b
├── pilotos/bNN_<distribución>/             bloque 0 de ensayo (--tipo piloto), mismo formato
├── verificacion/<fecha>_<distribución>/    verificaciones del orquestador, fallos controlados y pilotos de T-17.4
│     las sesiones `<fecha>_<distribución>_T-22` añaden `validacion/` (salida de k6/operacion/validacion.py)
│     cada carpeta de sesión lleva:  k6-resultados/  metadatos/  prometheus-ventanas/
├── exploratorio/<fecha>_<distribución>[_nota]/   corridas con otra política (boost encendido) o de sesiones previas;
│                                                 mismas subcarpetas, se citan en la evidencia pero no son resultados
├── reposo/                                 potencia del host sin VMs (reposo_host_s<NN>.json)
├── despliegue/                             tiempos de construcción y destrucción (despliegue_<distribución>.jsonl)
├── humo/                                   pruebas de humo de k6 (k6/medicion/correr.sh)
├── diagnostico/<fecha>/                    salidas de k6/diagnostico/diagnostico_desfase.py (T-24.4); despliegue_k3s.jsonl con ciclo 300 + n;
│                                           desde el 27-nov, huella_inicial.json (k6/diagnostico/huella.py) y abab_<factor>_*.json
├── calibracion/despliegue_<distribución>.jsonl registro de despliegue de la capacidad máxima (T-24.5, ciclo 600);
│                                           capacidad_<distribución>_<fecha>.json en calibracion/2026-11-27_<distribución>/
├── prometheus-snapshots/                   snapshots de la TSDB copiados con --copiar-snapshot
└── k6-crudo/<tipo>/<sesión>/               JSON crudo de k6, ignorado por git
```

La sesión por defecto es la fecha local y la distribución (`2026-10-27_k3s`); `k6/medicion/orquestador.py --sesion` la cambia y `k6/medicion/secuencia_piloto.sh` la fija una vez para toda la secuencia.

Las sesiones `<fecha>_<distribución>_control` (RTT y cgroups) y `<fecha>_<distribución>_fallo` (media con fallo) comparten la configuración definitiva y son `--tipo piloto`.

Las sesiones `2026-10-27_*` son la configuración inicial de los pilotos (NGINX estático, límite `500m`, 900 y 1600 rps). Las `2026-10-28_*` son la configuración definitiva (SHA-256 ×300 con njs, límite `2000m`, 450 y 900 rps); ambas son `--tipo piloto` y ninguna entra en la campaña.

## Contenido de una sesión

| Carpeta | Archivos |
|---|---|
| `k6-resultados/` | `<base>.por_segundo.json.gz` (`t`, `solicitudes`, `fallidas`, `descartadas`, `p50_ms`, `p95_ms`, `p99_ms`, `max_ms`) y `<base>.resumen.json` |
| `metadatos/` | `<base>.json` con la ventana estable y el contexto de la medición; con fallo controlado, además `<base>.observador.json.gz` con las muestras del host; desde el esquema 3, `<base>.muestreo.json.gz` con el muestreo local del host |
| `prometheus-ventanas/` | `<base>.json.gz`: muestras de Prometheus de la ventana (host, VMs, Scaphandre, kube-state-metrics) |

`<base>` es `<prefijo><distribución>_<escenario>_r<NN>`. El prefijo es `piloto_` o `verif_`; las corridas definitivas no llevan. Con fallo controlado el escenario es `media-fallo`. El `sha256` del crudo queda en los metadatos.

Los snapshots de Prometheus son acumulativos: cada uno contiene a los anteriores, así que se conserva el último de cada bloque. En la campaña, el ejecutor toma uno al final de cada bloque y lo guarda en `~/tesis_respaldo/prometheus/` (fuera del repositorio) con su SHA-256 en el diario; las corridas usan `--sin-snapshot`. El JSON crudo de k6 se copia también a `~/tesis_respaldo/k6-crudo/`.

## Metadatos de una repetición

Los escribe `k6/medicion/orquestador.py`. Las rutas que contienen apuntan a esta misma estructura.

| Campo | Contenido |
|---|---|
| `t_inicio`, `t_fin` | fase estable (punto medio de las dos lecturas de RAPL); `t_ejecucion_*` es la ejecución completa de k6 |
| `parametros` | tasa, fases, `pre_vus`, `max_vus`, espera de estabilización |
| `tipo`, `valida_para_campana`, `motivos_no_valida` | `definitiva`, `piloto`, `calibracion` o `verificacion`; solo una corrida `definitiva` con el host dentro de la política es válida para la campaña |
| `rapl` | `energy_uj` al inicio y fin, `max_energy_range_uj`, `desbordamiento`, `delta_uj`, `potencia_media_W` (`package-0`) |
| `estado_host`, `reloj_antes`, `reloj_espera_s` | estado frente a la política de medición y `chronyc tracking` del host y las VMs; el orquestador aborta si el reloj no converge |
| `nodo_vip_plano_control`, `nodo_vip_servicio`, `nodo_pod`, `titulares` | quién sostiene la `.100` y la `.150` y dónde corre NGINX, al inicio y al fin |
| `k6` | código de salida, CPU, `sha256_json`, rutas de los archivos, tamaño del crudo, versión |
| `ventana_prometheus`, `snapshot` | archivo de la ventana y snapshot copiado (si hubo) |
| `fallo` | solo con `--fallo`: nodo fallado, eventos, reinicios de kube-vip y análisis de caídas y migración de las VIP |
| `fallo.analisis.tiempos_s` | solo con `--fallo` (corridas desde el 2-nov-2026): líder previo del `kube-controller-manager` y si era el nodo fallado, `notready`, migración de cada VIP, API restablecida, restauración, `ready_tras_restauracion` y fallidas de k6 |
| `rtt` | solo con `--rtt`: `inicio` y `fin` (antes de la estabilización y después de k6, fuera de la fase estable) con min/media/máx/mdev/pérdida de ping del host a las VIP y a cada nodo y entre nodos |
| `red_virtual` | NIC (tipo, red y modelo) de cada dominio activo y modo de la red de libvirt (`forward`, puente, dirección) |
| `recursos_host` | `inicio` y `fin` (fuera de la ventana): `MemAvailable`, swap, contadores `pswpin`/`pswpout` y RSS de cada proceso QEMU; `resumen` con las páginas de swap movidas y el mínimo de `MemAvailable` de Prometheus en la ejecución completa |
| `cgroup_cp` | solo con `--cgroup-cp`: `cpu.stat` (`usage_usec`) y `memory.current` de las unidades del plano de control de cada nodo, leídos 5 s antes de la fase estable (rampa) y justo después de su término |
| `estado` | desde el esquema 3: `completa` o `abortada_memoria` (MemAvailable < 512 MB; el orquestador termina k6 y sale con código 86) |
| `instrumentacion` | desde el esquema 3: fotos del host 1 s antes de la lectura inicial de RAPL y justo después de la final (cpuidle, interrupciones, CPU por hilo de QEMU, KSM, halt polling, contadores de KVM de `tesis-kvm-stats`, temperatura, frecuencia) y de las VMs por SSH 10 s antes y 5 s después de la fase estable; con la hora real, la duración de cada foto y el intervalo que cubren los deltas |
| `muestreo_host`, `memoria_bajo_umbral` | desde el esquema 3: muestras locales cada 2 s durante toda la corrida (`<base>.muestreo.json.gz`: MemAvailable, SwapFree, `pswpin`/`pswpout`, temperatura y frecuencia media) y su resumen por corrida y por fase estable; `memoria_bajo_umbral` es verdadero si MemAvailable bajó de 1024 MB (no excluye la corrida) |

## Tamaño

El crudo de k6 pesa hasta ~144 B por solicitud; sobre unos 3300 rps en la fase estable un archivo superaría los 100 MB que admite GitHub (extrapolación, no verificada a esas tasas). El orquestador avisa al llegar al 80 % de ese límite. Un snapshot de Prometheus es una copia completa de la TSDB y crece con el tiempo, por eso se copia solo cuando se pide.
