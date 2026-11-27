"""Mejoras de la Etapa 3, antes y después (E9.3), solo con datos versionados.

  python3 -m analysis.antes_despues [--salida analysis/salidas/<fecha>_antes_despues]

Cada fila cita su fuente. Las mejoras sin datos versionados se marcan así y citan su evidencia; nunca llevan un valor.
"""
import argparse, csv, glob, json, os, statistics, sys

from k6.lib.comun import RAIZ

ESCENARIOS = ("idle", "media", "alta")
SAL = "analysis/salidas"
# (mejora, condición, distribución, sesión de metadatos, evidencia)
POTENCIA = [
    ("boost de CPU", "activo", "k3s", "data/exploratorio/2026-10-25_k3s_boost-activo", "evidencia_T-20.md 6.3"),
    ("boost de CPU", "apagado", "k3s", "data/exploratorio/2026-10-26_k3s", "evidencia_T-20.md 7.4"),
    ("aplicación de referencia", "NGINX estático, límite 500m", "k3s", "data/pilotos/2026-10-27_k3s", "evidencia_T-20.md 7.1"),
    ("aplicación de referencia", "NGINX estático, límite 500m", "microk8s", "data/pilotos/2026-10-27_microk8s", "evidencia_T-20.md 7.1"),
    ("aplicación de referencia", "SHA-256 x300, límite 2000m", "k3s", "data/pilotos/2026-10-28_k3s", "evidencia_T-20.md 7.6"),
    ("aplicación de referencia", "SHA-256 x300, límite 2000m", "microk8s", "data/pilotos/2026-10-28_microk8s", "evidencia_T-20.md 7.6"),
]
REPOSO = [("boost de CPU (reposo del host, sin VMs)", "activo", "data/reposo/reposo_host_boost-activo_s0*.json", "evidencia_T-20.md 2.3"),
          ("boost de CPU (reposo del host, sin VMs)", "apagado", "data/reposo/reposo_host_s0*.json", "evidencia_T-20.md 2.3")]
# kube-vip: la sesión del 19-oct es la configuración original (evidencia_T-19.md, nombres de los datos)
KUBE_VIP = [("original", f"{SAL}/2026-10-20_recuperacion_inicial/recuperacion.csv", lambda f: f["sesion"].endswith("2026-10-19_k3s")),
            ("nuevo (apiserver local)", f"{SAL}/2026-10-20_recuperacion_inicial/recuperacion.csv", lambda f: not f["sesion"].endswith("2026-10-19_k3s")),
            ("nuevo (apiserver local)", f"{SAL}/2026-10-27_recuperacion_definitiva/recuperacion.csv", lambda f: True),
            ("nuevo (apiserver local)", f"{SAL}/2026-11-02_recuperacion/recuperacion.csv", lambda f: True)]
# diseño: diferencia MicroK8s − K3s medida en sesiones separadas (Etapa 3) frente a dentro de cada bloque (campaña)
SESIONES_SEPARADAS = ["2026-10-28", "2026-11-02"]
CELDAS_CAMPANA = f"{SAL}/2026-11-22_campana/celdas.csv"
FALLO_POD = f"{SAL}/2026-11-26_fallo_pod/fallo_pod_resumen.csv"
SIN_DATOS = [("fallo del nodo que aloja el pod de NGINX", "Etapa 3: el pod se movía fuera del nodo que cae",
              "caso no medido en la Etapa 3", "evidencia_retroalimentacion3.md 5.4")]


def _r(x, n=3):
    return None if x is None else round(x, n) + 0.0  # sin -0.0


def potencia(sesion):
    """{escenario: (tasa, n, media W, sd W)} con la potencia RAPL de la fase estable de cada corrida."""
    por = {}
    for r in sorted(glob.glob(os.path.join(RAIZ, sesion, "metadatos", "*.json"))):
        if r.endswith(".observador.json"):
            continue
        m = json.load(open(r))
        if m.get("fallo") or m.get("escenario") not in ESCENARIOS:
            continue
        por.setdefault(m["escenario"], []).append(((m.get("parametros") or {}).get("tasa"), m["rapl"]["potencia_media_W"]))
    return {e: (v[0][0], len(v), statistics.mean(p for _, p in v), statistics.stdev(p for _, p in v) if len(v) > 1 else None)
            for e, v in por.items()}


def filas():
    out = []
    for mejora, cond, dist, ses, ev in POTENCIA:
        p = potencia(ses)
        if not p:
            out.append({"mejora": mejora, "condicion": cond, "distribucion": dist, "metrica": "potencia del paquete (W)",
                        "valor": "sin datos versionados", "fuente": ses, "evidencia": ev})
        for e in ESCENARIOS:
            if e in p:
                tasa, n, med, sd = p[e]
                out.append({"mejora": mejora, "condicion": cond, "distribucion": dist, "escenario": e, "tasa_rps": tasa, "n": n,
                            "metrica": "potencia del paquete (W)", "valor": _r(med), "sd": _r(sd), "fuente": ses, "evidencia": ev})
    for mejora, cond, patron, ev in REPOSO:
        v = [w["potencia_media_W"] for r in sorted(glob.glob(os.path.join(RAIZ, patron))) for w in json.load(open(r))["ventanas"]]
        out.append({"mejora": mejora, "condicion": cond, "n": len(v), "metrica": "potencia del paquete (W)",
                    "valor": _r(statistics.mean(v)) if v else "sin datos versionados", "sd": _r(statistics.stdev(v)) if len(v) > 1 else None,
                    "fuente": patron, "evidencia": ev})
    for cond, ruta, sel in KUBE_VIP:
        fs = [f for f in csv.DictReader(open(os.path.join(RAIZ, ruta))) if sel(f)]
        for dist in sorted({f["distribucion"] for f in fs}):
            d = [f for f in fs if f["distribucion"] == dist]
            mig = [float(f["migracion_vip_plano_control"]) for f in d if f["migracion_vip_plano_control"]]
            api = [float(f["api_restablecida"]) for f in d if f["api_restablecida"]]
            base = {"mejora": "kube-vip", "condicion": cond, "distribucion": dist, "escenario": "media",
                    "tasa_rps": d[0]["tasa"], "n": len(d), "fuente": ruta, "evidencia": "evidencia_T-19.md 2.3"}
            out.append(base | {"metrica": "corridas en que migró la VIP del plano de control", "valor": f"{len(mig)}/{len(d)}"})
            out.append(base | {"metrica": "restablecimiento de la API, mediana (s)", "valor": _r(statistics.median(api), 1) if api else None})
    for fecha in SESIONES_SEPARADAS:
        p = {d: potencia(f"data/pilotos/{fecha}_{d}") for d in ("k3s", "microk8s")}
        for e in ESCENARIOS:
            if all(e in p[d] for d in p):
                out.append({"mejora": "diseño estadístico", "condicion": f"sesiones separadas ({fecha})", "escenario": e,
                            "tasa_rps": p["k3s"][e][0], "n": p["k3s"][e][1], "metrica": "diferencia MicroK8s − K3s (W)",
                            "valor": _r(p["microk8s"][e][2] - p["k3s"][e][2]), "fuente": f"data/pilotos/{fecha}_<dist>",
                            "evidencia": "evidencia_retroalimentacion3.md 9.5"})
    celdas = list(csv.DictReader(open(os.path.join(RAIZ, CELDAS_CAMPANA))))
    for e in ESCENARIOS:
        w = {(c["bloque"], c["distribucion"]): float(c["potencia_W"]) for c in celdas if c["escenario"] == e}
        dif = [w[b, "microk8s"] - w[b, "k3s"] for b in sorted({b for b, _ in w}) if (b, "k3s") in w and (b, "microk8s") in w]
        out.append({"mejora": "diseño estadístico", "condicion": "bloques pareados (campaña)", "escenario": e, "n": len(dif),
                    "metrica": "diferencia MicroK8s − K3s (W), media por bloque", "valor": _r(statistics.mean(dif)),
                    "sd": _r(statistics.stdev(dif)), "fuente": CELDAS_CAMPANA, "evidencia": "resultados_campana.md 1"})
    for mejora, cond, motivo, ev in SIN_DATOS:
        out.append({"mejora": mejora, "condicion": cond, "valor": "sin datos versionados", "fuente": motivo, "evidencia": ev})
    for f in csv.DictReader(open(os.path.join(RAIZ, FALLO_POD))):
        if f["metrica"] == "app_caida":
            for d in ("k3s", "microk8s"):
                out.append({"mejora": "fallo del nodo que aloja el pod de NGINX", "condicion": "E9.7: el pod queda en el nodo que cae",
                            "distribucion": d, "escenario": "media", "tasa_rps": 450, "n": int(f[f"n_{d}"]),
                            "metrica": "caída de la aplicación, mediana (s)", "valor": _r(float(f[f"mediana_{d}"]), 1),
                            "fuente": FALLO_POD, "evidencia": "evidencia_E9.md 4b"})
    dec = sorted(glob.glob(os.path.join(RAIZ, SAL, "*diagnostico*", "decision.json")))
    if dec:
        d = json.load(open(dec[-1]))
        loc = [f"{x['bloque']} {x['dif_cpu_W']:+.2f} W" for x in d.get("localizacion") or []]
        out.append({"mejora": "factor del diagnóstico del desfase", "condicion": d.get("texto"),
                    "valor": "salto localizado en: " + ", ".join(loc) if loc else d.get("factor"),
                    "fuente": os.path.relpath(dec[-1], RAIZ), "evidencia": "evidencia_E6.md"})
    else:
        out.append({"mejora": "factor del diagnóstico del desfase", "valor": "sin datos versionados", "fuente": "pendiente del 19-nov",
                    "evidencia": "evidencia_E6.md 2.5"})
    return out


def autotest():
    f = filas()
    boost = {x["condicion"]: x["valor"] for x in f if x["mejora"] == "boost de CPU" and x.get("escenario") == "alta"}
    assert boost["activo"] > boost["apagado"], boost
    assert any(x["mejora"] == "kube-vip" and x["condicion"] == "original" and x["valor"] == "0/1" for x in f)
    dis = [x for x in f if x["mejora"] == "diseño estadístico"]
    # la diferencia entre sesiones separadas varía más que la sd entre bloques pareados
    sep = [x["valor"] for x in dis if x["condicion"].startswith("sesiones")]
    par = [x for x in dis if x["condicion"].startswith("bloques")]
    assert len(par) == 3 and max(sep) - min(sep) > 10 * max(x["sd"] for x in par), (sep, par)
    assert all(x["valor"] > 250 for x in f if x.get("metrica") == "caída de la aplicación, mediana (s)")
    print("autotest ok")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--salida")
    ap.add_argument("--autotest", action="store_true")
    a = ap.parse_args()
    if a.autotest:
        return autotest()
    f = filas()
    cols = ["mejora", "condicion", "distribucion", "escenario", "tasa_rps", "n", "metrica", "valor", "sd", "fuente", "evidencia"]
    if a.salida:
        os.makedirs(a.salida, exist_ok=True)
    w = csv.DictWriter(open(os.path.join(a.salida, "antes_despues.csv"), "w", newline="") if a.salida else sys.stdout, cols)
    w.writeheader()
    w.writerows(f)
    if a.salida:
        print("escrito", os.path.join(a.salida, "antes_despues.csv"))


if __name__ == "__main__":
    sys.exit(main())
