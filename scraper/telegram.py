"""
Envia o top 10 do dia para o Telegram — 100% gratuito.
Pré-requisitos (sem cartão, sem API paga):
  1. No Telegram, fale com @BotFather, crie um bot, copie o token.
  2. Envie qualquer mensagem para o bot, depois abra:
     https://api.telegram.org/bot<TOKEN>/getUpdates
     e copie o "chat":{"id": ...}
  3. No GitHub: repo > Settings > Secrets > Actions, crie
     TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_ID.
     Local: export TELEGRAM_BOT_TOKEN=... TELEGRAM_CHAT_ID=...
Uso: python scraper/telegram.py
"""
from __future__ import annotations

import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

def send(text: str) -> None:
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    chat = os.environ["TELEGRAM_CHAT_ID"]
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    data = urllib.parse.urlencode({"chat_id": chat, "text": text, "parse_mode": "HTML"}).encode()
    req = urllib.request.Request(url, data=data)
    with urllib.request.urlopen(req, timeout=20) as r:
        if r.status != 200:
            raise RuntimeError(f"Telegram HTTP {r.status}")

def main() -> None:
    latest = json.loads((ROOT / "data" / "latest.json").read_text(encoding="utf-8"))
    top = latest["ofertas"][:10]
    if not top:
        print("Nada validado hoje — nada enviado.")
        return
    lines = [f"<b>Top 10 ofertas validadas — {latest['data']}</b>",
             f"{latest['total_validadas']} ofertas passaram nos filtros (≥20 anúncios, ≥14 dias no ar).", ""]
    for o in top:
        lines.append(f"{o['posicao']}. <b>{o['oferta']}</b> — {o['nota']}/100")
        lines.append(f"   {o['n_anuncios']} anúncios · {o['dias_no_ar']} dias no ar · {o['pct_video']}% vídeo")
        lines.append(f"   Loja: {o['link_loja']}")
        lines.append(f"   Biblioteca: {o['link_biblioteca']}")
        lines.append("")
    send("\n".join(lines))
    print(f"Top {len(top)} enviado ao Telegram.")

if __name__ == "__main__":
    if not os.environ.get("TELEGRAM_BOT_TOKEN") or not os.environ.get("TELEGRAM_CHAT_ID"):
        print("Telegram não configurado (TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID ausentes) — pulando.")
        sys.exit(0)
    main()
