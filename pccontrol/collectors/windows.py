from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import subprocess


def powershell(script: str, timeout: int = 25):
    if os.name != "nt":
        raise OSError("Consulta disponível apenas no Windows")
    prefix = "[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new(); $ProgressPreference='SilentlyContinue'; "
    encoded = base64.b64encode((prefix + script).encode("utf-16-le")).decode("ascii")
    result = subprocess.run(
        ["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-OutputFormat", "Text", "-EncodedCommand", encoded],
        capture_output=True, timeout=timeout, creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.decode("utf-8", errors="replace").strip()[-1000:] or "Falha na consulta do Windows")
    output = result.stdout.decode("utf-8-sig", errors="replace").strip()
    return json.loads(output) if output else None


def query_file(name: str, timeout=40):
    return powershell(Path(__file__).with_name(name).read_text(encoding="utf-8"), timeout)


def windows_events():
    return powershell(r"""
    $result = @{events=@(); boot=$null; errors=@()}
    try {
        $result.events = @(Get-WinEvent -FilterHashtable @{LogName='System';Level=1,2;StartTime=(Get-Date).AddDays(-1)} -MaxEvents 30 -ErrorAction Stop | ForEach-Object {
            @{time=$_.TimeCreated.ToString('o'); id=$_.Id; source=$_.ProviderName; message=$_.Message}
        })
    } catch { $result.errors += $_.Exception.Message }
    try {
        $e = Get-WinEvent -FilterHashtable @{LogName='Microsoft-Windows-Diagnostics-Performance/Operational';Id=100} -MaxEvents 1 -ErrorAction Stop
        $xml = [xml]$e.ToXml()
        $d = $xml.Event.EventData.Data | Where-Object {$_.Name -eq 'BootTime'}
        if ($d) { $result.boot = @{milliseconds=[double]$d.'#text'; time=$e.TimeCreated.ToString('o')} }
    } catch { $result.errors += $_.Exception.Message }
    $result | ConvertTo-Json -Depth 6 -Compress
    """, 25)


def ping_host(host: str, count=4) -> dict:
    import re
    if not re.fullmatch(r"[a-zA-Z0-9.:%_-]{1,253}", host):
        raise ValueError("Informe um IP ou nome de host, sem URL")
    # JSON is UTF-8 encoded before crossing the PowerShell boundary.
    encoded = base64.b64encode(json.dumps(host).encode()).decode()
    return powershell("$hostName = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('" + encoded + "')) | ConvertFrom-Json; " + r"""
        $p = [System.Net.NetworkInformation.Ping]::new()
        $times = @(); $lost = 0
        try {
            for ($i=0; $i -lt COUNT; $i++) {
                try { $r=$p.Send($hostName,1200); if($r.Status -eq 'Success') { $times += [double]$r.RoundtripTime } else {$lost++} }
                catch {$lost++}
            }
        } finally {$p.Dispose()}
        @{host=$hostName; sent=COUNT; received=$times.Count; loss=($lost*100.0/COUNT); average_ms=if($times.Count){($times|Measure-Object -Average).Average}else{$null}; samples=$times; timestamp=[DateTimeOffset]::UtcNow.ToUnixTimeSeconds()} | ConvertTo-Json -Compress
        """.replace("COUNT", str(max(1, min(count, 20)))), 35)
