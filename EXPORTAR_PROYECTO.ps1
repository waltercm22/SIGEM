[CmdletBinding()]
param(
    [string]$Destino = (Join-Path $PSScriptRoot ("SIGEM-portable-" + (Get-Date -Format "yyyyMMdd-HHmmss") + ".zip")),
    [switch]$IncluirWheelhouse,
    [string]$BaseFicticia,
    [switch]$ConfirmarDatosFicticios
)

$ErrorActionPreference = "Stop"
if ($BaseFicticia -and -not $ConfirmarDatosFicticios) {
    throw "Confirma que la base cerrada solo contiene datos y documentos ficticios autorizados."
}
if ($BaseFicticia) {
    $demo = Get-Item -LiteralPath $BaseFicticia
    if ($demo.PSIsContainer -or $demo.Extension -ne ".db" -or
        ($demo.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw "Indica una base SQLite .db." }
    if ((Test-Path -LiteralPath ($demo.FullName + "-wal")) -or
        (Test-Path -LiteralPath ($demo.FullName + "-journal"))) {
        throw "Cierra el sistema que utiliza esta base antes de exportar."
    }
}

Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem
$root = (Get-Item -LiteralPath $PSScriptRoot).FullName
$destination = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Destino)
if ([IO.Path]::GetExtension($destination) -ne ".zip") { throw "El destino debe terminar en .zip." }

function Add-ProjectTree([string]$Relative) {
    $source = Get-Item -LiteralPath (Join-Path $root $Relative) -Force
    if ($source.Attributes -band [IO.FileAttributes]::ReparsePoint) { return }
    if ($source.PSIsContainer) {
        foreach ($child in Get-ChildItem -LiteralPath $source.FullName -Force) {
            if ($child.Name -match '^(\.|__pycache__$|instance$|uploads$|venv$|secrets?$)' -or
                $child.Extension -in @(".pyc", ".pyo", ".db", ".sqlite", ".sqlite3", ".log", ".zip", ".pem", ".key")) { continue }
            Add-ProjectTree (Join-Path $Relative $child.Name)
        }
    } else {
        [void][IO.Compression.ZipFileExtensions]::CreateEntryFromFile($archive, $source.FullName, ($Relative -replace '\\', '/'))
    }
}

$files = @("app", "tests", "config.py", "run.py", "requirements.txt", "README.md", ".env.example", ".gitignore",
           "INSTALAR.bat", "INICIAR.bat", "PREPARAR_OFFLINE.bat", "EXPORTAR_PROYECTO.ps1",
           "data", "modelos", "machine_learning", "resultados")
if ($IncluirWheelhouse) { $files += "wheelhouse" }
$stream = [IO.File]::Open($destination, [IO.FileMode]::CreateNew)
try {
    $archive = [IO.Compression.ZipArchive]::new($stream, [IO.Compression.ZipArchiveMode]::Create)
    try {
        foreach ($relative in $files) { Add-ProjectTree $relative }
        if ($BaseFicticia) {
            [void][IO.Compression.ZipFileExtensions]::CreateEntryFromFile($archive, $demo.FullName, "instance/sigem.db")
        }
    } finally { $archive.Dispose() }
} finally { $stream.Dispose() }
Write-Output "ZIP portable: $destination"

