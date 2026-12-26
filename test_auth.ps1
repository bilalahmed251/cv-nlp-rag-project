Write-Host "--- LOGIN ---"
$body = @{ email = "ba6503833@gmail.com"; password = "TempPass12345!" } | ConvertTo-Json
$response = Invoke-RestMethod -Uri "http://localhost:8000/api/auth/login" -Method Post -ContentType "application/json" -Body $body
$jwt = $response.access_token.Trim()
Write-Host "Token length: $($jwt.Length)"
Write-Host "--- CALL /api/logs with curl.exe ---"
# Use sub‑expression to be safe
curl.exe -i http://localhost:8000/api/logs -H "Authorization: Bearer $($jwt)"
Write-Host "--- CALL /api/logs with PowerShell native client ---"
$logs = Invoke-RestMethod -Uri "http://localhost:8000/api/logs" -Headers @{ Authorization = "Bearer $jwt" }
Write-Output $logs
