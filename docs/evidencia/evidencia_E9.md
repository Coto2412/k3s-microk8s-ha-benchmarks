# Evidencia E9 (Etapa 4): complementarios

Estado al 27-nov-2026: E9.1 a E9.5 y E9.7 hechos; E9.6 en borrador. Los scripts de E9.1 a E9.4 se escribieron antes de la campaña (18-nov) y se probaron con datos versionados de la Etapa 3.

## 1. E9.1 · Integridad de las corridas con fallo (T-25.3)

```
python3 -m analysis.campana.integridad_fallo --datos data/campana --salida analysis/salidas/<fecha>_campana
```

Entrega `integridad_fallo.csv`, con una fila por corrida con fallo, una columna por verificación (`ok`, `falla` o `no aplica`, con su detalle) y la columna `cumple`. Los umbrales son propios: un hueco máximo de 3 veces el período nominal y una cobertura de al menos 90 %.

**Continuidad, en la fase estable completa,** de estas fuentes:
- cada objetivo de Prometheus (`up`), con un período de 10 s;
- kube-state-metrics (`kube_node_status_condition`);
- el observador HTTP del host, cada 1 s;
- el estado vía `kubectl`, cada 2 s;
- los segundos de k6 con solicitudes;
- las lecturas de RAPL, que deben quedar a menos de 1 s de los bordes de la ventana.

**Secuencia de eventos:**

| Evento | Qué se verifica |
|---|---|
| Inyección | código 0, cota menor o igual a 2 s, y a ±2 s de lo programado |
| NotReady | ocurre entre 0 y la restauración |
| Migración de cada VIP | ocurre entre 0 y la restauración. Si el titular previo no era el nodo fallado, es «no aplica», y es «falla» si la VIP se movió igual. |
| API | caída y restablecimiento ordenados, antes de la restauración; «no aplica» si no cayó |
| Restauración | código 0 y a ±2 s de la retención |
| Ready | después de la restauración, dentro de la ventana, y nodo listo al final |
| Estrato de liderazgo | está determinado |

**Pruebas.**
- Autotest con huecos y cobertura conocidos. Además, una corrida sintética íntegra y otra con tres fallas inyectadas (código de inyección, VIP sin migrar y sin Ready): detecta exactamente esas tres.
- Las 10 corridas con fallo del 2-nov (`data/pilotos/2026-11-02_<dist>_fallo`) cumplen todas, con un hueco máximo de 4,8 s en el `kubectl` de K3s r01 y de 10 s en Prometheus.

## 2. E9.2 · Complejidad (`analysis/complejidad.py`)

Solo usa conteos reproducibles desde el repositorio.

| Métrica | K3s | MicroK8s |
|---|---|---|
| Tareas del rol del servidor (incluidos los handlers) | 14 | 28 |
| Tareas de Ansible en total | 60 | 79 |
| Líneas de IaC comunes | 667 | 667 |
| Líneas de IaC específicas | 114 | 227 |
| Tareas por nodo adicional | 2 | 7 |
| Órdenes (`command` o `shell`) por nodo adicional | 1 | 5 |
| Uniones secuenciales (`throttle: 1`, por Dqlite) | 0 | 1 |
| Retención de actualizaciones del snap | 0 | 1 |
| Tareas con reintentos | 0 | 4 |
| Esperas de disponibilidad de la API | 2 | 5 |
| Regeneración de certificados | 0 | 2 |
| Reinicios de la distribución | 0 | 3 |
| Servicio enmascarado (`apiserver-kicker`) | 0 | 1 |
| Token de unión por nodo (`add-node`) | 0 | 1 |

**Cómo se cuentan las líneas de IaC.** Se comparan los archivos de igual ruta en `k3sHA/` y `microk8sHA/`:
- sin comentarios ni líneas vacías;
- con el nombre de la distribución normalizado;
- con `difflib`, línea a línea.

Así, una línea que difiere solo en el nombre cuenta como común.

**Salidas:** `complejidad.csv`, `complejidad_roles.csv` y `complejidad_lineas.csv`, por archivo.

**Prueba:** el autotest normaliza y cuenta las tareas de un YAML conocido y corre sobre el repositorio.

## 3. E9.3 · Antes y después (`analysis/antes_despues.py`)

Entrega una tabla en formato largo (`antes_despues.csv`). Cada fila trae su fuente y su evidencia.

| Mejora | Antes | Después | Fuente |
|---|---|---|---|
| Boost de CPU (K3s, NGINX estático, `500m`) | activo: media a 1600 rps y alta a 2900 rps dan la misma potencia, 14,961 W (tope) | apagado: alta a 1600 rps da 7,764 W y la potencia crece con la carga | `data/exploratorio/2026-10-25_k3s_boost-activo`, `…/2026-10-26_k3s` |
| Boost de CPU, reposo del host sin VMs | 2,514 W (n = 9 ventanas) | 2,605 W (n = 9) | `data/reposo/` |
| Aplicación de referencia | estática con `500m` (900 y 1600 rps) | SHA-256 ×300 con `2000m` (450 y 900 rps). Los valores por distribución y escenario están en el CSV. | `data/pilotos/2026-10-27_<dist>`, `…/2026-10-28_<dist>` |
| kube-vip | original (K3s, 19-oct): VIP sin migrar en 0 de 1 corridas, API restablecida a los 93,7 s | contra el apiserver local: la VIP migró en 16 de 16 corridas (100 y 450 rps); mediana de la API de 18,4 a 21,7 s | `analysis/salidas/*recuperacion*/recuperacion.csv` |
| Diseño estadístico (diferencia MicroK8s − K3s en idle / media / alta) | sesiones separadas, misma configuración: 0,000 / +0,009 / +0,055 W el 28-oct y −1,592 / −1,884 / −1,937 W el 2-nov. El signo y la magnitud dependen de la sesión. | bloques pareados (campaña, 8 bloques): +0,085 / +0,062 / +0,081 W, con sd entre bloques de 0,029 / 0,023 / 0,037 W | `data/pilotos/2026-10-28_<dist>`, `…/2026-11-02_<dist>`, `analysis/salidas/2026-11-22_campana/celdas.csv` |
| Fallo del nodo que aloja el pod | no medido: el protocolo movía el pod fuera del nodo que cae | caída de la aplicación de 302,9 s (K3s) y 302,8 s (MicroK8s), mediana de 4 corridas | `analysis/salidas/2026-11-26_fallo_pod/fallo_pod_resumen.csv` |
| Diagnóstico del desfase | causa desconocida; saltos de hasta ≈ 1,9 W entre sesiones | ningún factor cumple la regla, pero el salto está localizado en la CPU fuera de los núcleos (−0,88 y +1,86 W) | `analysis/salidas/2026-11-27_diagnostico/decision.json` |

**Límites de la comparación.**
- Las condiciones de antes y después no tienen las mismas tasas. La tabla compara condiciones, no efectos aislados.
- En el boost apagado del 26-oct, media tiene una sd de 1,095 W por el salto de nivel documentado en `evidencia_T-20.md` 7.4.

**Prueba:** el autotest verifica tres cosas: el tope del boost activo frente al apagado, que la VIP original no migró y que la diferencia entre sesiones separadas varía más de 10 veces la sd entre bloques pareados. También verifica que la caída con el pod en el nodo caído supera los 250 s.

**Actualización del 27-nov** (`analysis/salidas/2026-11-27_antes_despues/`):
- Antes, la fila del diseño estadístico decía «sin datos versionados». Ahora se calcula con los pilotos de la Etapa 3 y las celdas de la campaña.
- Se agregó la fila del pod en el nodo caído.
- La fila del diagnóstico ahora lee el texto y la localización del 27-nov. Antes leía una clave inexistente y volcaba el JSON completo.
- Las 35 filas anteriores son idénticas a las de `2026-11-22_antes_despues/`.

## 4. E9.4 · Capacidad máxima (`k6/calibracion/capacidad.py`, T-24.5)

Hace 3 pasadas de `k6.calibracion.calibrar` con `--tasas 800,…,1300` y `--seguir`, con los criterios de escalón sostenido de la Etapa 3, sobre el mismo clúster. Escribe `capacidad_<dist>_<ts>.json` en `data/calibracion/<sesión>/`, con lo siguiente:
- por pasada, el último escalón sostenido antes del primer fallo, el mayor escalón sostenido y los motivos de falla;
- la mediana y el rango de las 3 pasadas.

**Prueba.**
- Autotest: un fallo intermedio con un escalón sostenido después.
- `--resumir` sobre las calibraciones del 27-oct reproduce `ultima_tasa_sostenida`: 1100 rps en K3s y 1000 rps en MicroK8s.

**Procedimiento** (ejecutado el 27-nov desde la consola de texto, en modo medición, con un clúster a la vez):

```
sudo /usr/local/sbin/tesis-modo-medicion entrar
DESPLIEGUE_REGISTRO=data/calibracion/despliegue_k3s.jsonl k6/operacion/despliegue.sh k3s construir 600
python3 -m k6.calibracion.capacidad --distribucion k3s
DESPLIEGUE_REGISTRO=data/calibracion/despliegue_k3s.jsonl k6/operacion/despliegue.sh k3s destruir 600
# lo mismo con microk8s
sudo /usr/local/sbin/tesis-modo-medicion salir
```

**Tiempo.** Cada pasada tiene 6 escalones de 60 s, con 20 s de pausa: unos 8 min. Las 3 pasadas toman unos 25 min por distribución, más la construcción y la destrucción.

**Resultados (27-nov, en modo medición, después de reiniciar el equipo).** Sesiones `data/calibracion/2026-11-27_k3s/` y `2026-11-27_microk8s/`, 3 pasadas cada una sobre el mismo clúster (ciclo 600). Las construcciones tomaron 394 s (K3s) y 1160 s (MicroK8s), dentro de los rangos de la campaña. Registro en `data/calibracion/despliegue_<dist>.jsonl`.

| | K3s | MicroK8s |
|---|---|---|
| Capacidad (último escalón sostenido antes del primer fallo), por pasada | 1100, — (falla a 800), 1100 | 1000, 900, 1000 |
| Mayor escalón sostenido, por pasada | 1100, 1100, 1100 | 1000, 1100, 1000 |
| Primer escalón que falla siempre | 1200 | 1100 (2 de 3 pasadas) y 1200 |
| Tasa aplicada a 1300 rps pedidos (techo de saturación) | 1103 a 1113 | 1079 a 1096 |
| p95 a 1000 rps | 6,0 a 9,5 ms | 7,8 a 38,4 ms |
| CPU del pod en saturación | 1,75 a 1,77 núcleos | 1,72 a 1,74 núcleos |

**Lectura.**
- **K3s sostiene 1100 rps en las 3 pasadas y MicroK8s, 1000 rps** (1100 en una sola). Se reproducen los valores de la calibración del 27-oct (Etapa 3): 1100 y 1000 rps.
- **El límite no es el generador** (`limite_por_generador: false`, CPU de k6 entre 0,21 y 0,36) **ni la cuota del pod:** no hubo periodos estrangulados y el pod no pasa de ≈ 1,77 núcleos, por debajo del límite de 2000m. Lo que se satura es la CPU de la VM (2 vCPU), que el pod comparte con los componentes del clúster. MicroK8s deja algo menos de CPU al pod, lo que coincide con su mayor uso de CPU en la campaña (familia secundaria de CPU).
- **Dos fallos aislados,** que no se repiten en el escalón siguiente: la pasada 2 de K3s falla a 800 rps (248 descartadas, 316 VUs y p95 de 3,6 ms, un transitorio al inicio de la pasada) y la pasada 2 de MicroK8s falla a 1000 rps solo por VUs (p95 de 38 ms), pero sostiene 1100. Por eso la «capacidad» estricta de esas pasadas queda baja, y el mayor escalón sostenido describe mejor el límite.
- **Alcance:** 3 pasadas sobre un solo clúster por distribución, así que es variabilidad dentro del clúster, no entre construcciones. Escalones de 100 rps: la diferencia real puede ser menor que 100 rps. A 1300 rps pedidos, el techo de MicroK8s queda ≈ 1,5 a 2 % bajo el de K3s.

## 4b. E9.7 · Fallo del nodo que aloja el pod de NGINX (retroalimentación de la entrega 3)

Es un complementario, fuera del pre-registro: la campaña no se modifica. Mide la reprogramación real del pod cuando cae su nodo. En la campaña, en cambio, el protocolo movía el pod fuera del nodo fallado (`evidencia_retroalimentacion3.md` §5.4).

**Protocolo.** Es el mismo fallo de la campaña: detener la unidad de la distribución en el titular de las dos VIPs, en el escenario media a 450 rps. Cambia lo siguiente:
- **El pod de NGINX parte en el nodo que cae** (`--fallo-pod-en-nodo`, con `fallo.ubicar_pod`):
  - se acordonan los otros dos nodos;
  - se borra el pod, y el ReplicaSet lo recrea en el único nodo disponible;
  - se desacordonan los otros dos nodos.

  No se usa `nodeSelector`, porque dejaría el pod fijo en ese nodo. Tampoco `rollout restart`: su anotación cambia la plantilla, y K3s, al reaplicar su manifiesto cuando el nodo vuelve, lanzaría un despliegue nuevo en medio de la corrida. Esto se vio en la primera prueba.
- **Tolerancias por defecto:** `not-ready` y `unreachable` con `tolerationSeconds: 300`, iguales en ambas distribuciones. No se tocan.
- **Retención de 540 s y fase estable de 660 s**, para que alcancen a ocurrir el desalojo (≈ NotReady + 300 s) y la reprogramación antes de restaurar el nodo.
- **La imagen se descarga antes en los 3 nodos** (`fallo.predescargar`). Así, la reprogramación no incluye bajarla por la Wi-Fi.
- **El observador registra cada 2 s los pods de la aplicación:** nodo, Ready y si se están borrando.

**Métricas por corrida** (`fallo.reprogramacion`, en s desde el fallo):
- `desalojo`, `pod_nuevo_creado` y `pod_nuevo_ready`, y el nodo de destino;
- la caída de la aplicación vista desde el host: `app_caida_desde`, `app_restablecida` y `app_caida`;
- las solicitudes fallidas y descartadas por k6;
- además, los tiempos de la campaña: NotReady, migración de las VIPs, API y Ready tras la restauración.

**Análisis:**
```
python3 -m analysis.fallo_pod --sesiones data/complementarios/<fecha>_k3s_fallo-pod,data/complementarios/<fecha>_microk8s_fallo-pod --salida analysis/salidas/<fecha>_fallo_pod
```
Entrega la mediana y el rango por distribución y, como apoyo, Mann–Whitney exacto (con 4 contra 4, el p mínimo es 0,029).

**Pruebas** (26-nov, fuera del modo medición, en `data/campana_simulacro/`, no versionado). Las filas 1 y 2 son de K3s:

| Prueba | NotReady | Desalojo | Pod nuevo Ready | Aplicación caída | Fallas después de la recuperación |
|---|---|---|---|---|---|
| 1 (con `rollout restart`) | 69,9 s | 369,9 s | 371,9 s (node3) | 70,8 a 371,8 s (301,0 s) | 257 entre 540 y 600 s, por el despliegue que lanzó K3s |
| 2 (borrando el pod) | 44,6 s | 344,6 s | 346,6 s (node1) | 45,7 a 347,5 s (301,8 s) | 0 |
| MicroK8s (borrando el pod) | 52,7 s | 352,8 s | 354,8 s (node2) | 52,8 a 356,7 s (303,9 s) | 0 |

**Lectura de la prueba.**
- La aplicación no cae al detener la unidad. El contenedor sigue sirviendo hasta que el nodo pasa a NotReady y Kubernetes saca el endpoint del servicio: entre 0 y 45 s hubo 0 fallas.
- Desde ahí queda caída los 300 s de la tolerancia, hasta que el pod se desaloja y se recrea, cerca de 2 s después, en otro nodo.
- **Ubicación del pod en MicroK8s.** En el primer intento, `kubectl wait` falló antes de que existiera el pod nuevo y la corrida se detuvo antes de lanzar k6. Se agregaron reintentos (6 de 20 s) y se probaron los dos caminos:
  - el éxito, moviendo el pod a 3 nodos distintos;
  - la falla, con los 3 nodos acordonados: código 1, nodos desacordonados y pod de vuelta en Ready.

**Primera medición de K3s, descartada (26-nov).** Está apartada en `data/complementarios_descartados/2026-11-26_k3s_fallo-pod/`, y su k6 crudo en `data/k6-crudo/complementarios_descartados/`.

- **Causa.** El manifiesto de la aplicación fija el pod a `app_node` (`k8s/nginx-deployment.yaml.j2`, con `nodeSelector`; es `k3s-node2` en K3s). Eso trajo dos efectos:
  - **r03 y r04:** el pod ya estaba en el nodo que iba a caer (`k3s-node2`), así que no se reubicó y conservó el `nodeSelector`. El pod nuevo quedó en Pending desde el desalojo (≈ 346 y 355 s) hasta que el nodo volvió (≈ 552 s). No hubo reprogramación a otro nodo.
  - **r01 y r02:** al restaurar `k3s-node1`, el único nodo con el manifiesto en `server/manifests`, K3s lo reaplicó y devolvió el `nodeSelector`. Eso lanzó un despliegue después de la restauración, con 43 y 282 solicitudes fallidas entre 540 y 700 s.
- **Corrección.**
  - La preparación ahora quita siempre el `nodeSelector` (`ubicar_pod` corre aunque el pod ya esté en el nodo), y aborta si el despliegue lo sigue teniendo.
  - En K3s, desliga el manifiesto del autodespliegue con `nginx-deployment.yaml.skip` en los 3 servidores (`desligar_manifiesto`). En MicroK8s, el manifiesto se aplicó una sola vez con `kubectl apply` y no se reaplica.
- **Verificación.** Corrida corta en `data/campana_simulacro/`, con el pod fijado otra vez a `k3s-node2`. La preparación lo desfijó, lo movió a `k3s-node1` (el nodo que cae) y, tras restaurar el nodo, el `nodeSelector` siguió vacío. Antes, con el `.skip` puesto, se reinició k3s en los 3 nodos sin que se reaplicara el manifiesto.
- **Análisis.** `analysis/fallo_pod.py` agrega la columna `reprogramado_antes_de_restaurar` y avisa en las corridas donde no se cumple. Sobre la medición descartada, marcó exactamente r03 y r04.
- **Reinicios de kube-vip (26-nov, segunda medición de K3s).** La r02 se detuvo antes de lanzar k6: «Las VIP siguen en nodos distintos tras 3 reinicios de kube-vip».
  - Después de cada fallo, las dos VIPs migran por separado y suelen quedar en nodos distintos. En la campaña no ocurría, porque había un solo fallo por clúster.
  - Se agregó `--reinicios-kube-vip`, que vale 3 por defecto, igual que en la campaña. E9.7 usa 10.
  - Los reinicios ocurren antes de lanzar k6 y quedan en `reinicios_kube_vip`.
- **Segunda medición de K3s.** La que se analiza es `2026-11-26_k3s_fallo-podb`, con r01 a r04 de un solo bucle y `--reinicios-kube-vip 10`, que necesitó 0 a 2 reinicios. La r01 suelta de `2026-11-26_k3s_fallo-pod` es válida, pero quedó de la pasada que se cortó por los reinicios de kube-vip, así que queda fuera del análisis.
- **Construcción de MicroK8s, ciclo 504.** Ansible quedó detenido 86 min en `ssh_config : Habilitar servicio SSH` de `microk8s-node1`, hasta que se interrumpió a mano (`rc 99`). Se destruye y se vuelve a construir; en las 16 construcciones de la campaña no había pasado.
- **`despliegue.sh` escribía JSON inválido** cuando una duración era menor que 1 s, porque `bc` devuelve `.836` sin el 0 inicial. Pasó en un solo registro (`destruir 502`), que se corrigió a `0.836…`, y el script ahora antepone el 0.
- **Construcción de MicroK8s del 26-nov.** Falló al instante (`rc 1`, «Network is already in use by interface virbr1») porque el clúster de K3s seguía arriba. Ambos registros quedan en `data/complementarios/despliegue_<dist>.jsonl`, y los recursos parciales se destruyeron (ciclo 502).

**Resultados (26-nov, en modo medición).** Sesiones `2026-11-26_k3s_fallo-podb` y `2026-11-26_microk8s_fallo-podb`, de 4 corridas cada una. Salida: `analysis/salidas/2026-11-26_fallo_pod/`. Las 8 cumplen `reprogramado_antes_de_restaurar`; todas terminan con el nodo Ready y con 0 fallas desde 15 s después del pod nuevo Ready.

| Métrica (s desde el fallo) | K3s, mediana [mín.; máx.] | MicroK8s, mediana [mín.; máx.] | p de Mann–Whitney exacto |
|---|---|---|---|
| NotReady | 47,3 [45,0; 51,0] | 47,7 [44,8; 114,1] | 1,0 |
| Desalojo del pod | 347,3 [345,0; 351,0] | 346,2 [344,2; 413,6] | 0,89 |
| Pod nuevo Ready (en otro nodo) | 349,4 [346,8; 351,0] | 349,5 [346,2; 413,6] | 0,89 |
| Aplicación caída, desde | 48,1 [45,1; 51,0] | 48,5 [46,0; 115,0] | 0,89 |
| Aplicación restablecida | 351,0 [350,0; 352,8] | 351,0 [349,1; 417,5] | 0,89 |
| **Duración de la caída** | **302,9 [301,8; 304,9]** | **302,8 [301,5; 303,5]** | 0,89 |
| Migración de la VIP del plano de control | 19,1 [17,0; 25,1] | 19,0 [18,9; 20,0] | 1,0 |
| Migración de la VIP del servicio | 21,6 [18,1; 26,0] | 17,5 [16,0; 20,0] | 0,20 |
| API restablecida | 20,1 [18,0; 26,1] | 20,0 [19,9; 21,0] | 1,0 |
| Solicitudes fallidas (k6) | 3588 [3556; 3694] | 3924 [3758; 4985] | 0,029 |
| Iteraciones descartadas (k6) | 94 381 [92 428; 96 339] | 96 263 [94 157; 124 405] | 0,34 |

**Lectura.**
- **La caída de la aplicación dura ≈ 303 s en ambas distribuciones.** La fija la tolerancia por defecto (`tolerationSeconds: 300`), contada desde que el nodo pasa a NotReady. A eso se suman ≈ 2 a 4 s para crear el pod nuevo y que el servicio vuelva a enrutar. No hay diferencia entre distribuciones (p = 0,89).
- **La indisponibilidad total, desde el fallo, es de ≈ 350 s:** ≈ 48 s de detección más ≈ 303 s de caída. Antes de NotReady, el contenedor sigue sirviendo.
- **Estrato de liderazgo:** solo la r04 de MicroK8s falló al líder del `kube-controller-manager`. Ahí NotReady llegó a los 114,1 s y todo se desplazó ≈ 65 s, pero la duración de la caída fue la misma (302,5 s). Es coherente con la campaña: el liderazgo retrasa la detección, no la reprogramación.
- **Solicitudes fallidas:** las 4 corridas de MicroK8s superan a las 4 de K3s (p = 0,029, el mínimo posible con 4 contra 4). La diferencia es de ≈ 8 % sin la r04 (media de 3868 frente a 3607), que por el estrato tuvo más tiempo de caída visible. Casi todo el error de k6 durante la caída aparece como iteraciones descartadas, no como fallidas, porque los VUs se agotan esperando la expiración. Por eso las fallidas no miden la duración de la caída. Se informa como descriptivo.
- **Figura:** `figura_fallo_pod.pdf`. Es la misma línea de tiempo que la de recuperación de la campaña (`analysis/figuras.py`, `fig_recuperacion`), con tres elementos más: la franja de la aplicación no disponible, el desalojo y el pod nuevo Ready. No reemplaza a la figura de la campaña, que sigue siendo la de la familia pre-registrada de recuperación (pod fuera del nodo caído, retención de 120 s).
- **Alcance:** es una sola configuración (1 réplica, tolerancias por defecto, 450 rps). Con 2 réplicas o con `tolerationSeconds` menor, la caída cambiaría; queda como trabajo futuro.

## 5. Estado de E9.5 y E9.6

- E9.5: hecho el 27-nov (`docs/reproducibilidad.md`). Desde un clon limpio, el análisis de la campaña y de E9.7 se reproduce byte a byte (con la caché de latencia versionada), y ambos clústeres se construyen, hacen una corrida corta y se destruyen. Se corrigieron los README.
- E9.6: borrador hecho el 26-nov en `docs/matriz_requisitos.md` (35 requisitos: 28 cumplidos, 4 con desviación y 3 pendientes, los de contraste con nube pública, que se resuelven en el informe). Falta revisar la redacción final.
