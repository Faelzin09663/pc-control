from __future__ import annotations

import time


def temperature_limits(sensor: dict, settings: dict) -> tuple[float, float, float]:
    custom = settings["component_limits"].get(sensor["id"])
    if custom:
        return custom["warning"], custom["high"], custom["critical"]
    critical = sensor.get("critical") or settings["temp_critical"]
    return min(settings["temp_warning"], critical-20), min(settings["temp_high"], critical-10), critical


def thermal_state(sensor: dict, settings: dict) -> str:
    value = sensor.get("value")
    if value is None:
        return "Indisponível"
    warning, high, critical = temperature_limits(sensor, settings)
    return "Crítica" if value >= critical else "Elevada" if value >= high else "Atenção" if value >= warning else "Normal"


def diagnose(s: dict, settings: dict, smart: dict | None = None, ping: dict | None = None) -> dict:
    issues = []
    scores = {"CPU": 100, "Memória": 100, "Armazenamento": 100 if s["disk"]["volumes"] else None,
              "Térmica": 100 if any(x["kind"] == "Temperature" for x in s["sensors"]) else None,
              "Conectividade": None, "GPU": 100 if any(g.get("usage") is not None for g in s["gpus"]) else None}

    def issue(key, category, severity, title, description, cause, recommendation, penalty):
        issues.append({"key": key, "category": category, "severity": severity, "title": title,
                       "description": description, "cause": cause, "recommendation": recommendation})
        if scores.get(category) is not None:
            scores[category] = max(0, scores[category]-penalty)

    if s["cpu"]["usage"] >= settings["cpu_limit"]:
        issue("cpu", "CPU", "atenção", "Utilização de CPU alta", f"Uso observado: {s['cpu']['usage']:.1f}%.",
              "Aplicativos ou tarefas intensivas podem estar em execução.", "Confira os processos de maior consumo; uma carga alta pode ser esperada durante testes.", 20)
    if s["memory"]["percent"] >= settings["ram_limit"]:
        issue("ram", "Memória", "atenção", "Memória próxima do limite", f"{s['memory']['percent']:.1f}% da memória física em uso.",
              "Muitos aplicativos abertos ou uma tarefa com grande conjunto de dados.", "Revise os processos por memória e feche aplicativos dispensáveis após salvar seu trabalho.", 25)
    for gpu in s["gpus"]:
        if gpu.get("usage") is not None and gpu["usage"] >= settings["gpu_limit"]:
            issue(f"gpu/{gpu['id']}", "GPU", "atenção", "Utilização de GPU alta", f"{gpu['name']}: {gpu['usage']:.1f}%.",
                  "Renderização, jogos ou computação podem justificar a carga.", "Confira os aplicativos que utilizam a GPU.", 15)
    for volume in s["disk"]["volumes"]:
        free = 100-volume["percent"]
        if free <= settings["disk_free_limit"]:
            issue(f"disk/{volume['mount']}", "Armazenamento", "crítica" if free < 3 else "atenção",
                  f"Pouco espaço em {volume['mount']}", f"{free:.1f}% de espaço livre.",
                  "Arquivos e aplicativos ocupam a maior parte do volume.", "Revise arquivos grandes e use a limpeza de armazenamento do Windows. Faça backup antes de excluir.", 30)
    for sensor in s["sensors"]:
        if sensor["kind"] != "Temperature":
            continue
        state = thermal_state(sensor, settings)
        if state != "Normal":
            issue(f"temp/{sensor['id']}", "Térmica", "crítica" if state == "Crítica" else "atenção",
                  f"Temperatura {state.lower()}: {sensor['hardware'] or sensor['name']}",
                  f"{sensor['name']}: {sensor['value']:.1f} °C. Limites configurados para este sensor.",
                  "Carga elevada, ventilação insuficiente ou característica do componente; a causa não foi confirmada.",
                  "Confira os limites do fabricante, a ventilação e a carga atual antes de intervir.", 45 if state == "Crítica" else 15)
    for disk in s["inventory"].get("storage", []):
        health = disk.get("HealthStatus", "Unknown")
        if health in ("Warning", "Unhealthy"):
            issue(f"storage/{disk.get('DeviceId')}", "Armazenamento", "crítica", "Controladora sinaliza alerta de disco",
                  f"{disk.get('FriendlyName')}: {health}.", "O Windows reportou uma condição de atenção no dispositivo.",
                  "Faça backup e confirme a condição com SMART e a ferramenta do fabricante.", 45)
    for disk in (smart or {}).get("devices", []):
        data = disk["data"]
        nvme = data.get("nvme_smart_health_information_log", {})
        passed = data.get("smart_status", {}).get("passed")
        if passed is False or (nvme.get("critical_warning") or 0) > 0:
            issue(f"smart/{disk['device']}", "Armazenamento", "crítica", "SMART sinaliza alerta de saúde",
                  f"{disk['device']}: status SMART reprovado ou alerta crítico NVMe.",
                  "O firmware do dispositivo reportou um alerta; isso não identifica sozinho a causa.",
                  "Priorize um backup e consulte o diagnóstico do fabricante.", 60)
    if ping and time.time()-ping.get("timestamp", 0) < 300:
        scores["Conectividade"] = 100 if ping["received"] else 40
        if ping["loss"]:
            issue("network", "Conectividade", "atenção", "Respostas ICMP ausentes",
                  f"{ping['loss']:.0f}% de perda na amostra para {ping['host']}.",
                  "Congestionamento ou bloqueio de ICMP podem produzir esse resultado.",
                  "Repita o teste com outro destino e confira o roteador. Falha no ping não prova ausência de internet.", 10)
    # PID 0 is the Windows idle pseudo-process; its counter is unused CPU capacity.
    heavy = sorted((p for p in s["processes"] if p["pid"] != 0), key=lambda p: p.get("cpu") or 0, reverse=True)[:3]
    for p in heavy:
        if (p.get("cpu") or 0) >= max(25, settings["cpu_limit"]/2):
            issue(f"process/{p['pid']}/{p.get('created')}", "CPU", "atenção", f"Processo com carga elevada: {p['name']}",
                  f"PID {p['pid']}: {p['cpu']:.1f}% da capacidade total de CPU na última leitura.",
                  "A tarefa em execução pode exigir processamento intenso; não é evidência de software malicioso.",
                  "Confira se o consumo é esperado antes de considerar fechar o aplicativo.", 5)
    measured = [x for x in scores.values() if x is not None]
    return {"timestamp": s["timestamp"], "scores": scores,
            "overall": round(sum(measured)/len(measured)) if measured else None,
            "coverage": f"{len(measured)}/{len(scores)} categorias com dados",
            "issues": issues, "heavy_processes": heavy,
            "limitations": ["Notas são indicadores das regras locais, sem certificação de hardware ou garantia de ausência de falhas.",
                            "Drivers: versões inventariadas; atualização não verificada sem catálogo oficial do fabricante.",
                            "Eventos do Windows são indícios e podem corresponder a situações já resolvidas.",
                            "Armazenamento: espaço e status da controladora; SMART somente quando consultado e acessível."]}


class AlertEngine:
    def __init__(self):
        self.first_seen = {}
        self.last_emitted = {}

    def evaluate(self, diagnosis: dict, settings: dict, now: float | None = None) -> list:
        now = time.monotonic() if now is None else now
        present = {i["key"] for i in diagnosis["issues"]}
        self.first_seen = {k: v for k, v in self.first_seen.items() if k in present}
        output = []
        for issue in diagnosis["issues"]:
            key = issue["key"]
            self.first_seen.setdefault(key, now)
            duration = 0 if issue["severity"] == "crítica" else settings["alert_seconds"]
            if now-self.first_seen[key] >= duration and now-self.last_emitted.get(key, -1e10) >= 300:
                output.append(issue)
                self.last_emitted[key] = now
        return output
