from __future__ import annotations

from datetime import datetime
import json
import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QGridLayout, QHBoxLayout, QLineEdit, QProgressBar,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from pccontrol.diagnostics import temperature_limits, thermal_state
from pccontrol.ui.theme import COLORS, icon
from pccontrol.ui.widgets import (Card, Chart, DataTable, Details, MetricCard, Page, Ring,
                                  button, byte_size, duration, label, number, row, temperature)


def cpu_name(s):
    records = s["inventory"].get("cpu", [])
    return records[0].get("Name", "").strip() if records else s["basic"]["processor"] or "Processador"


def chart_card(title, names, colors, percent=False, unit="%", height=160):
    card = Card(title)
    chart = Chart(names, colors, percent=percent, height=height, unit=unit)
    card.layout.addWidget(chart)
    return card, chart


def set_combo(combo, items):
    """Keep the selection stable as hardware appears/disappears."""
    existing = [(combo.itemText(i), combo.itemData(i)) for i in range(combo.count())]
    if existing == items:
        return
    selected = combo.currentData()
    combo.blockSignals(True)
    combo.clear()
    for text, value in items:
        combo.addItem(text, value)
    index = combo.findData(selected)
    if index >= 0:
        combo.setCurrentIndex(index)
    combo.blockSignals(False)


class Dashboard(Page):
    def __init__(self, navigate, export):
        super().__init__()
        hero = Card()
        hero.setObjectName("Hero")
        top = QHBoxLayout()
        machine_icon = label()
        machine_icon.setPixmap(icon("hardware", COLORS["cpu"], 44).pixmap(44, 44))
        top.addWidget(machine_icon)
        identity = QVBoxLayout()
        identity.addWidget(label("SEU SISTEMA / DETECÇÃO AUTOMÁTICA", "Eyebrow"))
        self.machine = label("Conhecendo seu computador…", "HeroName")
        identity.addWidget(self.machine)
        self.os = label("Leitura local • Nenhum dado enviado", muted=True)
        identity.addWidget(self.os)
        top.addLayout(identity, 1)
        self.connection = label("●  MONITORAMENTO ATIVO", "Badge")
        top.addWidget(self.connection, 0, Qt.AlignmentFlag.AlignVCenter)
        hero.layout.addLayout(top)
        self.hardware_line = label("Identificando processador, vídeo e memória…", muted=True, wrap=True)
        hero.layout.addWidget(self.hardware_line)
        self.live_line = label("", muted=True, wrap=True)
        hero.layout.addWidget(self.live_line)
        self.layout.addWidget(hero)
        self.metrics = {}
        metric_row = QHBoxLayout()
        metric_row.setSpacing(14)
        for key, title in [("cpu", "Processador"), ("gpu", "Placa de vídeo"), ("ram", "Memória"), ("disk", "Armazenamento")]:
            card = MetricCard(key, title)
            self.metrics[key] = card
            metric_row.addWidget(card, 1)
        self.layout.addLayout(metric_row)
        middle = QHBoxLayout()
        performance, self.performance = chart_card("Desempenho do sistema", ["CPU", "GPU", "RAM"],
                                                   [COLORS["cpu"], COLORS["gpu"], COLORS["ram"]], True, height=175)
        middle.addWidget(performance, 3)
        health = Card("Saúde do computador")
        self.health_ring = Ring(COLORS["disk"], 104, percent=False)
        self.health_ring.setToolTip("Indicador das regras locais, somente para categorias com dados. Não é garantia de ausência de falhas.")
        health.layout.addWidget(self.health_ring, alignment=Qt.AlignmentFlag.AlignHCenter)
        points = label("PONTOS / 100", muted=True)
        points.setStyleSheet("font-size: 9px; letter-spacing: 1px;")
        health.layout.addWidget(points, alignment=Qt.AlignmentFlag.AlignHCenter)
        self.health_title = label("Aguardando leitura", "CardTitle")
        self.health_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        health.layout.addWidget(self.health_title)
        self.coverage = label("", muted=True, wrap=True)
        self.coverage.setAlignment(Qt.AlignmentFlag.AlignCenter)
        health.layout.addWidget(self.coverage)
        health.layout.addWidget(button("Abrir diagnóstico  →", lambda: navigate("health")))
        middle.addWidget(health, 1)
        self.layout.addLayout(middle)
        bottom = QHBoxLayout()
        self.network_card = Card("Tráfego de rede")
        self.net_value = label("↓ —    ↑ —", "BigValue")
        self.net_value.setStyleSheet("font-size: 22px;")
        self.network_card.layout.addWidget(self.net_value)
        self.net_chart = Chart(["Download", "Upload"], [COLORS["cpu"], COLORS["up"]], height=90, unit="MiB/s")
        self.network_card.layout.addWidget(self.net_chart)
        bottom.addWidget(self.network_card, 2)
        self.quick = Details("Agora no seu PC", [("temperature", "Maior temperatura lida"), ("uptime", "Tempo ligado"),
                                                  ("processes", "Processos ativos"), ("free", "Espaço livre nos volumes"), ("sensors", "Sensores térmicos")])
        bottom.addWidget(self.quick, 2)
        self.layout.addLayout(bottom)
        volumes = Card("Seus volumes", "Capacidade lógica por volume • Espaços de armazenamento podem compartilhar o mesmo dispositivo físico.")
        self.volumes = DataTable(["Volume", "Sistema", "Capacidade", "Livre", "Ocupação"], height=150)
        self.volumes.setMaximumHeight(210)
        volumes.layout.addWidget(self.volumes)
        self.layout.addWidget(volumes)
        self.layout.addWidget(label("● Dados em tempo real  ·  Inventário consultado separadamente  ·  — indica leitura indisponível", muted=True))
        self.layout.addStretch()

    def update_data(self, s, settings):
        t = s["timestamp"]
        cpu, ram, disk, net = s["cpu"], s["memory"], s["disk"], s["network"]
        gpu = next((g for g in s["gpus"] if g.get("usage") is not None), s["gpus"][0] if s["gpus"] else {})
        self.machine.setText(s["basic"]["hostname"])
        os_records = s["inventory"].get("os", [])
        self.os.setText((os_records[0].get("Caption", "")+" • Build "+os_records[0].get("BuildNumber", "")) if os_records else s["basic"]["platform"])
        self.hardware_line.setText(f"{cpu_name(s)}    /    {gpu.get('name', 'GPU não identificada')}    /    {byte_size(ram['total'])} RAM")
        self.live_line.setText(f"↓ {byte_size(net['download'], True)}    ↑ {byte_size(net['upload'], True)}    •    Ligado há {duration(s['uptime'])}    •    {s['process_count']} processos")
        self.metrics["cpu"].update_data(t, cpu["usage"], number(cpu["frequency"], " MHz", 0), f"{s['basic']['physical_cores']} núcleos • {s['basic']['threads']} threads", settings)
        self.metrics["gpu"].update_data(t, gpu.get("usage"), temperature(gpu.get("temperature"), settings), "Temperatura da GPU" if gpu.get("temperature") is not None else "Telemetria não disponível", settings)
        self.metrics["ram"].update_data(t, ram["percent"], byte_size(ram["used"]), f"{byte_size(ram['available'])} disponíveis", settings)
        self.metrics["disk"].update_data(t, disk["usage"], byte_size(disk["total"]), "Capacidade dos volumes", settings)
        for key, card in self.metrics.items():
            card.setVisible(settings[f"dashboard_{key}"])
        self.performance.push(t, [cpu["usage"], gpu.get("usage"), ram["percent"]], settings)
        self.net_value.setText(f"↓ {byte_size(net['download'], True)}    ↑ {byte_size(net['upload'], True)}")
        self.net_chart.push(t, [net[k]/1024**2 if net[k] is not None else None for k in ("download", "upload")], settings)
        diagnosis = s["diagnosis"]
        self.health_ring.set_value(diagnosis["overall"], settings)
        self.health_title.setText(f"{len(diagnosis['issues'])} alerta(s) na amostra" if diagnosis["issues"] else "Dentro dos limites observados")
        self.coverage.setText(diagnosis["coverage"])
        temps = [x["value"] for x in s["sensors"] if x["kind"] == "Temperature"]
        self.quick.update_values({"temperature": temperature(max(temps) if temps else None, settings), "uptime": duration(s["uptime"]),
                                  "processes": s["process_count"], "free": byte_size(disk["free"]), "sensors": len(temps)})
        self.volumes.fill([[v["mount"], v["filesystem"], (v["total"], byte_size(v["total"])), (v["free"], byte_size(v["free"])), (v["percent"], number(v["percent"], "%"))] for v in disk["volumes"]])


class CpuPage(Page):
    def __init__(self):
        super().__init__()
        self.name = label("Processador", "HeroName")
        self.layout.addWidget(self.name)
        top = QHBoxLayout()
        details = [("vendor", "Fabricante"), ("architecture", "Arquitetura"), ("cores", "Núcleos / threads"),
                   ("frequency", "Frequência atual"), ("minmax", "Frequência mínima / máxima"),
                   ("cache", "Cache L1 / L2 / L3"), ("tdp", "TDP nominal"), ("uptime", "Tempo ligado")]
        self.details = Details("Informações do processador", details)
        top.addWidget(self.details, 1)
        utilization, self.usage = chart_card("Utilização", ["CPU"], [COLORS["cpu"]], True, height=200)
        self.current = label("—", "BigValue")
        utilization.layout.insertWidget(1, self.current)
        top.addWidget(utilization, 2)
        self.layout.addLayout(top)
        bottom = QHBoxLayout()
        freq, self.frequency = chart_card("Frequência observada", ["Frequência"], [COLORS["gpu"]], unit="MHz")
        thermal, self.thermal = chart_card("Temperatura", ["CPU"], [COLORS["ram"]], unit="°C")
        self.thermal_text = label("", muted=True)
        thermal.layout.addWidget(self.thermal_text)
        bottom.addWidget(freq)
        bottom.addWidget(thermal)
        self.layout.addLayout(bottom)
        cores = Card("Carga por processador lógico", "CPU por thread lógica; a frequência individual só é exibida quando o sistema fornece essa leitura.")
        self.cores = DataTable(["Thread lógica", "Uso", "Frequência"], 260)
        cores.layout.addWidget(self.cores)
        self.layout.addWidget(cores)
        self.layout.addWidget(label("Temperaturas e potência dependem de sensores compatíveis. O Windows pode informar frequência nominal em vez de clock instantâneo.", muted=True, wrap=True))

    def update_data(self, s, settings):
        c, basic = s["cpu"], s["basic"]
        info = (s["inventory"].get("cpu") or [{}])[0]
        self.name.setText(cpu_name(s))
        self.current.setText(number(c["usage"], "%"))
        self.details.update_values({"vendor": info.get("Manufacturer"), "architecture": basic["architecture"],
            "cores": f"{basic['physical_cores']} / {basic['threads']}", "frequency": number(c["frequency"], " MHz"),
            "minmax": f"{number(c['min_frequency'], ' MHz')} / {number(c['max_frequency'], ' MHz')}",
            "cache": f"— / {number(info.get('L2CacheSize'), ' KiB', 0)} / {number(info.get('L3CacheSize'), ' KiB', 0)}",
            "tdp": None, "uptime": duration(s["uptime"])})
        t = s["timestamp"]
        self.usage.push(t, [c["usage"]], settings)
        self.frequency.push(t, [c["frequency"]], settings)
        self.thermal.push(t, [c["temperature"]], settings)
        self.thermal_text.setText(f"Atual: {temperature(c['temperature'], settings)} • Máxima da sessão: {temperature(c['temperature_max'], settings)} • Potência: {number(c['power'], ' W')}")
        self.cores.fill([[f"CPU {i:02d}", (v, number(v, "%")), (c["per_frequency"][i], number(c["per_frequency"][i], " MHz")) if i < len(c["per_frequency"]) else None] for i, v in enumerate(c["cores"])])


class GpuPage(Page):
    def __init__(self):
        super().__init__()
        self.selector = QComboBox()
        self.selector.setMinimumWidth(350)
        self.layout.addWidget(self.selector)
        self.note = label("NVIDIA via NVML • AMD/Intel via sensores compatíveis. A identificação WMI não fornece telemetria completa.", muted=True, wrap=True)
        self.layout.addWidget(self.note)
        self.details = Details("Adaptador selecionado", [("vendor", "Fabricante"), ("source", "Fonte da leitura"),
            ("driver", "Versão do driver"), ("usage", "Utilização"), ("vram", "VRAM em uso / total"),
            ("temperature", "Temperatura"), ("clock", "Clock do núcleo / memória"), ("power", "Potência"),
            ("fan", "Ventoinha"), ("controller", "Controlador de memória")])
        self.layout.addWidget(self.details)
        charts = QHBoxLayout()
        usage, self.usage = chart_card("Carga da GPU", ["GPU"], [COLORS["gpu"]], True)
        thermal, self.thermal = chart_card("Histórico térmico", ["GPU"], [COLORS["ram"]], unit="°C")
        charts.addWidget(usage)
        charts.addWidget(thermal)
        self.layout.addLayout(charts)
        self.last_id = None
        self.layout.addStretch()

    def update_data(self, s, settings):
        set_combo(self.selector, [(g["name"], g["id"]) for g in s["gpus"]])
        g = next((g for g in s["gpus"] if g["id"] == self.selector.currentData()), {})
        if g.get("id") != self.last_id:
            self.usage.history.clear()
            self.thermal.history.clear()
            self.last_id = g.get("id")
        self.details.update_values({"vendor": g.get("vendor"), "source": g.get("source"), "driver": g.get("driver"),
            "usage": number(g.get("usage"), "%"), "vram": f"{byte_size(g.get('vram_used'))} / {byte_size(g.get('vram_total'))}",
            "temperature": temperature(g.get("temperature"), settings), "clock": f"{number(g.get('core_clock'), ' MHz')} / {number(g.get('memory_clock'), ' MHz')}",
            "power": number(g.get("power"), " W"), "fan": number(g.get("fan"), "%"), "controller": number(g.get("controller"), "%")})
        self.usage.push(s["timestamp"], [g.get("usage")], settings)
        self.thermal.push(s["timestamp"], [g.get("temperature")], settings)


class MemoryPage(Page):
    TYPES = {20: "DDR", 21: "DDR2", 24: "DDR3", 26: "DDR4", 30: "LPDDR4", 34: "DDR5", 35: "LPDDR5"}

    def __init__(self):
        super().__init__()
        top = QHBoxLayout()
        self.details = Details("Memória física", [("total", "Instalada / utilizável"), ("used", "Em uso"), ("available", "Disponível"),
            ("cached", "Cache"), ("commit", "Memória comprometida"), ("swap", "Paginação em uso / total"),
            ("percent", "Utilização"), ("modules", "Módulos identificados")])
        top.addWidget(self.details)
        chart, self.chart = chart_card("Consumo de RAM", ["RAM"], [COLORS["ram"]], True, height=240)
        top.addWidget(chart)
        self.layout.addLayout(top)
        modules = Card("Módulos instalados", "Informações estáticas do firmware / WMI. A velocidade é a configurada, quando reportada.")
        self.modules = DataTable(["Slot", "Fabricante", "Part number", "Capacidade", "Tipo", "Clock configurado (WMI)"], 250)
        modules.layout.addWidget(self.modules)
        self.layout.addWidget(modules)
        self.status = label("", "Badge")
        self.layout.addWidget(self.status)
        self.layout.addStretch()

    def update_data(self, s, settings):
        m = s["memory"]
        modules = s["inventory"].get("memory_modules", [])
        self.details.update_values({"total": f"{byte_size(sum((x.get('Capacity') or 0) for x in modules)) if modules else '—'} / {byte_size(m['total'])}",
            "used": byte_size(m["used"]), "available": byte_size(m["available"]), "cached": byte_size(m["cached"]),
            "commit": byte_size(m["commit"]), "swap": f"{byte_size(m['swap_used'])} / {byte_size(m['swap_total'])}",
            "percent": number(m["percent"], "%"), "modules": len(modules) if modules else None})
        self.modules.fill([[x.get("DeviceLocator"), x.get("Manufacturer"), x.get("PartNumber"),
            (x.get("Capacity"), byte_size(x.get("Capacity"))), self.TYPES.get(x.get("SMBIOSMemoryType"), "Não identificado"),
            (x.get("ConfiguredClockSpeed") or None, number(x.get("ConfiguredClockSpeed") or None, " MHz", 0))] for x in modules])
        self.chart.push(s["timestamp"], [m["percent"]], settings)
        self.status.setText("●  Atenção: uso acima do limite configurado" if m["percent"] >= settings["ram_limit"] else "●  Uso dentro do limite configurado")


class DiskPage(Page):
    def __init__(self, scan):
        super().__init__()
        toolbar = QHBoxLayout()
        self.selector = QComboBox()
        self.selector.setMinimumWidth(280)
        toolbar.addWidget(self.selector)
        toolbar.addStretch()
        self.scan_button = button("Consultar SMART", scan, name="refresh")
        toolbar.addWidget(self.scan_button)
        self.layout.addLayout(toolbar)
        self.details = Details("Dispositivo físico / contadores de E/S", [("model", "Modelo"), ("interface", "Interface"),
            ("total", "Capacidade física"), ("read", "Leitura"), ("write", "Escrita"), ("busy", "Taxa de atividade"),
            ("written", "Bytes escritos desde a inicialização"), ("firmware", "Firmware")])
        self.layout.addWidget(self.details)
        chart, self.chart = chart_card("Leitura e escrita", ["Leitura", "Escrita"], [COLORS["disk"], COLORS["gpu"]], unit="MiB/s")
        self.layout.addWidget(chart)
        volumes = Card("Volumes e espaço disponível")
        self.volumes = DataTable(["Volume", "Sistema", "Capacidade", "Utilizado", "Livre", "Uso"], 200)
        volumes.layout.addWidget(self.volumes)
        self.layout.addWidget(volumes)
        storage = Card("Estado informado pelo Windows", "Leitura estática do inventário • Atualize o inventário para renovar. Saúde da controladora não substitui análise SMART.")
        self.storage = DataTable(["Dispositivo", "Mídia / barramento", "Saúde", "Temperatura", "Horas ligadas", "Desgaste"], 180)
        storage.layout.addWidget(self.storage)
        self.layout.addWidget(storage)
        smart = Card("SMART detalhado", "Somente leitura. Algumas controladoras exigem privilégios ou não expõem os atributos.")
        self.smart_summary = DataTable(["Dispositivo", "SMART", "Temperatura", "Horas", "Total gravado NVMe", "Alerta crítico NVMe"], 140)
        smart.layout.addWidget(self.smart_summary)
        self.smart_tree = QTreeWidget()
        self.smart_tree.setHeaderLabels(["Atributo", "Valor"])
        self.smart_tree.setMinimumHeight(220)
        self.smart_status = label("Ainda não consultado. Instale smartmontools para habilitar esta fonte.", muted=True, wrap=True)
        smart.layout.addWidget(self.smart_status)
        smart.layout.addWidget(self.smart_tree)
        self.layout.addWidget(smart)
        self.last_id = None

    def update_data(self, s, settings):
        physical = s["inventory"].get("physical_disks", [])
        io = s["disk"]["io"]
        names = [x["name"] for x in io]
        for d in physical:
            name = str(d.get("DeviceID", "")).split("\\")[-1]
            if name and name not in names:
                names.append(name)
        def model(name):
            return next((d for d in physical if str(d.get("DeviceID", "")).split("\\")[-1].casefold() == name.casefold()), {})
        set_combo(self.selector, [(f"{n} • {model(n).get('Model', 'E/S')}", n) for n in names])
        selected = self.selector.currentData()
        d = model(selected) if selected else {}
        stats = next((x for x in io if x["name"] == selected), {})
        self.details.update_values({"model": d.get("Model"), "interface": d.get("InterfaceType"),
            "total": byte_size(int(d["Size"])) if d.get("Size") else None, "read": byte_size(stats.get("read_rate"), True),
            "write": byte_size(stats.get("write_rate"), True), "busy": number(stats.get("busy_percent"), "%"),
            "written": byte_size(stats.get("write_total")), "firmware": d.get("FirmwareRevision")})
        if selected != self.last_id:
            self.chart.history.clear()
            self.last_id = selected
        self.chart.push(s["timestamp"], [stats[k]/1024**2 if stats.get(k) is not None else None for k in ("read_rate", "write_rate")], settings)
        self.volumes.fill([[v["mount"], v["filesystem"], (v["total"], byte_size(v["total"])), (v["used"], byte_size(v["used"])),
            (v["free"], byte_size(v["free"])), (v["percent"], number(v["percent"], "%"))] for v in s["disk"]["volumes"]])
        self.storage.fill([[x.get("FriendlyName"), f"{x.get('MediaType')} / {x.get('BusType')}", x.get("HealthStatus"),
            temperature((x.get("Reliability") or {}).get("Temperature"), settings), (x.get("Reliability") or {}).get("PowerOnHours"),
            number((x.get("Reliability") or {}).get("Wear"), "%")] for x in s["inventory"].get("storage", [])])

    def show_smart(self, result):
        self.smart_tree.clear()
        add_tree(self.smart_tree, {d["device"]: d["data"] for d in result["devices"]})
        rows = []
        for device in result["devices"]:
            data = device["data"]
            passed = data.get("smart_status", {}).get("passed")
            nvme = data.get("nvme_smart_health_information_log", {})
            units = nvme.get("data_units_written")
            rows.append([device["device"], "Aprovado" if passed is True else "Alerta" if passed is False else None,
                         number(data.get("temperature", {}).get("current"), " °C"),
                         data.get("power_on_time", {}).get("hours", nvme.get("power_on_hours")),
                         byte_size(units*512000) if units is not None else None, nvme.get("critical_warning")])
        self.smart_summary.fill(rows)
        self.smart_status.setText(f"{len(result['devices'])} dispositivo(s) • {datetime.now():%H:%M:%S}. " + " ".join(result["errors"]))


class NetworkPage(Page):
    def __init__(self, ping):
        super().__init__()
        self.selector = QComboBox()
        self.layout.addWidget(self.selector)
        self.details = Details("Adaptador selecionado", [("status", "Estado / velocidade do link"), ("ipv4", "IPv4"), ("ipv6", "IPv6"),
            ("mac", "MAC"), ("gateway", "Gateway"), ("dns", "DNS"), ("download", "Download"), ("upload", "Upload"),
            ("total", "Recebido / enviado desde a inicialização"), ("errors", "Erros / descartes nos contadores")])
        self.layout.addWidget(self.details)
        chart, self.chart = chart_card("Tráfego do adaptador", ["Download", "Upload"], [COLORS["cpu"], COLORS["gpu"]], unit="MiB/s")
        self.layout.addWidget(chart)
        test = Card("Latência e perda ICMP", "Teste manual de 4 pacotes. Ausência de resposta pode ser bloqueio de ICMP; não comprova falta de internet.")
        self.host = QLineEdit("1.1.1.1")
        self.host.setPlaceholderText("IP ou nome do host")
        self.ping_button = button("Testar conexão", lambda: ping(self.host.text().strip()), primary=True)
        test.layout.addLayout(row(self.host, self.ping_button))
        self.ping_status = label("Nenhum teste realizado", muted=True, wrap=True)
        test.layout.addWidget(self.ping_status)
        self.layout.addWidget(test)
        self.layout.addWidget(label("As taxas indicam tráfego real, em bytes/s. A velocidade do link não é a velocidade da internet. VPNs e adaptadores virtuais podem contar o mesmo tráfego em mais de uma interface.", muted=True, wrap=True))
        self.last_id = None
        self.layout.addStretch()

    def update_data(self, s, settings):
        adapters = s["network"]["adapters"]
        set_combo(self.selector, [(a["name"]+(" • conectado" if a["up"] else " • desconectado"), a["name"]) for a in sorted(adapters, key=lambda a: not a["up"])])
        a = next((a for a in adapters if a["name"] == self.selector.currentData()), {})
        configs = s["inventory"].get("network_config", [])
        config = next((c for c in configs if c.get("MACAddress") and a.get("mac") and c["MACAddress"].replace(":", "").replace("-", "").lower() == a["mac"].replace(":", "").replace("-", "").lower()), {})
        self.details.update_values({"status": f"{'Conectado' if a.get('up') else 'Desconectado'} / {number(a.get('speed') or None, ' Mbps', 0)}",
            "ipv4": ", ".join(a.get("ipv4", [])) or None, "ipv6": ", ".join(a.get("ipv6", [])) or None,
            "mac": a.get("mac"), "gateway": ", ".join(config.get("DefaultIPGateway") or []) or None,
            "dns": ", ".join(config.get("DNSServerSearchOrder") or []) or None,
            "download": byte_size(a.get("download"), True), "upload": byte_size(a.get("upload"), True),
            "total": f"{byte_size(a.get('received'))} / {byte_size(a.get('sent'))}", "errors": f"{a.get('errors', '—')} / {a.get('drops', '—')}"})
        if a.get("name") != self.last_id:
            self.chart.history.clear()
            self.last_id = a.get("name")
        self.chart.push(s["timestamp"], [a[k]/1024**2 if a.get(k) is not None else None for k in ("download", "upload")], settings)

    def show_ping(self, result):
        self.ping_status.setText(f"Destino: {result['host']} • Média: {number(result['average_ms'], ' ms')} • Perda: {result['loss']:.0f}% • {result['received']}/{result['sent']} respostas • {datetime.now():%H:%M:%S}")


CATEGORY_NAMES = {"computer": "Computador", "os": "Sistema operacional", "cpu": "Processadores", "motherboard": "Placa-mãe", "bios": "BIOS / UEFI", "gpu": "Vídeo e monitores ativos", "memory_modules": "Módulos de RAM", "physical_disks": "Discos físicos", "storage": "Armazenamento / confiabilidade", "disk_map": "Volumes por disco", "network_config": "Configuração de rede", "monitors": "Monitores", "usb": "USB / periféricos", "audio": "Áudio", "battery": "Bateria", "errors": "Fontes indisponíveis"}


def add_tree(parent, data):
    if isinstance(data, dict):
        items = data.items()
    elif isinstance(data, list):
        items = [(str(i+1), item) for i, item in enumerate(data)]
    else:
        return
    for key, value in items:
        complex_value = isinstance(value, (dict, list))
        item = QTreeWidgetItem([str(key), "" if complex_value else str(value) if value is not None else "Não disponível"])
        if isinstance(parent, QTreeWidget):
            parent.addTopLevelItem(item)
        else:
            parent.addChild(item)
        if complex_value:
            add_tree(item, value)


class HardwarePage(Page):
    def __init__(self, refresh, export):
        super().__init__()
        self.refresh_button = button("Atualizar inventário", refresh, name="refresh")
        self.layout.addLayout(row(self.refresh_button, button("Salvar hardware em JSON", export, name="export")))
        self.status = label("Inventário sendo consultado em segundo plano…", muted=True, wrap=True)
        self.layout.addWidget(self.status)
        card = Card("Inventário completo", "Informações estáticas do firmware e do Windows. Campos vazios significam que a fonte não forneceu esse dado.")
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filtrar categorias e dispositivos…")
        self.search.textChanged.connect(self.filter)
        card.layout.addWidget(self.search)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Componente / propriedade", "Informação"])
        self.tree.setColumnWidth(0, 350)
        self.tree.setMinimumHeight(520)
        card.layout.addWidget(self.tree)
        self.layout.addWidget(card)
        self.last_inventory = None

    def update_data(self, s, settings):
        inventory = s["inventory"]
        identity = inventory.get("collected_at")
        if identity == self.last_inventory and self.tree.topLevelItemCount():
            return
        self.last_inventory = identity
        self.tree.clear()
        translated = {CATEGORY_NAMES.get(k, k): v for k, v in inventory.items() if k != "collected_at"}
        translated["Resumo de plataforma"] = s["basic"]
        if s.get("battery"):
            translated["Bateria em tempo real na última atualização desta tela"] = s["battery"]
        add_tree(self.tree, translated)
        self.tree.expandToDepth(0)
        self.status.setText(f"Última consulta: {identity or 'inventário básico'} • {len(inventory.get('errors', []))} fonte(s) com limitação")
        self.filter(self.search.text())

    def filter(self, text):
        term = text.casefold()
        def visit(item):
            own = term in (item.text(0)+" "+item.text(1)).casefold()
            children = [visit(item.child(i)) for i in range(item.childCount())]
            show = own or any(children)
            item.setHidden(not show)
            if own:
                def unhide(node):
                    for j in range(node.childCount()):
                        node.child(j).setHidden(False)
                        unhide(node.child(j))
                unhide(item)
            if term and show:
                item.setExpanded(True)
            return show
        for i in range(self.tree.topLevelItemCount()):
            visit(self.tree.topLevelItem(i))


class ThermalPage(Page):
    def __init__(self, navigate_settings):
        super().__init__()
        self.note = label("Leituras térmicas disponíveis", "Badge")
        self.layout.addLayout(row(self.note, button("Configurar limites", navigate_settings)))
        self.layout.addWidget(label("Para sensores adicionais no Windows, execute LibreHardwareMonitor com o provedor WMI ativo. O PC CONTROL apenas consulta os sensores; não instala drivers nem eleva permissões automaticamente.", muted=True, wrap=True))
        card = Card("Central de temperaturas", "Máximas calculadas desde a abertura do aplicativo. Limites individuais têm prioridade; o crítico informado pelo sensor é usado quando disponível.")
        self.table = DataTable(["Componente", "Sensor", "Atual", "Máxima da sessão", "Estado", "Atenção / elevada / crítica"], 300)
        card.layout.addWidget(self.table)
        self.layout.addWidget(card)
        self.selector = QComboBox()
        self.layout.addWidget(self.selector)
        thermal, self.chart = chart_card("Histórico do sensor selecionado", ["Temperatura"], [COLORS["ram"]], unit="°C")
        self.layout.addWidget(thermal)
        self.last_id = None
        self.layout.addStretch()

    def update_data(self, s, settings):
        sensors = [x for x in s["sensors"] if x["kind"] == "Temperature"]
        self.note.setText(f"●  {len(sensors)} sensor(es) térmico(s) disponível(is)" if sensors else "○  Nenhum sensor térmico acessível — temperatura não estimada")
        set_combo(self.selector, [(f"{x.get('hardware') or ''} / {x['name']}", x["id"]) for x in sensors])
        selected = next((x for x in sensors if x["id"] == self.selector.currentData()), None)
        if self.selector.currentData() != self.last_id:
            self.chart.history.clear()
            self.last_id = self.selector.currentData()
        self.table.fill([[x.get("hardware"), x["name"], (x["value"], temperature(x["value"], settings)),
            (x.get("session_max"), temperature(x.get("session_max"), settings)), thermal_state(x, settings),
            " / ".join(temperature(v, settings) for v in temperature_limits(x, settings))] for x in sensors])
        self.chart.push(s["timestamp"], [selected["value"] if selected else None], settings)
