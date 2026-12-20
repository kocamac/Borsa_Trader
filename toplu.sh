#!/usr/bin/env bash
# Hisse listesini sirayla, gozetimsiz analiz eder (toplu.ps1'in bash karsiligi; her hisse icin analiz.sh --no-open).
# DENENMEDI: yalnizca `bash -n` ile sozdizimi dogrulandi (Windows'ta calistirilamadi).
#
# Ornekler:
#   ./toplu.sh --hisseler ASTOR,FROTO,AEFES
#   ./toplu.sh --dosya liste.txt --ad toplu_aralik     # ayni --ad ile yeniden calistirinca kaldigi yerden devam eder
#   ./toplu.sh --hisseler NVDA,AMD --us
#   ./toplu.sh --hisseler ASTOR,FROTO --kuru           # yalniz plani yazdir
# Diger: --bekle SN (varsayilan 30), --azami-hata N (art arda, varsayilan 3), --yeniden-dene N (hisse basina, varsayilan 0).
# Uyari: hisse basina ~7-9 dk ve ~0,85 $ (tam LLM kosusu). Kosular siralidir, paralel degildir.
set -u
cd "$(dirname "$0")"

hisseler=""; dosya=""; us=0; ad=""; bekle=30; azami=3; yeniden=0; kuru=0
while [ $# -gt 0 ]; do
  case "$1" in
    --hisseler|-Hisseler) shift; hisseler="${1:-}" ;;
    --dosya|-Dosya) shift; dosya="${1:-}" ;;
    --us|-US) us=1 ;;
    --ad|-Ad) shift; ad="${1:-}" ;;
    --bekle|-Bekle) shift; bekle="${1:-30}" ;;
    --azami-hata|-AzamiHata) shift; azami="${1:-3}" ;;
    --yeniden-dene|-YenidenDene) shift; yeniden="${1:-0}" ;;
    --kuru|-Kuru) kuru=1 ;;
    -h|--help) sed -n 2,10p "$0"; exit 0 ;;
    *) echo "Bilinmeyen secenek: $1" >&2; exit 2 ;;
  esac
  shift
done

ham=$(printf '%s\n' "$hisseler" | tr ',;' '  ')
if [ -n "$dosya" ]; then
  [ -f "$dosya" ] || { echo "Dosya bulunamadi: $dosya" >&2; exit 2; }
  ham="$ham $(sed 's/#.*$//' "$dosya" | tr ',;' '  ')"
fi

liste=()
for h in $ham; do
  s=$(printf '%s' "$h" | tr '[:lower:]' '[:upper:]')
  if [ "$us" -eq 0 ] && ! printf '%s' "$s" | grep -q '[.=^-]'; then s="$s.IS"; fi
  dup=0; for x in ${liste[@]+"${liste[@]}"}; do [ "$x" = "$s" ] && dup=1; done
  [ "$dup" -eq 0 ] && liste+=("$s")
done
[ "${#liste[@]}" -gt 0 ] || { echo "Hisse listesi bos: --hisseler ya da --dosya verin." >&2; exit 2; }
[ -n "$ad" ] || ad="toplu_$(date +%Y%m%d_%H%M)"
case "$ad" in *[!A-Za-z0-9._-]*) echo "Gecersiz --ad: $ad" >&2; exit 2 ;; esac

if [ "$kuru" -eq 1 ]; then
  echo "Plan ($ad): ${#liste[@]} hisse, sirayla, aralarda $bekle sn"
  n=0; for s in "${liste[@]}"; do n=$((n+1)); printf '  %2d. %s\n' "$n" "$s"; done
  echo "Art arda hata siniri: $azami; hisse basina yeniden deneme: $yeniden"
  exit 0
fi

kok="$(pwd)"; raporlar="$kok/data/logs/reports"; dizin="$kok/data/toplu/$ad"
mkdir -p "$dizin"; durum="$dizin/durum.json"; log="$dizin/toplu.log"
tmpdurum="$dizin/.durum.tsv"   # hisse<TAB>durum<TAB>cikis<TAB>sure<TAB>rapor ; JSON bundan uretilir
: >> "$tmpdurum"

yaz_log() { l="$(date '+%Y-%m-%d %H:%M:%S') $*"; echo "$l" >> "$log"; echo "$l"; }
getir() { awk -F'\t' -v h="$1" -v a="$2" '$1==h{print $a}' "$tmpdurum" | tail -n1; }
koy() { # hisse durum cikis sure rapor
  awk -F'\t' -v h="$1" '$1!=h' "$tmpdurum" > "$tmpdurum.n" 2>/dev/null || true
  printf '%s\t%s\t%s\t%s\t%s\n' "$1" "$2" "$3" "$4" "$5" >> "$tmpdurum.n"; mv "$tmpdurum.n" "$tmpdurum"
}
json_yaz() {
  { echo "["; ilk=1
    for s in "${liste[@]}"; do
      d=$(getir "$s" 2); [ -n "$d" ] || d="bekliyor"
      [ "$ilk" -eq 1 ] || echo ","; ilk=0
      printf '  {"hisse": "%s", "durum": "%s", "cikis_kodu": "%s", "sure_sn": "%s", "rapor": "%s"}' \
        "$s" "$d" "$(getir "$s" 3)" "$(getir "$s" 4)" "$(getir "$s" 5 | sed 's/\\/\\\\/g; s/"/\\"/g')"
    done; echo; echo "]"; } > "$durum"
}
bugun_rapor() { # bugun tarihli, complete_report.html + scorecard.json olan en yeni klasor
  b=$(date +%Y%m%d)
  for d in $(ls -dt "$raporlar/$1"_"$b"_* 2>/dev/null); do
    [ -f "$d/complete_report.html" ] && [ -f "$d/scorecard.json" ] && { echo "$d"; return; }
  done
}

yaz_log "Toplu kosu basladi: $ad, ${#liste[@]} hisse"
json_yaz
ardisik=0; dur=0; son_gercek=0
for s in "${liste[@]}"; do
  d0=$(getir "$s" 2)
  if [ "$d0" = "tamam" ] || [ "$d0" = "mevcut" ]; then yaz_log "$s atlandi (onceki durum: $d0)"; continue; fi
  [ "$dur" -eq 1 ] && continue
  m=$(bugun_rapor "$s")
  if [ -n "$m" ]; then koy "$s" mevcut "" "" "$m"; json_yaz; yaz_log "$s icin bugunku tam rapor var, yeniden kosulmadi"; continue; fi
  if [ "$son_gercek" -eq 1 ] && [ "$bekle" -gt 0 ]; then yaz_log "$bekle sn bekleniyor"; sleep "$bekle"; fi
  hak=$((1 + yeniden)); ok=0; deneme=1
  while [ "$deneme" -le "$hak" ] && [ "$ok" -eq 0 ]; do
    koy "$s" calisiyor "" "" ""; json_yaz; yaz_log "$s kosuluyor (deneme $deneme/$hak)"
    bas=$(date +%s); isaret="$dizin/.bas"; : > "$isaret"
    if [ "$us" -eq 1 ]; then ./analiz.sh "$s" --us --no-open < /dev/null > "$dizin/${s}_$deneme.out.log" 2> "$dizin/${s}_$deneme.err.log"
    else ./analiz.sh "$s" --no-open < /dev/null > "$dizin/${s}_$deneme.out.log" 2> "$dizin/${s}_$deneme.err.log"; fi
    kod=$?; son_gercek=1; sure=$(( $(date +%s) - bas ))
    rapor=""
    if [ "$kod" -eq 0 ]; then
      for d in $(ls -dt "$raporlar/${s}"_* 2>/dev/null); do
        [ -f "$d/complete_report.html" ] && [ "$d/complete_report.html" -nt "$isaret" ] && { rapor="$d"; break; }
      done
    fi
    if [ "$kod" -eq 0 ] && [ -n "$rapor" ]; then
      koy "$s" tamam 0 "$sure" "$rapor"; ok=1; ardisik=0; yaz_log "$s tamam ($sure sn)"
    else
      [ "$kod" -eq 0 ] && kod=-1
      koy "$s" hata "$kod" "$sure" ""; ardisik=$((ardisik+1)); yaz_log "$s HATA (cikis kodu $kod)"
    fi
    json_yaz
    [ "$ok" -eq 0 ] && [ "$ardisik" -ge "$azami" ] && break
    deneme=$((deneme+1))
  done
  if [ "$ok" -eq 0 ] && [ "$ardisik" -ge "$azami" ]; then yaz_log "Art arda $ardisik hata: durduruldu."; dur=1; fi
done

{ echo "# Toplu kosu: $ad"; echo; echo "| Hisse | Durum | Sure (sn) | Rapor |"; echo "|---|---|---|---|"
  for s in "${liste[@]}"; do d=$(getir "$s" 2); echo "| $s | ${d:-bekliyor} | $(getir "$s" 4) | $(getir "$s" 5) |"; done; } > "$dizin/ozet.md"
cat "$dizin/ozet.md"
yaz_log "Toplu kosu bitti: $ad"
[ "$dur" -eq 1 ] && exit 2
for s in "${liste[@]}"; do d=$(getir "$s" 2); { [ "$d" = "tamam" ] || [ "$d" = "mevcut" ]; } || exit 1; done
exit 0
