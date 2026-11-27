"""E9.7 · Fallo del nodo que aloja el pod de NGINX: reprogramación real del pod y caída de la aplicación.
Complementario, fuera del pre-registro: descriptivo (mediana y rango por distribución) y, como apoyo, Mann–Whitney exacto
bilateral entre distribuciones (con 4 y 4 corridas el p mínimo es 2/70 = 0,029).

  python3 -m analysis.fallo_pod --sesiones data/complementarios/<fecha>_k3s_fallo-pod,data/complementarios/<fecha>_microk8s_fallo-pod \
      --salida analysis/salidas/<fecha>_fallo_pod
  python3 -m analysis.fallo_pod --autotest
"""
import argparse, glob, json, os, statistics, sys

from analysis.campana.todo import escribir
from k6.lib.comun import RAIZ

METRICAS = ("notready", "desalojo", "pod_nuevo_creado", "pod_nuevo_ready", "app_caida_desde", "app_restablecida", "app_caida",
            "migracion_vip_plano_control", "migracion_vip_servicio", "api_restablecida", "fallidas_k6", "descartadas_k6")


def fila(ruta):
    m = json.load(open(ruta))
    fa = m.get("fallo") or {}
    an = fa.get("analisis") or {}
    t, r = an.get("tiempos_s") or {}, an.get("reprogramacion_s") or {}
    return {"corrida": os.path.relpath(ruta, RAIZ), "distribucion": m["distribution"], "repeticion": m["repeticion"],
            "nodo_fallado": fa.get("nodo_fallado"), "nodo_fallado_lideraba": t.get("nodo_fallado_lideraba"),
            "pod_en_nodo_fallado": r.get("pod_en_nodo_fallado"), "nodo_pod_nuevo": r.get("nodo_pod_nuevo"),
            "retener_s": (fa.get("parametros") or {}).get("retener_s"),
            **{k: t.get(k) for k in ("api_caida_desde", "restauracion", "ready_tras_restauracion")},
            "nodo_listo_al_final": (fa.get("eventos") or {}).get("nodo_listo_al_final"),
            **{k: r.get(k, t.get(k)) for k in METRICAS if k != "descartadas_k6"},
            "descartadas_k6": (an.get("k6") or {}).get("descartadas_despues"),
            # válida para E9.7 solo si el pod nuevo quedó Ready en otro nodo antes de restaurar el nodo fallado
            "reprogramado_antes_de_restaurar": r.get("pod_nuevo_ready") is not None and t.get("restauracion") is not None
            and r["pod_nuevo_ready"] < t["restauracion"] and r.get("nodo_pod_nuevo") not in (None, fa.get("nodo_fallado"))}


def mann_whitney(x, y):
    from scipy import stats
    if len(x) < 2 or len(y) < 2:
        return None
    return float(stats.mannwhitneyu(x, y, alternative="two-sided", method="exact").pvalue)


def resumen(filas):
    out = []
    for k in METRICAS:
        v = {d: [f[k] for f in filas if f["distribucion"] == d and f.get(k) is not None] for d in ("k3s", "microk8s")}
        r = {"metrica": k}
        for d, xs in v.items():
            r |= {f"n_{d}": len(xs), f"mediana_{d}": statistics.median(xs) if xs else None,
                  f"min_{d}": min(xs) if xs else None, f"max_{d}": max(xs) if xs else None}
        r["p_mann_whitney_exacto"] = mann_whitney(v["k3s"], v["microk8s"])
        out.append(r)
    return out


def autotest():
    assert abs(mann_whitney([1, 2, 3, 4], [5, 6, 7, 8]) - 2 / 70) < 1e-9
    f = [{"distribucion": d, "app_caida": x} for d, x in (("k3s", 400), ("k3s", 410), ("microk8s", 450))]
    r = {x["metrica"]: x for x in resumen(f)}["app_caida"]
    assert r["mediana_k3s"] == 405 and r["n_microk8s"] == 1 and r["p_mann_whitney_exacto"] is None
    print("autotest ok")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sesiones", help="carpetas separadas por coma")
    ap.add_argument("--salida")
    ap.add_argument("--rotulo", default="", help="texto en la esquina de la figura")
    ap.add_argument("--autotest", action="store_true")
    a = ap.parse_args()
    if a.autotest:
        return autotest()
    if not (a.sesiones and a.salida):
        ap.error("--sesiones y --salida")
    rutas = [r for c in a.sesiones.split(",") for r in sorted(glob.glob(os.path.join(c, "metadatos", "*-fallo_r*.json")))
             if not r.endswith(".observador.json")]
    filas = [fila(r) for r in rutas]
    if not filas:
        sys.exit("sin corridas con fallo")
    os.makedirs(a.salida, exist_ok=True)
    escribir(os.path.join(a.salida, "fallo_pod.csv"), filas)
    escribir(os.path.join(a.salida, "fallo_pod_resumen.csv"), resumen(filas))
    from analysis.figuras import fig_recuperacion
    fig_recuperacion(filas, os.path.join(a.salida, "figura_fallo_pod.pdf"), a.rotulo)
    for f in filas:
        if not f["pod_en_nodo_fallado"] or not f["reprogramado_antes_de_restaurar"]:
            print("AVISO:", f["corrida"], "pod_en_nodo_fallado =", f["pod_en_nodo_fallado"],
                  "reprogramado_antes_de_restaurar =", f["reprogramado_antes_de_restaurar"])
    for r in resumen(filas):
        print(r["metrica"], {k: r[k] for k in r if k.startswith(("mediana", "min", "max"))}, "p =", r["p_mann_whitney_exacto"])


if __name__ == "__main__":
    main()
