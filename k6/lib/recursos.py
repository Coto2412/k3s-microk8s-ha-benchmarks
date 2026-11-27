"""RTT con ping, memoria y swap del host, RSS de QEMU, cgroups del plano de control y red virtual (informe 3).

Todo se lee fuera de la fase estable y de la ventana de RAPL; un error queda en el JSON y no detiene la corrida.
"""
import glob, re, statistics, struct, subprocess, sys, time
import threading
import xml.etree.ElementTree as ET

from k6.lib import fallo

VIRSH = ["virsh", "-c", "qemu:///system"]
UNIDADES_CP = {
    "k3s": ["k3s.service"],
    "microk8s": ["snap.microk8s.daemon-kubelite.service", "snap.microk8s.daemon-k8s-dqlite.service",
                 "snap.microk8s.daemon-containerd.service"],
}
SCRIPT_CGROUP = ('for u in {unidades}; do d=/sys/fs/cgroup/system.slice/$u; '
                 'echo "$u $(awk \'/^usage_usec/{{print $2}}\' $d/cpu.stat 2>/dev/null) $(cat $d/memory.current 2>/dev/null)"; done')


def parsear_ping(txt):
    """Resumen de `ping -q`: enviados, recibidos, pérdida (%) y min/media/máx/mdev en ms (None si todo se perdió)."""
    m = re.search(r"(\d+) packets transmitted, (\d+) (?:packets )?received.*?([\d.]+)% packet loss", txt, re.S)
    if not m:
        return {"error": txt.strip()[-200:] or "sin salida"}
    r = {"enviados": int(m[1]), "recibidos": int(m[2]), "perdida_pct": float(m[3])}
    t = re.search(r"= ([\d.]+)/([\d.]+)/([\d.]+)/([\d.]+) ms", txt)
    r.update(dict(zip(("min_ms", "media_ms", "max_ms", "mdev_ms"), map(float, t.groups()))) if t else {})
    return r


def _ping_cmd(destino, n, intervalo):
    return ["ping", "-c", str(n), "-i", str(intervalo), "-q", destino]


def ping_local(destino, n=20, intervalo=0.2):
    try:
        r = subprocess.run(_ping_cmd(destino, n, intervalo), capture_output=True, text=True, timeout=n * intervalo + 30)
    except subprocess.TimeoutExpired:
        return {"error": "ping excedió el tiempo"}
    return parsear_ping(r.stdout + r.stderr)


def ping_remoto(acc, origen, destino, n=20, intervalo=0.2):
    rc, out = fallo.ssh(acc, origen, " ".join(_ping_cmd(destino, n, intervalo)), int(n * intervalo + 30))
    return parsear_ping(out) if out else {"error": f"ssh rc={rc}"}


def medir_rtt(acc, ips_nodos, vip_cp, vip_svc, n=20, intervalo=0.2):
    """Desde el host a las dos VIP y a cada nodo, y entre nodos por SSH; todo en serie para no cargar la red virtual."""
    r = {"muestras": n, "intervalo_s": intervalo, "t_inicio": round(time.time(), 3), "host": {}, "entre_nodos": {}}
    for nombre, ip in [("vip_servicio", vip_svc), ("vip_plano_control", vip_cp)] + [(f"nodo_{ip}", ip) for ip in ips_nodos]:
        r["host"][nombre] = ping_local(ip, n, intervalo)
    for o in ips_nodos:
        for d in ips_nodos:
            if o != d:
                r["entre_nodos"][f"{o}->{d}"] = ping_remoto(acc, o, d, n, intervalo)
    r["t_fin"] = round(time.time(), 3)
    return r


def _meminfo():
    return {k: int(v) for k, v in re.findall(r"^(\w+):\s+(\d+) kB", open("/proc/meminfo").read(), re.M)}


def _vmstat():
    return {k: int(v) for k, v in re.findall(r"^(pswpin|pswpout) (\d+)$", open("/proc/vmstat").read(), re.M)}


def rss_qemu():
    """VmRSS (y su desglose) en kB de cada proceso qemu, con el nombre del dominio de libvirt."""
    out = []
    for ruta in glob.glob("/proc/[0-9]*/comm"):
        try:
            if open(ruta).read().strip() != "qemu-system-x86":
                continue
            pid = ruta.split("/")[2]
            cmd = open(f"/proc/{pid}/cmdline").read().split("\0")
            nombre = next((re.match(r"guest=([^,]+)", cmd[i + 1])[1] for i, x in enumerate(cmd[:-1]) if x == "-name"), None)
            st = dict(re.findall(r"^(VmRSS|RssAnon|RssFile|RssShmem):\s+(\d+) kB", open(f"/proc/{pid}/status").read(), re.M))
            out.append({"dominio": nombre, "pid": int(pid), **{k: int(v) for k, v in st.items()}})
        except (OSError, TypeError):
            continue
    return sorted(out, key=lambda x: x["dominio"] or "")


def foto_host():
    """Memoria, swap (nivel y contadores acumulados) y RSS de QEMU del host, sin tocar la red ni las VM."""
    try:
        m = _meminfo()
        return {"t": round(time.time(), 3), "memavailable_kb": m["MemAvailable"], "memtotal_kb": m["MemTotal"],
                "swaptotal_kb": m["SwapTotal"], "swapfree_kb": m["SwapFree"], **_vmstat(), "qemu": rss_qemu()}
    except (OSError, KeyError) as e:
        return {"error": str(e)}


def resumen_host(ini, fin, memavailable_min_mb=None):
    """Actividad de swap entre dos fotos (páginas; el tamaño de página no se lee aquí) y mínimo de MemAvailable."""
    if "error" in ini or "error" in fin:
        return {"error": "foto incompleta"}
    return {"pswpin_paginas": fin["pswpin"] - ini["pswpin"], "pswpout_paginas": fin["pswpout"] - ini["pswpout"],
            "swap_usado_kb_inicio": ini["swaptotal_kb"] - ini["swapfree_kb"],
            "swap_usado_kb_fin": fin["swaptotal_kb"] - fin["swapfree_kb"],
            "memavailable_min_mb_prometheus": memavailable_min_mb}


MEM_ABORTO_MB = 512  # umbral mío: bajo esto el orquestador termina la corrida (estado abortada_memoria)


def _temp_c():
    for hw in glob.glob("/sys/class/hwmon/hwmon*"):
        try:
            if open(hw + "/name").read().strip() == "k10temp":
                return int(open(hw + "/temp1_input").read()) / 1000
        except (OSError, ValueError):
            pass
    return None


def _frec_mhz():
    f = []
    for ruta in glob.glob("/sys/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_cur_freq"):
        try:
            f.append(int(open(ruta).read()))
        except (OSError, ValueError):
            pass
    return round(sum(f) / len(f) / 1000, 1) if f else None


GPU = (glob.glob("/sys/class/drm/card*/device/pp_dpm_fclk") or [""])[0].rsplit("/", 1)[0]  # iGPU AMD: relojes del SoC


def _nivel_mhz(nombre):
    """Nivel DPM activo (la línea marcada con *) de pp_dpm_<nombre>; None si no existe."""
    try:
        return next(int(l.split()[1].lower().rstrip("mhz")) for l in open(f"{GPU}/pp_dpm_{nombre}") if l.rstrip().endswith("*"))
    except (OSError, StopIteration, ValueError, IndexError):
        return None


def _ppt_w():
    try:
        return round(int(open(glob.glob(f"{GPU}/hwmon/hwmon*/power1_input")[0]).read()) / 1e6, 3)
    except (OSError, IndexError, ValueError):
        return None


def potencias_smu(datos):
    """gpu_metrics v2.x (APU): potencia de CPU, SoC y por núcleo en W, según el SMU. 0xFFFF = no informado."""
    if len(datos) < 64 or datos[2] != 2:
        return {}
    v = [None if x == 0xFFFF else round(x / 1000, 3) for x in struct.unpack_from("<12H", datos, 40)]
    return {"cpu_w": v[1], "soc_w": v[2], "nucleos_w": v[4:]}


def _smu():
    try:
        return potencias_smu(open(f"{GPU}/gpu_metrics", "rb").read())
    except OSError:
        return {}


def muestra_host():
    """Una muestra local y barata: solo /proc y /sys, sin SSH."""
    m, v = _meminfo(), _vmstat()
    return {"t": round(time.time(), 3), "memavailable_mb": m["MemAvailable"] // 1024, "swapfree_mb": m["SwapFree"] // 1024,
            "pswpin": v.get("pswpin"), "pswpout": v.get("pswpout"), "temperatura_C": _temp_c(), "frecuencia_mhz": _frec_mhz(),
            "fclk_mhz": _nivel_mhz("fclk"), "socclk_mhz": _nivel_mhz("socclk"), "ppt_w": _ppt_w(), **_smu()}


class Muestreador(threading.Thread):
    """Muestrea el host cada `periodo` s durante toda la corrida. Si MemAvailable baja de `aborto_mb`, llama una vez a `al_abortar`."""

    def __init__(self, periodo=2.0, aborto_mb=MEM_ABORTO_MB, al_abortar=None):
        super().__init__(daemon=True)
        self.periodo, self.aborto_mb, self.al_abortar = periodo, aborto_mb, al_abortar
        self.muestras, self.errores, self.t_aborto = [], 0, None
        self._fin = threading.Event()

    def run(self):
        while not self._fin.is_set():
            try:
                s = muestra_host()
                self.muestras.append(s)
                if self.t_aborto is None and s["memavailable_mb"] < self.aborto_mb:
                    self.t_aborto = s["t"]
                    if self.al_abortar:
                        self.al_abortar()
            except (OSError, KeyError):
                self.errores += 1
            self._fin.wait(self.periodo)

    def detener(self):
        self._fin.set()
        self.join(timeout=10)


def resumen_muestreo(muestras, t0, t1, umbral_mb):
    """Corrida completa: mínimo de MemAvailable y si bajó del umbral. Fase estable [t0, t1]: mínimo de MemAvailable,
    páginas de swap movidas, temperatura media y máxima, y frecuencia media."""
    def med(xs):
        xs = [x for x in xs if x is not None]
        return round(sum(xs) / len(xs), 2) if xs else None
    if not muestras:
        return {"error": "sin muestras"}
    est = [s for s in muestras if t0 is not None and t1 is not None and t0 <= s["t"] <= t1]
    minimo = min(s["memavailable_mb"] for s in muestras)
    r = {"muestras": len(muestras), "memavailable_min_mb": minimo, "memoria_bajo_umbral": minimo < umbral_mb, "umbral_mb": umbral_mb,
         "fase_estable": None}
    if est:
        r["fase_estable"] = {
            "muestras": len(est), "memavailable_min_mb": min(s["memavailable_mb"] for s in est),
            "pswpin_paginas": est[-1]["pswpin"] - est[0]["pswpin"], "pswpout_paginas": est[-1]["pswpout"] - est[0]["pswpout"],
            "temperatura_media_C": med(s["temperatura_C"] for s in est),
            "temperatura_max_C": max((s["temperatura_C"] for s in est if s["temperatura_C"] is not None), default=None),
            "frecuencia_media_mhz": med(s["frecuencia_mhz"] for s in est)}
        for k in ("fclk_mhz", "socclk_mhz"):  # fracción de muestras en cada nivel (exploratorio, desfase)
            xs = [s.get(k) for s in est if s.get(k) is not None]
            if xs:
                r["fase_estable"][k] = {str(x): round(xs.count(x) / len(xs), 3) for x in sorted(set(xs))}
        if any(s.get("ppt_w") is not None for s in est):
            r["fase_estable"]["ppt_media_w"] = med(s.get("ppt_w") for s in est)
        for k in ("cpu_w", "soc_w"):  # desglose del SMU (exploratorio, desfase)
            if any(s.get(k) is not None for s in est):
                r["fase_estable"][k.replace("_w", "_media_w")] = round(statistics.mean(s[k] for s in est if s.get(k) is not None), 3)
        nuc = [s["nucleos_w"] for s in est if s.get("nucleos_w")]
        if nuc:
            r["fase_estable"]["nucleos_media_w"] = [round(statistics.mean(x[i] for x in nuc if x[i] is not None), 3)
                                                    if any(x[i] is not None for x in nuc) else None for i in range(len(nuc[0]))]
    return r


def parsear_cgroup(txt):
    """'unidad usage_usec memory_current' por línea; None si el cgroup no existe."""
    d = {}
    for linea in txt.splitlines():
        p = linea.split()
        d[p[0]] = {"usage_usec": int(p[1]), "memory_current": int(p[2])} if len(p) == 3 and p[1].isdigit() and p[2].isdigit() else None
    return d


def leer_cgroup_cp(dist, acc, ips):
    """Una lectura de cpu.stat y memory.current de las unidades del plano de control en cada nodo, en paralelo."""
    res, t0 = {}, time.time()
    cmd = SCRIPT_CGROUP.format(unidades=" ".join(UNIDADES_CP[dist]))

    def uno(ip):
        rc, out = fallo.ssh(acc, ip, cmd, 20)
        res[ip] = parsear_cgroup(out) if rc == 0 else {"error": f"ssh rc={rc}"}

    hilos = [threading.Thread(target=uno, args=(ip,)) for ip in ips]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    return {"t_inicio": round(t0, 3), "t_fin": round(time.time(), 3), "nodos": res}


def red_virtual():
    """Tipo y modelo de la NIC de cada dominio activo y modo de la red de libvirt (NAT o bridge) que usa."""
    def virsh(*a):
        return subprocess.run([*VIRSH, *a], capture_output=True, text=True, timeout=20).stdout
    try:
        dominios, redes = {}, {}
        for dom in virsh("list", "--name").split():
            filas = [l.split() for l in virsh("domiflist", dom).splitlines()[2:] if l.split()]
            dominios[dom] = [{"interfaz": f[0], "tipo": f[1], "red": f[2], "modelo": f[3], "mac": f[4]} for f in filas if len(f) >= 5]
            for f in dominios[dom]:
                if f["red"] not in redes:
                    x = ET.fromstring(virsh("net-dumpxml", f["red"]))
                    fw, br, ip = x.find("forward"), x.find("bridge"), x.find("ip")
                    redes[f["red"]] = {"forward": fw.get("mode") if fw is not None else None,
                                       "bridge": br.get("name") if br is not None else None,
                                       "ip": ip.get("address") if ip is not None else None,
                                       "mascara": ip.get("netmask") if ip is not None else None}
        return {"dominios": dominios, "redes": redes}
    except (OSError, subprocess.SubprocessError, ET.ParseError, IndexError) as e:
        return {"error": str(e)}


def autotest():
    t = parsear_ping("--- x ping statistics ---\n20 packets transmitted, 19 received, 5% packet loss, time 3800ms\n"
                     "rtt min/avg/max/mdev = 0.210/0.350/1.200/0.100 ms\n")
    assert t == {"enviados": 20, "recibidos": 19, "perdida_pct": 5.0, "min_ms": 0.21, "media_ms": 0.35, "max_ms": 1.2, "mdev_ms": 0.1}, t
    assert parsear_ping("20 packets transmitted, 0 received, 100% packet loss, time 1ms")["perdida_pct"] == 100.0
    assert "error" in parsear_ping("ping: connect: Network is unreachable")
    assert parsear_cgroup("k3s.service 5000 7000\nx.service  \n") == {"k3s.service": {"usage_usec": 5000, "memory_current": 7000}, "x.service": None}
    r = resumen_host({"pswpin": 1, "pswpout": 5, "swaptotal_kb": 10, "swapfree_kb": 10},
                     {"pswpin": 4, "pswpout": 5, "swaptotal_kb": 10, "swapfree_kb": 7})
    assert r["pswpin_paginas"] == 3 and r["swap_usado_kb_fin"] == 3
    ms = [{"t": 0, "memavailable_mb": 2000, "pswpin": 5, "pswpout": 1, "temperatura_C": 50, "frecuencia_mhz": 1800},
          {"t": 10, "memavailable_mb": 900, "pswpin": 8, "pswpout": 1, "temperatura_C": 52, "frecuencia_mhz": 1900},
          {"t": 20, "memavailable_mb": 1500, "pswpin": 9, "pswpout": 4, "temperatura_C": None, "frecuencia_mhz": None}]
    r = resumen_muestreo(ms, 10, 20, 1024)
    r2 = resumen_muestreo([dict(x, fclk_mhz=f) for x, f in zip(ms, (400, 800, 1200))], 0, 20, 1024)["fase_estable"]
    assert r2["fclk_mhz"] == {"400": 0.333, "800": 0.333, "1200": 0.333}, r2
    assert r["memoria_bajo_umbral"] and r["memavailable_min_mb"] == 900, r
    assert r["fase_estable"] == {"muestras": 2, "memavailable_min_mb": 900, "pswpin_paginas": 1, "pswpout_paginas": 3,
                                 "temperatura_media_C": 52, "temperatura_max_C": 52, "frecuencia_media_mhz": 1900}, r
    smu = potencias_smu(struct.pack("<HBB28xQ12H", 128, 2, 2, 0, 5, 2093, 1082, 0xFFFF, 32, 2, 60, 2, 2, 777, 2, 62) + bytes(64))
    assert smu == {"cpu_w": 2.093, "soc_w": 1.082, "nucleos_w": [0.032, 0.002, 0.06, 0.002, 0.002, 0.777, 0.002, 0.062]}, smu
    assert potencias_smu(bytes(64)) == {}
    r3 = resumen_muestreo([dict(x, cpu_w=c, soc_w=1.0, nucleos_w=[c, None]) for x, c in zip(ms, (1.0, 2.0, 4.0))], 10, 20, 1024)
    assert r3["fase_estable"]["cpu_media_w"] == 3.0 and r3["fase_estable"]["nucleos_media_w"] == [3.0, None], r3
    avisos = []
    mu = Muestreador(0.2, aborto_mb=10**9, al_abortar=lambda: avisos.append(1))
    mu.start()
    time.sleep(0.7)
    mu.detener()
    assert avisos == [1] and mu.t_aborto and len(mu.muestras) >= 3, (avisos, len(mu.muestras))
    f = foto_host()
    assert "error" not in f and f["memavailable_kb"] > 0, f
    p = ping_local("127.0.0.1", 3, 0.2)
    assert p["recibidos"] == 3 and p["perdida_pct"] == 0, p
    print("autotest ok; qemu visibles:", [x["dominio"] for x in f["qemu"]], "; red_virtual:", sorted(red_virtual()))


if __name__ == "__main__":
    autotest() if "--autotest" in sys.argv else print(__doc__)
