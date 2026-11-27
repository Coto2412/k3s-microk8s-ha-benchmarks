# Matriz de requisitos y evidencia (borrador, 26 y 27-nov-2026)

Requisitos del capítulo 1 de la Entrega 1 (sección 1.4). Para cada uno se indica la evidencia concreta en el repositorio y un estado propuesto:
- **Cumplido:** hay evidencia y se cumplió como se definió.
- **Cumplido con desviación:** se cumplió, pero de una forma distinta a la definida, con el cambio documentado.
- **Pendiente:** todavía no hay evidencia en el repositorio.

Rutas relativas a la raíz. «Campaña» es `plan-campana-v1`: 8 bloques, con 96 corridas normales y 16 con fallo, todas válidas. Sus salidas están en `analysis/salidas/2026-11-22_campana/` y los resultados en `docs/evidencia/resultados_campana.md`.

## Resumen

| Grupo | Requisitos | Cumplido | Con desviación | Pendiente |
|---|---|---|---|---|
| Arquitectura (RF) | 5 | 4 | 1 | 0 |
| Automatización (RNF) | 4 | 4 | 0 | 0 |
| Energía (RE) | 4 | 3 | 1 | 0 |
| Observabilidad (RO) | 8 | 8 | 0 | 0 |
| Evaluación (REX) | 7 | 5 | 2 | 0 |
| Resiliencia (RR) | 4 | 4 | 0 | 0 |
| Nube pública (RC) | 3 | 0 | 0 | 3 |
| **Total** | **35** | **28** | **4** | **3** |

## 1. Arquitectura y orquestación (RF)

| ID | Requisito | Evidencia | Estado |
|---|---|---|---|
| RF-01 | K3s HA, 3 servidores con etcd embebido | `k3sHA/ansible/roles/k3s_server/tasks/main.yml` (`--cluster-init` en los 3 servidores). Se construyó 16 veces en la campaña (`data/campana/b0*_k3s/tramo.json`). Validación de HA: `k6/operacion/validacion.py` (`comprobar_ha`) y `docs/evidencia/evidencia_T-22.md` §3. | Cumplido |
| RF-02 | MicroK8s HA, 3 nodos con Dqlite | `microk8sHA/README.md` (3 nodos de plano de control; `microk8s status` da `high-availability: yes` y 3 nodos maestros del datastore). Se construyó 16 veces en la campaña. Misma validación de HA que RF-01. | Cumplido |
| RF-03 | IP virtual del plano de control con VRRP | VIP con kube-vip en modo ARP y elección de líder (`k3sHA/ansible/roles/kube_vip/templates/kube-vip.yaml.j2`, igual en MicroK8s). La VIP migró en las 16 corridas con fallo: media de 21,3 s en K3s y 19,1 s en MicroK8s (`secundaria_recuperacion.csv`). | Cumplido con desviación: kube-vip reemplazó a Keepalived/VRRP. El cambio quedó justificado en la Entrega 2. |
| RF-04 | Misma aplicación y misma interfaz | Misma imagen fijada por digest, `nginx:1.30.6@sha256:eb1c896d…`, en `{k3s,microk8s}HA/ansible/group_vars/all.yml`. Mismo manifiesto `k8s/nginx-deployment.yaml.j2` y mismo Service `LoadBalancer` con kube-vip (`k8s/nginx-service.yaml.j2`). Carga de SHA-256 ×300 por solicitud (pre-registro §9). | Cumplido |
| RF-05 | Mismo QEMU/KVM y VMs equivalentes | `{k3s,microk8s}HA/terraform/variables.tf`: 3 VMs de 2 vCPU, 4096 MB y 50 GB, en la misma subred; solo cambia el nombre del clúster. Misma afinidad de vCPU (`config/vcpupin.xsl.tftpl`) y la misma imagen de Ubuntu Server 24.04. | Cumplido |

## 2. Automatización e infraestructura (RNF)

| ID | Requisito | Evidencia | Estado |
|---|---|---|---|
| RNF-01 | Infraestructura reconstruible con código | Terraform en `{k3s,microk8s}HA/terraform/`. Cada tramo de la campaña construyó el clúster desde cero y lo destruyó al final: 16 construcciones (8 por distribución), todas al primer intento (`docs/evidencia/evidencia_E4-E5.md` §8). Además se construyó para E9.7 (`data/complementarios/despliegue_<dist>.jsonl`). | Cumplido. Prueba desde un clon limpio el 27-nov: ambos clústeres se construyen, hacen una corrida corta y se destruyen (`docs/reproducibilidad.md`). |
| RNF-02 | Configuración con Ansible | Playbooks por distribución en `{k3s,microk8s}HA/ansible/`. El host se configura con `ansible/playbook.yml` (Prometheus, Node Exporter, Scaphandre, chrony, k6 y operador del host). | Cumplido |
| RNF-03 | Nodos homogéneos | Igual que RF-05. Las diferencias se limitan a los roles propios de cada distribución, que cuantifica `analysis/complejidad.py` (`docs/evidencia/evidencia_E9.md` §2). | Cumplido |
| RNF-04 | Configuración y scripts versionados | Repositorio git con Terraform, Ansible, manifiestos, k6 (`k6/escenarios/`) y análisis (`analysis/`). La etiqueta `plan-campana-v1` fija el código de la campaña, y el código no cambió entre jornadas. Los resultados crudos de k6 (`data/k6-crudo/`) quedan fuera de git por tamaño (`data/.gitignore`), con respaldo manual. | Cumplido. Desde un clon limpio, el análisis se reproduce byte a byte con la caché de latencia versionada (`docs/reproducibilidad.md`). Falta la etiqueta `datos-campana-v1`. |

## 3. Observabilidad energética (RE)

| ID | Requisito | Evidencia | Estado |
|---|---|---|---|
| RE-01 | Energía del host con Scaphandre sobre RAPL | Variable principal: RAPL `package-0`, leído directamente (pre-registro §1 y §2). Scaphandre se registra en cada corrida como contraste (`scaphandre_W` en `corridas.csv`). | Cumplido con desviación: la medición principal es el contador RAPL directo y Scaphandre queda como contraste. Coinciden: en las 112 corridas, la diferencia mediana es −0,001 W y la máxima, 0,19 %. |
| RE-02 | Contador inicial y final por corrida | En cada metadato, `rapl.energy_uj_inicio`, `rapl.energy_uj_fin`, `rapl.delta_uj` y `rapl.desbordamiento`, con corrección por `max_energy_range_uj` (por ejemplo, `data/campana/b01_k3s/metadatos/k3s_media_r01.json`). También en cada construcción (energía del despliegue). | Cumplido |
| RE-03 | Dominio de medición explícito | `rapl.dominio = package-0` en cada metadato. El pre-registro §1 obliga a hablar de «potencia media del paquete según RAPL» y nunca de «consumo del equipo». Ver `docs/evidencia/evidencia_T-16.md` §2.1. | Cumplido |
| RE-04 | Contador directo contra Scaphandre en una ventana común | `docs/evidencia/evidencia_T-16.md` §2.3 a §2.6: ventanas de 60 s, intercalado con `analysis/verificacion/bracket.py` y comparación con Prometheus. En la campaña, la concordancia de RE-01 se repite en las 112 corridas. | Cumplido |

## 4. Observabilidad de recursos y rendimiento (RO)

| ID | Requisito | Evidencia | Estado |
|---|---|---|---|
| RO-01 | CPU de los nodos | Node Exporter en las VMs, recogido por Prometheus. Familia secundaria `secundaria_cpu.csv`. | Cumplido |
| RO-02 | Memoria de los nodos | Node Exporter, más la memoria del host y el RSS de QEMU (`recursos_host` en cada metadato). Familia secundaria `secundaria_memoria.csv`. | Cumplido |
| RO-03 | Series temporales en Prometheus | Ventana de Prometheus exportada por corrida (`data/campana/<sesión>/prometheus-ventanas/`, por ejemplo 1701 series en `k3s_media_r01`), referenciada en `ventana_prometheus` de cada metadato. | Cumplido |
| RO-04 | Solicitudes por unidad de tiempo | Resumen y serie por segundo de k6 en cada corrida (`k6-resultados/*.resumen.json`, `*.por_segundo.json.gz`). Solicitudes completadas en `corridas.csv`. | Cumplido |
| RO-05 | Latencia, p95 y p99 | Familia secundaria `secundaria_latencia.csv` y figura `figura_espectro_latencia.pdf`. | Cumplido |
| RO-06 | Tasa de solicitudes fallidas | Fallidas y descartadas de k6 por corrida (`corridas.csv`), revisadas en `anomalias.csv`. | Cumplido |
| RO-07 | Marcas de tiempo compatibles | chrony en el host y las VMs (`docs/evidencia/evidencia_T-34.md`). Antes de cada corrida se exige un desfase menor a 100 ms en el host y a 5 ms en las VMs (pre-registro §9; `reloj_antes` en cada metadato). | Cumplido |
| RO-08 | Identificación de cada ejecución | Ruta `data/campana/b<bloque>_<dist>/metadatos/<dist>_<escenario>_r<rep>.json`, con `distribution`, `escenario`, `repeticion` y `t_inicio`/`t_fin` en cada metadato. Etiqueta `distribution` en Prometheus (`docs/evidencia/evidencia_E1-E2.md` §1). | Cumplido |

## 5. Evaluación experimental (REX)

| ID | Requisito | Evidencia | Estado |
|---|---|---|---|
| REX-01 | idle, media y alta definidos antes de medir | Pre-registro §2: idle sin tráfico, media a 450 rps y alta a 900 rps, con carga abierta de k6 y fases fijas. Escenarios en `k6/escenarios/{idle,media,alta}.js`. Pre-registro fijado antes de la jornada 1 (etiqueta `plan-campana-v1`). | Cumplido |
| REX-02 | Réplicas con registros originales | 8 bloques × 2 repeticiones por celda, y una corrida con fallo por tramo: 112 corridas, cada una con sus crudos (energía, k6, Prometheus y muestreo del host). | Cumplido |
| REX-03 | Estabilización y verificación previa | Después de cada construcción, `tramo.verificar` (`k6/medicion/tramo.py`) aplica las comprobaciones de `k6/operacion/validacion.py` (HA, VIP y Prometheus). Antes de cada corrida hay 120 s de estabilización (pre-registro §2), se espera a que los relojes converjan (`reloj_antes`, `reloj_espera_s`) y se verifica el estado del host (`estado_host`). Las precondiciones de la jornada están en `k6/medicion/campana.py` (`precondiciones`). | Cumplido |
| REX-04 | Calidad de datos antes del análisis | Revisión automática del pipeline (`anomalias.csv`: desbordamientos, swap y fallidas), integridad de las corridas con fallo (`integridad_fallo.csv`, 10 de 16 cumplen; las 6 restantes fallan solo en la continuidad del observador `kubectl`) y continuidad de Prometheus (`analysis/verificacion/continuidad.py`). | Cumplido. Los umbrales de integridad no se cambiaron después de ver los datos (`docs/preregistro/desviaciones.md`, entrada 2). |
| REX-05 | Unidad de trabajo, energía por solicitud y potencia media | Potencia media = ΔE/Δt (variable principal) y J por solicitud completada en media y alta (`secundaria_energia_por_solicitud.csv`). | Cumplido |
| REX-06 | Prueba elegida y documentada | Pre-registro §3 a §6: Wilcoxon exacto pareado por bloque, Holm, Hodges-Lehmann, TOST con ±5 % y modelo mixto de sensibilidad. | Cumplido con desviación: modelo mixto no ajustado, familia de memoria sin significación posible con n = 8 y aproximación normal por empates en alta (`desviaciones.md`, entradas 3 a 5). |
| REX-07 | Política de energía constante y condiciones registradas | `estado_host` en cada metadato (perfil `balanced`, boost apagado, modo medición, sin sesión gráfica, sin contenedores). Afinidad de vCPU en Terraform. Covariables de fclk, socclk, temperatura y frecuencia por corrida. | Cumplido con desviación: la versión del kernel no se guarda en cada metadato. Según el journal (`journalctl -b <n> -k`), las 4 sesiones de arranque que cubren la campaña (del 20 al 22-nov) usaron `7.0.0-43-generic`, instalado el 16-nov (`/var/log/dpkg.log`). E9.7 (26-nov) usó el mismo kernel. |

## 6. Resiliencia (RR)

| ID | Requisito | Evidencia | Estado |
|---|---|---|---|
| RR-01 | Fallo controlado de un nodo | `k6/operacion/fallo-controlado.sh`, invocado por `k6/lib/fallo.py`. 16 corridas con fallo en la campaña y 8 en E9.7, sin pérdida de quórum. | Cumplido |
| RR-02 | Inicio y detección del fallo | Marcas de inyección (`t_antes`/`t_despues`) y transición a NotReady del observador en cada metadato (`fallo.analisis.tiempos_s`). Secuencia completa en las 16 corridas (`integridad_fallo.csv`). | Cumplido |
| RR-03 | Recuperación del clúster y de la aplicación | Campaña: migración de las VIP, API y Ready tras restaurar (`secundaria_recuperacion.csv`, `figura_recuperacion.pdf`). E9.7: pod de NGINX en el nodo caído, reprogramado en otro nodo; caída de la aplicación de ≈ 303 s en ambas distribuciones (`docs/evidencia/evidencia_E9.md` §4b, `analysis/salidas/2026-11-26_fallo_pod/`). | Cumplido |
| RR-04 | Solicitudes afectadas | Fallidas y descartadas de k6 en la ventana del fallo (`fallo.analisis.k6`). En E9.7, solicitudes fallidas por corrida (`fallo_pod.csv`). | Cumplido |

## 7. Contraste con nube pública (RC)

| ID | Requisito | Evidencia | Estado |
|---|---|---|---|
| RC-01 | Solo fuentes identificables | Ninguna en el repositorio. Se resuelve en el informe final (OE4). | Pendiente |
| RC-02 | Plataforma, instancia, métrica y condiciones de cada dato externo | Igual que RC-01. | Pendiente |
| RC-03 | Contraste como evidencia contextual, no como medición directa | Igual que RC-01. La limitación ya está planteada en la Entrega 3 (sexta limitación). | Pendiente |

## 8. Notas para la redacción

- **Desviaciones a declarar en el informe:** RF-03 (kube-vip en vez de VRRP), RE-01 (RAPL directo en vez de Scaphandre), REX-06 (entradas 3 a 5 de `desviaciones.md`) y REX-07 (kernel reconstruido desde el journal).
- **Limitaciones que no son incumplimientos:** estrato de liderazgo del KCM no controlado (`resultados_campana.md` §8), desfase de ≈ 1 W sin causa identificada (§5b) y alcance de E9.7 (1 réplica, tolerancias por defecto).
