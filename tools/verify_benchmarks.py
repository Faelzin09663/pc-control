"""Optional real short benchmark verification; no automatic invocation at app startup."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pccontrol.benchmarks import run_benchmark
from pccontrol.collectors.windows import ping_host


def main():
    output = {}
    cancel = threading.Event()
    directory = ROOT/"artifacts"/"benchmark_verification"
    directory.mkdir(parents=True, exist_ok=True)
    for kind in ("CPU", "Memória", "Disco", "Rede"):
        with tempfile.TemporaryDirectory(prefix="validation_", dir=directory) as folder:
            try:
                result = run_benchmark(kind, 3, cancel, lambda _: None, folder, 1)
                assert result["score"] > 0, result
                assert not list(Path(folder).iterdir()), "Arquivo temporário não removido"
                output[kind] = result
            except Exception as exc:
                output[kind] = {"error": str(exc)}
    try:
        output["ping_loopback"] = ping_host("127.0.0.1")
    except Exception as exc:
        output["ping_loopback"] = {"error": str(exc)}
    path = directory/"results.json"
    path.write_text(json.dumps(output, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(output, ensure_ascii=False))
    return 1 if any("error" in value for value in output.values()) else 0


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    sys.exit(main())
