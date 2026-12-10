<#
.SYNOPSIS
  Tek komutla hisse analizi: Borsa MCP + TradingAgents, rapor tarayicida acilir.

.EXAMPLE
  .\analiz.ps1 KCHOL            # BIST varsayilir -> KCHOL.IS
  .\analiz.ps1 NVDA -US         # sonek eklenmez
  .\analiz.ps1 KCHOL -Tam       # dort analist + sentiment dahil
  .\analiz.ps1 KCHOL -Yenile    # Borsa MCP onbellegini yok say, kaynaga yeniden sor
  .\analiz.ps1 KCHOL -Borsasiz  # Borsa MCP'yi hic deneme (Yahoo zinciri)
  .\analiz.ps1 KCHOL -Ekonomik  # hizli katman claude-haiku-4-5 (daha ucuz, daha dusuk kalite)
#>
param(
    [Parameter(Mandatory = $true, Position = 0)][string]$Ticker,
    [switch]$US,        # ABD / yabanci sembol: .IS eklenmez
    [switch]$Tam,       # market + sentiment + news + fundamentals
    [string]$Date,      # YYYY-MM-DD; bos = bugun
    [switch]$NoOpen,    # raporu tarayicida acma
    [switch]$Yenile,    # Borsa MCP disk onbellegini (ve basarisizlik isaretini) yok say
    [switch]$Borsasiz,  # Borsa MCP'yi hic deneme; sunucu da baslatilmaz
    [switch]$Ekonomik   # hizli katman (analistler, boga/ayi, trader) claude-haiku-4-5 olur
)

$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

# Turkce yerel ayarda 'i' -> 'I' donusumu bozulmasin diye Invariant kullan.
$symbol = $Ticker.Trim().ToUpperInvariant()
if (-not $US -and $symbol -notmatch '[.=^\-]') { $symbol = "$symbol.IS" }
if (-not $Date) { $Date = (Get-Date).ToString('yyyy-MM-dd') }

# Sentiment (StockTwits/Reddit) BIST icin bos rapor uretir; yalniz -Tam ile eklenir.
$analysts = if ($Tam) { 'market,social,news,fundamentals' } else { 'market,news,fundamentals' }

# Borsa MCP: 60 sn icinde saglikli olmazsa durma, Yahoo zinciriyle surdur.
$useBorsa = -not $Borsasiz
if ($useBorsa) {
    Write-Host "Borsa MCP ayaga kaldiriliyor..." -ForegroundColor Cyan
    $up = $false
    try {
        docker compose up -d --wait --wait-timeout 60 borsa-mcp
        $up = ($LASTEXITCODE -eq 0)
    } catch {
        $up = $false
    }
    if (-not $up) {
        Write-Host "UYARI: borsa-mcp 60 sn icinde saglikli olmadi; analiz Borsa MCP olmadan (Yahoo zinciri) surdurulecek." -ForegroundColor Yellow
        $useBorsa = $false
    }
} else {
    Write-Host "Borsa MCP kullanilmayacak (-Borsasiz)." -ForegroundColor Yellow
}

Write-Host "Analiz: $symbol ($Date) | analistler: $analysts" -ForegroundColor Cyan
$runArgs = @('compose', 'run', '--rm')
# Girdi yonlendirilmisse (zamanlanmis gorev, borudan cagri) TTY ayrilamaz.
if ([Console]::IsInputRedirected) { $runArgs += '-T' }
# Sunucu yoksa bagimliligi (healthy bekleme) atla ve satici hicbir ag cagrisi yapmasin.
if (-not $useBorsa) { $runArgs += @('--no-deps', '-e', 'BORSA_MCP_DISABLED=1') }
if ($Yenile -and $useBorsa) { $runArgs += @('-e', 'BORSA_MCP_REFRESH=1') }
if ($Ekonomik) { $runArgs += @('-e', 'TRADINGAGENTS_QUICK_THINK_LLM=claude-haiku-4-5') }
$runArgs += @('tradingagents', '--ticker', $symbol, '--date', $Date, '--analysts', $analysts, '--save', '--no-show')
& docker @runArgs
$code = $LASTEXITCODE
if ($code -ne 0) {
    Write-Host "Analiz bitmedi (cikis kodu $code). Ayrinti yukaridaki mesajda." -ForegroundColor Yellow
    exit $code
}

$reports = Join-Path $PSScriptRoot 'data\logs\reports'
$latest = Get-ChildItem -Path $reports -Directory -Filter "$($symbol)_*" -ErrorAction SilentlyContinue |
    Where-Object { Test-Path (Join-Path $_.FullName 'complete_report.html') } |
    Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not $latest) { throw "complete_report.html bulunamadi: $reports" }

$page = Join-Path $latest.FullName 'complete_report.html'
Write-Host "Rapor: $page" -ForegroundColor Green
$usage = Join-Path $latest.FullName 'usage.json'
if (Test-Path $usage) { Write-Host ("Kullanim: " + (Get-Content $usage -Raw -Encoding UTF8).Replace("`r`n", ' ').Replace("`n", ' ')) }

# Veri kapsami ozeti: raporun "## Veri kapsami" tablosundan (yoksa atla).
$md = Join-Path $latest.FullName 'complete_report.md'
if (Test-Path $md) {
    $lines = @(Get-Content $md -Encoding UTF8)
    $start = -1
    for ($i = 0; $i -lt $lines.Count; $i++) { if ($lines[$i] -match '^##\s+Veri kaps') { $start = $i; break } }
    if ($start -ge 0) {
        Write-Host "Veri kapsami:" -ForegroundColor Cyan
        for ($j = $start + 1; $j -lt $lines.Count; $j++) {
            $row = $lines[$j]
            if ($row -notmatch '^\|') { if ($row.Trim() -eq '') { continue } else { break } }
            if ($row -match '^\|\s*-') { continue }
            if ($row -match '^\|\s*Veri kalemi') { continue }
            $text = ($row -replace '^\|\s*', '' -replace '\s*\|\s*$', '') -replace '\s*\|\s*', ' | '
            $color = if ($text -match 'ulasilamadi|ulaşılamadı|\| yok$') { 'Red' } elseif ($text -match 'yedek') { 'Yellow' } else { 'Gray' }
            Write-Host ("  " + $text) -ForegroundColor $color
        }
    }
}
if (-not $NoOpen) { Start-Process $page }
