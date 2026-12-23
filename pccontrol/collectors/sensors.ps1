$result = @{sensors=@(); providers=@(); errors=@()}
foreach ($ns in @('root/LibreHardwareMonitor','root/OpenHardwareMonitor')) {
    try {
        $hardware = @{}
        Get-CimInstance -Namespace $ns -ClassName Hardware -ErrorAction Stop | ForEach-Object { $hardware[$_.Identifier] = $_.Name }
        $items = @(Get-CimInstance -Namespace $ns -ClassName Sensor -ErrorAction Stop | Where-Object {$null -ne $_.Value} | ForEach-Object {
            @{id=$_.Identifier; name=$_.Name; hardware=$hardware[$_.Parent]; parent=$_.Parent; kind=$_.SensorType; value=[double]$_.Value; minimum=$_.Min; maximum=$_.Max; source=$ns}
        })
        $result.sensors += $items
        $result.providers += $ns
        if ($items.Count -gt 0) { break }
    } catch { $result.errors += "$ns indisponivel" }
}
$result | ConvertTo-Json -Depth 5 -Compress
