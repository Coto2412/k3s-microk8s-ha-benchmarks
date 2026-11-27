# Desviaciones respecto del pre-registro `plan-campana-v1`

Cada entrada registra un cambio o un incidente posterior a la etiqueta `plan-campana-v1`, con su efecto sobre el análisis.

## 1. Primer lanzamiento de la jornada 1, interrumpido (20-nov)

- **Hecho.** A las 12:10, primer lanzamiento de la jornada 1. En `b01_k3s`, la primera construcción falló porque `k3s-node3` no levantó `k3s.service` al unirse al clúster («Job for k3s.service failed»). El ejecutor destruyó el clúster y lanzó el reintento previsto. El operador lo interrumpió con Ctrl+C a las 12:24, porque no sabía que el reintento era el comportamiento esperado.
- **Acción.** Se destruyó el clúster del reintento y se movió todo lo generado (sesión `b01_k3s`, diario y registro de despliegue) a `data/campana_descartada/2026-11-20_intento1/`. La jornada 1 se relanzó de cero a las 12:31.
- **Efecto en el análisis.** Ninguno. El pipeline solo lee `data/campana/`. El intento apartado no cuenta para la regla de reintento de construcción ni entra en ninguna estadística. El fallo de unión de `k3s-node3` queda como observación cualitativa sobre la construcción de K3s.

## 2. Umbral de continuidad del observador en la integridad de los fallos (E9.1)

No es una desviación del pre-registro: la integridad de los fallos (`analysis/campana/integridad_fallo.py`) es complementaria y sus umbrales son propios, fijados antes de la campaña. Se anota porque en la jornada 1 hubo 3 de 6 corridas con fallo que no alcanzaron el umbral de continuidad del observador vía `kubectl`:
- hueco máximo de 6,6 y 6,2 s, con un umbral de 6 s;
- cobertura de 0,878, con un umbral de 0,9.

En las tres, la secuencia de eventos y las demás fuentes cumplen. Los umbrales no se cambian después de ver los datos: se informan tal como salen.

## 3. Modelo mixto declarado no ajustado (análisis del 22-nov)

- **Hecho.** El pipeline informa «no convergió con jornada fija ni aleatoria». Con los mismos datos, `statsmodels` sí converge (`converged = True`), pero emite un `ConvergenceWarning` porque la varianza de bloque queda en el borde (≈ 0,0002 W²). El filtro del pipeline busca «converge» en el texto del aviso, incluida su clase, y por eso lo cuenta como no convergencia.
- **Acción.** El pipeline no se cambia y el resultado se informa tal como sale. El ajuste se informa como exploratorio: coeficiente de distribución de +0,081 W (p < 0,001) y jornadas 2 y 3 sin efecto (p = 0,49 y 0,34).
- **Efecto en el análisis.** Ninguno sobre la familia principal. El modelo mixto es solo de sensibilidad.

## 4. Familia de memoria sin significación posible con n = 8

No es una desviación: el pipeline aplica lo fijado. Con 9 pruebas y n = 8, el p de Holm más bajo posible es 9 × 2/256 = 0,0703, por encima de 0,05. La sección 3 del pre-registro calculó la potencia del diseño solo para la familia principal, con 3 pruebas. MemAvailable y RSS de QEMU tienen el mismo signo en los 8 bloques (p exacto de 0,0078 en cada prueba) y se informan como «no significativas por el tamaño de la familia», con su magnitud descriptiva. El mismo límite rige para cualquier familia con 7 pruebas o más: 7 × 2/256 = 0,0547.

## 5. Wilcoxon de alta con aproximación normal por empates

No es una desviación: el pipeline aplica lo fijado e informa el método. En alta, dos diferencias por bloque son iguales (0,0815 W). Con empates, el pipeline usa la aproximación normal: p = 0,0116. Las 8 diferencias son positivas, así que el p exacto por permutación de signos es 2/256 = 0,0078. El veredicto es el mismo con cualquiera de los dos: p de Holm de 0,0234 en los tres escenarios.

## 6. Rediseño de las figuras de la campaña (22-nov)

No es una desviación: solo cambia la presentación. Se modificaron `analysis/figuras.py` (`fig_bloques`, `fig_espectro` y `fig_recuperacion`) y la llamada de `analysis/campana/todo.py`, después de ver la primera versión:
- **Potencia por bloque:** una línea por distribución, un panel con la diferencia de cada bloque y su media, y separadores de jornada.
- **Espectro:** la mediana y la banda del mínimo al máximo, en lugar de una línea por corrida.
- **Recuperación:** carriles fijos por evento.

Los CSV de la salida son idénticos byte a byte a los de la primera ejecución (verificado con `md5sum`).

**Agregado el 27-nov.** `todo.py` genera además `figura_energia_latencia.pdf` (potencia frente a la p95 por corrida), la misma figura de la Etapa 3 con los datos de la campaña. Se agregó en respuesta a la retroalimentación de la Etapa 3. Los CSV y JSON de la salida siguen idénticos (verificado con `cmp` desde un directorio nuevo con la caché de latencia).
