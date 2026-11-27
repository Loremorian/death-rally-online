$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$root = Split-Path $PSScriptRoot -Parent
$lock = Get-Content -LiteralPath (Join-Path $root 'dependencies.json') -Raw | ConvertFrom-Json
$tools = Join-Path $root 'tools'
New-Item -ItemType Directory -Force -Path $tools | Out-Null
foreach ($download in ($lock.downloads | Where-Object file -eq 'zig.zip')) {
    $target = Join-Path $tools $download.file
    if (!(Test-Path -LiteralPath $target)) {
        Invoke-WebRequest -Uri $download.url -OutFile $target
    }
    if ((Get-FileHash -LiteralPath $target -Algorithm SHA256).Hash.ToLowerInvariant() -ne $download.sha256) {
        throw "Checksum mismatch: $target"
    }
}
$engine = Join-Path $root 'upstream/DreeRally'
if (!(Test-Path -LiteralPath $engine)) {
    git clone $lock.engine.repository $engine
    if ($LASTEXITCODE -ne 0) { throw 'git clone failed' }
    git -C $engine checkout --detach $lock.engine.commit
    if ($LASTEXITCODE -ne 0) { throw 'git checkout failed' }
}
$compiler = Join-Path $tools 'zig-windows-x86_64-0.13.0/zig.exe'
if (!(Test-Path -LiteralPath $compiler)) {
    Expand-Archive -LiteralPath (Join-Path $tools 'zig.zip') -DestinationPath $tools
}
python (Join-Path $PSScriptRoot 'patch_dree.py')
if ($LASTEXITCODE -ne 0) { throw 'Engine patch failed' }
python (Join-Path $PSScriptRoot 'build_dree.py')
if ($LASTEXITCODE -ne 0) { throw 'Build failed' }
