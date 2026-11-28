# Download, verify, and install a standalone Windows release.
& {
    $ErrorActionPreference = 'Stop'
    $repository = 'https://github.com/nuomistack/saodem'
    if ($env:OS -ne 'Windows_NT') { throw 'Use bootstrap.sh on macOS.' }
    $architecture = $env:PROCESSOR_ARCHITEW6432
    if (-not $architecture) { $architecture = $env:PROCESSOR_ARCHITECTURE }
    if ($architecture -ne 'AMD64') { throw "Windows standalone releases currently require x64; detected $architecture." }
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    $version = $env:SAODEM_VERSION
    if (-not $version -or $version -eq 'latest') {
        try {
            $release = Invoke-RestMethod -Uri 'https://api.github.com/repos/nuomistack/saodem/releases/latest'
            $version = $release.tag_name
        } catch {
            throw 'No published release is available, or GitHub could not be reached.'
        }
    }
    if ($version -cnotmatch '^v[0-9][a-zA-Z0-9._-]*$') { throw 'SAODEM_VERSION must be a version tag such as v0.4.1.' }
    $asset = 'saodem-windows-x86_64.zip'
    $temporary = Join-Path ([IO.Path]::GetTempPath()) ('saodem-download-' + [Guid]::NewGuid().ToString('N'))
    [void](New-Item -ItemType Directory -Path $temporary)
    try {
        Write-Host "Downloading Saodem $version (x86_64)…"
        foreach ($file in @($asset, "$asset.sha256")) {
            Invoke-WebRequest -UseBasicParsing -Uri "$repository/releases/download/$version/$file" -OutFile (Join-Path $temporary $file)
        }
        $archive = Join-Path $temporary $asset
        $checksum = (Get-Content -LiteralPath "$archive.sha256" -Raw).Trim()
        if ($checksum -cnotmatch ('^([a-fA-F0-9]{64})\s+' + [Regex]::Escape($asset) + '$')) { throw 'Invalid SHA256 file.' }
        $expected = $Matches[1]
        if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne $expected) {
            throw 'SHA256 mismatch; installation was stopped.'
        }
        Expand-Archive -LiteralPath $archive -DestinationPath $temporary
        $binary = Join-Path $temporary 'saodem/saodem.exe'
        if (-not (Test-Path -LiteralPath $binary -PathType Leaf)) { throw 'The release does not contain the Saodem executable.' }
        & $binary --install
        if ($LASTEXITCODE -ne 0) { throw "Saodem installation failed with exit code $LASTEXITCODE." }
    } finally {
        Remove-Item -LiteralPath $temporary -Recurse -Force
    }
}
