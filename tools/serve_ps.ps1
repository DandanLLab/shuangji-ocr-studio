# Shuangji OCR Studio - fallback static frontend server for PowerShell
# (frontend recognition only; no Python required, no admin rights required).
param([int]$Port = 8787)
$root = Split-Path -Parent $PSScriptRoot

function Get-FreePort($p) {
  for ($i = $p; $i -lt $p + 80; $i++) {
    try {
      $listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $i)
      $listener.Start()
      $listener.Stop()
      return $i
    } catch {}
  }
  return $p
}

$Port = Get-FreePort $Port
$mime = @{
  '.html' = 'text/html; charset=utf-8'
  '.js' = 'application/javascript; charset=utf-8'
  '.mjs' = 'application/javascript; charset=utf-8'
  '.css' = 'text/css; charset=utf-8'
  '.json' = 'application/json; charset=utf-8'
  '.png' = 'image/png'
  '.jpg' = 'image/jpeg'
  '.jpeg' = 'image/jpeg'
  '.webp' = 'image/webp'
  '.gz' = 'application/gzip'
  '.svg' = 'image/svg+xml'
  '.ico' = 'image/x-icon'
  '.ttf' = 'font/ttf'
  '.woff2' = 'font/woff2'
}
$listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $Port)
$listener.Start()
$url = "http://127.0.0.1:$Port/%E9%9C%9C%E8%BF%B9.html"
Write-Host "Shuangji frontend-only server is running: $url (press Ctrl+C to stop)."
Write-Host "Python not found: frontend recognition only; backend training APIs are unavailable."
try { Start-Process $url } catch {}

while ($true) {
  $client = $listener.AcceptTcpClient()
  try {
    $stream = $client.GetStream()
    $reader = [System.IO.StreamReader]::new($stream, [System.Text.Encoding]::ASCII, $false, 1024, $true)
    $line = $reader.ReadLine()
    while (($header = $reader.ReadLine()) -and $header.Length -gt 0) {}
    if (-not $line) {
      $client.Close()
      continue
    }
    $parts = $line.Split(' ')
    $requestPath = [System.Uri]::UnescapeDataString($parts[1].Split('?')[0])
    if ($requestPath -eq '/') { $requestPath = '/霜迹.html' }
    $file = [System.IO.Path]::GetFullPath((Join-Path $root $requestPath.TrimStart('/')))
    if (-not $file.StartsWith($root, [System.StringComparison]::OrdinalIgnoreCase) -or -not (Test-Path $file -PathType Leaf)) {
      $body = [Text.Encoding]::UTF8.GetBytes('404 Not Found')
      $hdr = "HTTP/1.1 404 Not Found`r`nContent-Length: $($body.Length)`r`nConnection: close`r`n`r`n"
      $stream.Write([Text.Encoding]::ASCII.GetBytes($hdr), 0, $hdr.Length)
      $stream.Write($body, 0, $body.Length)
      $client.Close()
      continue
    }
    $bytes = [System.IO.File]::ReadAllBytes($file)
    $ext = [System.IO.Path]::GetExtension($file).ToLower()
    $contentType = if ($mime.ContainsKey($ext)) { $mime[$ext] } else { 'application/octet-stream' }
    $hdr = "HTTP/1.1 200 OK`r`nContent-Type: $contentType`r`nContent-Length: $($bytes.Length)`r`nCache-Control: no-cache`r`nConnection: close`r`n`r`n"
    $headerBytes = [Text.Encoding]::ASCII.GetBytes($hdr)
    $stream.Write($headerBytes, 0, $headerBytes.Length)
    $stream.Write($bytes, 0, $bytes.Length)
    $stream.Flush()
  } catch {} finally {
    try { $client.Close() } catch {}
  }
}
