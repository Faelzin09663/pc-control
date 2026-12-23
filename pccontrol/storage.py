from __future__ import annotations

from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
import time


class Database:
    def __init__(self, path: Path):
        self.path = path
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS samples (
                    timestamp REAL PRIMARY KEY, cpu REAL, gpu REAL, ram REAL,
                    disk REAL, download REAL, upload REAL, temperature REAL,
                    cpu_frequency REAL, read_rate REAL, write_rate REAL
                );
                CREATE TABLE IF NOT EXISTS alerts (
                    id INTEGER PRIMARY KEY, timestamp REAL, severity TEXT,
                    title TEXT, description TEXT
                );
                CREATE TABLE IF NOT EXISTS benchmarks (
                    id INTEGER PRIMARY KEY, timestamp REAL, kind TEXT, result TEXT
                );
                CREATE TABLE IF NOT EXISTS inventory (
                    id INTEGER PRIMARY KEY CHECK(id=1), timestamp REAL, data TEXT
                );
                CREATE TABLE IF NOT EXISTS thermal_sensors (
                    sensor_id TEXT PRIMARY KEY, name TEXT, hardware TEXT, last_seen REAL
                );
                CREATE TABLE IF NOT EXISTS thermal_samples (
                    sensor_id TEXT, timestamp REAL, value REAL NOT NULL,
                    PRIMARY KEY(sensor_id, timestamp)
                );
                CREATE INDEX IF NOT EXISTS thermal_time ON thermal_samples(timestamp);
            """)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def add_sample(self, s: dict):
        gpu = next((g.get("usage") for g in s["gpus"] if g.get("usage") is not None), None)
        temps = [x["value"] for x in s["sensors"] if x.get("kind") == "Temperature" and x.get("value") is not None]
        with self.connect() as db:
            db.execute("INSERT OR REPLACE INTO samples VALUES(?,?,?,?,?,?,?,?,?,?,?)", (
                s["timestamp"], s["cpu"]["usage"], gpu, s["memory"]["percent"],
                s["disk"]["usage"], s["network"]["download"], s["network"]["upload"],
                max(temps) if temps else None, s["cpu"]["frequency"],
                s["disk"]["read_rate"], s["disk"]["write_rate"],
            ))
            for sensor in s["sensors"]:
                if sensor.get("kind") != "Temperature" or sensor.get("value") is None:
                    continue
                db.execute("INSERT OR REPLACE INTO thermal_sensors VALUES(?,?,?,?)",
                           (sensor["id"], sensor["name"], sensor.get("hardware"), s["timestamp"]))
                db.execute("INSERT OR REPLACE INTO thermal_samples VALUES(?,?,?)",
                           (sensor["id"], s["timestamp"], sensor["value"]))

    def list_sensors(self) -> list[dict]:
        with self.connect() as db:
            return [dict(row) for row in db.execute("SELECT * FROM thermal_sensors ORDER BY hardware,name")]

    def thermal_history(self, sensor_id: str, since: float, until: float | None = None, limit=2000) -> list[dict]:
        until = until or time.time()
        with self.connect() as db:
            parameters = (sensor_id, since, until)
            first = db.execute("SELECT timestamp FROM thermal_samples WHERE sensor_id=? AND timestamp BETWEEN ? AND ? ORDER BY timestamp LIMIT 1", parameters).fetchone()
            last = db.execute("SELECT timestamp FROM thermal_samples WHERE sensor_id=? AND timestamp BETWEEN ? AND ? ORDER BY timestamp DESC LIMIT 1", parameters).fetchone()
            bucket = max(1, (last[0]-first[0])/max(1, limit)) if first and last else 1
            return [dict(row) for row in db.execute("""SELECT MIN(timestamp) AS timestamp, MAX(value) AS value
                FROM thermal_samples WHERE sensor_id=? AND timestamp BETWEEN ? AND ?
                GROUP BY CAST((timestamp-?)/? AS INTEGER) ORDER BY timestamp""", (sensor_id, since, until, since, bucket))]

    def export_temperature_rows(self, since: float):
        with self.connect() as db:
            cursor = db.execute("""SELECT t.timestamp,t.sensor_id,s.name,s.hardware,t.value AS celsius
                FROM thermal_samples t LEFT JOIN thermal_sensors s ON t.sensor_id=s.sensor_id
                WHERE t.timestamp >= ? ORDER BY t.timestamp,t.sensor_id""", (since,))
            while rows := cursor.fetchmany(1000):
                for row in rows:
                    yield dict(row)

    def history(self, since: float, until: float | None = None, limit: int = 2000) -> list[dict]:
        until = until or time.time()
        with self.connect() as db:
            # Aggregate into time buckets; never load an unbounded query into the GUI.
            first = db.execute("SELECT timestamp FROM samples WHERE timestamp BETWEEN ? AND ? ORDER BY timestamp LIMIT 1", (since, until)).fetchone()
            last = db.execute("SELECT timestamp FROM samples WHERE timestamp BETWEEN ? AND ? ORDER BY timestamp DESC LIMIT 1", (since, until)).fetchone()
            span = last[0]-first[0] if first and last else 0
            bucket = max(1, span / max(1, limit))
            rows = db.execute("""SELECT MIN(timestamp) AS timestamp,
                AVG(cpu) AS cpu, AVG(gpu) AS gpu, AVG(ram) AS ram,
                AVG(disk) AS disk, AVG(download) AS download, AVG(upload) AS upload,
                MAX(temperature) AS temperature, AVG(cpu_frequency) AS cpu_frequency,
                AVG(read_rate) AS read_rate, AVG(write_rate) AS write_rate
                FROM samples WHERE timestamp BETWEEN ? AND ?
                GROUP BY CAST((timestamp - ?) / ? AS INTEGER) ORDER BY timestamp""",
                (since, until, since, bucket)).fetchall()
            return [dict(row) for row in rows]

    def summary(self, since: float, until: float | None = None) -> dict:
        with self.connect() as db:
            row = db.execute("""SELECT COUNT(*) AS count, AVG(cpu) AS cpu_avg,
                MAX(cpu) AS cpu_peak, AVG(ram) AS ram_avg, MAX(ram) AS ram_peak,
                MAX(gpu) AS gpu_peak, MAX(temperature) AS temp_peak,
                MIN(timestamp) AS first, MAX(timestamp) AS last
                FROM samples WHERE timestamp BETWEEN ? AND ?""", (since, until or time.time())).fetchone()
            return dict(row)

    def export_rows(self, since: float):
        with self.connect() as db:
            cursor = db.execute("SELECT * FROM samples WHERE timestamp >= ? ORDER BY timestamp", (since,))
            while rows := cursor.fetchmany(1000):
                for row in rows:
                    yield dict(row)

    def save_inventory(self, data: dict):
        with self.connect() as db:
            db.execute("INSERT OR REPLACE INTO inventory VALUES(1,?,?)", (time.time(), json.dumps(data, ensure_ascii=False)))

    def add_alert(self, issue: dict):
        with self.connect() as db:
            db.execute("INSERT INTO alerts(timestamp,severity,title,description) VALUES(?,?,?,?)",
                       (time.time(), issue["severity"], issue["title"], issue["description"]))

    def alerts(self, limit=200) -> list[dict]:
        with self.connect() as db:
            return [dict(r) for r in db.execute("SELECT * FROM alerts ORDER BY timestamp DESC LIMIT ?", (limit,))]

    def add_benchmark(self, kind: str, result: dict):
        with self.connect() as db:
            db.execute("INSERT INTO benchmarks(timestamp,kind,result) VALUES(?,?,?)", (time.time(), kind, json.dumps(result)))

    def benchmarks(self) -> list[dict]:
        with self.connect() as db:
            return [{**dict(r), "result": json.loads(r["result"])} for r in db.execute("SELECT * FROM benchmarks ORDER BY timestamp DESC LIMIT 100")]

    def prune(self, days: int):
        cutoff = time.time() - days * 86400
        with self.connect() as db:
            db.execute("DELETE FROM samples WHERE timestamp < ?", (cutoff,))
            db.execute("DELETE FROM alerts WHERE timestamp < ?", (cutoff,))
            db.execute("DELETE FROM thermal_samples WHERE timestamp < ?", (cutoff,))
            db.execute("DELETE FROM thermal_sensors WHERE last_seen < ?", (cutoff,))

    def clear_samples(self):
        with self.connect() as db:
            db.execute("DELETE FROM samples")
            db.execute("DELETE FROM thermal_samples")
            db.execute("DELETE FROM thermal_sensors")
