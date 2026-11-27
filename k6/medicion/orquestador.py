"""Orquestador de una repetición (T-32.1): estabiliza, ejecuta k6, mide RAPL, registra titulares y toma el snapshot.

Ejemplo (verificación corta, no es una repetición válida):
  python3 -m k6.medicion.orquestador --distribucion k3s --escenario media --repeticion 0 --tasa 50 \
      --rampa 5 --estable 20 --descenso 5 --estabilizacion 10 --verificacion
"""
import argparse, gzip, json, os, re, shutil, signal, subprocess, sys, time
import threading
import urllib.parse, urllib.request

from k6.lib import agregado, estado_host, fallo, instrumentacion, recursos
from k6.lib.comun import RAIZ, RAPL, IP_VIP_CP, IP_VIP_SVC, IPS_NODOS, delta_rapl, estabilizar, leer_rapl, prom, sha256

B_POR_SOLICITUD = 144  # bytes del .json.gz por solicitud: máximo de 4 corridas de humo (133 a 144)
LIMITE_ARCHIVO, UMBRAL_AVISO = 100_000_000, 0.8  # GitHub rechaza archivos > 100 MB
CODIGO_ABORTO_MEMORIA = 86  # MemAvailable < recursos.MEM_ABORTO_MB; el ejecutor (E5) aborta el tramo (no lo usa k6)
PERIODO_MUESTREO_S = 2


def mac_de(ip):
    subprocess.run(["ping", "-c1", "-W1", ip], capture_output=True)
    out = subprocess.run(["ip", "neigh", "show", ip], capture_output=True, text=True).stdout
    m = re.search(r"lladdr ([0-9a-f:]{17})", out)
    return m.group(1) if m else None


def prom_rango(url, consulta, t0, t1):
    q = urllib.parse.urlencode({"query": consulta, "start": t0, "end": t1, "step": 5})
    d = json.load(urllib.request.urlopen(f"{url}/api/v1/query_range?" + q, timeout=30))
    assert d["status"] == "success", d
    return [(float(t), v == "1") for t, v in d["data"]["result"][0]["values"]] if d["data"]["result"] else []


def nombres_nodos(url, distribucion):
    return {x["metric"]["internal_ip"]: x["metric"]["node"]
            for x in prom(url, f'kube_node_info{{distribution="{distribucion}"}}')}


def titulares(url, distribucion):
    """Nodo de cada VIP por la MAC que el host ve en ARP; el pod, por kube-state-metrics."""
    macs = {ip: mac_de(ip) for ip in IPS_NODOS}
    nombre_de_ip = nombres_nodos(url, distribucion)

    def nodo(vip):
        m = mac_de(vip)
        ips = [ip for ip, mm in macs.items() if m and mm == m]
        if len(ips) != 1:
            return "no determinado"
        return nombre_de_ip.get(ips[0], ips[0])

    pods = prom(url, f'kube_pod_info{{distribution="{distribucion}",namespace="default",pod=~"nginx-referencia-.*"}}')
    nodos_pod = {x["metric"]["node"] for x in pods}
    return {"nodo_vip_plano_control": nodo(IP_VIP_CP), "nodo_vip_servicio": nodo(IP_VIP_SVC),
            "nodo_pod": nodos_pod.pop() if len(nodos_pod) == 1 else "no determinado"}


def exportar_ventana(url, t0, t1, destino):
    """Muestras crudas de la ventana (consulta de rango vectorial) para que cada repetición sea analizable sin la TSDB."""
    dur = int(t1 - t0) + 1
    selectores = [f'{{job=~"node_exporter_host|node_exporter_vms|scaphandre"}}[{dur}s]',
                  f'{{job="kube_state_metrics",__name__=~"kube_node_status_condition|kube_node_info|kube_pod_info|kube_pod_status_ready"}}[{dur}s]']
    datos = {}
    for sel in selectores:
        q = urllib.parse.urlencode({"query": sel, "time": t1})
        d = json.load(urllib.request.urlopen(f"{url}/api/v1/query?{q}", timeout=60))
        assert d["status"] == "success", d
        datos[sel] = d["data"]["result"]
    with gzip.open(destino, "wt") as fh:
        json.dump({"t_desde": t0, "t_hasta": t1, "resultado": datos}, fh)
    return {"archivo": destino, "series": sum(len(v) for v in datos.values())}


def snapshot(url, datos_prom, destino, copiar):
    r = json.load(urllib.request.urlopen(urllib.request.Request(url + "/api/v1/admin/tsdb/snapshot", method="POST"), timeout=60))
    nombre = r["data"]["name"]
    if not copiar:
        return {"nombre": nombre, "copiado": False, "motivo": "snapshot cumulativo: se copia solo con --copiar-snapshot"}
    try:
        shutil.copytree(os.path.join(datos_prom, "snapshots", nombre), os.path.join(destino, nombre))
        return {"nombre": nombre, "copiado": True, "destino": os.path.join("data/prometheus-snapshots", nombre)}
    except OSError as e:
        return {"nombre": nombre, "copiado": False, "error": str(e)}


def preparar_fallo(a, acc, tit):
    """Nodo a fallar = titular de la .100 y la .150 a la vez; el pod de NGINX no puede estar en él (se mueve si coincide).
    Cada VIP tiene su lease: si los titulares difieren, se reinicia kube-vip (hasta --reinicios-kube-vip veces, 3 por defecto) para que se vuelvan a elegir."""
    ip_de = {n: ip for ip, n in nombres_nodos(a.prometheus, a.distribucion).items()}
    reinicios = 0
    while "no determinado" in tit.values() or tit["nodo_vip_plano_control"] != tit["nodo_vip_servicio"]:
        if reinicios == a.reinicios_kube_vip:
            sys.exit(f"Las VIP siguen en nodos distintos tras {reinicios} reinicios de kube-vip: {tit}")
        rc, out = fallo.reiniciar_kube_vip(a.distribucion, acc, next(iter(ip_de.values())))
        if rc:
            sys.exit(f"No pude reiniciar kube-vip: {out}")
        reinicios += 1
        time.sleep(30)
        tit = titulares(a.prometheus, a.distribucion)
    nodo = tit["nodo_vip_plano_control"]
    otros = sorted(n for n in ip_de if n != nodo)
    movido = None
    if a.fallo_pod_en_nodo:  # E9.7: el pod debe estar en el nodo que cae, sin quedar fijado a él
        img = re.search(r"^nginx_image:\s*(\S+)", open(os.path.join(RAIZ, fallo.DIR_DIST[a.distribucion], "ansible", "group_vars", "all.yml")).read(), re.M).group(1)
        pre = fallo.predescargar(a.distribucion, acc, list(ip_de.values()), img)
        if any(rc for rc, _ in pre.values()):
            sys.exit(f"No pude descargar {img} en todos los nodos: {pre}")
        desligado = fallo.desligar_manifiesto(a.distribucion, acc, list(ip_de.values()))
        if any(desligado.values()):
            sys.exit(f"No pude desligar el manifiesto de la aplicación: {desligado}")
        # siempre, aunque el pod ya esté ahí: el manifiesto lo fija a app_node con nodeSelector y hay que quitárselo
        rc, out = fallo.ubicar_pod(a.distribucion, acc, ip_de[otros[0]], nodo, otros)
        if rc:
            sys.exit(f"No pude ubicar el pod en {nodo}: {out}")
        for _ in range(18):
            time.sleep(5)
            if titulares(a.prometheus, a.distribucion)["nodo_pod"] == nodo:
                break
        else:
            sys.exit("kube-state-metrics no refleja el pod en el nodo a fallar")
        _, sel = fallo.ssh(acc, ip_de[otros[0]], f"{fallo.KUBECTL[a.distribucion]} get deployment nginx-referencia "
                                                  "-o jsonpath='{.spec.template.spec.nodeSelector}'")
        if sel.strip():
            sys.exit(f"El despliegue sigue con nodeSelector {sel}: el pod no podría reprogramarse")
        movido = {"hacia_nodo_fallado": nodo, "nodo_pod_previo": tit["nodo_pod"], "imagen": img,
                  "predescarga": {ip: rc for ip, (rc, _) in pre.items()}, "manifiesto_desligado": desligado, "node_selector": None}
        return nodo, ip_de[nodo], ip_de[otros[0]], movido, reinicios
    if tit["nodo_pod"] == nodo:
        rc, out = fallo.mover_pod(a.distribucion, acc, ip_de[otros[0]], otros[0])
        if rc:
            sys.exit(f"No pude mover el pod a {otros[0]}: {out}")
        movido = {"desde": nodo, "hacia": otros[0]}
        for _ in range(18):
            time.sleep(5)
            if titulares(a.prometheus, a.distribucion)["nodo_pod"] == otros[0]:
                break
        else:
            sys.exit("kube-state-metrics no refleja el pod en el nodo nuevo")
    return nodo, ip_de[nodo], ip_de[otros[0]], movido, reinicios


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--distribucion", required=True, choices=["k3s", "microk8s"])
    ap.add_argument("--escenario", required=True, choices=["idle", "media", "alta"])
    ap.add_argument("--repeticion", required=True, type=int)
    ap.add_argument("--tasa", type=float, help="solicitudes/s de la fase estable (obligatoria en media y alta)")
    ap.add_argument("--rampa", type=int, default=30)
    ap.add_argument("--estable", type=int, default=180)
    ap.add_argument("--descenso", type=int, default=30)
    ap.add_argument("--pre-vus", type=int, default=50)
    ap.add_argument("--max-vus", type=int, default=200)
    ap.add_argument("--estabilizacion", type=int, default=60, help="s de espera antes de lanzar k6 (provisional)")
    ap.add_argument("--objetivo", default=f"http://{IP_VIP_SVC}:80/")
    ap.add_argument("--prometheus", default="http://127.0.0.1:9090")
    ap.add_argument("--datos-prometheus", default="/var/lib/prometheus/data")
    ap.add_argument("--cpus", default="0,1")
    ap.add_argument("--fallo", action="store_true", help="inyecta el fallo controlado (solo escenario media)")
    ap.add_argument("--fallo-en", type=int, default=30, help="s desde el inicio de la fase estable (provisional)")
    ap.add_argument("--fallo-retener", type=int, default=120, help="s con el proceso caído antes de restaurarlo (provisional)")
    ap.add_argument("--reinicios-kube-vip", type=int, default=3,
                    help="máximo de reinicios de kube-vip para juntar las dos VIP antes del fallo (E9.7 usa 10: varios fallos por clúster)")
    ap.add_argument("--fallo-pod-en-nodo", action="store_true",
                    help="E9.7: el pod de NGINX queda en el nodo que cae (sin fijarlo) y la imagen se descarga antes en los 3 nodos")
    ap.add_argument("--tipo", default="definitiva", choices=["definitiva", "piloto", "calibracion", "verificacion", "complementario"],
                    help="piloto, calibración y verificación no son resultados finales; llevan prefijo en los archivos")
    ap.add_argument("--verificacion", action="store_const", const="verificacion", dest="tipo", help="alias de --tipo verificacion")
    ap.add_argument("--sesion", help="carpeta de sesión en <datos>/<tipo>/ (por defecto: fecha local y distribución)")
    ap.add_argument("--datos", default="data", help="raíz de los datos relativa al repositorio (el simulacro usa data/campana_simulacro)")
    ap.add_argument("--rtt", action="store_true",
                    help="mide RTT con ping (host a VIP y nodos, y entre nodos) antes de la estabilización y al terminar, fuera de la fase estable")
    ap.add_argument("--rtt-muestras", type=int, default=20)
    ap.add_argument("--cgroup-cp", action="store_true",
                    help="lee cpu.stat y memory.current de las unidades del plano de control justo antes y justo después de la ventana de RAPL")
    ap.add_argument("--sin-snapshot", action="store_true")
    ap.add_argument("--copiar-snapshot", action="store_true",
                    help="copia el snapshot a data/ (cada uno contiene los anteriores: copiar el último de cada bloque)")
    a = ap.parse_args()
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    if a.escenario != "idle" and a.tasa is None:
        ap.error("--tasa es obligatoria en media y alta")
    if a.fallo and a.escenario != "media":
        ap.error("--fallo solo se define en el escenario media (protocolo, sección 4.4)")
    if a.fallo and (a.rtt or a.cgroup_cp):
        ap.error("--rtt y --cgroup-cp no se combinan con --fallo")
    if a.rtt and a.rtt_muestras < 20:
        ap.error("--rtt-muestras debe ser al menos 20")

    if a.fallo_pod_en_nodo and not a.fallo:
        ap.error("--fallo-pod-en-nodo requiere --fallo")
    if a.fallo_pod_en_nodo and a.fallo_en + a.fallo_retener + 60 > a.estable:
        ap.error("--fallo-pod-en-nodo: la fase estable debe cubrir el fallo, la retención y 60 s más")
    prefijo = {"definitiva": "", "piloto": "piloto_", "calibracion": "calib_", "verificacion": "verif_", "complementario": "comp_"}[a.tipo]
    base = prefijo + f"{a.distribucion}_{a.escenario}{'-fallo' if a.fallo else ''}_r{a.repeticion:02d}"
    tipo_dir = {"definitiva": "campana", "piloto": "pilotos", "calibracion": "calibracion", "verificacion": "verificacion",
                "complementario": "complementarios"}[a.tipo]
    sesion = a.sesion or f"{time.strftime('%Y-%m-%d')}_{a.distribucion}"
    d_k6, d_meta, d_ventana = (os.path.join(RAIZ, a.datos, tipo_dir, sesion, x) for x in (
        "k6-resultados", "metadatos", "prometheus-ventanas"))
    d_snap, d_crudo = os.path.join(RAIZ, a.datos, "prometheus-snapshots"), os.path.join(RAIZ, a.datos, "k6-crudo", tipo_dir, sesion)
    f_json, f_res, f_meta = (os.path.join(d_crudo, base + ".json.gz"), os.path.join(d_k6, base + ".resumen.json"),
                             os.path.join(d_meta, base + ".json"))
    f_seg, f_ventana = os.path.join(d_k6, base + ".por_segundo.json.gz"), os.path.join(d_ventana, base + ".json.gz")
    f_muestreo = os.path.join(d_meta, base + ".muestreo.json.gz")
    for f in (f_json, f_res, f_meta, f_seg, f_ventana, f_muestreo):
        if os.path.exists(f):
            sys.exit(f"Ya existe {f}; no se sobrescribe")
    for d in (d_k6, d_meta, d_snap, d_crudo, d_ventana):
        os.makedirs(d, exist_ok=True)

    if a.tasa:
        est = a.tasa * (a.rampa / 2 + a.estable + a.descenso / 2) * B_POR_SOLICITUD
        if est > UMBRAL_AVISO * LIMITE_ARCHIVO:
            print(f"AVISO: el JSON de k6 estimaría {est / 1e6:.0f} MB (límite de GitHub 100 MB por archivo)", file=sys.stderr)

    try:
        acc = fallo.acceso(RAIZ, a.distribucion)
    except (OSError, AttributeError):
        acc = None
    red_virtual = recursos.red_virtual()
    rtt_ini = None
    if a.rtt:
        if acc is None:
            sys.exit(f"Falta el inventario de {a.distribucion} (lo genera Terraform): --rtt necesita SSH entre nodos")
        rtt_ini = recursos.medir_rtt(acc, IPS_NODOS, IP_VIP_CP, IP_VIP_SVC, a.rtt_muestras)
    abortar_ev, proc = threading.Event(), {}

    def abortar():
        abortar_ev.set()
        if proc.get("k6") and proc["k6"].poll() is None:
            proc["k6"].terminate()

    mu = recursos.Muestreador(PERIODO_MUESTREO_S, aborto_mb=recursos.MEM_ABORTO_MB, al_abortar=abortar)
    mu.start()
    estabilizar(a.prometheus, a.distribucion, a.estabilizacion, a.objetivo)
    if abortar_ev.is_set():
        print(f"MemAvailable < {recursos.MEM_ABORTO_MB} MB antes de lanzar k6: corrida abortada_memoria", file=sys.stderr)
        sys.exit(CODIGO_ABORTO_MEMORIA)
    if a.fallo and acc is None:
        sys.exit(f"Falta el inventario de {a.distribucion} (lo genera Terraform) para acceder por SSH")
    pol = estado_host.cargar_politica()
    if pol is None:
        sys.exit("Falta /etc/tesis/medicion.json: correr el playbook del host (rol host_mediciones)")
    if acc is None:
        sys.exit(f"Falta el inventario de {a.distribucion} (lo genera Terraform): sin SSH no se puede verificar el reloj de las VM")
    reloj, motivos_reloj, espera_reloj = estado_host.esperar_reloj(lambda: fallo.reloj(acc, IPS_NODOS), pol)
    if motivos_reloj:
        sys.exit(f"Reloj sin converger tras {espera_reloj} s, no se lanza k6: {motivos_reloj}")
    estado, motivos_estado = estado_host.estado_host(pol, memoria_invalida=False)  # la memoria se juzga durante la corrida
    tit_ini = titulares(a.prometheus, a.distribucion)
    plan = None
    if a.fallo:
        plan = preparar_fallo(a, acc, tit_ini)
        tit_ini = titulares(a.prometheus, a.distribucion)
        params = fallo.parametros_efectivos(a.distribucion, acc, plan[2])
        macs = {ip: mac_de(ip) for ip in IPS_NODOS}
        obs = fallo.Observador(a.distribucion, acc, plan[2], {m: nombres_nodos(a.prometheus, a.distribucion)[ip] for ip, m in macs.items()},
                               pods=a.fallo_pod_en_nodo)

    env = dict(os.environ, DISTRIBUCION=a.distribucion, ESCENARIO=a.escenario, REPETICION=str(a.repeticion),
               RAMPA_S=str(a.rampa), ESTABLE_S=str(a.estable), DESCENSO_S=str(a.descenso),
               PRE_VUS=str(a.pre_vus), MAX_VUS=str(a.max_vus), OBJETIVO=a.objetivo)
    if a.tasa is not None:
        env["TASA"] = str(a.tasa)
    cmd = ["taskset", "-c", a.cpus, "k6", "run", "--out", f"json={f_json}", "--summary-export", f_res,
           os.path.join(RAIZ, "k6", "escenarios", f"{a.escenario}.js")]
    ev, hilo = {}, None
    if plan:
        nodo_f, ip_f, ip_s, movido, reinicios = plan
        ev["preparacion"] = fallo.preparar(a.distribucion, acc, ip_f)
        obs.iniciar()
    recursos_ini = recursos.foto_host()
    t_lanzado = time.time()
    k6 = proc["k6"] = subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def fallar():
        if abortar_ev.wait(max(0, t_lanzado + a.rampa + a.fallo_en - time.time())):
            return  # interrupción o aborto antes de inyectar: no se inyecta
        ev["rc_inyeccion"], ev["t_antes"], ev["t_despues"] = fallo.inyectar(RAIZ, a.distribucion, acc, ip_f)
        abortar_ev.wait(a.fallo_retener)  # una interrupción acorta la retención
        ev["t_restaura"] = time.time()
        ev["restauracion"] = fallo.restaurar(a.distribucion, acc, ip_f)

    def hasta(t):
        """Espera hasta t; False si la corrida se abortó por memoria."""
        abortar_ev.wait(max(0, t - time.time()))
        return not abortar_ev.is_set()

    t_est, t_fin_est = t_lanzado + a.rampa, t_lanzado + a.rampa + a.estable
    e0 = e1 = h_ini = h_fin = vm_fin = None
    vm_ini = {}
    try:
        if plan:
            hilo = threading.Thread(target=fallar)
            hilo.start()
        cg_ini = cg_fin = None
        # foto de las VMs por SSH en la rampa, en un hilo: si tarda, no retrasa la lectura de RAPL
        hilo_vm = threading.Thread(target=lambda: vm_ini.update(instrumentacion.foto_vms(acc, IPS_NODOS), t_fin=time.time()))
        if hasta(t_est - 10):
            hilo_vm.start()
        if a.cgroup_cp and hasta(t_est - 5):
            cg_ini = recursos.leer_cgroup_cp(a.distribucion, acc, IPS_NODOS)
        if hasta(t_est - 1):
            h_ini = instrumentacion.foto_host()  # local (≈ 0,06 s), justo antes de la lectura inicial de RAPL
        if hasta(t_est):
            e0, ta0, tb0 = leer_rapl()
        if hasta(t_fin_est):
            e1, ta1, tb1 = leer_rapl()
            h_fin = instrumentacion.foto_host()
            if a.cgroup_cp:
                cg_fin = recursos.leer_cgroup_cp(a.distribucion, acc, IPS_NODOS)
        if hilo_vm.ident:
            hilo_vm.join()
        if hasta(t_fin_est + 5):
            vm_fin = instrumentacion.foto_vms(acc, IPS_NODOS)
            vm_fin["t_fin"] = time.time()
        rc = k6.wait()
        t_fin_ejec = time.time()
    except KeyboardInterrupt:  # Ctrl+C o SIGTERM del ejecutor: termina k6 y restaura el fallo en el finally
        for sig in (signal.SIGINT, signal.SIGTERM):  # una segunda señal no debe cortar la restauración
            signal.signal(sig, signal.SIG_IGN)
        abortar_ev.set()
        if k6.poll() is None:
            k6.terminate()
        raise
    finally:
        if plan:
            if hilo:
                hilo.join(timeout=a.fallo_retener + 200)
            ev["restauracion_final"] = fallo.restaurar(a.distribucion, acc, ip_f)
            for _ in range(150):
                if obs.nodo_listo(nodo_f):
                    break
                time.sleep(2)
            ev["nodo_listo_al_final"] = obs.nodo_listo(nodo_f)
            obs.detener()

    mu.detener()
    recursos_fin = recursos.foto_host()
    rtt_fin = recursos.medir_rtt(acc, IPS_NODOS, IP_VIP_CP, IP_VIP_SVC, a.rtt_muestras) if a.rtt else None
    maximo = int(open(RAPL + "max_energy_range_uj").read())
    completa = e0 is not None and e1 is not None
    t_ini_v, t_fin_v = ((ta0 + tb0) / 2, (ta1 + tb1) / 2) if completa else (None, None)
    d_uj = delta_rapl(e0, e1, maximo) if completa else None
    tit_fin = titulares(a.prometheus, a.distribucion)
    snap = None if a.sin_snapshot else snapshot(a.prometheus, a.datos_prometheus, d_snap, a.copiar_snapshot)
    try:
        dur = int(time.time() - t_lanzado) + 1
        mem_min = prom(a.prometheus, f'min_over_time(node_memory_MemAvailable_bytes{{job="node_exporter_host"}}[{dur}s])')
        mem_min = round(float(mem_min[0]["value"][1]) / 2**20) if mem_min else None
    except (OSError, ValueError, AssertionError):
        mem_min = None
    ventana = exportar_ventana(a.prometheus, t_lanzado - 30, time.time(), f_ventana)
    ventana["archivo"] = os.path.relpath(f_ventana, RAIZ)
    filas = agregado.por_segundo(f_json) if os.path.exists(f_json) else []
    with gzip.open(f_seg, "wt") as fh:
        json.dump(filas, fh)

    tam_json = os.path.getsize(f_json) if os.path.exists(f_json) else None
    if tam_json and tam_json > UMBRAL_AVISO * LIMITE_ARCHIVO:
        print(f"AVISO: {f_json} pesa {tam_json / 1e6:.0f} MB (límite de GitHub 100 MB por archivo)", file=sys.stderr)
    bloque_fallo = None
    if plan and "t_antes" in ev:
        consulta = (f'kube_node_status_condition{{distribution="{a.distribucion}",node="{nodo_f}",'
                    'condition="Ready",status="true"}')
        ksm = prom_rango(a.prometheus, consulta, ev["t_antes"] - 60, time.time())
        f_obs = os.path.join(d_meta, base + ".observador.json.gz")
        with gzip.open(f_obs, "wt") as fh:
            json.dump({"muestras": obs.muestras, "estado": obs.estado, "ksm": ksm}, fh)
        bloque_fallo = {
            "nodo_fallado": nodo_f, "ip": ip_f, "unidad": fallo.UNIDAD[a.distribucion], "nodo_observador": ip_s,
            "parametros": {"fallo_en_s": a.fallo_en, "retener_s": a.fallo_retener, "reinicio_automatico": "desactivado durante la retención"},
            "pod_movido": None if a.fallo_pod_en_nodo else movido, "reinicios_kube_vip": reinicios,
            "pod_en_nodo_fallado": movido if a.fallo_pod_en_nodo else None,
            "parametros_efectivos": params, "eventos": ev,
            "observador": os.path.relpath(f_obs, RAIZ),
            "analisis": fallo.analizar(obs, ev["t_antes"], ev["t_despues"], nodo_f, ksm, f_json),
        }
        bloque_fallo["analisis"]["tiempos_s"] = fallo.tiempos(bloque_fallo["analisis"], nodo_f, ev.get("t_restaura"))
        if a.fallo_pod_en_nodo:
            bloque_fallo["analisis"]["reprogramacion_s"] = fallo.reprogramacion(bloque_fallo["analisis"], nodo_f)
    elif plan:
        bloque_fallo = {"error": "no se inyectó el fallo", "eventos": ev}
    primer_punto = None
    if os.path.exists(f_json):
        with gzip.open(f_json, "rt") as fh:
            for linea in fh:
                m = re.search(r'"time":"([^"]+)"', linea)
                if m:
                    primer_punto = m.group(1)
                    break
    with gzip.open(f_muestreo, "wt") as fh:
        json.dump({"periodo_s": PERIODO_MUESTREO_S, "muestras": mu.muestras}, fh)
    res_mu = recursos.resumen_muestreo(mu.muestras, t_ini_v, t_fin_v, estado_host.MEM_MIN_MB)
    motivos = motivos_estado + (["abortada_memoria"] if mu.t_aborto else []) + (["fase estable incompleta"] if not completa else [])

    def resumen_foto(f):
        return None if not f else {k: f.get(k) for k in ("t", "dur_s", "t_fin") if k in f}
    vm_ini = vm_ini or None
    instr = {"esquema": 1,
             "host": {"foto_inicio": resumen_foto(h_ini), "foto_fin": resumen_foto(h_fin),
                      "delta": instrumentacion.delta(h_ini, h_fin) if h_ini and h_fin else None},
             "vms": {"foto_inicio": resumen_foto(vm_ini), "foto_fin": resumen_foto(vm_fin),
                     "foto_inicio_antes_de_fase_estable": bool(vm_ini) and vm_ini["t_fin"] <= t_est,
                     "delta": instrumentacion.delta(vm_ini, vm_fin) if vm_ini and vm_fin else None}}
    rapl = ({"dominio": "package-0", "max_energy_range_uj": maximo, "energy_uj_inicio": e0, "energy_uj_fin": e1,
             "lectura_inicio_s": [round(ta0, 3), round(tb0, 3)], "lectura_fin_s": [round(ta1, 3), round(tb1, 3)],
             "desbordamiento": e1 < e0, "delta_uj": d_uj,
             "potencia_media_W": round(d_uj / 1e6 / (t_fin_v - t_ini_v), 3)}
            if completa else {"dominio": "package-0", "error": "fase estable incompleta (corrida abortada)", "energy_uj_inicio": e0})
    meta = {
        "esquema": 3, "tipo": a.tipo, "estado": "abortada_memoria" if mu.t_aborto else "completa", "verificacion": a.tipo == "verificacion", "distribution": a.distribucion,
        "escenario": a.escenario, "repeticion": a.repeticion,
        "t_inicio": t_ini_v and round(t_ini_v, 3), "t_fin": t_fin_v and round(t_fin_v, 3),
        "t_ejecucion_inicio": round(t_lanzado, 3), "t_ejecucion_fin": round(t_fin_ejec, 3),
        "parametros": {"tasa": a.tasa, "rampa_s": a.rampa, "estable_s": a.estable, "descenso_s": a.descenso,
                       "pre_vus": a.pre_vus, "max_vus": a.max_vus, "estabilizacion_s": a.estabilizacion,
                       "objetivo": a.objetivo},
        "rapl": rapl,
        "titulares": {"inicio": tit_ini, "fin": tit_fin, "cambiaron": tit_ini != tit_fin,
                      "metodo": "VIP: MAC vista por el host en ARP (ip neigh tras ping) comparada con la MAC de cada nodo; "
                                "pod: kube_pod_info de kube-state-metrics vía Prometheus"},
        "k6": {"codigo_salida": rc, "cpus": a.cpus, "json": os.path.relpath(f_json, RAIZ),
               "resumen": os.path.relpath(f_res, RAIZ), "tamano_json_bytes": tam_json, "sha256_json": sha256(f_json) if tam_json else None,
               "por_segundo": os.path.relpath(f_seg, RAIZ), "primer_punto_json": primer_punto,
               "version": subprocess.run(["k6", "version"], capture_output=True, text=True).stdout.strip()},
        "rtt": {"inicio": rtt_ini, "fin": rtt_fin} if a.rtt else None, "red_virtual": red_virtual,
        "recursos_host": {"inicio": recursos_ini, "fin": recursos_fin,
                          "resumen": recursos.resumen_host(recursos_ini, recursos_fin, mem_min)},
        "cgroup_cp": {"unidades": recursos.UNIDADES_CP[a.distribucion], "inicio": cg_ini, "fin": cg_fin} if a.cgroup_cp else None,
        "instrumentacion": instr,
        "muestreo_host": {"periodo_s": PERIODO_MUESTREO_S, "archivo": os.path.relpath(f_muestreo, RAIZ), "errores": mu.errores,
                          "aborto_mb": recursos.MEM_ABORTO_MB, "t_aborto": mu.t_aborto, "resumen": res_mu},
        "memoria_bajo_umbral": res_mu.get("memoria_bajo_umbral"),
        "snapshot": snap, "ventana_prometheus": ventana, "reloj_antes": reloj,
        "reloj_espera_s": espera_reloj, "estado_host": estado, "valida_para_campana": a.tipo == "definitiva" and not motivos,
        "motivos_no_valida": motivos + ([f"tipo {a.tipo}"] if a.tipo != "definitiva" else []), "fallo": bloque_fallo,
    }
    json.dump(meta, open(f_meta, "w"), indent=2)
    print(json.dumps({k: meta[k] for k in ("estado", "t_inicio", "t_fin", "titulares", "snapshot", "memoria_bajo_umbral")} | {"k6_rc": rc,
          "rapl_W": meta["rapl"].get("potencia_media_W"), "meta": os.path.relpath(f_meta, RAIZ)}, indent=2))
    return CODIGO_ABORTO_MEMORIA if mu.t_aborto else rc


if __name__ == "__main__":
    sys.exit(main() or 0)
