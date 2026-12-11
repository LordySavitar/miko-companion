$port = 8780
$conn = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
if (-not $conn) {
    Write-Host "Miko nao esta rodando." -ForegroundColor DarkGray
    exit 0
}

foreach ($owner in ($conn.OwningProcess | Select-Object -Unique)) {
    Stop-Process -Id $owner -Force -ErrorAction SilentlyContinue
    Write-Host "Parado PID $owner" -ForegroundColor Yellow
}
