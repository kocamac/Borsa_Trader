#!/usr/bin/env bash
# Tek komutla hisse analizi: Borsa MCP + TradingAgents (analiz.ps1'in bash karsiligi).
#
# Ornekler:
#   ./analiz.sh KCHOL               # BIST varsayilir -> KCHOL.IS
#   ./analiz.sh NVDA --us           # sonek eklenmez
#   ./analiz.sh KCHOL --tam         # dort analist + sentiment dahil
#   ./analiz.sh KCHOL --yenile      # Borsa MCP onbellegini yok say, kaynaga yeniden sor
#   ./analiz.sh KCHOL --borsasiz    # Borsa MCP'yi hic deneme (Yahoo zinciri)
#   ./analiz.sh KCHOL --ekonomik    # hizli katman claude-haiku-4-5 (daha ucuz, daha dusuk kalite)
# Diger: --date YYYY-MM-DD (bos = bugun), --no-open (raporu acma). PowerShell tarzi -US, -Tam vb. de kabul edilir.
set -u
cd "$(dirname "$0")"

ticker=""; us=0; tam=0; yenile=0; borsasiz=0; ekonomik=0; noopen=0; tarih=""
while [ $# -gt 0 ]; do
  case "$1" in
    --us|-US|-us) us=1 ;;
    --tam|-Tam|-tam) tam=1 ;;
    --yenile|-Yenile|-yenile) yenile=1 ;;
    --borsasiz|-Borsasiz|-borsasiz) borsasiz=1 ;;
    --ekonomik|-Ekonomik|-ekonomik) ekonomik=1 ;;
    --no-open|-NoOpen|-noopen) noopen=1 ;;
    --date|-Date|-date) shift; tarih="${1:-}" ;;
    -h|--help) sed -n 2,11p "$0"; exit 0 ;;
    -*) echo "Bilinmeyen secenek: $1" >&2; exit 2 ;;
    *) ticker="$1" ;;
  esac
  shift
done
[ -n "$ticker" ] || { echo "Kullanim: ./analiz.sh SEMBOL [--us] [--tam] [--yenile] [--borsasiz] [--ekonomik] [--date YYYY-MM-DD] [--no-open]" >&2; exit 2; }

symbol=$(printf '%s' "$ticker" | tr '[:lower:]' '[:upper:]' | tr -d '[:space:]')
if [ "$us" -eq 0 ] && ! printf '%s' "$symbol" | grep -q '[.=^-]'; then symbol="$symbol.IS"; fi
[ -n "$tarih" ] || tarih=$(date +%Y-%m-%d)

if [ "$tam" -eq 1 ]; then analysts="market,social,news,fundamentals"; else analysts="market,news,fundamentals"; fi

use_borsa=1
if [ "$borsasiz" -eq 0 ]; then
  echo "Borsa MCP ayaga kaldiriliyor..."
  if ! docker compose up -d --wait --wait-timeout 60 borsa-mcp; then
    echo "UYARI: borsa-mcp 60 sn icinde saglikli olmadi; analiz Borsa MCP olmadan (Yahoo zinciri) surdurulecek." >&2
    use_borsa=0
  fi
else
  echo "Borsa MCP kullanilmayacak (--borsasiz)."
  use_borsa=0
fi

echo "Analiz: $symbol ($tarih) | analistler: $analysts"
args=(compose run --rm)
[ -t 0 ] || args+=(-T)
[ "$use_borsa" -eq 0 ] && args+=(--no-deps -e BORSA_MCP_DISABLED=1)
[ "$yenile" -eq 1 ] && [ "$use_borsa" -eq 1 ] && args+=(-e BORSA_MCP_REFRESH=1)
[ "$ekonomik" -eq 1 ] && args+=(-e TRADINGAGENTS_QUICK_THINK_LLM=claude-haiku-4-5)
args+=(tradingagents --ticker "$symbol" --date "$tarih" --analysts "$analysts" --save --no-show)
docker "${args[@]}"
code=$?
if [ "$code" -ne 0 ]; then
  echo "Analiz bitmedi (cikis kodu $code). Ayrinti yukaridaki mesajda." >&2
  exit "$code"
fi

reports="$(pwd)/data/logs/reports"
latest=""
for d in $(ls -dt "$reports/${symbol}_"* 2>/dev/null); do
  if [ -f "$d/complete_report.html" ]; then latest="$d"; break; fi
done
[ -n "$latest" ] || { echo "complete_report.html bulunamadi: $reports" >&2; exit 1; }
echo "Rapor: $latest/complete_report.html"
[ -f "$latest/usage.json" ] && echo "Kullanim: $(tr '\n' ' ' < "$latest/usage.json")"

md="$latest/complete_report.md"
if [ -f "$md" ]; then
  tablo=$(awk '/^##[[:space:]]+Veri kaps/{f=1;next} f&&/^\|/{if($0 !~ /^\|[[:space:]]*-/ && $0 !~ /^\|[[:space:]]*Veri kalemi/){print}} f&&!/^\|/&&NF{exit}' "$md")
  if [ -n "$tablo" ]; then
    echo "Veri kapsami:"
    printf '%s\n' "$tablo" | sed -e 's/^|[[:space:]]*//' -e 's/[[:space:]]*|[[:space:]]*$//' -e 's/[[:space:]]*|[[:space:]]*/ | /g' -e 's/^/  /'
  fi
fi
if [ "$noopen" -eq 0 ]; then
  page="$latest/complete_report.html"
  if command -v xdg-open >/dev/null 2>&1; then xdg-open "$page" >/dev/null 2>&1 || true
  elif command -v open >/dev/null 2>&1; then open "$page" || true
  fi
fi
