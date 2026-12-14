#!/usr/bin/env python3
"""Genera carga REAL de CPU en todos los núcleos para provocar la alerta (CPU > 85 % x 3 mediciones).

    python tools/stress_cpu.py            # 40 segundos
    python tools/stress_cpu.py 90         # 90 segundos

Ejecútalo en el mismo equipo donde corre el agente. Con el agente enviando cada 5 s,
la alerta aparece tras ~15 s de carga sostenida. Ctrl+C para detenerlo antes.
"""
import multiprocessing
import sys
import time


def burn(stop_at):
    while time.time() < stop_at:
        sum(i * i for i in range(10000))


if __name__ == "__main__":
    seconds = float(sys.argv[1]) if len(sys.argv) > 1 else 40
    n = multiprocessing.cpu_count()
    print(f"Cargando {n} núcleos durante {seconds:g} s... (Ctrl+C para parar)")
    stop_at = time.time() + seconds
    procs = [multiprocessing.Process(target=burn, args=(stop_at,)) for _ in range(n)]
    try:
        for p in procs:
            p.start()
        for p in procs:
            p.join()
    except KeyboardInterrupt:
        for p in procs:
            p.terminate()
    print("Carga terminada.")
