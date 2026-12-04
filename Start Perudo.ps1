$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$perudoPython = $null
# Windows may prohibit listing WindowsApps even when a known executable is
# readable. Use the verified local path, then derive a path from bundled Node.
$bundledPython = 'C:\Program Files\WindowsApps\OpenAI.CodexPrimaryRuntime.v26-1119-907-0_26.1119.907.0_x64__3k8sg7r9htsxt\dependencies\python\python.exe'
if (Test-Path -LiteralPath $bundledPython) { $perudoPython = $bundledPython }
if (-not $perudoPython) {
    $bundledNode = Get-Command node -ErrorAction SilentlyContinue
    if ($bundledNode -and $bundledNode.Source -like '*CodexPrimaryRuntime*') {
        $dependencyRoot = Split-Path (Split-Path (Split-Path $bundledNode.Source))
        $siblingPython = Join-Path $dependencyRoot 'python\python.exe'
        if (Test-Path -LiteralPath $siblingPython) { $perudoPython = $siblingPython }
    }
}
foreach ($command in @('python', 'py')) {
    if ($perudoPython) { break }
    $candidate = Get-Command $command -ErrorAction SilentlyContinue
    if ($candidate) {
        try {
            & $candidate.Source -c "import sys; assert sys.version_info >= (3,10)"
            if ($LASTEXITCODE -eq 0) { $perudoPython = $candidate.Source; break }
        } catch { continue }
    }
}
if (-not $perudoPython) { throw 'Python 3.10 or newer is required. Install Python, then run this launcher again.' }
Write-Host 'Open http://127.0.0.1:8765 in your browser once the server is ready.'
& $perudoPython -m perudo.webapp
