$ErrorActionPreference = "Stop"
$projectFolder = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $projectFolder

$secureKey = Read-Host "Cole sua TMDB API Key v3 (a entrada fica oculta)" -AsSecureString
$keyPointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureKey)
try {
    $env:TMDB_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($keyPointer)
    python app.py
}
finally {
    Remove-Item Env:TMDB_API_KEY -ErrorAction SilentlyContinue
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($keyPointer)
    $secureKey.Dispose()
}

