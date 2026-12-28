Set-Location -Path $PSScriptRoot
Write-Host "Iniciando dashboard en http://127.0.0.1:8000 ..."
Write-Host "Esperando a que el servidor responda antes de abrir el navegador..."
Write-Host "Presiona Ctrl+C para detener el servidor."

$openJob = Start-Job -ScriptBlock {
    $healthUrl = "http://127.0.0.1:8000/api/health"
    $dashboardUrl = "http://127.0.0.1:8000"
    $deadline = (Get-Date).AddSeconds(30)
    while ((Get-Date) -lt $deadline) {
        try {
            $resp = Invoke-WebRequest -Uri $healthUrl -UseBasicParsing -TimeoutSec 2
            if ($resp.StatusCode -eq 200) {
                Start-Process $dashboardUrl
                return
            }
        } catch {
            # El servidor aun esta cargando dependencias.
        }
        Start-Sleep -Milliseconds 300
    }
}

try {
    python -m uvicorn laboratorio.web.app:app --host 127.0.0.1 --port 8000
    if ($LASTEXITCODE -ne 0) {
        Write-Host ""
        Write-Host "El servidor termino con error (codigo $LASTEXITCODE)." -ForegroundColor Red
        Write-Host "Si el puerto 8000 esta ocupado, cierra la otra instancia o usa otro puerto." -ForegroundColor Yellow
    }
} finally {
    Remove-Job -Job $openJob -Force -ErrorAction SilentlyContinue
}
