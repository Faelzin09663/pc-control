from __future__ import annotations

from collections import deque
from datetime import datetime
import json
import time

import psutil
import pyqtgraph as pg
from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QFileDialog, QHBoxLayout,
                               QHeaderView, QLineEdit, QMessageBox, QProgressBar,
                               QSpinBox, QTableView, QTextEdit, QTreeWidget, QTreeWidgetItem)

from pccontrol.ui.theme import COLORS, palette
from pccontrol.ui.widgets import Card, Chart, DataTable, Page, button, byte_size, duration, label, number, row, temperature


class ProcessModel(QAbstractTableModel):
    columns = [("name", "Processo"), ("pid", "PID"), ("cpu", "CPU"), ("ram", "Memória"),
               ("disk", "E/S por segundo"), ("network", "Rede por processo"), ("user", "Usuário"),
               ("runtime", "Tempo ativo"), ("exe", "Executável")]

    def __init__(self):
        super().__init__()
        self.rows = []

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return len(self.columns)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return self.columns[section][1]

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        p = self.rows[index.row()]
        key = self.columns[index.column()][0]
        value = p.get(key)
        if role == Qt.ItemDataRole.UserRole:
            return value if value is not None else -1 if key in ("cpu", "ram", "disk", "runtime", "pid", "network") else ""
        if role == Qt.ItemDataRole.ToolTipRole:
            return p.get("exe") or "Caminho não acessível neste nível de permissão"
        if role == Qt.ItemDataRole.ForegroundRole and key == "cpu" and value and value >= 20 and p["pid"] != 0:
            return QColor("#f4b86a")
        if role == Qt.ItemDataRole.DisplayRole:
            if key == "cpu":
                return number(value, "%")
            if key in ("ram", "disk", "network"):
                return byte_size(value, key != "ram")
            if key == "runtime":
                return duration(value)
            return str(value) if value is not None else "—"

    def replace(self, rows):
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()


class ProcessFilter(QSortFilterProxyModel):
    def __init__(self):
        super().__init__()
        self.query = ""

    def set_query(self, text):
        self.query = text.casefold()
        self.invalidate()

    def filterAcceptsRow(self, source_row, parent):
        pattern = self.query
        p = self.sourceModel().rows[source_row]
        return not pattern or pattern in " ".join(str(p.get(k) or "") for k in ("name", "pid", "user", "exe")).casefold()


class ProcessesPage(Page):
    def __init__(self, terminate):
        super().__init__()
        self.terminate = terminate
        card = Card("Gerenciador de processos", "CPU normalizada pela capacidade total do computador. E/S pode incluir arquivos, dispositivos e outras operações no Windows. Rede individual requer rastreamento adicional e aparece indisponível.")
        self.search = QLineEdit()
        self.search.setPlaceholderText("Pesquisar nome, PID, usuário ou caminho…")
        self.count = label("", muted=True)
        toolbar = QHBoxLayout()
        toolbar.addWidget(self.search, 1)
        toolbar.addWidget(button("Detalhes", self.show_details))
        self.kill_button = button("Encerrar processo", self.ask_terminate)
        self.kill_button.setObjectName("Danger")
        toolbar.addWidget(self.kill_button)
        card.layout.addLayout(toolbar)
        card.layout.addWidget(self.count)
        self.table = QTableView()
        self.table.setMinimumHeight(560)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(38)
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.model = ProcessModel()
        self.proxy = ProcessFilter()
        self.proxy.setSourceModel(self.model)
        self.proxy.setSortRole(Qt.ItemDataRole.UserRole)
        self.table.setModel(self.proxy)
        self.table.setSortingEnabled(True)
        self.table.sortByColumn(2, Qt.SortOrder.DescendingOrder)
        self.table.setColumnWidth(0, 210)
        self.table.setColumnWidth(1, 70)
        self.table.setColumnWidth(2, 85)
        self.table.setColumnWidth(3, 110)
        self.table.setColumnWidth(4, 130)
        self.table.setColumnWidth(6, 180)
        self.table.horizontalHeader().setStretchLastSection(True)
        card.layout.addWidget(self.table)
        self.layout.addWidget(card)
        self.search.textChanged.connect(self.proxy.set_query)
        self.table.doubleClicked.connect(self.show_details)
        self.last_rows = None

    def selected(self):
        selected = self.table.selectionModel().selectedRows()
        if selected:
            source = self.proxy.mapToSource(selected[0])
            return self.model.rows[source.row()]
        return None

    def show_details(self, *_):
        p = self.selected()
        if not p:
            QMessageBox.information(self, "Processos", "Selecione um processo na tabela.")
            return
        text = (f"Processo: {p['name']}\nPID: {p['pid']}\nCPU: {number(p['cpu'], '%')}\nRAM: {byte_size(p['ram'])}"
                f"\nUsuário: {p.get('user') or 'Não disponível'}\nAtivo: {duration(p['runtime'])}\nCaminho: {p.get('exe') or 'Não disponível'}")
        box = QMessageBox(QMessageBox.Icon.Information, "Detalhes do processo", text, parent=self)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.exec()

    def ask_terminate(self):
        p = self.selected()
        if not p or not p.get("created"):
            QMessageBox.information(self, "Processos", "Selecione um processo com identidade acessível.")
            return
        answer = QMessageBox.question(self, "Confirmar encerramento",
            f"Encerrar {p['name']} (PID {p['pid']})?\n\nDados não salvos nesse aplicativo podem ser perdidos. Esta ação só afeta o processo selecionado.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        if answer == QMessageBox.StandardButton.Yes:
            self.terminate(dict(p))

    def update_data(self, s, settings):
        if s["processes"] is not self.last_rows:
            p = self.selected()
            self.model.replace(s["processes"])
            self.last_rows = s["processes"]
            if p:
                for i, current in enumerate(self.model.rows):
                    if (current["pid"], current["created"]) == (p["pid"], p["created"]):
                        mapped = self.proxy.mapFromSource(self.model.index(i, 0))
                        if mapped.isValid():
                            self.table.selectRow(mapped.row())
                        break
        self.count.setText(f"{s['process_count']} processos ativos • {len(s['processes'])} registros acessíveis • Atualização da lista a cada 3 segundos")


class HealthPage(Page):
    def __init__(self, read_events, refresh_alerts):
        super().__init__()
        self.summary = label("Aguardando diagnóstico", "HeroName")
        self.layout.addWidget(self.summary)
        self.scores = DataTable(["Categoria", "Nota", "Cobertura"], 225)
        self.scores.setMaximumHeight(270)
        score_card = Card("Indicadores por categoria", "Notas de regras locais sobre a amostra atual. Categorias sem dados não entram na média. Carga alta durante um benchmark pode ser esperada.")
        score_card.layout.addWidget(self.scores)
        self.layout.addWidget(score_card)
        findings = Card("Observações e recomendações")
        self.issues = QTreeWidget()
        self.issues.setHeaderLabels(["Gravidade / observação", "Detalhes"])
        self.issues.setColumnWidth(0, 300)
        self.issues.setMinimumHeight(240)
        findings.layout.addWidget(self.issues)
        self.layout.addWidget(findings)
        self.layout.addWidget(label("Versões de drivers são inventariadas; a existência de atualizações não é verificada sem um catálogo oficial do fabricante.", muted=True, wrap=True))
        events = Card("Eventos e inicialização do Windows", "Consulta manual dos últimos 30 erros/críticos de Sistema em 24 horas. Eventos não representam, por si só, um problema atual.")
        self.events_button = button("Consultar eventos e boot", read_events, name="refresh")
        events.layout.addWidget(self.events_button)
        self.boot = label("Duração do boot: ainda não consultada", muted=True, wrap=True)
        events.layout.addWidget(self.boot)
        self.events = DataTable(["Horário", "ID", "Origem", "Mensagem"], 200)
        self.events.setColumnWidth(3, 500)
        events.layout.addWidget(self.events)
        self.layout.addWidget(events)
        alerts = Card("Notificações registradas", "Alertas persistentes respeitam a duração configurada. Alertas críticos são imediatos; repetições têm intervalo mínimo de 5 minutos.")
        alerts.layout.addWidget(button("Atualizar registros", refresh_alerts, name="refresh"))
        self.alerts = DataTable(["Horário", "Gravidade", "Título", "Descrição"], 200)
        self.alerts.setColumnWidth(2, 260)
        self.alerts.setColumnWidth(3, 420)
        alerts.layout.addWidget(self.alerts)
        self.layout.addWidget(alerts)

    def update_data(self, s, settings):
        d = s["diagnosis"]
        self.summary.setText(f"Indicador geral: {d['overall']}/100  •  {d['coverage']}")
        self.scores.fill([[key, (value, f"{value}/100" if value is not None else "—"), "Leitura disponível" if value is not None else "Dados insuficientes"] for key, value in d["scores"].items()])
        self.issues.clear()
        if not d["issues"]:
            self.issues.addTopLevelItem(QTreeWidgetItem(["Nenhum limiar excedido", "Nas leituras e regras disponíveis nesta amostra."]))
        for issue in d["issues"]:
            item = QTreeWidgetItem([f"{issue['severity'].upper()} / {issue['title']}", issue["description"]])
            item.addChild(QTreeWidgetItem(["Possível causa", issue["cause"]]))
            item.addChild(QTreeWidgetItem(["Recomendação", issue["recommendation"]]))
            self.issues.addTopLevelItem(item)
            item.setExpanded(True)

    def show_events(self, result):
        boot = result.get("boot")
        self.boot.setText((f"Último boot registrado: {boot['milliseconds']/1000:.2f} segundos • {boot['time']}" if boot else "Duração do boot indisponível nesta fonte.") + ("\nLimitações: "+"; ".join(result["errors"]) if result.get("errors") else ""))
        self.events.fill([[e["time"], e["id"], e["source"], e.get("message")] for e in result.get("events", [])])

    def show_alerts(self, alerts):
        self.alerts.fill([[(a["timestamp"], datetime.fromtimestamp(a["timestamp"]).strftime("%d/%m %H:%M:%S")), a["severity"], a["title"], a["description"]] for a in alerts])


class BenchmarkPage(Page):
    def __init__(self, start, cancel, refresh):
        super().__init__()
        self.start_callback = start
        self.busy = False
        card = Card("Testes sob seu controle", "Testes opcionais podem aquecer componentes, consumir energia e reduzir a responsividade. Salve seu trabalho e mantenha ventilação adequada.")
        self.kind = QComboBox()
        self.kind.addItems(["CPU", "Memória", "Disco", "Rede"])
        self.duration = QSpinBox()
        self.duration.setRange(3, 60)
        self.duration.setValue(10)
        self.duration.setSuffix(" segundos")
        self.workers = QSpinBox()
        self.workers.setRange(1, min(psutil.cpu_count() or 1, 16))
        self.workers.setSuffix(" worker(s) CPU")
        card.layout.addLayout(row(self.kind, self.duration, self.workers))
        self.folder = QLineEdit()
        self.folder.setPlaceholderText("Pasta para o teste de disco (nenhum arquivo existente será alterado)")
        self.folder_button = button("Escolher pasta", self.choose_folder)
        card.layout.addLayout(row(self.folder, self.folder_button))
        self.note = label("", muted=True, wrap=True)
        card.layout.addWidget(self.note)
        self.start_button = button("Iniciar teste", self.ask_start, primary=True)
        self.cancel_button = button("Cancelar", cancel)
        self.cancel_button.setEnabled(False)
        card.layout.addLayout(row(self.start_button, self.cancel_button))
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        card.layout.addWidget(self.progress)
        self.status = label("Nenhum teste em execução", muted=True, wrap=True)
        card.layout.addWidget(self.status)
        self.layout.addWidget(card)
        self.live = label("Telemetria durante o teste: aguardando", "Badge")
        self.layout.addWidget(self.live)
        results = Card("Histórico de resultados", "Compare condições equivalentes, mesma versão de Python e a mesma quantidade de workers. Disco inclui cache; rede é uma amostra de até 5 MB.")
        results.layout.addWidget(button("Atualizar histórico", refresh, name="refresh"))
        self.table = DataTable(["Data", "Teste", "Resultado", "Duração", "Workers"], 240)
        self.table.itemSelectionChanged.connect(self.show_selected)
        results.layout.addWidget(self.table)
        self.detail = QTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setMinimumHeight(160)
        results.layout.addWidget(self.detail)
        self.plot = pg.PlotWidget()
        self.plot.setMinimumHeight(190)
        self.plot.setMenuEnabled(False)
        results.layout.addWidget(self.plot)
        self.layout.addWidget(results)
        self.results = []
        self.kind.currentTextChanged.connect(self.kind_changed)
        self.workers.valueChanged.connect(self.draw_results)
        self.kind_changed()

    def choose_folder(self):
        chosen = QFileDialog.getExistingDirectory(self, "Pasta para teste temporário")
        if chosen:
            self.folder.setText(chosen)

    def kind_changed(self):
        kind = self.kind.currentText()
        self.workers.setEnabled(kind == "CPU" and not self.busy)
        self.folder.setEnabled(kind == "Disco" and not self.busy)
        self.folder_button.setEnabled(kind == "Disco" and not self.busy)
        notes = {"CPU": "Aritmética Python em processos independentes. Mais workers geram mais carga e calor.",
                 "Memória": "Cópia NumPy com até dois buffers de 64 MiB; influência de caches deve ser considerada.",
                 "Disco": "Cria um arquivo temporário de 64 MiB na pasta escolhida; escrita total limitada a 512 MiB, leitura a 2 GiB. Atingir o limite encerra essa etapa antes da duração escolhida.",
                 "Rede": "Baixa até 5 MB por HTTPS de speed.cloudflare.com. Usa sua conexão e pode consumir franquia. Não envia arquivos locais nem mede upload. O timeout de leitura pode estender a duração."}
        self.note.setText(notes[kind])
        self.draw_results()

    def ask_start(self):
        kind = self.kind.currentText()
        if kind == "Disco" and not self.folder.text().strip():
            self.choose_folder()
            if not self.folder.text().strip():
                return
        text = f"Executar teste de {kind.lower()} por até {self.duration.value()} segundos?\n\n{self.note.text()}\n\nVocê poderá cancelar."
        if QMessageBox.question(self, "Iniciar benchmark", text, QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
            self.start_callback(kind, self.duration.value(), self.folder.text().strip(), self.workers.value())

    def set_busy(self, busy):
        self.busy = busy
        self.start_button.setEnabled(not busy)
        self.cancel_button.setEnabled(busy)
        self.kind.setEnabled(not busy)
        self.duration.setEnabled(not busy)
        self.kind_changed()
        if busy:
            self.progress.setValue(0)
            self.status.setText("Teste em execução…")

    def show_results(self, results):
        self.results = results
        self.table.fill([[(r["timestamp"], datetime.fromtimestamp(r["timestamp"]).strftime("%d/%m %H:%M:%S")), r["kind"],
            (r["result"]["score"], number(r["result"]["score"], " "+r["result"]["unit"], 2)),
            (r["result"].get("duration"), number(r["result"].get("duration"), " s")), r["result"].get("workers", "—")] for r in results])
        self.draw_results()

    def show_selected(self):
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        item = self.table.item(rows[0].row(), 0)
        if item is None:
            return
        timestamp = item.data(Qt.ItemDataRole.UserRole)
        result = next((r for r in self.results if r["timestamp"] == timestamp), None)
        if result:
            self.detail.setPlainText(json.dumps(result["result"], indent=2, ensure_ascii=False))

    def draw_results(self):
        if not hasattr(self, "results"):
            return
        self.plot.clear()
        kind = self.kind.currentText()
        results = [r for r in reversed(self.results) if r["kind"] == kind and
                   (kind != "CPU" or r["result"].get("workers") == self.workers.value())][-20:]
        if results:
            self.plot.addItem(pg.BarGraphItem(x=list(range(1, len(results)+1)), height=[r["result"]["score"] for r in results], width=.55, brush=COLORS["cpu"], pen=None))
        self.plot.setLabel("bottom", "Execuções armazenadas (mais recente à direita)")
        self.plot.setLabel("left", results[-1]["result"]["unit"] if results else "Sem resultados")

    def update_data(self, s, settings):
        from pccontrol.ui.widgets import temperature
        temps = [x["value"] for x in s["sensors"] if x["kind"] == "Temperature"]
        self.live.setText(f"CPU {s['cpu']['usage']:.1f}%  •  RAM {s['memory']['percent']:.1f}%  •  Maior temperatura: {temperature(max(temps) if temps else None, settings)}")
        c = palette(settings["theme"])
        self.plot.setBackground(c["card"])
        for axis in ("left", "bottom"):
            self.plot.getAxis(axis).setTextPen(c["muted"])
            self.plot.getAxis(axis).setPen(c["line"])


class HistoryPage(Page):
    def __init__(self, refresh, csv, pdf, clear, thermal_csv):
        super().__init__()
        self.refresh_callback = refresh
        self.period = QComboBox()
        for text, seconds in [("Última hora", 3600), ("Últimas 24 horas", 86400), ("Últimos 7 dias", 7*86400), ("Últimos 30 dias", 30*86400)]:
            self.period.addItem(text, seconds)
        self.period.setCurrentIndex(1)
        self.period.currentIndexChanged.connect(refresh)
        self.layout.addLayout(row(self.period, button("Atualizar", refresh, name="refresh"),
                                  button("Exportar CSV", csv, name="export"), button("Relatório PDF", pdf, name="export")))
        self.status = label("Carregando registros…", muted=True, wrap=True)
        self.layout.addWidget(self.status)
        card = Card("Utilização ao longo do tempo", "Gravação a cada 5 segundos. Gráficos agregam pontos para exibição; o CSV preserva todas as amostras armazenadas.")
        self.chart = Chart(["CPU", "GPU", "RAM"], [COLORS["cpu"], COLORS["gpu"], COLORS["ram"]], percent=True, height=240, absolute_time=True)
        card.layout.addWidget(self.chart)
        self.layout.addWidget(card)
        thermal = Card("Máximas térmicas registradas", "Maior temperatura entre os sensores disponíveis em cada amostra. Mudanças na cobertura de sensores podem alterar a série.")
        self.sensor_selector = QComboBox()
        self.sensor_selector.addItem("Maior temperatura de todos os sensores", None)
        self.sensor_selector.currentIndexChanged.connect(refresh)
        thermal.layout.addLayout(row(self.sensor_selector, button("CSV de temperaturas", thermal_csv, name="export")))
        self.thermal = Chart(["Temperatura máxima"], [COLORS["ram"]], unit="°C", height=150, absolute_time=True)
        thermal.layout.addWidget(self.thermal)
        self.layout.addWidget(thermal)
        comparison = Card("Comparação com o período anterior", "Períodos sem amostras são indicados como indisponíveis. Tempos de cobertura diferentes limitam a comparação.")
        self.comparison = DataTable(["Indicador", "Período selecionado", "Período anterior"], 280)
        comparison.layout.addWidget(self.comparison)
        self.layout.addWidget(comparison)
        clear_button = button("Apagar histórico de monitoramento", clear)
        clear_button.setObjectName("Danger")
        self.layout.addWidget(clear_button)
        self.layout.addStretch()

    def show_history(self, result, settings):
        rows, current, previous = result["rows"], result["current"], result["previous"]
        local = {**settings, "chart_seconds": self.period.currentData()}
        self.chart.history = deque([(r["timestamp"], [r["cpu"], r["gpu"], r["ram"]]) for r in rows], maxlen=7200)
        sensors = result.get("sensors", [])
        items = [("Maior temperatura de todos os sensores", None)] + [(f"{s.get('hardware') or ''} / {s['name']}", s["sensor_id"]) for s in sensors]
        existing = [(self.sensor_selector.itemText(i), self.sensor_selector.itemData(i)) for i in range(self.sensor_selector.count())]
        if items != existing:
            selected = self.sensor_selector.currentData()
            self.sensor_selector.blockSignals(True)
            self.sensor_selector.clear()
            for name, value in items:
                self.sensor_selector.addItem(name, value)
            index = self.sensor_selector.findData(selected)
            self.sensor_selector.setCurrentIndex(max(0, index))
            self.sensor_selector.blockSignals(False)
        if self.sensor_selector.currentData() and result.get("sensor_rows") is not None:
            thermal_rows = [(r["timestamp"], [r["value"]]) for r in result["sensor_rows"]]
        else:
            thermal_rows = [(r["timestamp"], [r["temperature"]]) for r in rows]
        self.thermal.history = deque(thermal_rows, maxlen=7200)
        # Clear old curves even when the new selected period contains no rows.
        for chart in (self.chart, self.thermal):
            for curve in chart.curves:
                curve.setData([], [])
            chart.draw(local)
        self.status.setText(f"{current['count']} amostras no período • Atualizado em {datetime.now():%H:%M:%S}" if current["count"] else "Nenhuma amostra salva neste período. Deixe o monitoramento ativo para formar o histórico.")
        definitions = [("Amostras", "count", ""), ("CPU média", "cpu_avg", "%"), ("Pico de CPU", "cpu_peak", "%"),
                       ("RAM média", "ram_avg", "%"), ("Pico de RAM", "ram_peak", "%"), ("Pico de GPU", "gpu_peak", "%"),
                       ("Máxima térmica", "temp_peak", " °C")]
        self.comparison.fill([[name, (current[key], temperature(current[key], settings) if key == "temp_peak" else number(current[key], unit)), (previous[key], temperature(previous[key], settings) if key == "temp_peak" else number(previous[key], unit))] for name, key, unit in definitions] +
            [["Início das amostras", datetime.fromtimestamp(current["first"]).strftime("%d/%m %H:%M") if current["first"] else "—",
              datetime.fromtimestamp(previous["first"]).strftime("%d/%m %H:%M") if previous["first"] else "—"]])

    def update_data(self, s, settings):
        pass
