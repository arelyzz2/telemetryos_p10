# Validates Telegram, discovers the most recent private chat, sends a test message,
# then runs an isolated backend CPU-alert check. Credentials stay in process memory.
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'

function Invoke-TelegramApi {
    param(
        [Parameter(Mandatory)][string]$Token,
        [Parameter(Mandatory)][string]$Method,
        [hashtable]$Body
    )

    $uri = "https://api.telegram.org/bot${Token}/${Method}"
    try {
        if ($PSBoundParameters.ContainsKey('Body')) {
            return Invoke-RestMethod -Uri $uri -Method Post -ContentType 'application/json' `
                -Body ($Body | ConvertTo-Json -Compress) -TimeoutSec 20
        }
        return Invoke-RestMethod -Uri $uri -Method Get -TimeoutSec 20
    }
    catch {
        $status = 'sin respuesta HTTP'
        if ($_.Exception.Response -and $_.Exception.Response.StatusCode) {
            $status = [string][int]$_.Exception.Response.StatusCode
        }
        throw "Telegram rechazó la solicitud o no respondió (HTTP $status). Se omitieron detalles sensibles."
    }
}

$secureToken = Read-Host 'Token del bot (entrada oculta)' -AsSecureString
$bstr = [IntPtr]::Zero
$token = $null
$oldToken = $env:TELEGRAM_BOT_TOKEN
$oldChatId = $env:TELEGRAM_CHAT_ID
$oldDb = $env:TELEMETRY_DB
$tempDb = Join-Path ([System.IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString() + '.db')
try {
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureToken)
    $token = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr).Trim()
    if (-not $token -or $token -notmatch '^\d+:[A-Za-z0-9_-]+$') {
        throw 'Formato de token inesperado.'
    }

    $me = Invoke-TelegramApi -Token $token -Method 'getMe'
    if (-not $me.ok) { throw 'Telegram no confirmó el bot.' }
    Write-Host 'getMe: correcto; token válido.' -ForegroundColor Green

    $updates = Invoke-TelegramApi -Token $token -Method 'getUpdates'
    $privateChats = @{}
    foreach ($update in @($updates.result)) {
        foreach ($property in @('message', 'edited_message')) {
            $message = $update.$property
            if ($message -and $message.chat -and $message.chat.type -eq 'private') {
                $id = [string]$message.chat.id
                if (-not $privateChats.ContainsKey($id) -or $update.update_id -gt $privateChats[$id].update_id) {
                    $privateChats[$id] = [pscustomobject]@{ id = $id; update_id = $update.update_id }
                }
            }
        }
    }
    if ($privateChats.Count -eq 0) {
        throw 'getUpdates no encontró un chat privado. Envía /start al bot y vuelve a ejecutar este script.'
    }
    $chat = @($privateChats.Values | Sort-Object update_id -Descending)[0]
    $chatId = [string]$chat.id
    Write-Host 'getUpdates: Chat ID privado recuperado automáticamente.' -ForegroundColor Green

    $test = Invoke-TelegramApi -Token $token -Method 'sendMessage' -Body @{
        chat_id = $chatId
        text = 'Prueba de TelemetryOS: conexión de Telegram correcta.'
    }
    if (-not $test.ok) { throw 'Telegram no aceptó el mensaje de prueba.' }
    Write-Host 'Mensaje de prueba: enviado.' -ForegroundColor Green

    # Configure only this process and its temporary Python child; restore on exit.
    $env:TELEGRAM_BOT_TOKEN = $token
    $env:TELEGRAM_CHAT_ID = $chatId
    $env:TELEMETRY_DB = $tempDb
    $harness = @'
import backend.main as main
from backend import database
from backend.alerts import AlertEngine
from backend.models import MetricIn

sent = []
real_notify = main.notify_critical_alert
def counted_notify(alert):
    result = real_notify(alert)
    sent.append((alert["type"], result))
    return result
main.notify_critical_alert = counted_notify
database.init_db()
main.engine = AlertEngine()

for cpu in (90, 91, 92, 95, 99, 98, 97, 96):
    main.receive_metrics(MetricIn(
        hostname="telegram-integration-check", cpu_percent=cpu,
        memory_percent=40, disk_percent=50,
        network_rx_bytes=1000, network_tx_bytes=500,
    ))
alerts = database.list_alerts(100, None, "telegram-integration-check")
assert len(alerts) == 1, f"se esperaba 1 alerta crítica; se encontraron {len(alerts)}"
assert len(sent) == 1 and sent[0][1] is True, f"envío Telegram inesperado: {sent!r}"
print("CPU crítica: alerta generada y notificada una vez.")
print("Duplicados: 0 con 5 mediciones adicionales mientras seguía activa.")
'@
    Push-Location (Split-Path -Parent $PSScriptRoot)
    try {
        $python = Join-Path (Split-Path -Parent $PSScriptRoot) '.venv\Scripts\python.exe'
        if (-not (Test-Path -LiteralPath $python)) { $python = 'python' }
        & $python -c $harness
        if ($LASTEXITCODE -ne 0) { throw 'Falló la prueba de integración del backend.' }
    }
    finally { Pop-Location }
}
finally {
    $env:TELEGRAM_BOT_TOKEN = $oldToken
    $env:TELEGRAM_CHAT_ID = $oldChatId
    $env:TELEMETRY_DB = $oldDb
    if (Test-Path -LiteralPath $tempDb) { Remove-Item -LiteralPath $tempDb -Force -ErrorAction SilentlyContinue }
    if (Test-Path -LiteralPath ($tempDb + '-wal')) { Remove-Item -LiteralPath ($tempDb + '-wal') -Force -ErrorAction SilentlyContinue }
    if (Test-Path -LiteralPath ($tempDb + '-shm')) { Remove-Item -LiteralPath ($tempDb + '-shm') -Force -ErrorAction SilentlyContinue }
    if ($bstr -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
    if ($secureToken) { $secureToken.Dispose() }
    $token = $null
    $chatId = $null
}
