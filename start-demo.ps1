<#
.SYNOPSIS
    Start AURA for the local presentation: development mode, local demo inbox enabled,
    fixed installation paths, port and base URL.

.DESCRIPTION
    Uses an EXISTING installation only. It never creates or regenerates keys, never
    initializes or resets a database, and never confirms accounts. Settings are applied to
    this PowerShell session only while the server runs and are restored when it stops
    (Ctrl+C). No credential is stored in this file.

.PARAMETER Installation
    main      (default) instance\aura.db with keys in %LOCALAPPDATA%\AURA, port 5000
    separate  the separate demonstration installation in %LOCALAPPDATA%\AURA-demo, port 5077

.PARAMETER Groq
    Use the GroqCloud provider (hosted, external). Prompts for the API key with hidden input
    unless GROQ_API_KEY is already set in this session. Without -Groq the offline
    FakeProvider is used and no key is passed to the server.

.PARAMETER OpenLink
    Do not start a server: open the newest confirmation or reset link of this installation's
    demo inbox in the default browser (use it in a second terminal while the server runs).

.EXAMPLE
    .\start-demo.ps1
.EXAMPLE
    .\start-demo.ps1 -OpenLink
.EXAMPLE
    .\start-demo.ps1 -Groq
.EXAMPLE
    .\start-demo.ps1 -Installation separate -Groq
#>
[CmdletBinding()]
param(
    [ValidateSet('main', 'separate')]
    [string]$Installation = 'main',
    [switch]$Groq,
    [switch]$OpenLink,
    [ValidateSet('openai/gpt-oss-120b', 'qwen/qwen3.8-27b')]
    [string]$GroqModel = 'openai/gpt-oss-120b'
)

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { Write-Error "Python virtual environment not found: $python"; exit 1 }

if ($Installation -eq 'main') {
    $port = 5000
    $paths = [ordered]@{
        AURA_KEY_DIR         = Join-Path $env:LOCALAPPDATA 'AURA\keys'
        AURA_CHECKPOINT_DIR  = Join-Path $env:LOCALAPPDATA 'AURA\checkpoints'
        AURA_DB_PATH         = Join-Path $root 'instance\aura.db'
        AURA_UPLOAD_DIR      = Join-Path $root 'instance\uploads'
        AURA_MAIL_OUTBOX_DIR = Join-Path $root 'instance\mail_outbox'
    }
} else {
    $port = 5077
    $demo = Join-Path $env:LOCALAPPDATA 'AURA-demo'
    $paths = [ordered]@{
        AURA_KEY_DIR         = Join-Path $demo 'keys'
        AURA_CHECKPOINT_DIR  = Join-Path $demo 'checkpoints'
        AURA_DB_PATH         = Join-Path $demo 'aura.db'
        AURA_UPLOAD_DIR      = Join-Path $demo 'uploads'
        AURA_MAIL_OUTBOX_DIR = Join-Path $demo 'mail_outbox'
    }
}
$baseUrl = "http://127.0.0.1:$port"
$inboxRoot = Join-Path $root 'instance\demo_inbox'

# --- refuse instead of creating anything ------------------------------------------------
foreach ($required in @($paths.AURA_DB_PATH, $paths.AURA_KEY_DIR, $paths.AURA_CHECKPOINT_DIR)) {
    if (-not (Test-Path $required)) {
        Write-Error "Installation '$Installation' not found ($required is missing). This script never creates keys or databases."
        exit 1
    }
}
$listening = $null
if (-not $OpenLink) { $listening = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue }
if ($listening) {
    $owner = $listening | Select-Object -First 1 -ExpandProperty OwningProcess
    $cmd = (Get-CimInstance Win32_Process -Filter "ProcessId=$owner").CommandLine
    Write-Host "Port $port is already in use by process $owner :" -ForegroundColor Red
    Write-Host "  $cmd"
    Write-Host "Stop that server first (Ctrl+C in its window, or: Stop-Process -Id $owner), then run this script again."
    exit 1
}

# --- this installation's own inbox folder (port + first 8 characters of its installation id) ---
$installId = & $python -c "import sqlite3,sys; c=sqlite3.connect('file:'+sys.argv[1]+'?mode=ro', uri=True); print(c.execute('SELECT install_id FROM installation_meta').fetchone()[0][:8])" $paths.AURA_DB_PATH
if ($LASTEXITCODE -ne 0 -or -not $installId) { Write-Error 'Could not read the installation id from the database.'; exit 1 }
$inbox = Join-Path $inboxRoot ("port-{0}_install-{1}" -f $port, $installId.Trim())
if (-not (Test-Path $inboxRoot)) {
    New-Item -ItemType Directory -Path $inboxRoot | Out-Null
}
# Owner-only access (idempotent): the inbox holds live confirmation and reset links.
icacls $inboxRoot /inheritance:r /grant:r "${env:USERNAME}:(OI)(CI)F" | Out-Null

# --- session settings, restored afterwards -------------------------------------------------
$settings = [ordered]@{
    AURA_ENV            = 'development'
    AURA_HOST           = '127.0.0.1'
    AURA_PORT           = "$port"
    AURA_BASE_URL       = $baseUrl
    AURA_MAIL_BACKEND   = 'outbox'
    AURA_DEMO_INBOX_DIR = $inboxRoot
}
foreach ($k in $paths.Keys) { $settings[$k] = $paths[$k] }
$removed = @('OPENAI_API_KEY', 'OPENAI_ORG_ID', 'OPENAI_PROJECT_ID', 'OPENAI_CUSTOM_HEADERS', 'OPENAI_ADMIN_KEY', 'OPENAI_BASE_URL')
if ($Groq) {
    $settings.AI_PROVIDER = 'groq'
    $settings.AI_EXTERNAL_ENABLED = 'true'
    $settings.AI_GROQ_MODEL = $GroqModel
    $settings.AI_DAILY_BUDGET_USD = '1.00'
    $settings.AI_DAILY_REQUEST_CAP = '40'
} else {
    $settings.AI_PROVIDER = 'fake'
    $settings.AI_EXTERNAL_ENABLED = 'false'
    $removed += 'GROQ_API_KEY'
}
$touched = @($settings.Keys) + $removed + @('GROQ_API_KEY')
$saved = @{}
foreach ($k in ($touched | Select-Object -Unique)) { $saved[$k] = [Environment]::GetEnvironmentVariable($k, 'Process') }

try {
    foreach ($k in $removed) { Remove-Item "Env:$k" -ErrorAction SilentlyContinue }
    foreach ($k in $settings.Keys) { Set-Item "Env:$k" $settings[$k] }
    if ($OpenLink) {
        Write-Host "Demo inbox: $inbox"
        Push-Location $root
        try { & $python -m app.cli open-link }
        finally { Pop-Location }
        return
    }
    if ($Groq -and -not $env:GROQ_API_KEY) {
        $secure = Read-Host 'Groq API key (input hidden)' -AsSecureString
        $env:GROQ_API_KEY = [System.Net.NetworkCredential]::new('', $secure).Password
        if (-not $env:GROQ_API_KEY) { throw 'No Groq API key entered.' }
    }

    Write-Host ''
    Write-Host 'AURA presentation start' -ForegroundColor Green
    Write-Host "  Application   $baseUrl"
    Write-Host "  Mode          development (local demo inbox enabled)"
    Write-Host "  Installation  $Installation  (id $($installId.Trim())...)"
    Write-Host "  Database      $($paths.AURA_DB_PATH)"
    Write-Host "  Keys          $($paths.AURA_KEY_DIR)"
    Write-Host "  Checkpoints   $($paths.AURA_CHECKPOINT_DIR)"
    Write-Host "  Mail outbox   $($paths.AURA_MAIL_OUTBOX_DIR)"
    Write-Host "  Demo inbox    $inbox" -ForegroundColor Cyan
    if ($Groq) { Write-Host "  AI            GroqCloud (hosted, external), model $GroqModel" }
    else { Write-Host '  AI            offline FakeProvider (deterministic, not AI)' }
    Write-Host ''
    Write-Host '  Register each fictional doctor with a NEW username and a NEW email address; an existing'
    Write-Host '  account never receives a confirmation link. Then open the newest .txt in the demo inbox'
    Write-Host '  and Ctrl+click the link, or run .\start-demo.ps1 -OpenLink in a second terminal.'
    Write-Host '  Press Ctrl+C to stop the server.'
    Write-Host ''

    Push-Location $root
    try { & $python (Join-Path $root 'run.py') }
    finally { Pop-Location }
}
finally {
    foreach ($k in $saved.Keys) {
        if ($null -eq $saved[$k]) { Remove-Item "Env:$k" -ErrorAction SilentlyContinue }
        else { Set-Item "Env:$k" $saved[$k] }
    }
}
