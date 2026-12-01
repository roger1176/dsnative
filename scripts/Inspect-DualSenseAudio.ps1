# Read-only inventory of the composite DualSense exported through usbip-win2.
# Run after USB/IP attach and before launching the game.
$ErrorActionPreference = 'Stop'

function Get-DevicePropertyData {
    param([string]$DeviceId, [string]$KeyName)
    $property = Get-PnpDeviceProperty -InstanceId $DeviceId -KeyName $KeyName -ErrorAction SilentlyContinue
    if ($property) { $property.Data }
}

function Get-DeviceAncestors {
    param([string]$DeviceId)
    $current = $DeviceId
    for ($depth = 0; $depth -lt 16; $depth++) {
        $parent = Get-DevicePropertyData $current 'DEVPKEY_Device_Parent'
        if (-not $parent -or $parent -eq $current) { break }
        $parent
        $current = $parent
    }
}

$roots = @(Get-PnpDevice -PresentOnly | Where-Object {
    $_.InstanceId -match '^USB\\VID_054C&PID_0CE6\\' -and
    (Get-DevicePropertyData $_.InstanceId 'DEVPKEY_Device_Service') -eq 'usbccgp' -and
    @(Get-DeviceAncestors $_.InstanceId | Where-Object {
        (Get-DevicePropertyData $_ 'DEVPKEY_Device_Service') -eq 'usbip2_ude'
    }).Count -gt 0
})
if ($roots.Count -ne 1) {
    throw "Esperado exatamente um DualSense USB composto sob usbip-win2. Encontrados: $($roots.Count)."
}

$root = $roots[0]
$container = Get-DevicePropertyData $root.InstanceId 'DEVPKEY_Device_ContainerId'
if (-not $container -or $container -eq [guid]::Empty) {
    throw 'A raiz USB virtual ainda está sem ContainerId.'
}

$hardwareChildren = @(Get-PnpDevice -PresentOnly -Class HIDClass,Media | Where-Object {
    $_.Status -eq 'OK' -and @(Get-DeviceAncestors $_.InstanceId) -contains $root.InstanceId
})
$hid = @($hardwareChildren | Where-Object { $_.Class -eq 'HIDClass' })
$media = @($hardwareChildren | Where-Object { $_.Class -eq 'Media' })
$endpoints = @(Get-PnpDevice -PresentOnly -Class AudioEndpoint | Where-Object {
    (Get-DevicePropertyData $_.InstanceId 'DEVPKEY_Device_ContainerId') -eq $container
})

$inventory = @($root) + $hardwareChildren + $endpoints
$inventory | Select-Object Status, Class, FriendlyName, InstanceId, @{
    Name = 'ContainerId'
    Expression = { Get-DevicePropertyData $_.InstanceId 'DEVPKEY_Device_ContainerId' }
} | Format-List

if (-not $hid -or -not $media) {
    throw 'A árvore PnP virtual ainda não combina HID e Media sob a mesma raiz USB.'
}
$otherContainer = @($hardwareChildren | Where-Object {
    (Get-DevicePropertyData $_.InstanceId 'DEVPKEY_Device_ContainerId') -ne $container
})
if ($otherContainer) {
    throw 'Uma função filha HID ou Media pertence a outro container.'
}
$healthyEndpoints = @($endpoints | Where-Object { $_.Status -eq 'OK' })
if ($healthyEndpoints.Count -lt 2) {
    throw 'Esperados dois endpoints de áudio disponíveis no mesmo container, para reprodução e captura.'
}
Write-Output "Associação PnP verificada para $container."
