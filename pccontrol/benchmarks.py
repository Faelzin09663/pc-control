from __future__ import annotations

import math
import multiprocessing as mp
import os
from pathlib import Path
import queue
import tempfile
import time
import urllib.request

import numpy as np
import psutil


class BenchmarkCancelled(Exception):
    pass


def _cpu_loop(duration, stop, results):
    start = time.perf_counter()
    count = 0
    accumulator = 0.0
    while time.perf_counter()-start < duration and not stop.is_set():
        for i in range(1, 4001):
            accumulator += math.sqrt(i) * math.sin(i)
        count += 4000
    results.put((count, time.perf_counter()-start, accumulator))


def run_benchmark(kind: str, duration: int, cancelled, progress, folder: str | None = None, workers=1) -> dict:
    duration = max(3, min(60, int(duration)))
    started = time.perf_counter()

    def check(percent):
        if cancelled.is_set():
            raise BenchmarkCancelled()
        progress(min(100, max(0, int(percent))))

    if kind == "CPU":
        context = mp.get_context("spawn")
        stop = context.Event()
        results = context.Queue()
        jobs = [context.Process(target=_cpu_loop, args=(duration, stop, results), daemon=True)
                for _ in range(max(1, min(int(workers), psutil.cpu_count() or 1, 16)))]
        try:
            for job in jobs:
                job.start()
            while any(job.is_alive() for job in jobs):
                check((time.perf_counter()-started)/duration*100)
                if time.perf_counter()-started > duration+20:
                    raise TimeoutError("O teste de CPU excedeu o limite de execução")
                cancelled.wait(.1)
            rows = []
            for _ in jobs:
                try:
                    rows.append(results.get(timeout=2))
                except queue.Empty:
                    raise RuntimeError("Um worker de CPU terminou sem resultado")
            score = sum(r[0]/r[1] for r in rows)
            return {"score": score, "unit": "operações/s", "workers": len(jobs), "duration": time.perf_counter()-started,
                    "note": "Microbenchmark Python de aritmética de ponto flutuante. Compare apenas mesma versão, número de workers e condições de energia."}
        finally:
            stop.set()
            for job in jobs:
                if job.pid:
                    job.join(2)
                    if job.is_alive():
                        job.terminate()
                        job.join(2)
            results.close()
    if kind == "Memória":
        size = min(64*1024**2, psutil.virtual_memory().available//16)
        if size < 4*1024**2:
            raise RuntimeError("Memória disponível insuficiente para um teste seguro")
        a = np.ones(size, dtype=np.uint8)
        b = np.empty_like(a)
        copied = 0
        while time.perf_counter()-started < duration:
            check((time.perf_counter()-started)/duration*100)
            np.copyto(b, a)
            copied += size
        elapsed = time.perf_counter()-started
        return {"score": copied/elapsed/1024**3, "unit": "GiB/s", "duration": elapsed,
                "buffer_mib": size/1024**2, "note": "Vazão efetiva de cópia NumPy; caches da CPU influenciam. Dois buffers limitados a 128 MiB no total."}
    if kind == "Disco":
        if not folder or not Path(folder).is_dir():
            raise ValueError("Selecione uma pasta existente para o arquivo temporário")
        if psutil.disk_usage(folder).free < 256*1024**2:
            raise RuntimeError("É necessário pelo menos 256 MiB livres")
        write_bytes = read_bytes = 0
        block = os.urandom(4*1024**2)
        write_start = time.perf_counter()
        with tempfile.TemporaryDirectory(prefix="pccontrol_bench_", dir=folder) as temp:
            target = Path(temp) / "benchmark.bin"
            # One new 64 MiB file; bounded writes, no raw device access.
            with target.open("wb", buffering=0) as f:
                for _ in range(16):
                    check(10)
                    write_bytes += f.write(block)
                os.fsync(f.fileno())
            while time.perf_counter()-write_start < duration/2 and write_bytes < 512*1024**2:
                with target.open("r+b", buffering=0) as f:
                    for _ in range(16):
                        check((time.perf_counter()-started)/duration*100)
                        write_bytes += f.write(block)
                    os.fsync(f.fileno())
            write_time = time.perf_counter()-write_start
            read_start = time.perf_counter()
            while time.perf_counter()-read_start < duration/2 and read_bytes < 2*1024**3:
                with target.open("rb", buffering=0) as f:
                    while chunk := f.read(4*1024**2):
                        check((time.perf_counter()-started)/duration*100)
                        read_bytes += len(chunk)
            read_time = time.perf_counter()-read_start
        return {"score": write_bytes/write_time/1024**2, "unit": "MiB/s escrita", "read_mib_s": read_bytes/read_time/1024**2,
                "written_mib": write_bytes/1024**2, "read_mib": read_bytes/1024**2,
                "duration": time.perf_counter()-started, "folder": folder,
                "note": "Arquivo temporário removido. Escrita com fsync, limitada a 512 MiB. A leitura inclui cache do sistema e não representa velocidade bruta do dispositivo."}
    if kind == "Rede":
        url = "https://speed.cloudflare.com/__down?bytes=5000000"
        req = urllib.request.Request(url, headers={"User-Agent": "PC-CONTROL/1.0"})
        received = 0
        transfer_start = time.perf_counter()
        with urllib.request.urlopen(req, timeout=min(duration, 15)) as response:
            while received < 5_000_000:
                check(received/5_000_000*100)
                if time.perf_counter()-transfer_start >= duration:
                    break
                chunk = response.read(min(65536, 5_000_000-received))
                if not chunk:
                    break
                received += len(chunk)
        elapsed = time.perf_counter()-transfer_start
        if not received:
            raise RuntimeError("O destino não enviou dados no intervalo")
        return {"score": received*8/elapsed/1_000_000, "unit": "Mbps", "bytes": received,
                "duration": elapsed, "endpoint": url,
                "note": "Download HTTPS de até 5 MB da Cloudflare, incluindo conexão/TLS. Amostra curta, sem teste de upload; não certifica a velocidade contratada."}
    raise ValueError("Teste desconhecido")
