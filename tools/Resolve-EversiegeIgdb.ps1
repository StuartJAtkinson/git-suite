$ErrorActionPreference = 'Stop'
$clientId = Read-Host 'IGDB Client ID'
$secret = Read-Host 'IGDB Client Secret' -AsSecureString
try {
    $token = Invoke-RestMethod -Method Post -Uri 'https://id.twitch.tv/oauth2/token' -Body @{
        client_id = $clientId
        client_secret = [System.Net.NetworkCredential]::new('', $secret).Password
        grant_type = 'client_credentials'
    }
    $headers = @{ 'Client-ID' = $clientId; Authorization = "Bearer $($token.access_token)" }
    $game = Invoke-RestMethod -Method Post -Uri 'https://api.igdb.com/v4/games' -Headers $headers -ContentType 'text/plain' -Body 'fields id,name; where slug = "eversiege-untold-ages";'
    if (@($game).Count -ne 1 -or -not $game[0].id) { throw 'No unique game match.' }
    $id = [int]$game[0].id
    $steam = Invoke-RestMethod -Method Post -Uri 'https://api.igdb.com/v4/external_games' -Headers $headers -ContentType 'text/plain' -Body "fields uid,url; where game = $id & uid = `"3363680`";"
    if (-not ($steam | Where-Object { $_.url -match '^https?://store\.steampowered\.com/app/3363680(?:[/?#]|$)' })) {
        throw 'IGDB did not confirm Steam app 3363680.'
    }
    [pscustomobject]@{ igdb_id = $id; name = $game[0].name; steam_app_id = 3363680 } | ConvertTo-Json -Compress
}
catch {
    Write-Error 'IGDB lookup failed or did not confirm the Steam match. Check credentials and try again.'
}
finally {
    $secret.Dispose()
}
