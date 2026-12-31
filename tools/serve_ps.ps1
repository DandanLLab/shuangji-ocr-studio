# 霜迹 · 无 Python 应急静态服务器（纯前端离线识别；PowerShell 自带，TcpListener 无需管理员权限）
param([int]$Port = 8787)
$root = Split-Path -Parent $PSScriptRoot
function Get-FreePort($p){ for($i=$p;$i -lt $p+80;$i++){ try{ $l=[System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback,$i); $l.Start(); $l.Stop(); return $i }catch{} } return $p }
$Port = Get-FreePort $Port
$mime = @{ '.html'='text/html; charset=utf-8'; '.js'='application/javascript; charset=utf-8'; '.css'='text/css; charset=utf-8'; '.json'='application/json; charset=utf-8'; '.png'='image/png'; '.jpg'='image/jpeg'; '.webp'='image/webp'; '.gz'='application/gzip'; '.svg'='image/svg+xml'; '.ico'='image/x-icon' }
$listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $Port)
$listener.Start()
$url = "http://127.0.0.1:$Port/%E9%9C%9C%E8%BF%B9.html"
Write-Host "霜迹纯前端服务器已启动：$url （Ctrl+C 退出；未检测到 Python，仅提供纯前端识别，不含后端训练）"
try { Start-Process $url } catch {}
while($true){
  $client = $listener.AcceptTcpClient()
  try {
    $stream = $client.GetStream()
    $reader = [System.IO.StreamReader]::new($stream, [System.Text.Encoding]::ASCII, $false, 1024, $true)
    $line = $reader.ReadLine()
    while(($h = $reader.ReadLine()) -and $h.Length -gt 0){}
    if(-not $line){ $client.Close(); continue }
    $parts = $line.Split(' ')
    $path = [System.Uri]::UnescapeDataString($parts[1].Split('?')[0])
    if($path -eq '/'){ $path = '/霜迹.html' }
    $file = [System.IO.Path]::GetFullPath((Join-Path $root $path.TrimStart('/')))
    if(-not $file.StartsWith($root, [System.StringComparison]::OrdinalIgnoreCase) -or -not (Test-Path $file -PathType Leaf)){ $body=[Text.Encoding]::UTF8.GetBytes('404 Not Found'); $hdr="HTTP/1.1 404 Not Found`r`nContent-Length: $($body.Length)`r`nConnection: close`r`n`r`n"; $stream.Write([Text.Encoding]::ASCII.GetBytes($hdr),0,$hdr.Length); $stream.Write($body,0,$body.Length); $client.Close(); continue }
    $bytes = [System.IO.File]::ReadAllBytes($file)
    $ext = [System.IO.Path]::GetExtension($file).ToLower()
    $ct = if($mime.ContainsKey($ext)){ $mime[$ext] } else { 'application/octet-stream' }
    $hdr = "HTTP/1.1 200 OK`r`nContent-Type: $ct`r`nContent-Length: $($bytes.Length)`r`nCache-Control: no-cache`r`nConnection: close`r`n`r`n"
    $hb = [Text.Encoding]::ASCII.GetBytes($hdr); $stream.Write($hb,0,$hb.Length); $stream.Write($bytes,0,$bytes.Length); $stream.Flush()
  } catch {} finally { try { $client.Close() } catch {} }
}
