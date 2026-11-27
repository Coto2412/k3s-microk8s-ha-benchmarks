# Incorporación de la retroalimentación de la Etapa 3

La retroalimentación del informe 3 pidió tres cosas:
1. CPU y RAM de cada entorno.
2. Gráficos comparativos con energía y latencia de red.
3. Tiempos de recuperación de cada distribución.

La primera respuesta es del 2-nov (`evidencia_retroalimentacion3.md`) y se adelantó en la Entrega 3 (§1, jornada 4). Era preliminar: una sesión por distribución, 3 repeticiones por celda (5 en las corridas con fallo) y sin pruebas de hipótesis. Esa respuesta también mostró un problema que invalidaba la comparación de energía: el nivel de potencia cambiaba hasta ≈ 1,9 W entre sesiones.

En la Etapa 4 los tres puntos pasaron a la campaña pre-registrada `plan-campana-v1`: 8 bloques pareados, 112 corridas válidas y pruebas fijadas antes de medir. Cada punto quedó como una familia de pruebas, y lo que la campaña no cubría se midió aparte.

## Resumen

| Punto | Etapa 3 (2-nov, preliminar) | Etapa 4 (campaña y complementarios) |
|---|---|---|
| 1. CPU y RAM | Promedios de una sesión, sin prueba | Familias secundarias de CPU, memoria y almacenamiento, con Wilcoxon pareado y Holm sobre 8 bloques |
| 2. Energía y latencia de red | Figuras de una sesión, con la potencia no comparable entre sesiones | Diseño pareado que neutraliza el desfase, familia principal de potencia, energía por solicitud, latencia, RTT por tramo y diagnóstico del desfase |
| 3. Recuperación | 5 corridas por distribución, con el pod movido fuera del nodo que cae | 16 corridas con fallo dentro de la campaña, integridad verificada y caso del pod en el nodo caído medido (E9.7) |

La tabla de antes y después de todas las mejoras se genera con `analysis/antes_despues.py` (`evidencia_E9.md` §3; salida en `analysis/salidas/2026-11-27_antes_despues/`). La fila del diseño estadístico resume el efecto del cambio en el punto 2. Medida en sesiones separadas, la diferencia MicroK8s − K3s fue de ≈ 0 W el 28-oct y de −1,6 a −1,9 W el 2-nov. En bloques pareados es de +0,06 a +0,09 W, con una sd entre bloques ≤ 0,037 W.

## 1. CPU y RAM de cada entorno

**Antes (2-nov).**
- CPU del host en idle, media y alta: K3s 4,0 / 11,7 / 20,5 %; MicroK8s 5,4 / 12,4 / 21,1 %.
- RSS de QEMU: 7643 MB (K3s) frente a 11 993 MB (MicroK8s).
- Una sesión, sin prueba estadística.

**Cambios.**
- **Código.** Instrumentación integrada en el orquestador. Un muestreador local cada 2 s registra la CPU y la memoria del host y de las VMs, el RSS de QEMU y el swap. Fotos de host y VMs se toman fuera de la fase estable (`k6/lib/recursos.py`, commit `385e6aa`). Se agregaron mediciones de almacenamiento por tramo (`k6/medicion/tramo.py`, commit `f6b4360`).
- **Diseño.** CPU, memoria y almacenamiento son familias secundarias del pre-registro, con Holm dentro de cada familia.

**Después (campaña, `resultados_campana.md` §2).**
- **CPU de las VMs** en idle, media y alta: K3s 6,1 / 15,3 / 29,7 %, MicroK8s 8,4 / 18,0 / 33,4 %. Diferencia de +2,3 a +3,7 puntos, p Holm 0,0469 en los 3 escenarios.
- **CPU del host:** +1,0 a +1,8 puntos para MicroK8s, p Holm 0,0469 en los 3.
- **Memoria.** MicroK8s deja ≈ 4,5 GB menos de memoria disponible en el host, con el mismo signo en los 8 bloques. Con n = 8 y 9 pruebas, ninguna prueba de la familia podía ser significativa (`desviaciones.md`, entrada 4), así que la magnitud se informa de forma descriptiva.
- **Almacenamiento (nuevo):** MicroK8s ocupa +1503 MB por nodo en su directorio y +3189 MB en el qcow2 total, p Holm 0,0469.

## 2. Gráficos comparativos con energía y latencia de red

**Antes (2-nov).**
- Hubo figuras de energía frente a latencia y un espectro de latencia, de una sesión.
- El 2-nov, K3s consumió 1,6 a 1,9 W más que MicroK8s. El 28-oct, con la misma configuración, ambas coincidían a ≈ 0,01 W. Con eso, la energía de una distribución no era comparable con la de la otra si se medían en sesiones distintas.
- RTT de la red virtual: ≈ 0,26 ms en ambas.

**Cambios.**
- **Diseño.** Bloques pareados: en cada bloque se miden ambas distribuciones en la misma sesión, en orden sorteado y con el clúster construido desde cero. Cada jornada parte con un reinicio y una sola activación del modo medición. La comparación se hace sobre las diferencias por bloque (`plan-campana-v1.md`).
- **Análisis.** Potencia media del paquete según RAPL como familia principal: Wilcoxon exacto pareado, Holm, Hodges-Lehmann y TOST con margen de ±5 %. Energía por solicitud y latencia (p50, p95 y p99) como familias secundarias.
- **Red.** El RTT se mide una vez por tramo, fuera de las ventanas de medición, para no cargar la fase estable.
- **Diagnóstico del desfase** (T-24.4; `evidencia_E6.md` §2.6 a 2.10). Se probaron ksm, haltpoll, emulatorpin, fclk, cstates, ASPM, la gestión de energía PCI/USB y la Wi-Fi. El salto está en la CPU fuera de los núcleos (L3/CCX); el mecanismo exacto no se identificó.
- **Figuras** (`desviaciones.md`, entrada 6): potencia por bloque con la diferencia de cada bloque, espectro de latencia con la banda del mínimo al máximo y, desde el 27-nov, energía frente a latencia en el pipeline de la campaña.

**Después (campaña).**
- **Potencia.** MicroK8s usa más potencia que K3s en idle, media y alta, en los 8 bloques: +0,085, +0,062 y +0,081 W (1,1 a 1,7 %), p Holm 0,0234. El intervalo al 90 % de la razón queda dentro de ±5 %: diferencia detectada, dentro del margen de equivalencia.
- **El desfase no apareció en la campaña.** La idle por tramo varió 0,079 W en K3s y 0,053 W en MicroK8s, en 3 jornadas y 16 construcciones.
- **Energía por solicitud:** +0,00014 J en media y +0,00009 J en alta para MicroK8s, p Holm 0,0156.
- **Latencia en alta:** p95 de 6,38 ms (K3s) frente a 50,1 ms (MicroK8s), y p99 de 19,2 frente a 83,1 ms, p Holm 0,0469.
- **RTT de la red virtual** (`tramos.csv`, 8 tramos por distribución, mediana): host a la VIP del servicio, 0,262 ms (K3s) y 0,249 ms (MicroK8s); host a la VIP del plano de control, 0,265 y 0,254 ms. El RTT es dos órdenes menor que la p95 en alta, así que la diferencia de latencia no viene de la red virtual. Este resultado es descriptivo: el RTT no es una familia del pre-registro.
- **Figuras** (en `analysis/salidas/2026-11-22_campana/`):
  - `figura_energia_latencia.pdf`: la figura de la Etapa 3 con las 64 corridas normales de media y alta. Muestra el costo conjunto: a 900 rps, MicroK8s gasta ≈ 0,08 W más y tiene una p95 ≈ 8 veces mayor (50,1 frente a 6,38 ms).
  - `figura_potencia_bloques.pdf`: potencia de cada celda por bloque y diferencia de cada bloque.
  - `figura_espectro_latencia.pdf`: espectro de percentiles de latencia.

## 3. Tiempos de recuperación de cada distribución

**Antes (2-nov).**
- 5 corridas con fallo por distribución, en una sesión.
- El NotReady quedó confundido por el liderazgo del `kube-controller-manager`: estratos de 2 y 3 corridas.
- El protocolo movía el pod de NGINX fuera del nodo que caía, así que la caída de la aplicación no se medía. Quedó declarado como limitación (`evidencia_retroalimentacion3.md` §5.4).

**Cambios.**
- **Código.** `k6/lib/fallo.py` calcula los tiempos de cada corrida: NotReady, migración de cada VIP, API restablecida y Ready tras la restauración. Los reinicios de `kube-vip` antes del fallo pasaron a ser configurables (commit `a260b45`).
- **Diseño.** Una corrida con fallo por tramo: 16 en total, 8 por distribución, pareadas por bloque. El liderazgo del controlador se registra y se reporta por estrato.
- **Validación.** Se agregó un control de integridad de las corridas con fallo (E9.1, commit `c38f256`): secuencia de eventos, fuentes y continuidad del observador vía `kubectl`.
- **Complementario E9.7.** Fallo del nodo que aloja el pod. La preparación desfija el pod y lo lleva al nodo que cae (commit `a260b45`).

**Después.**
- **Campaña** (`resultados_campana.md` §2 y §5):

| Métrica (s, media de 8 bloques) | K3s | MicroK8s | p Holm |
|---|---|---|---|
| Migración de la VIP del plano de control | 21,3 | 19,1 | 0,766 |
| Migración de la VIP del servicio | 21,4 | 19,1 | 0,383 |
| Restablecimiento de la API | 22,4 | 20,2 | 0,766 |
| Ready tras la restauración | 13,3 | 9,0 | 0,0313 |

- **NotReady por estrato** (exploratorio). Si el nodo fallado lideraba el controlador: K3s 68 a 78 s (8 tramos), MicroK8s 111 a 117 s (6 tramos). Si no lideraba: MicroK8s 43 y 52 s (2 tramos).
- **Integridad.** 10 de 16 corridas cumplen todo. Las 6 restantes fallan solo en la continuidad del observador; los umbrales no se cambiaron (`desviaciones.md`, entrada 2).
- **Pod en el nodo caído** (E9.7, 4 corridas por distribución; `evidencia_E9.md` §4b). La aplicación cae ≈ 303 s en ambas (p = 0,89). La caída la fija la tolerancia por defecto (`tolerationSeconds: 300`). La indisponibilidad total desde el fallo es de ≈ 350 s.
- **Figuras:** `figura_recuperacion.pdf` (campaña) y `figura_fallo_pod.pdf` (E9.7).

## Planificación

- **Backlog.**
  - Se agregó T-25.4, el fallo con el pod en el nodo caído.
  - T-24.4 (pendientes técnicos previos a la campaña) incluyó el diagnóstico del desfase.
  - EP-07 quedó realizada el 27-nov.
- **Pre-registro.** El plan se fijó con la etiqueta `plan-campana-v1` (commit `105a7a6`, 19-nov) antes del primer dato de la campaña (21-nov).
- **Datos.** Los datos y los análisis están fijados con la etiqueta `datos-campana-v1` (commit `88c4aa0`).
- **Desviaciones.** Las desviaciones respecto del plan están en `docs/preregistro/desviaciones.md`.

## Commits

| Commit | Fecha | Qué incorpora |
|---|---|---|
| `3ecef07` | 2-nov | Primera respuesta: RTT, cgroups, RSS de QEMU, espectro de latencia y recuperación |
| `8a8c7bf`, `385e6aa`, `f6b4360` | 16-nov | Etiqueta por distribución sin playbook, instrumentación integrada, mediciones por tramo y ejecutor de campaña |
| `3ae7ef6`, `c38f256` | 18-nov | Figuras del pipeline e integridad de las corridas con fallo |
| `21f4673`, `8d7f68d` | 18 y 19-nov | Diagnóstico del desfase |
| `105a7a6` | 19-nov | Pre-registro fijado (`plan-campana-v1`) |
| `302babb`, `83495fc`, `84ac633` | 21 y 26-nov | Campaña y análisis completo |
| `a260b45` | 26-nov | Fallo con el pod en el nodo caído (E9.7) |
| `88c4aa0` | 27-nov | Capacidad máxima, localización del desfase y reproducibilidad (`datos-campana-v1`) |
