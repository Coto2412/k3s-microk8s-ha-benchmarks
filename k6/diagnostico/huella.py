"""Huella del host para el diagnóstico del desfase: estados de energía de CPU, SoC, dispositivos y servicios.
Solo lectura y sin root. `comparar` revisa solo lo configurable (lo que una intervención puede dejar cambiado).

  python3 -m k6.diagnostico.huella guardar <archivo.json>
  python3 -m k6.diagnostico.huella comparar <archivo.json>   # código 1 si algo configurable cambió
  sudo python3 -m k6.diagnostico.huella probar                # aplica y restaura aspm, pcipm y wifi (prueba de escritura)
  python3 -m k6.diagnostico.huella --autotest
"""
import glob, json, os, subprocess, sys

from k6.lib import recursos

WIFI = "wlp3s0"
CONFIGURABLES = ("aspm", "pci_control", "usb_control", "wifi_power_save", "epp", "max_khz", "min_khz", "gobernador",
                 "perfil_plataforma", "boost", "dpm_forzado", "thp", "cstates_desactivados")


def _rd(ruta):
    try:
        return open(ruta).read().strip()
    except OSError:
        return None


def _por_ruta(patron, archivo, clave=lambda r: os.path.basename(r)):
    return {clave(r): _rd(os.path.join(r, archivo)) for r in sorted(glob.glob(patron)) if os.path.exists(os.path.join(r, archivo))}


def _cpus(archivo):
    return _por_ruta("/sys/devices/system/cpu/cpu[0-9]*", f"cpufreq/{archivo}")


def _activo(texto):
    """'[madvise]' o la línea con '*' de pp_dpm_*."""
    if texto is None:
        return None
    if "[" in texto:
        return texto.split("[")[1].split("]")[0]
    return next((l.split()[1] for l in texto.splitlines() if l.rstrip().endswith("*")), None)


def wifi_power_save():
    r = subprocess.run(["iw", "dev", WIFI, "get", "power_save"], capture_output=True, text=True)
    return r.stdout.split(":")[-1].strip() if r.returncode == 0 else None


def huella():
    g = recursos.GPU
    usb = "/sys/bus/usb/devices/[0-9]*-[0-9]*"  # dispositivos, no interfaces (estas llevan ':')
    meminfo = dict(l.split(":", 1) for l in open("/proc/meminfo"))
    unidades = subprocess.run(["systemctl", "list-units", "--type=service", "--state=running", "--no-legend", "--plain"],
                              capture_output=True, text=True).stdout.split("\n")
    return {
        "epp": _cpus("energy_performance_preference"), "max_khz": _cpus("scaling_max_freq"), "min_khz": _cpus("scaling_min_freq"),
        "gobernador": _cpus("scaling_governor"), "prefcore": _cpus("amd_pstate_prefcore_ranking"),
        "amd_pstate": _rd("/sys/devices/system/cpu/amd_pstate/status"),
        "perfil_plataforma": _rd("/sys/firmware/acpi/platform_profile"), "boost": _rd("/sys/devices/system/cpu/cpufreq/boost"),
        "cstates_desactivados": sorted(os.path.relpath(f, "/sys/devices/system/cpu") for f in
                                       glob.glob("/sys/devices/system/cpu/cpu[0-9]*/cpuidle/state*/disable") if _rd(f) == "1"),
        "aspm": _activo(_rd("/sys/module/pcie_aspm/parameters/policy")),
        "pci_control": _por_ruta("/sys/bus/pci/devices/*", "power/control"),
        "pci_estado": _por_ruta("/sys/bus/pci/devices/*", "power/runtime_status"),
        "usb_control": {k: v for k, v in _por_ruta(usb, "power/control").items() if ":" not in k},
        "usb_estado": {k: v for k, v in _por_ruta(usb, "power/runtime_status").items() if ":" not in k},
        "wifi_power_save": wifi_power_save(), "rfkill": _por_ruta("/sys/class/rfkill/*", "state", lambda r: _rd(r + "/name")),
        "pantalla": {"dpms": _por_ruta("/sys/class/drm/card*-*", "dpms"), "brillo": _por_ruta("/sys/class/backlight/*", "actual_brightness"),
                     "bl_power": _por_ruta("/sys/class/backlight/*", "bl_power")},
        "dpm": {k: _activo(_rd(f"{g}/pp_dpm_{k}")) for k in ("sclk", "mclk", "fclk", "socclk", "dcefclk")},
        "dpm_forzado": _rd(f"{g}/power_dpm_force_performance_level"),
        "gpu_ocupada_pct": _rd(f"{g}/gpu_busy_percent"), "vcn_ocupada_pct": _rd(f"{g}/vcn_busy_percent"),
        "thp": {"enabled": _activo(_rd("/sys/kernel/mm/transparent_hugepage/enabled")),
                "defrag": _activo(_rd("/sys/kernel/mm/transparent_hugepage/defrag"))},
        "anon_huge_kb": int(meminfo.get("AnonHugePages", "0 kB").split()[0]),
        "unidades": sorted(l.split()[0] for l in unidades if l.strip()),
    }


def diferencias(a, b, claves=None):
    """{clave: (a, b)} de las claves que cambiaron; en los diccionarios, solo las subclaves distintas."""
    out = {}
    for k in claves or sorted(set(a) | set(b)):
        x, y = a.get(k), b.get(k)
        if isinstance(x, dict) and isinstance(y, dict):
            d = {s: (x.get(s), y.get(s)) for s in sorted(set(x) | set(y)) if x.get(s) != y.get(s)}
            if d:
                out[k] = d
        elif x != y:
            out[k] = (x, y)
    return out


def autotest():
    h = huella()
    assert h["epp"] and h["pci_control"] and h["unidades"], h
    assert not diferencias(h, json.loads(json.dumps(h)), CONFIGURABLES)
    h2 = json.loads(json.dumps(h))
    h2["aspm"], h2["pci_control"][next(iter(h2["pci_control"]))] = "x", "y"
    d = diferencias(h, h2, CONFIGURABLES)
    assert set(d) == {"aspm", "pci_control"} and len(d["pci_control"]) == 1, d
    assert _activo("always [madvise] never") == "madvise" and _activo("0: 400Mhz\n1: 1200Mhz *\n") == "1200Mhz"
    print("autotest ok;", {k: h[k] for k in ("aspm", "wifi_power_save", "dpm", "perfil_plataforma", "anon_huge_kb")})


def main():
    if "--autotest" in sys.argv:
        return autotest()
    if sys.argv[1:] == ["probar"]:
        from k6.diagnostico.diagnostico_desfase import factor  # diferido: diagnostico_desfase importa este módulo
        mal = 0
        for n in ("aspm", "pcipm", "wifi"):
            try:
                _, aplicar, restaurar, _ = factor(n)
                aplicar()
                restaurar()
                print(n, "ok")
            except Exception as e:
                mal = 1
                print(n, "ERROR:", str(e)[:200])
        return mal
    if len(sys.argv) != 3 or sys.argv[1] not in ("guardar", "comparar"):
        sys.exit(__doc__)
    if sys.argv[1] == "guardar":
        json.dump(huella(), open(sys.argv[2], "w"), indent=1)
        return print("huella guardada en", sys.argv[2])
    d = diferencias(json.load(open(sys.argv[2])), huella(), CONFIGURABLES)
    print(json.dumps(d, indent=1, ensure_ascii=False) if d else "sin diferencias en lo configurable")
    return 1 if d else 0


if __name__ == "__main__":
    sys.exit(main() or 0)
