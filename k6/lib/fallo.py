"""Fallo controlado de un nodo (T-19): inyección, observación desde el host y cálculo de tiempos.

Lo usa k6/medicion/orquestador.py con --fallo. El protocolo es el de la Etapa 2, sección 4.4.
"""
import datetime, gzip, json, os, re, ssl, subprocess, threading, time, urllib.error, urllib.request

UNIDAD = {"k3s": "k3s", "microk8s": "snap.microk8s.daemon-kubelite"}
KUBECTL = {"k3s": "sudo k3s kubectl", "microk8s": "sudo microk8s kubectl"}
PUERTO_API = {"k3s": 6443, "microk8s": 16443}
DIR_DIST = {"k3s": "k3sHA", "microk8s": "microk8sHA"}
SSH_OPC = ["-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR",
           "-o", "ConnectTimeout=5", "-o", "BatchMode=yes"]
IP_VIP_CP, IP_VIP_SVC = "192.168.100.100", "192.168.100.150"
CTX = ssl._create_unverified_context()
# El reinicio automático de systemd (Restart=always, 5 s) recupera el proceso antes de que el nodo se marque NotReady.
DROP_IN = "/run/systemd/system/{u}.service.d/sin-reinicio.conf"


def acceso(raiz, dist):
    """Usuario y llave SSH del inventario que genera Terraform."""
    d = os.path.join(raiz, DIR_DIST[dist], "ansible")
    txt = open(os.path.join(d, "inventory.ini")).read()
    usuario = re.search(r"^ansible_user=(\S+)", txt, re.M).group(1)
    llave = re.search(r"^ansible_ssh_private_key_file=(\S+)", txt, re.M).group(1)
    return usuario, os.path.normpath(os.path.join(d, llave))


def ssh(acc, ip, cmd, timeout=60):
    try:
        r = subprocess.run(["ssh", "-i", acc[1], *SSH_OPC, f"{acc[0]}@{ip}", cmd],
                           capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout.strip()
    except subprocess.TimeoutExpired:
        return 255, ""


def preparar(dist, acc, ip):
    u = UNIDAD[dist]
    d = os.path.dirname(DROP_IN.format(u=u))
    cmd = (f"sudo mkdir -p {d} && printf '[Service]\\nRestart=no\\n' | sudo tee {DROP_IN.format(u=u)} >/dev/null "
           f"&& sudo systemctl daemon-reload && systemctl show {u} -p Restart")
    return ssh(acc, ip, cmd)


def restaurar(dist, acc, ip):
    """Idempotente: quita el drop-in y arranca la unidad (si ya corre, no hace nada)."""
    u = UNIDAD[dist]
    return ssh(acc, ip, f"sudo rm -f {DROP_IN.format(u=u)} && sudo systemctl daemon-reload && sudo systemctl start {u}"
                        f" && systemctl is-active {u}", 120)


def inyectar(raiz, dist, acc, ip):
    r = subprocess.run(["bash", os.path.join(raiz, "k6", "operacion", "fallo-controlado.sh"), dist, ip, *acc],
                       capture_output=True, text=True)
    m = dict(re.findall(r"(t_\w+)=([\d.]+)", r.stdout))
    return r.returncode, float(m["t_antes"]), float(m["t_despues"])


def mover_pod(dist, acc, ip_sobreviviente, nodo):
    k = KUBECTL[dist]
    parche = '{"spec":{"template":{"spec":{"nodeSelector":{"kubernetes.io/hostname":"%s"}}}}}' % nodo
    return ssh(acc, ip_sobreviviente, f"{k} patch deployment nginx-referencia -p '{parche}' "
                                       f"&& {k} rollout status deployment/nginx-referencia --timeout=120s", 150)


def ubicar_pod(dist, acc, ip, nodo, otros):
    """Deja el pod de referencia en `nodo` sin fijarlo ahí (E9.7): quita un nodeSelector previo, acordona los otros nodos,
    borra el pod (el ReplicaSet lo recrea en `nodo`) y los desacordona siempre. Así el pod puede reprogramarse al caer `nodo`.
    Se borra el pod y no se usa `rollout restart`: la anotación cambiaría la plantilla y K3s, al reaplicar su manifiesto
    cuando el nodo vuelve, lanzaría un despliegue nuevo en medio de la corrida."""
    k = KUBECTL[dist]
    o = " ".join(otros)
    return ssh(acc, ip, "ok=1; "
                        f"{k} patch deployment nginx-referencia --type=json "
                        "-p '[{\"op\":\"remove\",\"path\":\"/spec/template/spec/nodeSelector\"}]' >/dev/null 2>&1; "
                        f"{k} cordon {o} && {k} delete pod -l app=nginx-referencia --wait=true --timeout=90s "
                        # reintentos: el wait falla al instante si el ReplicaSet aún no crea el pod nuevo
                        f"&& for i in 1 2 3 4 5 6; do {k} wait --for=condition=Ready pod -l app=nginx-referencia --timeout=20s "
                        f"&& {{ ok=0; break; }}; sleep 2; done; {k} uncordon {o}; exit $ok", 300)


def desligar_manifiesto(dist, acc, ips):
    """E9.7, solo K3s: un .skip evita que K3s reaplique el manifiesto de la aplicación (con su nodeSelector) al volver el
    nodo; en MicroK8s el manifiesto se aplicó una vez con kubectl. {ip: rc}."""
    if dist != "k3s":
        return {}
    m = "/var/lib/rancher/k3s/server/manifests/nginx-deployment.yaml.skip"
    return {ip: ssh(acc, ip, f"sudo touch {m}")[0] for ip in ips}


def predescargar(dist, acc, ips, imagen):
    """Descarga la imagen de la aplicación en cada nodo (E9.7): la reprogramación no incluye bajarla por la red.
    {ip: (rc, salida)}; sin efecto si ya está."""
    nombre = imagen if "/" in imagen.split("@")[0] else "docker.io/library/" + imagen
    cmd = {"k3s": f"sudo k3s crictl pull {imagen}", "microk8s": f"sudo microk8s ctr --namespace k8s.io images pull {nombre}"}[dist]
    return {ip: ssh(acc, ip, f"{cmd} >/dev/null && echo ok", 600) for ip in ips}


def reiniciar_kube_vip(dist, acc, ip):
    """Fuerza una nueva elección de líder de las dos VIP (cada una tiene su propio lease)."""
    k = KUBECTL[dist]
    return ssh(acc, ip, f"{k} -n kube-system rollout restart ds/kube-vip-ds "
                        f"&& {k} -n kube-system rollout status ds/kube-vip-ds --timeout=120s", 150)


def parametros_efectivos(dist, acc, ip):
    """Líneas de configuración de detección y tolerancia, tal como están en el nodo (no valores por defecto)."""
    k = KUBECTL[dist]
    patron = "node-monitor|grace|toleration|eviction|nodeStatus|node-status|default-not-ready|default-unreachable"
    if dist == "k3s":
        fuente = (f"sudo journalctl -u k3s --no-pager | grep -E 'Running kube-controller-manager|Running kube-apiserver' | tail -2 | tr ' ' '\\n' | grep -E '^--' ; "
                  f"sudo sh -c 'cat /etc/rancher/k3s/config.yaml /var/lib/rancher/k3s/agent/etc/kubelet.conf.d/*.conf 2>/dev/null'")
    else:
        fuente = "sudo cat /var/snap/microk8s/current/args/kube-controller-manager /var/snap/microk8s/current/args/kubelet /var/snap/microk8s/current/args/kube-apiserver 2>/dev/null"
    _, args = ssh(acc, ip, f"({fuente}) | grep -E '{patron}' | sort -u")
    _, tol = ssh(acc, ip, f"{k} get pod -l app=nginx-referencia -o jsonpath='{{.items[0].spec.tolerations}}'")
    return {"argumentos_explicitos": args.splitlines(), "tolerancias_pod": json.loads(tol) if tol else None}


def reloj(acc, ips):
    """chronyc tracking del host y de cada VM, antes de lanzar k6."""
    def campos(txt):
        return {k: v for k, v in re.findall(r"^(Reference ID|Stratum|System time|Last offset|Leap status)\s*:\s*(.+)$", txt, re.M)}
    r = subprocess.run(["chronyc", "tracking"], capture_output=True, text=True)
    return {"host": campos(r.stdout), "vms": {ip: campos(ssh(acc, ip, "chronyc tracking", 20)[1]) for ip in ips}}


def pod_nginx(dist, acc, ip):
    """(uid, IP del nodo) del pod de referencia."""
    rc, out = ssh(acc, ip, f"{KUBECTL[dist]} get pod -l app=nginx-referencia "
                  "-o jsonpath='{.items[0].metadata.uid} {.items[0].status.hostIP}'")
    if rc or len(out.split()) != 2:
        raise RuntimeError(f"no encontré el pod de referencia: {out}")
    return tuple(out.split())


def cpu_pod(acc, ip, uid):
    """cpu.stat del cgroup del pod (usage_usec, nr_periods, nr_throttled, throttled_usec) en su nodo."""
    cmd = (f"sudo find /sys/fs/cgroup -type f -name cpu.stat \\( -path '*pod{uid}/cpu.stat' -o "
           f"-path '*pod{uid.replace('-', '_')}.slice/cpu.stat' \\) | head -1 | xargs -r sudo cat")
    rc, out = ssh(acc, ip, cmd)
    d = dict((k, int(v)) for k, v in re.findall(r"^(usage_usec|nr_periods|nr_throttled|throttled_usec) (\d+)$", out, re.M))
    if rc or len(d) != 4:
        raise RuntimeError(f"no pude leer cpu.stat del pod {uid}: {out}")
    return d


def _http(url, https=False):
    t0 = time.time()
    try:
        c = urllib.request.urlopen(url, timeout=1, context=CTX if https else None).status
    except urllib.error.HTTPError as e:
        c = e.code
    except Exception as e:
        c = type(e).__name__
    return c, round((time.time() - t0) * 1e3)


def _mac(ip):
    o = subprocess.run(["ip", "neigh", "show", ip], capture_output=True, text=True).stdout
    m = re.search(r"lladdr ([0-9a-f:]{17})", o)
    return m.group(1) if m else None


class Observador:
    """Muestrea desde el host cada ~1 s la app (.150), la API (.100) y la MAC de cada VIP, y cada ~2 s
    el estado de los nodos y los leases de kube-vip y del controller-manager/scheduler vistos desde un nodo que no se falla."""

    def __init__(self, dist, acc, ip_sobreviviente, nombre_de_mac, pods=False):
        self.dist, self.acc, self.ip, self.nombre, self.pods = dist, acc, ip_sobreviviente, nombre_de_mac, pods
        self.muestras, self.estado = [], []
        self._fin = threading.Event()
        self._hilos = [threading.Thread(target=self._muestrear, daemon=True),
                       threading.Thread(target=self._estado, daemon=True)]

    def iniciar(self):
        for h in self._hilos:
            h.start()

    def detener(self):
        self._fin.set()
        for h in self._hilos:
            h.join(timeout=20)

    def _muestrear(self):
        puerto = PUERTO_API[self.dist]
        while not self._fin.is_set():
            t = time.time()
            app, app_ms = _http(f"http://{IP_VIP_SVC}:80/")
            cp, cp_ms = _http(f"https://{IP_VIP_CP}:{puerto}/livez", True)
            m_cp, m_svc = _mac(IP_VIP_CP), _mac(IP_VIP_SVC)
            self.muestras.append({"t": round(t, 3), "app": app, "app_ms": app_ms, "cp": cp, "cp_ms": cp_ms,
                                  "titular_cp": self.nombre.get(m_cp, m_cp), "titular_svc": self.nombre.get(m_svc, m_svc)})
            self._fin.wait(max(0, t + 1 - time.time()))

    def _estado(self):
        k = KUBECTL[self.dist]
        nodos = "{range .items[*]}{.metadata.name}={.status.conditions[?(@.type==\"Ready\")].status} {end}"
        leases = "{range .items[*]}{.metadata.name}={.spec.holderIdentity} {end}"
        cmd = f"{k} get nodes -o jsonpath='{nodos}'; echo; {k} -n kube-system get lease -o jsonpath='{leases}'"
        nl = 2
        if self.pods:  # E9.7: pods de la aplicación como nombre=nodo=Ready=borrándose
            pods = ("{range .items[*]}{.metadata.name}={.spec.nodeName}={.status.conditions[?(@.type==\"Ready\")].status}="
                    "{.metadata.deletionTimestamp} {end}")
            cmd += f"; echo; {k} get pod -l app=nginx-referencia -o jsonpath='{pods}'"
            nl = 3
        while not self._fin.is_set():
            t = time.time()
            rc, out = ssh(self.acc, self.ip, cmd, 10)
            lineas = out.split("\n") if rc == 0 else [""] * nl
            if len(lineas) == nl:
                e = {"t": round(t, 3),
                     "nodos": dict(p.split("=") for p in lineas[0].split() if "=" in p),
                     "leases": {n: h for n, h in (p.split("=", 1) for p in lineas[1].split() if "=" in p)
                                if n.startswith("plndr-") or n in ("kube-controller-manager", "kube-scheduler")}}
                if self.pods:
                    e["pods"] = _pods(lineas[2])
                self.estado.append(e)
            self._fin.wait(max(0, t + 2 - time.time()))

    def nodo_listo(self, nodo):
        return bool(self.estado) and self.estado[-1]["nodos"].get(nodo) == "True"


def _caidas(serie):
    """[(t_inicio, t_fin|None)] de los tramos consecutivos con ok=False."""
    out, ini = [], None
    for t, ok in serie:
        if not ok and ini is None:
            ini = t
        elif ok and ini is not None:
            out.append((ini, t))
            ini = None
    return out + ([(ini, None)] if ini is not None else [])


def _rel(x, t0):
    return None if x is None else round(x - t0, 1)


def _pods(linea):
    """{nombre: {nodo, ready, borrando}} desde «nombre=nodo=True=<deletionTimestamp>» (campos vacíos si faltan)."""
    out = {}
    for p in linea.split():
        c = (p.split("=") + [""] * 4)[:4]
        out[c[0]] = {"nodo": c[1] or None, "ready": c[2] == "True", "borrando": bool(c[3])}
    return out


def reprogramacion(an, nodo):
    """E9.7, pod en el nodo fallado: desalojo, pod nuevo (creado y Ready, en qué nodo) y caída de la aplicación,
    en s desde el fallo. Resolución de 2 s (kubectl) y 1 s (aplicación)."""
    lin = an.get("pods") or []
    previos = [x for x in lin if x["t_s"] <= 0]
    antes = previos[-1]["pods"] if previos else {}
    despues = [x for x in lin if x["t_s"] > 0]

    def primero(cond):
        return next(((x["t_s"], n, p) for x in despues for n, p in x["pods"].items() if cond(n, p)), (None, None, None))
    nuevo = lambda n, p: n not in antes
    t_des = primero(lambda n, p: n in antes and p["nodo"] == nodo and p["borrando"])[0]
    t_cre, _, p_cre = primero(nuevo)
    t_rdy, _, p_rdy = primero(lambda n, p: nuevo(n, p) and p["ready"])
    app = next((c for c in an.get("app_vip") or [] if c["hasta_s"] is None or c["hasta_s"] > 0), None)
    return {"pod_en_nodo_fallado": bool(antes) and all(p["nodo"] == nodo for p in antes.values()),
            "desalojo": t_des, "pod_nuevo_creado": t_cre, "pod_nuevo_ready": t_rdy,
            "nodo_pod_nuevo": (p_rdy or p_cre or {}).get("nodo"),
            "app_caida_desde": app["desde_s"] if app else None, "app_restablecida": app["hasta_s"] if app else None,
            "app_caida": None if not app or app["hasta_s"] is None else round(app["hasta_s"] - max(app["desde_s"], 0), 1)}


def k6_fallidas(ruta, t_fallo):
    """Solicitudes fallidas y descartadas por k6 antes y después del fallo (http_req_failed, dropped_iterations)."""
    r = {"fallidas_antes": 0, "fallidas_despues": 0, "total_antes": 0, "total_despues": 0, "descartadas_despues": 0,
         "ultima_fallida_s": None}
    with gzip.open(ruta, "rt") as fh:
        for linea in fh:
            if '"http_req_failed"' not in linea and '"dropped_iterations"' not in linea:
                continue
            p = json.loads(linea)
            if p.get("type") != "Point":
                continue
            t = datetime.datetime.fromisoformat(p["data"]["time"]).timestamp()
            v = p["data"]["value"]
            lado = "antes" if t < t_fallo else "despues"
            if p["metric"] == "dropped_iterations":
                if lado == "despues":
                    r["descartadas_despues"] += int(v)
            else:
                r["total_" + lado] += 1
                if v:
                    r["fallidas_" + lado] += 1
                    if lado == "despues":
                        r["ultima_fallida_s"] = round(t - t_fallo, 1)
    return r


def analizar(obs, t_antes, t_despues, nodo, ksm, ruta_k6):
    """Tiempos relativos al fallo (s). Resolución: 1 s (muestras del host), 2 s (estado vía kubectl) y 10 s (kube-state-metrics)."""
    t0 = (t_antes + t_despues) / 2
    m = [x for x in obs.muestras if x["t"] >= t0 - 30]
    ok_cp = [(x["t"], x["cp"] in (200, 401, 403)) for x in m]
    ok_app = [(x["t"], x["app"] == 200) for x in m]

    def titulares(clave):
        out, prev = [], None
        for x in m:
            if x[clave] != prev:
                out.append({"t_s": _rel(x["t"], t0), "titular": x[clave]})
                prev = x[clave]
        return out

    def caidas(serie):
        return [{"desde_s": _rel(a, t0), "hasta_s": _rel(b, t0)} for a, b in _caidas([s for s in serie if s[0] >= t0 - 5])]

    listo = [(e["t"], e["nodos"].get(nodo) == "True") for e in obs.estado]
    nr = _caidas([s for s in listo if s[0] >= t0])
    ksm_c = _caidas([s for s in ksm if s[0] >= t0])
    return {
        "t_fallo": round(t0, 3), "cota_t_fallo_s": round((t_despues - t_antes) / 2, 3),
        "api_vip": caidas(ok_cp), "app_vip": caidas(ok_app),
        "titular_vip_cp": titulares("titular_cp"), "titular_vip_svc": titulares("titular_svc"),
        "nodo_notready_kubectl": {"desde_s": _rel(nr[0][0], t0), "hasta_s": _rel(nr[0][1], t0)} if nr else None,
        "nodo_notready_ksm": {"desde_s": _rel(ksm_c[0][0], t0), "hasta_s": _rel(ksm_c[0][1], t0)} if ksm_c else None,
        "leases": [{"t_s": _rel(e["t"], t0), **e["leases"]} for i, e in enumerate(obs.estado)
                   if i == 0 or e["leases"] != obs.estado[i - 1]["leases"]],
        "k6": k6_fallidas(ruta_k6, t0) if ruta_k6 and os.path.exists(ruta_k6) else None,
        **({"pods": [{"t_s": _rel(e["t"], t0), "pods": e["pods"]} for i, e in enumerate(ventana)
                     if i == 0 or e["pods"] != ventana[i - 1]["pods"]]}
           if (ventana := [e for e in obs.estado if e["t"] >= t0 - 30 and "pods" in e]) else {}),
    }


def tiempos(an, nodo, t_restaura=None):
    """Tiempos (s desde el fallo) y líder del controller-manager previo, calculados solo con el bloque `analisis` y t_restaura."""
    def migracion(lista):
        c = [x["t_s"] for x in lista if x["t_s"] > 0]
        return c[0] if c else None
    nr, api = an.get("nodo_notready_kubectl") or {}, an.get("api_vip") or []
    previos = [e["kube-controller-manager"] for e in an.get("leases", []) if e["t_s"] < 0 and e.get("kube-controller-manager")]
    lider = previos[-1].split("_")[0] if previos else None
    t_rest = None if t_restaura is None else round(t_restaura - an["t_fallo"], 1)
    return {"lider_controller_manager_previo": lider, "nodo_fallado_lideraba": None if lider is None else lider == nodo,
            "notready": nr.get("desde_s"), "migracion_vip_plano_control": migracion(an.get("titular_vip_cp", [])),
            "migracion_vip_servicio": migracion(an.get("titular_vip_svc", [])),
            "api_caida_desde": api[0]["desde_s"] if api else None, "api_restablecida": api[0]["hasta_s"] if api else None,
            "restauracion": t_rest, "ready_tras_restauracion": None if nr.get("hasta_s") is None or t_rest is None else round(nr["hasta_s"] - t_rest, 1),
            "fallidas_k6": (an.get("k6") or {}).get("fallidas_despues")}


def autotest():
    an = {"t_fallo": 100.0, "api_vip": [{"desde_s": 1.0, "hasta_s": 19.0}],
          "titular_vip_cp": [{"t_s": -29.0, "titular": "n1"}, {"t_s": 18.0, "titular": "n2"}],
          "titular_vip_svc": [{"t_s": -29.0, "titular": "n1"}], "nodo_notready_kubectl": {"desde_s": 70.0, "hasta_s": 135.0},
          "leases": [{"t_s": -60.0, "kube-controller-manager": "n1_abc"}, {"t_s": 15.0, "kube-controller-manager": "n3_def"}],
          "k6": {"fallidas_despues": 0}}
    t = tiempos(an, "n1", 220.0)
    assert t["lider_controller_manager_previo"] == "n1" and t["nodo_fallado_lideraba"] is True
    assert t["migracion_vip_plano_control"] == 18.0 and t["migracion_vip_servicio"] is None
    assert t["restauracion"] == 120.0 and t["ready_tras_restauracion"] == 15.0 and t["api_restablecida"] == 19.0
    pods = lambda **kw: {n: dict(zip(("nodo", "ready", "borrando"), v)) for n, v in kw.items()}
    an = {"pods": [{"t_s": -30.0, "pods": pods(a=("n1", True, False))}, {"t_s": 80.0, "pods": pods(a=("n1", False, False))},
                   {"t_s": 380.0, "pods": pods(a=("n1", False, True), b=(None, False, False))},
                   {"t_s": 382.0, "pods": pods(a=("n1", False, True), b=("n2", False, False))},
                   {"t_s": 390.0, "pods": pods(a=("n1", False, True), b=("n2", True, False))}],
          "app_vip": [{"desde_s": -20.0, "hasta_s": -19.0}, {"desde_s": 0.4, "hasta_s": 391.0}]}
    r = reprogramacion(an, "n1")
    assert r == {"pod_en_nodo_fallado": True, "desalojo": 380.0, "pod_nuevo_creado": 380.0, "pod_nuevo_ready": 390.0,
                 "nodo_pod_nuevo": "n2", "app_caida_desde": 0.4, "app_restablecida": 391.0, "app_caida": 390.6}, r
    assert _pods("a=n1=True= b===") == {"a": {"nodo": "n1", "ready": True, "borrando": False},
                                        "b": {"nodo": None, "ready": False, "borrando": False}}
    print("autotest ok")


if __name__ == "__main__":
    autotest()
