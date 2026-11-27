# Reproducibilidad desde un clon limpio (E9.5)

Prueba del 27-nov-2026: clonar el repositorio publicado en un directorio nuevo, seguir solo los README, reproducir el análisis desde los datos versionados, construir cada clúster, hacer una corrida corta y destruirlo. Lo que faltaba en los README se corrigió.

## Alcance

- **Clon:** `git clone https://github.com/Coto2412/Tesis.git`, commit `a260b45`, en un directorio temporal. Ocupa 311 MB.
- **Host:** el mismo del laboratorio, ya preparado con `ansible/playbook.yml` (Prometheus, Node Exporter, Scaphandre, k6, chrony y modo medición). Esta prueba no reinstala el host, porque el playbook pide la contraseña de `sudo`; esa parte está cubierta por la idempotencia probada en `evidencia_T-17.md` §2.5.
- **Fuera del modo medición:** no es una medición. Los registros de despliegue y las corridas quedan fuera del repositorio.

## 1. Análisis desde los datos versionados

```bash
python3 -m analysis.campana.todo --datos data/campana --salida <salida>
python3 -m analysis.fallo_pod --sesiones data/complementarios/2026-11-26_k3s_fallo-podb,data/complementarios/2026-11-26_microk8s_fallo-podb --salida <salida_fp>
```

| Análisis | Resultado |
|---|---|
| Campaña, salida vacía | 12 de 18 archivos idénticos (15 CSV y 3 JSON). Difieren los que dependen de la latencia por corrida (`corridas`, `celdas`, `anomalias`, `secundaria_latencia`, `secundaria_energia_por_solicitud` y la caché), porque los crudos de k6 no se versionan. |
| Campaña, con `cache_latencia.json` copiado a la salida | **18 de 18 idénticos** byte a byte. La familia principal, las secundarias, la sensibilidad y los exploratorios se reproducen. |
| Fallo con el pod en el nodo caído (E9.7) | `fallo_pod.csv` y `fallo_pod_resumen.csv` idénticos |

Las figuras (PDF) no se comparan byte a byte, porque llevan la fecha de creación; salen de los mismos CSV.

## 2. Construcción, corrida corta y destrucción

En cada distribución:
1. Se crean `keys/key` y `terraform/terraform.tfvars` según el README de la distribución, con la corrección de la sección 3.
2. Desde la raíz del clon:

```bash
DESPLIEGUE_REGISTRO=<fuera>/despliegue_<dist>.jsonl k6/operacion/despliegue.sh <dist> construir <ciclo>
python3 -m k6.operacion.etiqueta --distribucion <dist>
python3 -m k6.medicion.orquestador --distribucion <dist> --escenario media --repeticion 0 --tasa 50 \
    --rampa 5 --estable 20 --descenso 5 --estabilizacion 10 --verificacion
DESPLIEGUE_REGISTRO=<fuera>/despliegue_<dist>.jsonl k6/operacion/despliegue.sh <dist> destruir <ciclo>
```

| | K3s | MicroK8s |
|---|---|---|
| Construcción | 306 s, rc 0, 3 nodos Ready (`v1.36.3+k3s1`) | 939 s (ciclo 990) y 686 s (ciclo 991), rc 0 |
| Corrida corta de verificación | `completa`, 6,17 W, 1779 series de Prometheus | `completa`, 7,10 W, 1772 series |
| Destrucción | rc 0 | rc 0 |

- **Incidente con MicroK8s, ciclo 990.** La corrida corta no arrancó: «Prometheus etiqueta ['k3s', 'microk8s'] y se pidió 'microk8s'». El orquestador mira la etiqueta de los últimos 30 s, y la corrida se lanzó ≈ 20 s después de cambiarla, con `--estabilizacion 10`. El clúster se destruyó antes de repetir, así que se construyó de nuevo (ciclo 991) y la corrida pasó.
  - No es un defecto: en la campaña la etiqueta se cambia antes de construir y la estabilización es de 120 s.
  - Para corridas cortas, conviene cambiar la etiqueta antes de construir o esperar 30 s.
- **En el clon, `git status` solo muestra los datos de verificación generados.** Llaves, `tfvars`, `inventory.ini` y el estado de Terraform quedan fuera de git.

## 3. Correcciones en los README

| Falta encontrada | Corrección |
|---|---|
| `ssh-keygen -f keys/key` falla en un clon: `keys/` no se versiona y `ssh-keygen` no crea el directorio | `mkdir -p keys` antes, en `k3sHA/README.md` y `microk8sHA/README.md` |
| No se indicaba de dónde sale la imagen base ni cuál se usó | URL de la imagen cloud de Ubuntu 24.04 y SHA-256 de la usada, en el README raíz |
| No se indicaban las versiones de las herramientas ni cómo instalar las dependencias de Python | Versiones probadas y `apt install` de los `python3-*` equivalentes a `analysis/requirements.txt` |
| La latencia no se reproducía sin los crudos de k6 | Nota en el README raíz: copiar `cache_latencia.json` a la salida |
| «Estado» y «Protocolo experimental» describían el diseño de la Etapa 3 | Actualizados a la campaña `plan-campana-v1` |
