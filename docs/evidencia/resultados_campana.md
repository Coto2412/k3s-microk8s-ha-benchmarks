# Resultados de la campaña `plan-campana-v1`

Análisis del 22-nov-2026 sobre los 8 bloques (`data/campana/`), con el pipeline fijado en la etiqueta `plan-campana-v1`.

```
python3 -m analysis.campana.todo --datos data/campana --salida analysis/salidas/2026-11-22_campana
python3 -m analysis.campana.integridad_fallo --datos data/campana --salida analysis/salidas/2026-11-22_campana
python3 -m analysis.antes_despues --salida analysis/salidas/2026-11-22_antes_despues
python3 -m analysis.complejidad --salida analysis/salidas/2026-11-22_complejidad
```

- **Datos:** 112 corridas, todas incluidas: 96 normales y 16 con fallo. 8 bloques con ambas distribuciones.
- **Ejecución:** `evidencia_E4-E5.md` §8.
- **Notas del pre-registro:** `docs/preregistro/desviaciones.md`, entradas 3 a 5.

## 1. Familia principal: potencia media del paquete según RAPL

Diferencia MicroK8s − K3s por bloque, con el promedio de celda.

| Escenario | K3s (W) | MicroK8s (W) | Diferencia (W) | HL [IC 94,53 %] | p Wilcoxon | p Holm | Razón [IC 90 %] | Veredicto |
|---|---|---|---|---|---|---|---|---|
| idle | 4,925 | 5,009 | +0,085 | 0,086 [0,061; 0,113] | 0,0078 (exacto) | 0,0234 | 1,017 [1,013; 1,021] | diferencia detectada, dentro del margen de equivalencia |
| media | 5,911 | 5,974 | +0,062 | 0,062 [0,042; 0,081] | 0,0078 (exacto) | 0,0234 | 1,011 [1,008; 1,013] | diferencia detectada, dentro del margen de equivalencia |
| alta | 6,582 | 6,663 | +0,081 | 0,082 [0,041; 0,119] | 0,0116 (normal, por empates) | 0,0234 | 1,012 [1,008; 1,016] | diferencia detectada, dentro del margen de equivalencia |
**Lectura.**
- MicroK8s usa más potencia que K3s en los tres escenarios. Lo hace en los 8 bloques de cada escenario, sin excepción.
- La diferencia es de 0,06 a 0,09 W, es decir, de 1,1 a 1,7 %.
- El intervalo al 90 % de la razón queda dentro de ±5 % en los tres escenarios. Por eso el resultado es «diferencia detectada, dentro del margen de equivalencia»: la diferencia es real, pero menor que el margen fijado como relevante.

**Diferencias por bloque (W, MicroK8s − K3s):**

| Escenario | b1 | b2 | b3 | b4 | b5 | b6 | b7 | b8 |
|---|---|---|---|---|---|---|---|---|
| idle | 0,073 | 0,128 | 0,112 | 0,063 | 0,073 | 0,115 | 0,057 | 0,058 |
| media | 0,029 | 0,080 | 0,090 | 0,083 | 0,062 | 0,072 | 0,049 | 0,036 |
| alta | 0,040 | 0,119 | 0,082 | 0,121 | 0,082 | 0,126 | 0,043 | 0,040 |

## 2. Familias secundarias

Cada familia aplica Holm entre sus propias pruebas. Todas las diferencias son MicroK8s − K3s.

| Familia | Métrica | K3s | MicroK8s | Diferencia | p Holm | Significativa |
|---|---|---|---|---|---|---|
| Energía por solicitud | J por solicitud, media | 0,01314 | 0,01327 | +0,00014 | 0,0156 | sí |
| | J por solicitud, alta | 0,00732 | 0,00741 | +0,00009 | 0,0156 | sí |
| CPU | CPU media de las VMs (%), idle / media / alta | 6,1 / 15,3 / 29,7 | 8,4 / 18,0 / 33,4 | +2,3 / +2,7 / +3,7 | 0,0469 | sí, en las 3 |
| | CPU del host (%), idle / media / alta | 4,4 / 11,1 / 19,7 | 5,4 / 12,2 / 21,5 | +1,0 / +1,1 / +1,8 | 0,0469 | sí, en las 3 |
| Memoria | MemAvailable mínimo del host (MB), idle / media / alta | 6087 / 6004 / 5931 | 1587 / 1518 / 1452 | ≈ −4490 | 0,0703 | no (ver nota) |
| | RSS total de QEMU (MB), idle / media / alta | 7597 / 7626 / 7657 | 12 100 / 12 120 / 12 140 | ≈ +4500 | 0,0703 | no (ver nota) |
| | Páginas de swap movidas, idle / media / alta | 0 / 0,25 / 0,06 | 92 / 3 / 455 | — | 0,083 a 0,144 | no |
| Latencia | p50 (ms), media / alta | 1,30 / 1,89 | 1,32 / 2,01 | +0,01 / +0,11 | 0,148 / 0,0469 | no / sí |
| | p95 (ms), media / alta | 2,11 / 6,38 | 2,45 / 50,1 | +0,33 / +43,7 | 0,0469 | sí |
| | p99 (ms), media / alta | 4,04 / 19,2 | 5,07 / 83,1 | +1,03 / +64,0 | 0,0469 | sí |
| Despliegue | tiempo de construcción (s) | 410 | 963 | +553 | 0,0156 | sí |
| | energía de construcción (J) | 2363 | 5372 | +3009 | 0,0156 | sí |
| Recuperación (s) | migración de la VIP del plano de control | 21,3 | 19,1 | −2,2 | 0,766 | no |
| | migración de la VIP del servicio | 21,4 | 19,1 | −2,3 | 0,383 | no |
| | restablecimiento de la API | 22,4 | 20,2 | −2,2 | 0,766 | no |
| | Ready tras la restauración | 13,3 | 9,0 | −4,4 | 0,0313 | sí |
| Almacenamiento | directorio de la distribución por nodo (MB) | 806 | 2309 | +1503 | 0,0469 | sí |
| | containerd por nodo (MB) | 408 | 1263 | +854 | 0,0469 | sí |
| | `df` usado por nodo (MB) | 2969 | 3931 | +962 | 0,0469 | sí |
| | qcow2 total (MB) | 9619 | 12 810 | +3189 | 0,0469 | sí |
| | contenido de las imágenes (MB) | 92 | 350 | +257 | 0,0469 | sí |
| | bytes escritos a disco en idle, por nodo (MB) | 23 | 37 | +14 | 0,0469 | sí |

**Memoria.** La diferencia es del mismo signo en los 8 bloques de las 6 primeras pruebas, con un p exacto de 0,0078 en cada una. Aun así, la familia tiene 9 pruebas, y con n = 8 el p de Holm más bajo posible es 9 × 2/256 = 0,0703. Ninguna prueba de la familia podía ser significativa con este diseño (`desviaciones.md`, entrada 4). La magnitud se informa de forma descriptiva: MicroK8s deja unos 4,5 GB menos de memoria disponible en el host. Su mínimo por tramo fue de 1187 a 1443 MB; el de K3s, de 5490 a 5953 MB.

**Latencia en alta.** La p95 y la p99 de MicroK8s son de 8 a 4 veces las de K3s. Las solicitudes fallidas y las iteraciones descartadas por k6 están en `anomalias.csv`: 32 corridas con fallidas o descartadas en la fase estable, 16 por distribución.

## 3. Sensibilidad

- **Modelo mixto:** el pipeline lo declara no ajustado («no convergió con jornada fija ni aleatoria»). La causa está en `desviaciones.md`, entrada 3. El ajuste exploratorio da un coeficiente de distribución de +0,081 W (p < 0,001), sin efecto de jornada (p = 0,49 y 0,34) y con una varianza de bloque cercana a 0.
- **Sobrecosto en reposo** (idle menos la ventana de referencia): +0,069 W, con un p exacto de Wilcoxon de 0,078. No es significativo; el intervalo de HL [−0,003; 0,124] contiene el 0.

## 4. Integridad de las corridas con fallo (E9.1)

Cumplen 10 de 16. Las 6 que no cumplen fallan solo en la continuidad del observador vía `kubectl`:
- 5 de K3s (bloques 1, 3, 5, 6 y 7), con un hueco máximo de 6,2 a 7,1 s y un umbral de 6 s;
- 1 de MicroK8s (bloque 3), con una cobertura de 0,878 y un umbral de 0,9.

En las 16, la secuencia de eventos y las demás fuentes cumplen. Los umbrales no se cambian (`desviaciones.md`, entrada 2).

## 5. Exploratorio

- **NotReady por estrato:** está en `exploratorio_notready_estrato.csv`. Cuando el nodo fallado lideraba el `kube-controller-manager`, K3s marcó NotReady a los 68 a 78 s (8 tramos) y MicroK8s, a los 111 a 117 s (6 tramos). En los 2 tramos de MicroK8s en que no lideraba, tardó 43 y 52 s.
- **Niveles idle y covariables:** `exploratorio_niveles_idle.csv` y `exploratorio_covariables_idle.csv`.
- **Referencia sin VMs:** de 2,158 a 2,405 W en los 16 tramos.

## 5b. Desfase de ~1 W entre sesiones (T-24.4)

- **Diagnóstico** (`evidencia_E6.md` §2.6 a 2.8, 18 y 19-nov):
  - ningún factor cumplió la regla;
  - ksm, haltpoll, emulatorpin y fclk quedaron descartados y cstates, no concluyente;
  - el mecanismo no se identificó.
- **En la campaña, el desfase no apareció.** La idle por tramo varió 0,079 W en K3s (4,869 a 4,948 W) y 0,053 W en MicroK8s (4,984 a 5,037 W), en 3 jornadas y 16 construcciones (`celdas.csv`). En la Etapa 3, los saltos entre sesiones eran cercanos a 1 W.
- **Lectura.**
  - El protocolo de la campaña contuvo el desfase: reinicio antes de cada jornada, una sola activación del modo medición por jornada y construcción desde cero en cada tramo.
  - La variación residual entre construcciones (hasta ≈ 0,07 W) es común a ambas distribuciones dentro de un bloque, y el diseño pareado la absorbe.
  - La causa del salto sigue como limitación declarada, pero ya está localizada. El 27-nov (`evidencia_E6.md` §2.10) el salto se reprodujo y quedó en la CPU fuera de los núcleos (L3/CCX), con tres niveles discretos (≈ 0,3, 1,2 y 2,1 W). No cambiaron los núcleos, el SoC, la iGPU, la memoria, ASPM, la gestión de energía PCI/USB ni la Wi-Fi.

## 6. Complementarios

- **Complejidad** (`2026-11-22_complejidad/`): sin cambios respecto de `evidencia_E9.md` §2.
- **Antes y después** (`2026-11-27_antes_despues/`): suma el diseño estadístico con datos (la diferencia entre distribuciones iba de −1,9 a +0,06 W según la sesión; en bloques pareados, +0,06 a +0,09 W con sd ≤ 0,037 W), el pod en el nodo caído y la localización del desfase (`evidencia_E9.md` §3).
- **Fallo con el pod en el nodo caído** (E9.7, 26-nov): la aplicación cae ≈ 303 s en ambas distribuciones (`evidencia_E9.md` §4b).
- **Capacidad máxima** (E9.4, 27-nov): K3s sostiene 1100 rps en las 3 pasadas y MicroK8s 1000 rps (1100 en una). El límite es la CPU de la VM, no el generador ni la cuota del pod (`evidencia_E9.md` §4).

## 7. Figuras

- `figura_potencia_bloques.pdf`: potencia de cada celda por bloque, con una línea por distribución, y, abajo, la diferencia MicroK8s − K3s de cada bloque y su media. Las líneas punteadas separan las jornadas.
- `figura_espectro_latencia.pdf`: por percentil, la mediana de las 16 corridas de cada distribución y la banda del mínimo al máximo.
- `figura_energia_latencia.pdf` (27-nov): potencia frente a la p95 de cada corrida normal de media y alta, con una flecha de media a alta por distribución y la potencia en idle como referencia. A 900 rps, MicroK8s queda ≈ 0,08 W más arriba y con una p95 ≈ 8 veces mayor (50,1 frente a 6,38 ms).
- `figura_recuperacion.pdf`: una fila por corrida con fallo, con carriles fijos (VIP del plano de control, API y estado del nodo, VIP del servicio).

Todas están en `analysis/salidas/2026-11-22_campana/`.

## 8. Limitaciones

**El estrato de liderazgo del `kube-controller-manager` no se controló en las corridas con fallo.**

- **Cómo se elige el nodo a fallar.** El protocolo falla al titular de las dos VIPs (`preparar_fallo` en `k6/medicion/orquestador.py`). El liderazgo del `kube-controller-manager` no interviene en la elección: solo se registra para asignar el estrato.
- **Lo que resultó, según los metadatos de las 16 corridas con fallo:**

| | Líder del `kube-controller-manager` | Titular de las VIPs (nodo fallado) |
|---|---|---|
| K3s | `node1` en 8 de 8 | `node1` en 8 de 8 |
| MicroK8s | `node1` en 8 de 8 | `node1` en 6 de 8; `node3` en los bloques 1 y 7 |

  En ninguna se reinició kube-vip antes del fallo (`reinicios_kube_vip: 0`): fue la elección inicial de cada construcción.
- **Explicación probable, no verificada en los registros de kube-vip:** en K3s, `node1` arranca solo (`cluster-init`) y los demás se unen después, así que kube-vip parte primero en `node1`. En MicroK8s, los tres pods de kube-vip arrancan casi a la vez.
- **Qué afecta.**
  - Solo NotReady, que depende de que haya que elegir un nuevo líder. Por eso se informa como descriptivo y por estrato (pre-registro, §5 y §10). La comparación entre distribuciones se hace dentro del estrato «lideraba»: K3s con n = 8 y MicroK8s con n = 6.
  - Las 4 pruebas de la familia de recuperación no dependen del liderazgo, así que no se ven afectadas: migración de las dos VIPs, restablecimiento de la API y Ready tras la restauración.
- **Trabajo futuro:** controlar el estrato, ya sea forzando que kube-vip quede en el nodo líder o eligiendo el nodo a fallar por liderazgo, y balancear ambos estratos por distribución.
