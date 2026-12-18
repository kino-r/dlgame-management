$ErrorActionPreference = 'Stop'
$projectDir = $PSScriptRoot
$runtimeDir = Join-Path $projectDir '.runtime'
$tempDir = Join-Path $projectDir '.setup-temp'
New-Item -ItemType Directory -Force -Path $runtimeDir, $tempDir | Out-Null
$env:TEMP = $tempDir
$env:TMP = $tempDir
$env:PYTHONNOUSERSITE = '1'
$env:PIP_CONFIG_FILE = 'NUL'
$pythonExe = Join-Path $runtimeDir 'python.exe'
if (-not (Test-Path -LiteralPath $pythonExe)) {
    Invoke-WebRequest -UseBasicParsing -Uri 'https://www.python.org/ftp/python/3.13.7/python-3.13.7-embed-amd64.zip' -OutFile (Join-Path $tempDir 'python.zip')
    Expand-Archive -LiteralPath (Join-Path $tempDir 'python.zip') -DestinationPath $runtimeDir -Force
}
$pathFile = Join-Path $runtimeDir 'python313._pth'
@('python313.zip', '.', 'packages', '../launcher', '..', 'import site') | Set-Content -LiteralPath $pathFile -Encoding ASCII
$packages = Join-Path $runtimeDir 'packages'
if (-not (Test-Path -LiteralPath (Join-Path $packages 'pip'))) {
    Invoke-WebRequest -UseBasicParsing -Uri 'https://bootstrap.pypa.io/get-pip.py' -OutFile (Join-Path $tempDir 'get-pip.py')
    & $pythonExe (Join-Path $tempDir 'get-pip.py') --target $packages --no-cache-dir --no-warn-script-location --disable-pip-version-check
    if ($LASTEXITCODE -ne 0) { throw 'pip setup failed' }
}
& $pythonExe -m pip install --target $packages --no-cache-dir --no-warn-script-location --disable-pip-version-check -r (Join-Path $projectDir 'requirements.txt')
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed' }
Write-Host 'Setup complete. Double-click start.cmd.'
