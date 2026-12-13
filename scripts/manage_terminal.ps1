# PowerShell 统一包装脚本：水源分析终端进程管理中枢
param (
    [Parameter(Position = 0, Mandatory = $true)]
    [ValidateSet("start", "stop", "restart", "status", "schedule-install", "schedule-remove", "schedule-status")]
    [string]$Action,

    [int]$Port = 8765,
    [string]$HostAddress = "127.0.0.1",
    [switch]$Open,
    [switch]$ManualOnly,
    [switch]$Wake,
    [switch]$DryRun
)

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = Split-Path -Parent $ScriptDir
$PythonScript = Join-Path $ScriptDir "manage_terminal.py"

if ($Action -like "schedule-*") {
    $ArgsList = @($PythonScript, $Action)
    if ($Wake) { $ArgsList += "--wake" }
    if ($DryRun) { $ArgsList += "--dry-run" }
    python @ArgsList
    exit $LASTEXITCODE
}

$ArgsList = @($PythonScript, $Action, "--port", $Port, "--host", $HostAddress)
if ($Open) {
    $ArgsList += "--open"
}
if ($ManualOnly) {
    $ArgsList += "--manual-only"
}

python @ArgsList
exit $LASTEXITCODE
