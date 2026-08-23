<#
.SYNOPSIS
    Cleared for Push installer for Windows.

.DESCRIPTION
    Downloads the latest release binary and installs it into the current
    user's application directory, adding that directory to the user PATH.

    Run with:
        irm https://raw.githubusercontent.com/sanjayrohith/clearedforpush/main/scripts/install.ps1 | iex

.PARAMETER Version
    Version tag to install. Defaults to the latest release.
    Override with $env:CFP_VERSION.

.PARAMETER InstallDir
    Directory to install into. Defaults to %LOCALAPPDATA%\Programs\clearedforpush.
    Override with $env:CFP_INSTALL_DIR.
#>

$ErrorActionPreference = 'Stop'

$repo = 'sanjayrohith/clearedforpush'
$bin  = 'clearedforpush'

$version    = if ($env:CFP_VERSION) { $env:CFP_VERSION } else { '' }
$installDir = if ($env:CFP_INSTALL_DIR) {
    $env:CFP_INSTALL_DIR
} else {
    Join-Path $env:LOCALAPPDATA "Programs\$bin"
}

function Write-Info { param($m) Write-Host "  $m" }
function Write-Warn { param($m) Write-Host "  warning: $m" -ForegroundColor Yellow }
function Stop-WithError {
    param($m)
    Write-Host "  error: $m" -ForegroundColor Red
    exit 1
}

# Windows PowerShell 5.1 still defaults to TLS 1.0, which GitHub rejects.
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

# --- platform detection ---------------------------------------------------
$arch = $env:PROCESSOR_ARCHITECTURE
switch ($arch) {
    'AMD64' { $target = 'x86_64-pc-windows-msvc' }
    'ARM64' {
        Stop-WithError @"
no prebuilt binary for windows/arm64 yet.
    Install with Rust instead:  cargo install $bin
"@
    }
    default { Stop-WithError "unsupported architecture: $arch" }
}

# --- resolve version ------------------------------------------------------
if (-not $version) {
    Write-Info 'Resolving latest release...'
    try {
        $release = Invoke-RestMethod -Uri "https://api.github.com/repos/$repo/releases/latest" `
                                     -Headers @{ 'User-Agent' = 'clearedforpush-installer' }
        $version = $release.tag_name
    } catch {
        Stop-WithError "could not determine the latest release version: $($_.Exception.Message)"
    }
}
if (-not $version) { Stop-WithError 'could not determine the latest release version' }

$archive = "$bin-$version-$target.zip"
$url     = "https://github.com/$repo/releases/download/$version/$archive"

# --- download and unpack --------------------------------------------------
$tmp = Join-Path ([IO.Path]::GetTempPath()) ([IO.Path]::GetRandomFileName())
New-Item -ItemType Directory -Path $tmp -Force | Out-Null

try {
    Write-Info "Downloading $bin $version ($target)..."
    $zipPath = Join-Path $tmp $archive
    try {
        Invoke-WebRequest -Uri $url -OutFile $zipPath -UseBasicParsing
    } catch {
        Stop-WithError "download failed: $url"
    }

    # Clear the mark-of-the-web so SmartScreen does not block the extracted exe.
    Unblock-File -Path $zipPath -ErrorAction SilentlyContinue

    Expand-Archive -Path $zipPath -DestinationPath $tmp -Force

    $exeSrc = Join-Path $tmp "$bin.exe"
    if (-not (Test-Path $exeSrc)) {
        Stop-WithError "archive did not contain the expected $bin.exe"
    }
    Unblock-File -Path $exeSrc -ErrorAction SilentlyContinue

    # --- install ----------------------------------------------------------
    New-Item -ItemType Directory -Path $installDir -Force | Out-Null
    $exeDest = Join-Path $installDir "$bin.exe"

    try {
        Move-Item -Path $exeSrc -Destination $exeDest -Force
    } catch {
        Stop-WithError @"
could not install to $installDir
    If $bin is currently running, close it and retry.
"@
    }

    Write-Host ''
    Write-Info "Installed $bin $version to $exeDest"

    # --- PATH -------------------------------------------------------------
    $userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
    if (-not $userPath) { $userPath = '' }

    $onPath = $userPath.Split(';') | Where-Object { $_.TrimEnd('\') -ieq $installDir.TrimEnd('\') }

    if (-not $onPath) {
        $newPath = if ($userPath.TrimEnd(';')) {
            $userPath.TrimEnd(';') + ';' + $installDir
        } else {
            $installDir
        }
        [Environment]::SetEnvironmentVariable('Path', $newPath, 'User')

        # Make it usable in this session too, without waiting for a restart.
        $env:Path = $env:Path.TrimEnd(';') + ';' + $installDir

        Write-Info "Added $installDir to your user PATH."
        Write-Warn 'Open a new terminal for the PATH change to apply everywhere.'
    }

    Write-Host ''
    Write-Info "Run '$bin --help' to get started."
    Write-Host ''
}
finally {
    Remove-Item -Path $tmp -Recurse -Force -ErrorAction SilentlyContinue
}
