from __future__ import annotations

import csv
from datetime import datetime
import json
from pathlib import Path
from xml.sax.saxutils import escape


def export_csv(database, path: str, since: float):
    fields = ["timestamp", "cpu", "gpu", "ram", "disk", "download", "upload", "temperature", "cpu_frequency", "read_rate", "write_rate"]
    with Path(path).open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=["data_hora_local", *fields])
        writer.writeheader()
        for row in database.export_rows(since):
            writer.writerow({"data_hora_local": datetime.fromtimestamp(row["timestamp"]).isoformat(), **row})
    return path


def export_hardware(snapshot: dict, path: str):
    payload = {"generated_at": datetime.now().isoformat(), "basic": snapshot["basic"],
               "inventory": snapshot["inventory"], "sensors": snapshot["sensors"],
               "gpus": snapshot["gpus"], "battery": snapshot["battery"], "sources": snapshot["sources"]}
    Path(path).write_text(json.dumps(payload, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    return path


def export_temperature_csv(database, path: str, since: float):
    with Path(path).open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=["data_hora_local", "timestamp", "sensor_id", "name", "hardware", "celsius"])
        writer.writeheader()
        for item in database.export_temperature_rows(since):
            writer.writerow({"data_hora_local": datetime.fromtimestamp(item["timestamp"]).isoformat(), **item})
    return path


def export_pdf(snapshot: dict, database, path: str, smart: dict | None = None):
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, KeepTogether

    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="SmallPC", fontSize=8, leading=12, textColor=colors.HexColor("#415066"), alignment=TA_LEFT))
    styles["Title"].textColor = colors.HexColor("#0b8198")
    doc = SimpleDocTemplate(path, pagesize=(21*cm, 29.7*cm), rightMargin=1.6*cm, leftMargin=1.6*cm, topMargin=1.5*cm, bottomMargin=1.5*cm)
    story = []

    def p(value, style="SmallPC"):
        return Paragraph(escape(str(value if value is not None else "Não disponível")).replace("\n", "<br/>"), styles[style])

    def section(title):
        story.extend([Spacer(1, .35*cm), p(title, "Heading2")])

    def table(rows):
        if not rows:
            story.append(p("Não disponível nesta fonte."))
            return
        t = Table([[p(a), p(b)] for a, b in rows], colWidths=[5.3*cm, 12.2*cm], hAlign="LEFT")
        t.setStyle(TableStyle([("VALIGN", (0,0), (-1,-1), "TOP"), ("ROWBACKGROUNDS", (0,0), (-1,-1), [colors.HexColor("#f0f5f8"), colors.white]), ("BOTTOMPADDING", (0,0), (-1,-1), 7), ("TOPPADDING", (0,0), (-1,-1), 7)]))
        story.append(t)

    story.extend([p("PC CONTROL", "Title"), p("Relatório de hardware e saúde", "Heading2"),
                  p(f"Gerado em {datetime.now():%d/%m/%Y %H:%M:%S} • {snapshot['basic']['hostname']}"),
                  p("Dados locais observados no instante da coleta. Ausência de alertas não garante ausência de falhas. Valores ausentes não foram estimados.")])
    section("Visão geral")
    table([( "Sistema", snapshot["basic"]["platform"]), ("CPU", f"{snapshot['cpu']['usage']:.1f}%"),
           ("Memória", f"{snapshot['memory']['percent']:.1f}% • {snapshot['memory']['total']/1024**3:.1f} GiB físicos"),
           ("Tempo ligado", f"{snapshot['uptime']/3600:.1f} horas"), ("Processos", snapshot["process_count"]),
           ("Indicador de saúde", f"{snapshot['diagnosis']['overall']}/100 • {snapshot['diagnosis']['coverage']}")])
    section("Diagnóstico e limitações")
    for issue in snapshot["diagnosis"]["issues"]:
        story.append(KeepTogether([p(f"{issue['severity'].upper()} — {issue['title']}", "Heading3"), p(issue["description"]), p(f"Possível causa: {issue['cause']}"), p(f"Recomendação: {issue['recommendation']}")]))
    if not snapshot["diagnosis"]["issues"]:
        story.append(p("Nenhum limiar de alerta excedido na amostra disponível."))
    for line in snapshot["diagnosis"]["limitations"]:
        story.append(p(line))
    section("Sensores disponíveis")
    table([(f"{s.get('hardware') or ''} / {s['name']}", f"{s['value']} ({s['kind']}) • {s['source']}") for s in snapshot["sensors"]])
    section("Volumes")
    table([(v["mount"], f"{v['total']/1024**3:.1f} GiB • {v['free']/1024**3:.1f} GiB livres • {v['filesystem']}") for v in snapshot["disk"]["volumes"]])
    for category, records in snapshot["inventory"].items():
        if not isinstance(records, list) or not records or not isinstance(records[0], dict):
            continue
        section(f"Inventário / {category}")
        for index, item in enumerate(records, 1):
            story.append(p(f"Dispositivo {index}", "Heading3"))
            table([(key, json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else value) for key, value in item.items()])
    if smart:
        section("Última leitura SMART")
        for device in smart.get("devices", []):
            data = device["data"]
            table([(device["device"], json.dumps({k: data.get(k) for k in ("model_name", "smart_status", "temperature", "power_on_time", "nvme_smart_health_information_log")}, ensure_ascii=False))])
        for error in smart.get("errors", []):
            story.append(p(error))
    section("Histórico armazenado / últimas 24 horas")
    import time
    summary = database.summary(time.time()-86400)
    table([(key, round(value, 2) if isinstance(value, float) else value) for key, value in summary.items()])
    samples = database.history(time.time()-86400, limit=240)
    if len(samples) > 1:
        from reportlab.graphics.shapes import Drawing, String
        from reportlab.graphics.charts.lineplots import LinePlot
        drawing = Drawing(490, 175)
        plot = LinePlot()
        plot.x, plot.y, plot.width, plot.height = 32, 30, 440, 120
        first = samples[0]["timestamp"]
        series = []
        series_colors = []
        for key, color in [("cpu", "#159cb9"), ("gpu", "#8164d9"), ("ram", "#bc8129")]:
            points = [((r["timestamp"]-first)/3600, r[key]) for r in samples if r[key] is not None]
            if points:
                series.append(points)
                series_colors.append(colors.HexColor(color))
        plot.data = series
        plot.yValueAxis.valueMin, plot.yValueAxis.valueMax = 0, 100
        plot.yValueAxis.valueStep = 25
        for i, color in enumerate(series_colors):
            plot.lines[i].strokeColor = color
            plot.lines[i].strokeWidth = 1.3
        drawing.add(plot)
        drawing.add(String(35, 5, "Horas desde a primeira amostra do período • CPU ciano / GPU roxo / RAM âmbar", fontSize=8))
        story.extend([Spacer(1, .25*cm), drawing])

    def footer(canvas, document):
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#607086"))
        canvas.drawString(1.6*cm, .8*cm, "PC CONTROL • Relatório local • Unidades de temperatura: Celsius")
        canvas.drawRightString(19.4*cm, .8*cm, str(document.page))

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return path
