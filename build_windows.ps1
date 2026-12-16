# Phone Audio Bridge (ban web) - build tren Windows, khong can quyen Administrator.
# Tao ra: dist\PhoneAudioBridge.exe (chay nen o khay he thong, bang dieu khien web)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$Root  = Split-Path -Parent $MyInvocation.MyCommand.Path
$Tools = Join-Path $Root '.buildtools'
$Dist  = Join-Path $Root 'dist'
$Log   = Join-Path $Root 'build_log.txt'
New-Item -ItemType Directory -Force $Tools, $Dist | Out-Null
try { Stop-Transcript | Out-Null } catch {}
Start-Transcript -Path $Log -Force | Out-Null

function Step($msg) { Write-Host "`n==== $msg ====" -ForegroundColor Cyan }
function Run($exe, [string[]]$argList) {
    & $exe @argList
    if ($LASTEXITCODE -ne 0) { throw "Lenh that bai ($LASTEXITCODE): $exe $($argList -join ' ')" }
}

try {
    Step '1/3 Python'
    $py = $null
    foreach ($c in @("$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
                     "$env:LOCALAPPDATA\Programs\Python\Python313\python.exe",
                     (Join-Path $Tools 'python\python.exe'))) {
        if (Test-Path $c) { $py = $c; break }
    }
    if (-not $py) {
        $installer = Join-Path $Tools 'python-3.12.10-amd64.exe'
        if (-not (Test-Path $installer)) {
            Invoke-WebRequest -Uri 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe' -OutFile $installer -UseBasicParsing
        }
        Start-Process -FilePath $installer -Wait -ArgumentList @('/quiet', 'InstallAllUsers=0',
            "TargetDir=$(Join-Path $Tools 'python')", 'Include_launcher=0', 'Include_test=0', 'PrependPath=0',
            'Shortcuts=0', 'AssociateFiles=0', 'Include_tcltk=0', 'Include_pip=1')
        $py = Join-Path $Tools 'python\python.exe'
        if (-not (Test-Path $py)) { throw 'Cai Python that bai' }
    }
    Write-Host "Python: $py"

    Step '2/3 Thu vien'
    $venv = Join-Path $Tools 'venv'
    $vpy = Join-Path $venv 'Scripts\python.exe'
    if (-not (Test-Path $vpy)) { Run $py @('-m', 'venv', $venv) }
    Run $vpy @('-m', 'pip', 'install', '--disable-pip-version-check', '-q', '--upgrade', 'pip')
    Run $vpy @('-m', 'pip', 'install', '--disable-pip-version-check', '-q', '-r', (Join-Path $Root 'requirements.txt'), 'pyinstaller')

    Step '3/3 Build EXE'
    Get-Process PhoneAudioBridge -ErrorAction SilentlyContinue | Stop-Process -Force
    Run $vpy @('-m', 'PyInstaller', '--noconfirm', '--clean', '--onefile', '--windowed',
               '--name', 'PhoneAudioBridge',
               '--icon', (Join-Path $Root 'assets\icon.ico'),
               '--add-data', "$(Join-Path $Root 'assets');assets",
               '--add-data', "$(Join-Path $Root 'web');web",
               '--collect-data', 'soundcard',
               '--hidden-import', 'pystray._win32',
               '--hidden-import', 'pycaw.pycaw',
               '--hidden-import', 'psutil',
               '--hidden-import', 'audioop',
               '--hidden-import', 'bridge_core',
               '--hidden-import', 'remote',
               '--collect-all', 'webview',
               '--hidden-import', 'clr',
               '--paths', $Root,
               '--distpath', $Dist,
               '--workpath', (Join-Path $Tools 'pyi-work'),
               '--specpath', (Join-Path $Tools 'pyi-spec'),
               (Join-Path $Root 'agent.py'))

    Step 'XONG'
    Write-Host "EXE: $(Join-Path $Dist 'PhoneAudioBridge.exe')" -ForegroundColor Green
    Write-Host 'BUILD_OK'
}
catch {
    Write-Host "`nBUILD_FAILED: $($_.Exception.Message)" -ForegroundColor Red
}
finally {
    try { Stop-Transcript | Out-Null } catch {}
}
Start-Sleep -Seconds 3
