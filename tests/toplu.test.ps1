# toplu.ps1 testleri: gercek analiz.ps1 + sahte docker (LLM, ag, gercek veri yok).
# Calistirma:  powershell -NoProfile -ExecutionPolicy Bypass -File tests\toplu.test.ps1
# Betikler gecici bir klasore kopyalanir; depodaki data\ klasorune dokunulmaz.
$ErrorActionPreference = 'Continue'
$repo = Split-Path -Parent $PSScriptRoot
$T = Join-Path ([IO.Path]::GetTempPath()) ('toplu_test_' + [guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Force -Path $T, "$T\bin", "$T\data\logs\reports" | Out-Null
Copy-Item "$repo\analiz.ps1", "$repo\toplu.ps1" $T
$utf8 = New-Object Text.UTF8Encoding $false

# Sahte docker: 'compose up' -> 0; 'compose run' -> rapor klasoru uretir, FAKE_FAIL listesindekiler 3 ile cikar.
[IO.File]::WriteAllText("$T\bin\docker.cmd", "@echo off`r`npowershell -NoProfile -ExecutionPolicy Bypass -File `"%~dp0fake_docker.ps1`" %*`r`nexit /b %ERRORLEVEL%`r`n")
[IO.File]::WriteAllText("$T\bin\fake_docker.ps1", @'
Add-Content -Path $env:FAKE_LOG -Value ($args -join ' ')
if ($args[0] -eq 'compose' -and $args[1] -eq 'up') { exit 0 }
if ($args[0] -eq 'compose' -and $args[1] -eq 'run') {
    $i = [array]::IndexOf($args, '--ticker'); $t = $args[$i + 1]
    Add-Content -Path $env:FAKE_ORDER -Value $t
    Start-Sleep -Milliseconds 1200
    if (($env:FAKE_FAIL -split ',') -contains $t) { [Console]::Error.WriteLine('sahte hata'); exit 3 }
    $d = Join-Path $env:FAKE_REPORTS ("{0}_{1}" -f $t, (Get-Date).ToString('yyyyMMdd_HHmmss'))
    New-Item -ItemType Directory -Force -Path $d | Out-Null
    Set-Content -Path "$d\complete_report.html" -Value '<html></html>'
    Set-Content -Path "$d\scorecard.json" -Value '{"total":50,"band":"Karisik"}'
    Set-Content -Path "$d\usage.json" -Value '{"tokens_in":100,"tokens_out":10}'
    exit 0
}
exit 0
'@, $utf8)

$env:PATH = "$T\bin;" + $env:PATH
$env:FAKE_LOG = "$T\docker.log"
$env:FAKE_ORDER = "$T\order.log"
$env:FAKE_REPORTS = "$T\data\logs\reports"

$script:fail = 0
function Assert([bool]$ok, [string]$ad) {
    if ($ok) { Write-Host "  OK   $ad" -ForegroundColor Green } else { Write-Host "  FAIL $ad" -ForegroundColor Red; $script:fail++ }
}
function Reset-Log { Remove-Item "$T\docker.log", "$T\order.log" -ErrorAction SilentlyContinue }
function Get-Order { if (Test-Path "$T\order.log") { @(Get-Content "$T\order.log") } else { @() } }
function Invoke-Toplu([string[]]$a, [string]$kultur = '') {
    $cmd = ''
    if ($kultur) { $cmd = "[Threading.Thread]::CurrentThread.CurrentCulture=[Globalization.CultureInfo]'$kultur'; " }
    $q = ($a | ForEach-Object { if ($_ -match '^-[A-Za-z]+$') { $_ } elseif ($_ -match '^\d+$') { $_ } else { "'" + $_ + "'" } }) -join ' '
    $cmd += "& '$T\toplu.ps1' $q"; $cmd += "; exit `$LASTEXITCODE"
    $p = Start-Process powershell.exe -NoNewWindow -Wait -PassThru -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', ('"' + ($cmd -replace '"', '\"') + '"') `
        -RedirectStandardOutput "$T\o.txt" -RedirectStandardError "$T\e.txt"
    return $p.ExitCode
}
function Get-Durum([string]$ad) {
    $f = "$T\data\toplu\$ad\durum.json"
    $b = [IO.File]::ReadAllBytes($f)
    $script:bom = ($b.Length -ge 3 -and $b[0] -eq 0xEF)
    $j = [Text.Encoding]::UTF8.GetString($b) | ConvertFrom-Json
    $h = @{}; foreach ($e in @($j)) { $h[$e.hisse] = $e }
    return $h
}

Write-Host '1) Sirali kosu, hata sonrasi devam, -T (TTY yok), JSON gecerli'
Reset-Log; $env:FAKE_FAIL = 'BBB.IS'
$kod = Invoke-Toplu @('-Hisseler', 'aaa,bbb,ccc', '-Ad', 't1', '-Bekle', '0')
$d = Get-Durum 't1'
Assert ((Get-Order) -join ',' -eq 'AAA.IS,BBB.IS,CCC.IS') 'sira AAA,BBB,CCC (kucuk harf girdi buyutuldu)'
Assert ($d['AAA.IS'].durum -eq 'tamam' -and $d['BBB.IS'].durum -eq 'hata' -and $d['CCC.IS'].durum -eq 'tamam') 'hata sonrasi devam: tamam/hata/tamam'
Assert ($d['BBB.IS'].cikis_kodu -eq 3) 'cikis kodu kaydedildi'
Assert ($d['AAA.IS'].token_in -eq 100 -and $d['AAA.IS'].skor -eq 50) 'token ve skor usage/scorecard dosyasindan'
Assert (-not $script:bom) 'durum.json BOM yok (UTF-8)'
Assert ((Select-String -Path "$T\docker.log" -Pattern 'compose run --rm -T ' -Quiet)) 'analiz.ps1 TTY istemedi (-T)'
Assert ($kod -eq 1) 'cikis kodu 1 (hata var)'
Assert (Test-Path "$T\data\toplu\t1\ozet.md") 'ozet.md yazildi'

Write-Host '2) Kaldigi yerden devam'
Reset-Log; $env:FAKE_FAIL = ''
$kod = Invoke-Toplu @('-Hisseler', 'AAA,BBB,CCC', '-Ad', 't1', '-Bekle', '0')
Assert ((Get-Order) -join ',' -eq 'BBB.IS') 'yalniz basarisiz BBB yeniden kosuldu'
$d = Get-Durum 't1'
Assert ($d['BBB.IS'].durum -eq 'tamam' -and $kod -eq 0) 'BBB tamam, cikis 0'

Write-Host '3) Bugunku tam rapor varsa "mevcut"'
Reset-Log
$kod = Invoke-Toplu @('-Hisseler', 'AAA', '-Ad', 't3', '-Bekle', '0')
$d = Get-Durum 't3'
Assert ((Get-Order).Count -eq 0) 'docker run cagrilmadi'
Assert ($d['AAA.IS'].durum -eq 'mevcut') 'durum mevcut'
# skor karti olmayan rapor sayilmaz
Reset-Log
$x = "$T\data\logs\reports\XXX.IS_" + (Get-Date).ToString('yyyyMMdd_HHmmss'); New-Item -ItemType Directory $x | Out-Null; Set-Content "$x\complete_report.html" 'x'
$kod = Invoke-Toplu @('-Hisseler', 'XXX', '-Ad', 't3b', '-Bekle', '0')
Assert (((Get-Order) -join ',') -eq 'XXX.IS') 'skor karti olmayan rapor mevcut sayilmadi'

Write-Host '4) Art arda hata siniri'
Reset-Log; $env:FAKE_FAIL = 'F1.IS,F2.IS,F3.IS,F4.IS'
$kod = Invoke-Toplu @('-Hisseler', 'F1,F2,F3,F4', '-Ad', 't4', '-Bekle', '0', '-AzamiHata', '2')
$d = Get-Durum 't4'
Assert (((Get-Order) -join ',') -eq 'F1.IS,F2.IS') 'ikinci hatadan sonra durdu'
Assert ($d['F3.IS'].durum -eq 'bekliyor' -and $d['F4.IS'].durum -eq 'bekliyor') 'kalanlar bekliyor'
Assert ($kod -eq 2) 'cikis kodu 2'

Write-Host '5) -Kuru'
Reset-Log
$kod = Invoke-Toplu @('-Hisseler', 'K1,K2', '-Ad', 't5', '-Kuru')
Assert ((Get-Order).Count -eq 0 -and -not (Test-Path "$T\data\toplu\t5")) 'hicbir sey kosulmadi, durum klasoru yok'
Assert ((Select-String -Path "$T\o.txt" -Pattern 'K2.IS' -Quiet)) 'plan yazdirildi'

Write-Host '6) Turkce yerel ayarda isctr -> ISCTR.IS'
Reset-Log; $env:FAKE_FAIL = ''
$kod = Invoke-Toplu @('-Hisseler', 'isctr', '-Ad', 't6', '-Bekle', '0') 'tr-TR'
Assert (((Get-Order) -join ',') -eq 'ISCTR.IS') 'sembol ISCTR.IS (I noktasiz bozulmadi)'

Write-Host '7) -US ve -YenidenDene'
Reset-Log; $env:FAKE_FAIL = 'NVDA'
$kod = Invoke-Toplu @('-Hisseler', 'nvda', '-US', '-Ad', 't7', '-Bekle', '0', '-YenidenDene', '1')
Assert (((Get-Order) -join ',') -eq 'NVDA,NVDA') '-US: sonek yok; 1 yeniden deneme (toplam 2 kosu)'
$d = Get-Durum 't7'
Assert ($d['NVDA'].durum -eq 'hata' -and $d['NVDA'].deneme -eq 2) 'durum hata, deneme 2'

if (-not $env:TOPLU_TEST_KEEP) { Remove-Item -Recurse -Force $T -ErrorAction SilentlyContinue }
if ($script:fail -gt 0) { Write-Host "$script:fail test basarisiz" -ForegroundColor Red; exit 1 }
Write-Host 'Tum toplu.ps1 testleri gecti' -ForegroundColor Green
exit 0
