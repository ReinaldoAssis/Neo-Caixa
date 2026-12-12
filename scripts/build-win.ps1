# Build Neo Caixa onefile for Windows.
# Run from project root in PowerShell:
#   powershell -ExecutionPolicy Bypass -File .\scripts\build-win.ps1
#
# The progress bar is written to the console and mirrored in the native
# PowerShell progress UI. Each external command logs to build-logs\ so a
# failure can be inspected without re-running the whole build.

$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$LogDir = Join-Path $Root "build-logs"
if (Test-Path $LogDir) { Remove-Item -Recurse -Force $LogDir }
New-Item -ItemType Directory -Force $LogDir | Out-Null

# Keep pip and npm caches out of %LOCALAPPDATA%. Sandboxed/restricted processes
# (low integrity) cannot create files there, which makes pip hang forever in
# tempfile while writing its HTTP cache (retry loop on PermissionError).
$env:PIP_NO_CACHE_DIR = "1"
$env:PIP_DISABLE_PIP_VERSION_CHECK = "1"
$env:npm_config_cache = Join-Path $env:TEMP "neocaixa-npm-cache"
$env:npm_config_audit = "false"
$env:npm_config_fund = "false"

$Py = Join-Path $Root ".venv\Scripts\python.exe"
$Package = Join-Path $Root "requirements.txt"
$FrontDir = Join-Path $Root "app\frontend"
$Interactive = -not [Console]::IsOutputRedirected

$script:LastPrint = [DateTime]::MinValue

function Write-BuildBar {
    param(
        [int]$Percent,
        [string]$Label,
        [int]$Seconds = -1,
        [switch]$Force
    )
    if ($Percent -lt 0) { $Percent = 0 }
    if ($Percent -gt 100) { $Percent = 100 }
    $width = 22
    $filled = [int][math]::Floor($Percent * $width / 100.0)
    $bar = ("#" * $filled) + ("-" * ($width - $filled))
    $extra = ""
    if ($Seconds -ge 0) { $extra = "  " + $Seconds + "s" }
    $line = "  [" + $bar + "] " + $Percent.ToString().PadLeft(3) + "%  " + $Label + $extra

    if ($Interactive) {
        $padded = $line
        if ($padded.Length -gt 100) { $padded = $padded.Substring(0, 100) }
        [Console]::Write("`r" + $padded.PadRight(100))
    } else {
        # Non-interactive (CI, captured output): print a line every 5s (or when forced).
        $now = [DateTime]::UtcNow
        if ($Force -or ($now - $script:LastPrint).TotalSeconds -ge 5) {
            [Console]::WriteLine($line)
            $script:LastPrint = $now
        }
    }
    Write-Progress -Activity "Neo Caixa build" -Status ($Label + $extra) -PercentComplete $Percent
}

function Complete-BuildBar {
    param([int]$Percent, [string]$Label)
    Write-BuildBar -Percent $Percent -Label $Label -Force
    if ($Interactive) { [Console]::WriteLine() }
}

function Show-Step {
    param([int]$Index, [int]$Total, [string]$Label)
    if ($Interactive) { [Console]::WriteLine() }
    Write-Host ("[" + $Index + "/" + $Total + "] " + $Label) -ForegroundColor Cyan
}

# Removes a folder; a locked file (app running, dev server) gets a clear hint
# instead of a raw PowerShell stack trace.
function Remove-BuildPath {
    param([string]$Path, [string]$Hint)
    if (-not (Test-Path $Path)) { return }
    try {
        Remove-Item -Recurse -Force $Path -ErrorAction Stop
    } catch {
        if ($Interactive) { [Console]::WriteLine() }
        Write-Host ("[ERRO] Nao consegui remover " + $Path) -ForegroundColor Red
        Write-Host ("  " + $_.Exception.Message) -ForegroundColor DarkGray
        Write-Host ("  " + $Hint) -ForegroundColor Yellow
        exit 1
    }
}

# Runs an external command showing a live bar. Output goes to build-logs\ so the
# bar stays readable; on failure the log tail is printed.
function Invoke-BuildStep {
    param(
        [string]$Label,
        [string]$FilePath,
        [string]$Arguments,
        [string]$WorkDir,
        [int]$StartPct,
        [int]$EndPct,
        [string]$LogName
    )
    $outLog = Join-Path $LogDir ($LogName + ".out.log")
    $errLog = Join-Path $LogDir ($LogName + ".err.log")
    $sw = [Diagnostics.Stopwatch]::StartNew()
    Write-BuildBar -Percent $StartPct -Label $Label -Seconds 0

    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $FilePath
    $psi.Arguments = $Arguments
    $psi.WorkingDirectory = $WorkDir
    $psi.UseShellExecute = $false
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.CreateNoWindow = $true

    try {
        $proc = [System.Diagnostics.Process]::Start($psi)
    } catch {
        if ($Interactive) { [Console]::WriteLine() }
        Write-Host ("[ERRO] " + $Label + ": " + $_.Exception.Message) -ForegroundColor Red
        exit 1
    }

    # Read asynchronously so the child never blocks on a full pipe.
    $outTask = $proc.StandardOutput.ReadToEndAsync()
    $errTask = $proc.StandardError.ReadToEndAsync()

    $frames = @("|", "/", "-", "\")
    $tick = 0
    while (-not $proc.HasExited) {
        $elapsed = [int]$sw.Elapsed.TotalSeconds
        # Asymptotic estimate so the bar moves even when the step duration is unknown.
        $ratio = 1 - [math]::Exp(-$elapsed / 30.0)
        $pct = [int]($StartPct + ($EndPct - $StartPct) * $ratio)
        if ($pct -ge $EndPct) { $pct = $EndPct - 1 }
        $spin = $frames[$tick % 4]
        Write-BuildBar -Percent $pct -Label ($Label + " " + $spin) -Seconds $elapsed
        $tick++
        Start-Sleep -Milliseconds 400
    }
    $proc.WaitForExit()
    $sw.Stop()

    $stdout = ""
    $stderr = ""
    if ($null -ne $outTask.Result) { $stdout = $outTask.Result }
    if ($null -ne $errTask.Result) { $stderr = $errTask.Result }
    [IO.File]::WriteAllText($outLog, $stdout)
    [IO.File]::WriteAllText($errLog, $stderr)

    if ($proc.ExitCode -ne 0) {
        if ($Interactive) { [Console]::WriteLine() }
        Write-Host ("[FALHOU] " + $Label + " (exit " + $proc.ExitCode + ")") -ForegroundColor Red
        if (-not [string]::IsNullOrWhiteSpace($stderr)) {
            Write-Host "  --- stderr (ultimas 40 linhas) ---" -ForegroundColor DarkYellow
            ($stderr -split "`r?`n") | Select-Object -Last 40 | ForEach-Object { Write-Host ("  " + $_) }
        }
        if (-not [string]::IsNullOrWhiteSpace($stdout)) {
            Write-Host "  --- stdout (ultimas 20 linhas) ---" -ForegroundColor DarkYellow
            ($stdout -split "`r?`n") | Select-Object -Last 20 | ForEach-Object { Write-Host ("  " + $_) }
        }
        Write-Host ("  log completo: " + $LogDir) -ForegroundColor DarkGray
        exit 1
    }

    Complete-BuildBar -Percent $EndPct -Label $Label
}

Write-Host "=== Neo Caixa - Windows build ===" -ForegroundColor Cyan
Write-Host ("  raiz: " + $Root) -ForegroundColor DarkGray
Write-Host ("  logs: " + $LogDir) -ForegroundColor DarkGray
$buildClock = [Diagnostics.Stopwatch]::StartNew()

# --- [1/7] venv -------------------------------------------------
Show-Step -Index 1 -Total 7 -Label "Checking virtualenv"
if (-not (Test-Path $Py)) {
    Invoke-BuildStep -Label "Creating .venv" -FilePath "python.exe" `
        -Arguments "-m venv .venv" -WorkDir $Root `
        -StartPct 0 -EndPct 3 -LogName "venv"
    if (-not (Test-Path $Py)) {
        Write-Host "[ERRO] python.exe nao encontrado em .venv apos criar o ambiente." -ForegroundColor Red
        exit 1
    }
} else {
    Complete-BuildBar -Percent 3 -Label "Virtualenv pronta"
}

# --- [2/7] pip --------------------------------------------------
Show-Step -Index 2 -Total 7 -Label "Upgrading pip"
Invoke-BuildStep -Label "Upgrading pip" -FilePath $Py `
    -Arguments "-m pip install --no-cache-dir --disable-pip-version-check --upgrade pip" `
    -WorkDir $Root -StartPct 3 -EndPct 7 -LogName "pip-upgrade"

# --- [3/7] Python deps ------------------------------------------
Show-Step -Index 3 -Total 7 -Label "Installing Python deps"
Invoke-BuildStep -Label "Installing Python deps" -FilePath $Py `
    -Arguments ("-m pip install --no-cache-dir --disable-pip-version-check --no-input -r `"" + $Package + "`"") `
    -WorkDir $Root -StartPct 7 -EndPct 37 -LogName "pip-deps"

# --- [4/7] Frontend deps ----------------------------------------
Show-Step -Index 4 -Total 7 -Label "Installing frontend deps (npm install)"
if (Test-Path (Join-Path $FrontDir "node_modules")) {
    Write-BuildBar -Percent 39 -Label "Removendo node_modules antigo"
    Remove-BuildPath -Path (Join-Path $FrontDir "node_modules") `
        -Hint "Feche o 'npm run dev'/servidor de desenvolvimento e rode o build de novo."
}
Invoke-BuildStep -Label "npm install" -FilePath "cmd.exe" `
    -Arguments "/d /c npm install --no-audit --no-fund" -WorkDir $FrontDir `
    -StartPct 39 -EndPct 57 -LogName "npm-install"

# --- [5/7] Frontend build ---------------------------------------
Show-Step -Index 5 -Total 7 -Label "Building frontend (npm run build)"
Invoke-BuildStep -Label "npm run build" -FilePath "cmd.exe" `
    -Arguments "/d /c npm run build" -WorkDir $FrontDir `
    -StartPct 57 -EndPct 72 -LogName "npm-build"

# --- [6/7] Clean ------------------------------------------------
Show-Step -Index 6 -Total 7 -Label "Cleaning old build artifacts"
Write-BuildBar -Percent 73 -Label "Limpando build/ e dist/"
Remove-BuildPath -Path (Join-Path $Root "build") `
    -Hint "Feche o NeoCaixa.exe (app em execucao) e rode o build de novo."
Remove-BuildPath -Path (Join-Path $Root "dist") `
    -Hint "Feche o NeoCaixa.exe (app em execucao) e rode o build de novo."
Complete-BuildBar -Percent 75 -Label "Artefatos antigos removidos"

# --- [7/7] PyInstaller ------------------------------------------
Show-Step -Index 7 -Total 7 -Label "Running PyInstaller (onefile)"
Invoke-BuildStep -Label "PyInstaller" -FilePath $Py `
    -Arguments "-m PyInstaller helena.spec --clean --noconfirm" `
    -WorkDir $Root -StartPct 75 -EndPct 100 -LogName "pyinstaller"

$buildClock.Stop()
Write-Host ""
Write-Host ("Done in " + [int]$buildClock.Elapsed.TotalSeconds + "s.") -ForegroundColor Green
Write-Host "  Executable: dist\NeoCaixa.exe"

# Confere o icone realmente embutido no exe (o Explorer pode manter cache antigo).
$exePath = Join-Path $Root "dist\NeoCaixa.exe"
if (Test-Path $exePath) {
    try {
        Add-Type -AssemblyName System.Drawing
        $ico = [System.Drawing.Icon]::ExtractAssociatedIcon($exePath)
        if ($ico) {
            Write-Host ("  Icone embutido: OK (" + $ico.Width + "x" + $ico.Height + ")") -ForegroundColor DarkGray
        } else {
            Write-Host "  [AVISO] Icone nao encontrado no exe." -ForegroundColor Yellow
        }
    } catch {
        Write-Host "  [AVISO] Nao foi possivel verificar o icone do exe." -ForegroundColor Yellow
    }
}
Write-Host "  Se o Explorer mostrar o icone padrao, rode: ie4uinit.exe -show" -ForegroundColor DarkGray
Write-Host ("  Logs: " + $LogDir) -ForegroundColor DarkGray
