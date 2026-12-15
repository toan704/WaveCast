# Phone Audio Bridge - build toàn bộ trên Windows (không cần quyền Administrator)
# Tạo ra:  dist\PhoneAudioBridge.exe  và  dist\PhoneAudioBridge.apk
# Mọi công cụ (Python, JDK, Android SDK, Gradle) được tải về thư mục .buildtools bên cạnh.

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

$PythonVersion = '3.12.10'
$GradleVersion = '8.11.1'
$CmdlineTools  = 'commandlinetools-win-11076708_latest.zip'

function Step($msg) { Write-Host "`n==== $msg ====" -ForegroundColor Cyan }
function Download($url, $out) {
    if (Test-Path $out) { return }
    Write-Host "Dang tai: $url"
    $tmp = "$out.part"
    Invoke-WebRequest -Uri $url -OutFile $tmp -UseBasicParsing
    Move-Item -Force $tmp $out
}
function Run($exe, [string[]]$argList) {
    & $exe @argList
    if ($LASTEXITCODE -ne 0) { throw "Lenh that bai ($LASTEXITCODE): $exe $($argList -join ' ')" }
}

try {
    # ------------------------------------------------------------------ Python
    Step '1/6 Python'
    $py = Join-Path $Tools 'python\python.exe'
    if (-not (Test-Path $py)) {
        $installer = Join-Path $Tools "python-$PythonVersion-amd64.exe"
        Download "https://www.python.org/ftp/python/$PythonVersion/python-$PythonVersion-amd64.exe" $installer
        Write-Host 'Dang cai Python (rieng cho thu muc build)...'
        $p = Start-Process -FilePath $installer -Wait -PassThru -ArgumentList @(
            '/quiet', 'InstallAllUsers=0', "TargetDir=$(Join-Path $Tools 'python')",
            'Include_launcher=0', 'Include_test=0', 'Include_doc=0', 'PrependPath=0',
            'Shortcuts=0', 'AssociateFiles=0', 'Include_tcltk=1', 'Include_pip=1')
        if (-not (Test-Path $py)) {
            # Máy đã có đúng bản Python này -> dùng bản có sẵn
            $found = Get-ChildItem "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" -ErrorAction SilentlyContinue
            if ($found) { $py = $found.FullName } else { throw "Cai Python that bai (ma $($p.ExitCode))" }
        }
    }
    Write-Host "Python: $py"

    $venv = Join-Path $Tools 'venv'
    $vpy = Join-Path $venv 'Scripts\python.exe'
    if (-not (Test-Path $vpy)) { Run $py @('-m', 'venv', $venv) }
    Run $vpy @('-m', 'pip', 'install', '--disable-pip-version-check', '-q', '--upgrade', 'pip')
    Run $vpy @('-m', 'pip', 'install', '--disable-pip-version-check', '-q',
               'numpy', 'soundcard>=0.4.4', 'aiohttp', 'cryptography', 'qrcode', 'pillow', 'pyinstaller')

    # --------------------------------------------------------------------- JDK
    Step '2/6 Java JDK 17'
    $jdkRoot = Join-Path $Tools 'jdk'
    if (-not (Test-Path $jdkRoot)) {
        $zip = Join-Path $Tools 'jdk17.zip'
        Download 'https://api.adoptium.net/v3/binary/latest/17/ga/windows/x64/jdk/hotspot/normal/eclipse' $zip
        Expand-Archive -Force $zip $jdkRoot
    }
    $env:JAVA_HOME = (Get-ChildItem $jdkRoot -Directory | Select-Object -First 1).FullName
    $env:Path = "$env:JAVA_HOME\bin;$env:Path"
    Write-Host "JAVA_HOME: $env:JAVA_HOME"

    # ------------------------------------------------------------- Android SDK
    Step '3/6 Android SDK'
    $sdk = Join-Path $Tools 'android-sdk'
    $sdkmanager = Join-Path $sdk 'cmdline-tools\latest\bin\sdkmanager.bat'
    if (-not (Test-Path $sdkmanager)) {
        $zip = Join-Path $Tools $CmdlineTools
        Download "https://dl.google.com/android/repository/$CmdlineTools" $zip
        $tmp = Join-Path $Tools 'cmdline-tmp'
        if (Test-Path $tmp) { Remove-Item -Recurse -Force $tmp }
        Expand-Archive -Force $zip $tmp
        New-Item -ItemType Directory -Force (Join-Path $sdk 'cmdline-tools') | Out-Null
        Move-Item (Join-Path $tmp 'cmdline-tools') (Join-Path $sdk 'cmdline-tools\latest')
        Remove-Item -Recurse -Force $tmp
    }
    $env:ANDROID_HOME = $sdk
    $env:ANDROID_SDK_ROOT = $sdk
    Write-Host 'Chap nhan giay phep Android SDK...'
    ("y`n" * 30) | & $sdkmanager "--sdk_root=$sdk" --licenses | Out-Null
    Write-Host 'Dang tai platform-tools, platform 34, build-tools 34 (lan dau mat vai phut)...'
    Run $sdkmanager @("--sdk_root=$sdk", 'platform-tools', 'platforms;android-34', 'build-tools;34.0.0')
    $adbDir = Join-Path $sdk 'platform-tools'

    # ------------------------------------------------------------------ Gradle
    Step '4/6 Gradle'
    $gradle = Join-Path $Tools "gradle-$GradleVersion\bin\gradle.bat"
    if (-not (Test-Path $gradle)) {
        $zip = Join-Path $Tools "gradle-$GradleVersion-bin.zip"
        Download "https://services.gradle.org/distributions/gradle-$GradleVersion-bin.zip" $zip
        Expand-Archive -Force $zip $Tools
    }
    $env:GRADLE_USER_HOME = Join-Path $Tools 'gradle-home'

    # --------------------------------------------------------------------- APK
    Step '5/6 Build APK'
    $androidDir = Join-Path $Root 'android'
    $sdkEsc = $sdk.Replace('\', '\\').Replace(':', '\:')
    Set-Content -Encoding ASCII -Path (Join-Path $androidDir 'local.properties') -Value "sdk.dir=$sdkEsc"
    Run $gradle @('-p', $androidDir, 'assembleDebug', '--no-daemon', '--console=plain')
    Copy-Item -Force (Join-Path $androidDir 'app\build\outputs\apk\debug\app-debug.apk') (Join-Path $Dist 'PhoneAudioBridge.apk')

    # --------------------------------------------------------------------- EXE
    Step '6/6 Build EXE'
    $pc = Join-Path $Root 'pc'
    Run $vpy @('-m', 'PyInstaller', '--noconfirm', '--clean', '--onefile', '--windowed',
               '--name', 'PhoneAudioBridge',
               '--icon', (Join-Path $pc 'assets\icon.ico'),
               '--add-data', "$(Join-Path $pc 'assets');assets",
               '--add-data', "$(Join-Path $pc 'web');web",
               '--add-binary', "$(Join-Path $adbDir 'adb.exe');adb",
               '--add-binary', "$(Join-Path $adbDir 'AdbWinApi.dll');adb",
               '--add-binary', "$(Join-Path $adbDir 'AdbWinUsbApi.dll');adb",
               '--collect-data', 'soundcard',
               '--hidden-import', 'bridge_core',
               '--paths', $pc,
               '--distpath', $Dist,
               '--workpath', (Join-Path $Tools 'pyi-work'),
               '--specpath', (Join-Path $Tools 'pyi-spec'),
               (Join-Path $pc 'app.py'))

    Step 'XONG'
    Write-Host "EXE: $(Join-Path $Dist 'PhoneAudioBridge.exe')" -ForegroundColor Green
    Write-Host "APK: $(Join-Path $Dist 'PhoneAudioBridge.apk')" -ForegroundColor Green
    Write-Host 'BUILD_OK'
    Start-Process explorer.exe $Dist
}
catch {
    Write-Host "`nBUILD_FAILED: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host $_.ScriptStackTrace
}
finally {
    try { Stop-Transcript | Out-Null } catch {}
}
Read-Host 'Nhan Enter de dong cua so'
