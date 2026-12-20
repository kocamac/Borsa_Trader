<#
.SYNOPSIS
  Hisse listesini sirayla, gozetimsiz analiz eder (her biri icin analiz.ps1 -NoOpen) ve ozet tablo yazar.

.EXAMPLE
  .\toplu.ps1 -Hisseler ASTOR,FROTO,AEFES
  .\toplu.ps1 -Dosya liste.txt -Ad toplu_aralik     # ayni -Ad ile yeniden calistirinca kaldigi yerden devam eder
  .\toplu.ps1 -Hisseler NVDA,AMD -US
  .\toplu.ps1 -Hisseler ASTOR,FROTO -Kuru           # yalniz plani yazdir

  Uyari: hisse basina yaklasik 7-9 dk ve yaklasik 0,85 $ (tam LLM kosusu). Kosular siralidir, paralel degildir.
#>
param(
    [string[]]$Hisseler,       # dizi ya da virgullu metin
    [string]$Dosya,            # satir basina bir sembol, '#' yorum
    [switch]$US,               # sembollere .IS eklenmez
    [string]$Ad,               # kosu adi; varsayilan toplu_<yyyyMMdd_HHmm>
    [int]$Bekle = 30,          # iki gercek kosu arasi bekleme (sn)
    [int]$AzamiHata = 3,       # art arda hata siniri
    [int]$YenidenDene = 0,     # hisse basina yeniden deneme
    [switch]$Kuru              # yalniz plani yazdir
)

$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

# --- sembol listesi ---
$ham = @()
if ($Hisseler) { foreach ($h in $Hisseler) { $ham += ($h -split '[,;\s]+') } }
if ($Dosya) {
    if (-not (Test-Path $Dosya)) { throw "Dosya bulunamadi: $Dosya" }
    foreach ($satir in (Get-Content $Dosya -Encoding UTF8)) {
        $s = ($satir -replace '#.*$', '').Trim()
        if ($s) { $ham += ($s -split '[,;\s]+') }
    }
}
$ham = @($ham | Where-Object { $_ -and $_.Trim() })
if ($ham.Count -eq 0) { throw 'Hisse listesi bos: -Hisseler ya da -Dosya verin.' }

# analiz.ps1 ile ayni sembol kurali (Turkce yerel ayarda 'i' -> 'I' bozulmasin diye Invariant).
function ConvertTo-Sembol([string]$t) {
    $s = $t.Trim().ToUpperInvariant()
    if (-not $US -and $s -notmatch '[.=^\-]') { $s = "$s.IS" }
    return $s
}

$liste = New-Object System.Collections.ArrayList
foreach ($h in $ham) {
    $s = ConvertTo-Sembol $h
    if ($liste -notcontains $s) { [void]$liste.Add($s) }
}

if (-not $Ad) { $Ad = 'toplu_' + (Get-Date).ToString('yyyyMMdd_HHmm') }
if ($Ad -notmatch '^[\w.\-]+$') { throw "Gecersiz -Ad: $Ad" }

if ($Kuru) {
    Write-Host "Plan ($Ad): $($liste.Count) hisse, sirayla, aralarda $Bekle sn" -ForegroundColor Cyan
    $n = 0
    foreach ($s in $liste) { $n++; Write-Host ("  {0,2}. {1}" -f $n, $s) }
    Write-Host "Art arda hata siniri: $AzamiHata; hisse basina yeniden deneme: $YenidenDene" -ForegroundColor Gray
    exit 0
}

$raporKok = Join-Path $PSScriptRoot 'data\logs\reports'
$durumDir = Join-Path $PSScriptRoot ("data\toplu\" + $Ad)
New-Item -ItemType Directory -Force -Path $durumDir | Out-Null
$durumDosya = Join-Path $durumDir 'durum.json'
$logDosya = Join-Path $durumDir 'toplu.log'
$ozetDosya = Join-Path $durumDir 'ozet.md'
$bosGirdi = Join-Path $durumDir 'bos_girdi.txt'
[IO.File]::WriteAllText($bosGirdi, '')
$utf8 = New-Object Text.UTF8Encoding $false

function Write-Log([string]$m, [string]$renk = 'Gray') {
    $satir = '{0} {1}' -f (Get-Date).ToString('yyyy-MM-dd HH:mm:ss'), $m
    [IO.File]::AppendAllText($logDosya, $satir + "`r`n", $utf8)
    Write-Host $satir -ForegroundColor $renk
}

# --- durum (hisse anahtarli; onceki durumla birlestirilir) ---
$durum = [ordered]@{}
if (Test-Path $durumDosya) {
    try {
        $eski = Get-Content $durumDosya -Raw -Encoding UTF8 | ConvertFrom-Json
        foreach ($e in @($eski)) {
            if ($e.hisse) { $durum[[string]$e.hisse] = $e }
        }
    } catch { Write-Log "UYARI: durum.json okunamadi, bastan baslaniyor: $($_.Exception.Message)" 'Yellow' }
}
function New-Kayit([string]$s) {
    [pscustomobject]@{
        hisse = $s; durum = 'bekliyor'; baslangic = $null; bitis = $null; sure_sn = $null
        cikis_kodu = $null; deneme = 0; rapor = $null; token_in = $null; token_out = $null
        skor = $null; bant = $null
    }
}
foreach ($s in $liste) { if (-not $durum.Contains($s)) { $durum[$s] = New-Kayit $s } }

function Save-Durum {
    $dizi = @($durum.Values)
    $json = ConvertTo-Json -InputObject $dizi -Depth 5
    [IO.File]::WriteAllText($durumDosya, $json, $utf8)
}

function Get-Rapor([string]$sembol, $sonra) {
    # En yeni, complete_report.html'i olan rapor klasoru; $sonra verilirse o andan sonra yazilmis olmali.
    if (-not (Test-Path $raporKok)) { return $null }
    $pat = '^' + [regex]::Escape($sembol) + '_\d{8}_\d{6}$'
    $adaylar = Get-ChildItem -Path $raporKok -Directory -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -match $pat -and (Test-Path (Join-Path $_.FullName 'complete_report.html')) }
    if ($sonra) { $adaylar = $adaylar | Where-Object { $_.LastWriteTime -ge $sonra } }
    return ($adaylar | Sort-Object LastWriteTime -Descending | Select-Object -First 1)
}

function Get-BugunTamRapor([string]$sembol) {
    $bugun = (Get-Date).Date
    $k = Get-Rapor $sembol $null
    if (-not $k) { return $null }
    # Gun: klasor adindaki tarih ya da yazilma zamani bugunse (konteyner saati UTC olabilir).
    $adTarih = $null
    if ($k.Name -match '_(\d{8})_\d{6}$') {
        $adTarih = [datetime]::ParseExact($Matches[1], 'yyyyMMdd', [Globalization.CultureInfo]::InvariantCulture)
    }
    $bugunMu = ($adTarih -and $adTarih.Date -eq $bugun) -or ($k.LastWriteTime.Date -eq $bugun)
    if (-not $bugunMu) { return $null }
    if (-not (Test-Path (Join-Path $k.FullName 'scorecard.json'))) { return $null }
    return $k
}

function Read-Kullanim($kayit, [string]$klasor) {
    $u = Join-Path $klasor 'usage.json'
    if (Test-Path $u) {
        try {
            $j = Get-Content $u -Raw -Encoding UTF8 | ConvertFrom-Json
            $kayit.token_in = $j.tokens_in
            $kayit.token_out = $j.tokens_out
        } catch { }
    }
    $sc = Join-Path $klasor 'scorecard.json'
    if (Test-Path $sc) {
        try {
            $j = Get-Content $sc -Raw -Encoding UTF8 | ConvertFrom-Json
            $kayit.skor = $j.total
            $kayit.bant = $j.band
        } catch { }
    }
}

function Write-Ozet {
    $sb = New-Object Text.StringBuilder
    [void]$sb.AppendLine("# Toplu kosu: $Ad")
    [void]$sb.AppendLine('')
    [void]$sb.AppendLine('| Hisse | Durum | Sure (sn) | Token (gir/cik) | Skor | Rapor |')
    [void]$sb.AppendLine('|---|---|---|---|---|---|')
    foreach ($k in $durum.Values) {
        $tok = if ($null -ne $k.token_in) { "$($k.token_in) / $($k.token_out)" } else { '-' }
        $skor = if ($null -ne $k.skor) { "$($k.skor)" } else { '-' }
        $sure = if ($null -ne $k.sure_sn) { "$($k.sure_sn)" } else { '-' }
        $rapor = if ($k.rapor) { $k.rapor } else { '-' }
        [void]$sb.AppendLine("| $($k.hisse) | $($k.durum) | $sure | $tok | $skor | $rapor |")
    }
    [IO.File]::WriteAllText($ozetDosya, $sb.ToString(), $utf8)
    return $sb.ToString()
}

Save-Durum
Write-Log "Toplu kosu basladi: $Ad, $($liste.Count) hisse" 'Cyan'

$analiz = Join-Path $PSScriptRoot 'analiz.ps1'
$psExe = Join-Path $PSHOME 'powershell.exe'
$ardisikHata = 0
$durduruldu = $false
$sonGercek = $false

foreach ($sembol in $liste) {
    $kayit = $durum[$sembol]
    if ($kayit.durum -eq 'tamam' -or $kayit.durum -eq 'mevcut') {
        Write-Log "$sembol atlandi (onceki durum: $($kayit.durum))"
        continue
    }
    if ($durduruldu) { continue }

    $mevcut = Get-BugunTamRapor $sembol
    if ($mevcut) {
        $kayit.durum = 'mevcut'
        $kayit.rapor = $mevcut.FullName
        $kayit.bitis = (Get-Date).ToString('s')
        Read-Kullanim $kayit $mevcut.FullName
        Save-Durum
        Write-Log "$sembol icin bugunku tam rapor var, yeniden kosulmadi: $($mevcut.Name)" 'Green'
        continue
    }

    if ($sonGercek -and $Bekle -gt 0) {
        Write-Log "$Bekle sn bekleniyor (kaynaga saygi)"
        Start-Sleep -Seconds $Bekle
    }

    $hak = 1 + [Math]::Max(0, $YenidenDene)
    $basarili = $false
    for ($deneme = 1; $deneme -le $hak -and -not $basarili; $deneme++) {
        $baslangic = Get-Date
        $kayit.durum = 'calisiyor'
        $kayit.baslangic = $baslangic.ToString('s')
        $kayit.deneme = $deneme
        Save-Durum
        Write-Log "$sembol kosuluyor (deneme $deneme/$hak)" 'Cyan'

        $cikLog = Join-Path $durumDir ("{0}_{1}.out.log" -f $sembol, $deneme)
        $hataLog = Join-Path $durumDir ("{0}_{1}.err.log" -f $sembol, $deneme)
        $arg = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', ('"' + $analiz + '"'), $sembol, '-NoOpen')
        if ($US) { $arg += '-US' }
        $kod = 1
        try {
            $p = Start-Process -FilePath $psExe -ArgumentList $arg -NoNewWindow -Wait -PassThru `
                -RedirectStandardInput $bosGirdi -RedirectStandardOutput $cikLog -RedirectStandardError $hataLog
            $kod = $p.ExitCode
            if ($null -eq $kod) { $kod = 1 }
        } catch {
            Write-Log "$sembol baslatilamadi: $($_.Exception.Message)" 'Red'
            $kod = 1
        }
        $sonGercek = $true
        $bitis = Get-Date
        $kayit.bitis = $bitis.ToString('s')
        $kayit.sure_sn = [int]($bitis - $baslangic).TotalSeconds
        $kayit.cikis_kodu = $kod

        $klasor = $null
        if ($kod -eq 0) { $klasor = Get-Rapor $sembol $baslangic.AddSeconds(-5) }
        if ($kod -eq 0 -and $klasor) {
            $kayit.durum = 'tamam'
            $kayit.rapor = $klasor.FullName
            Read-Kullanim $kayit $klasor.FullName
            $basarili = $true
            $ardisikHata = 0
            Write-Log "$sembol tamam ($($kayit.sure_sn) sn, skor $($kayit.skor))" 'Green'
        } else {
            $kayit.durum = 'hata'
            if ($kod -eq 0) { $kayit.cikis_kodu = -1 }
            Write-Log "$sembol HATA (cikis kodu $($kayit.cikis_kodu)); ayrinti: $hataLog" 'Red'
            $ardisikHata++
        }
        Save-Durum
        if (-not $basarili -and $ardisikHata -ge $AzamiHata) { break }
    }
    if (-not $basarili -and $ardisikHata -ge $AzamiHata) {
        Write-Log "Art arda $ardisikHata hata: durduruldu (kaynak ya da anahtar sorunu varsayildi)." 'Red'
        $durduruldu = $true
    }
}

$ozet = Write-Ozet
Write-Host ''
Write-Host $ozet
Write-Log "Toplu kosu bitti: $Ad" 'Cyan'
$hatali = @($durum.Values | Where-Object { $_.durum -eq 'hata' }).Count
$bekleyen = @($durum.Values | Where-Object { $_.durum -eq 'bekliyor' -or $_.durum -eq 'calisiyor' }).Count
if ($durduruldu) { exit 2 }
if ($hatali -gt 0 -or $bekleyen -gt 0) { exit 1 }
exit 0
