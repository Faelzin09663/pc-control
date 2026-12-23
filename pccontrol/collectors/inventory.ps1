$ErrorActionPreference = 'Stop'
$result = @{ collected_at=(Get-Date).ToUniversalTime().ToString('o'); errors=@() }
function Read-Cim($key, $class, $fields, $namespace='root/cimv2') {
    try { $result[$key] = @(Get-CimInstance -Namespace $namespace -ClassName $class -ErrorAction Stop | Select-Object -Property $fields) }
    catch { $result[$key]=@(); $result.errors += "$key : $($_.Exception.Message)" }
}
Read-Cim 'computer' 'Win32_ComputerSystem' @('Manufacturer','Model','Name','TotalPhysicalMemory','SystemType')
Read-Cim 'os' 'Win32_OperatingSystem' @('Caption','Version','BuildNumber','OSArchitecture','LastBootUpTime')
Read-Cim 'cpu' 'Win32_Processor' @('Name','Manufacturer','NumberOfCores','NumberOfLogicalProcessors','MaxClockSpeed','L2CacheSize','L3CacheSize','SocketDesignation','Architecture')
Read-Cim 'motherboard' 'Win32_BaseBoard' @('Manufacturer','Product','Version','SerialNumber')
Read-Cim 'bios' 'Win32_BIOS' @('Manufacturer','SMBIOSBIOSVersion','ReleaseDate','Version')
Read-Cim 'gpu' 'Win32_VideoController' @('Name','AdapterCompatibility','DriverVersion','DriverDate','VideoProcessor','PNPDeviceID','CurrentHorizontalResolution','CurrentVerticalResolution','CurrentRefreshRate','Status')
Read-Cim 'memory_modules' 'Win32_PhysicalMemory' @('Manufacturer','PartNumber','Capacity','Speed','ConfiguredClockSpeed','SMBIOSMemoryType','DeviceLocator','BankLabel','SerialNumber')
Read-Cim 'physical_disks' 'Win32_DiskDrive' @('Index','Model','Manufacturer','Size','InterfaceType','MediaType','SerialNumber','DeviceID','Status','FirmwareRevision')
Read-Cim 'monitors' 'Win32_DesktopMonitor' @('Name','MonitorManufacturer','ScreenWidth','ScreenHeight','PNPDeviceID','Status')
Read-Cim 'audio' 'Win32_SoundDevice' @('Name','Manufacturer','Status')
Read-Cim 'battery' 'Win32_Battery' @('Name','BatteryStatus','DesignCapacity','FullChargeCapacity','EstimatedChargeRemaining','EstimatedRunTime')
try {
    $result.usb = @(Get-CimInstance Win32_PnPEntity -Filter "PNPDeviceID LIKE 'USB%'" | Select-Object Name,Manufacturer,PNPDeviceID,Status)
} catch { $result.usb=@(); $result.errors += "USB: $($_.Exception.Message)" }
try {
    $result.network_config = @(Get-CimInstance Win32_NetworkAdapterConfiguration -Filter 'IPEnabled=True' | Select-Object Description,MACAddress,IPAddress,DefaultIPGateway,DNSServerSearchOrder,DHCPEnabled)
} catch { $result.network_config=@(); $result.errors += "Rede: $($_.Exception.Message)" }
try {
    $result.storage = @(Get-PhysicalDisk | ForEach-Object {
        $disk = $_
        $reliability = $null
        try { $reliability = $disk | Get-StorageReliabilityCounter -ErrorAction Stop | Select-Object Temperature,TemperatureMax,PowerOnHours,ReadErrorsTotal,ReadErrorsUncorrected,WriteErrorsTotal,WriteErrorsUncorrected,Wear } catch {}
        @{DeviceId=$disk.DeviceId; FriendlyName=$disk.FriendlyName; MediaType=[string]$disk.MediaType; BusType=[string]$disk.BusType; Size=$disk.Size; HealthStatus=[string]$disk.HealthStatus; OperationalStatus=[string]$disk.OperationalStatus; Reliability=$reliability}
    })
} catch { $result.storage=@(); $result.errors += "Storage: $($_.Exception.Message)" }
try {
    $result.disk_map = @(Get-CimInstance Win32_DiskDrive | ForEach-Object {
        $drive=$_
        Get-CimAssociatedInstance -InputObject $drive -Association Win32_DiskDriveToDiskPartition | ForEach-Object {
            Get-CimAssociatedInstance -InputObject $_ -Association Win32_LogicalDiskToPartition | ForEach-Object {
                @{index=$drive.Index; mount=$_.DeviceID; model=$drive.Model}
            }
        }
    })
} catch { $result.disk_map=@(); $result.errors += "Mapeamento: $($_.Exception.Message)" }
$result | ConvertTo-Json -Depth 9 -Compress
