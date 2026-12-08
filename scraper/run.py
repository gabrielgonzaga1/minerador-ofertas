"""
Orquestrador: coleta -> pipeline -> Telegram (opcional).
Uso local:
  python scraper/run.py --sample     # gera dados de exemplo, sem abrir o Facebook
  python scraper/run.py              # coleta real (demora; 1 palavra por vez)
  python scraper/run.py --no-check   # pula checagem de destino
No GitHub Actions ele roda com --all (todas as keywords).
"""
from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scraper"))

def sample_ads() -> list[dict]:
    """Dados de exemplo realistas para testar painel/pontuação sem coletar.
    3 ofertas validadas + 2 rejeitadas (poucos anúncios / pouco tempo no ar)."""
    today = datetime.now(timezone.utc).date()
    def ad(page, domain, days_ago, i, media="video", kw="kit"):
        d = today - timedelta(days=days_ago)
        return {"ad_id": f"{abs(hash(page+str(i)))%10**10}", "page_name": page,
                "started_at": d.isoformat(), "ad_text": f"Oferta {page} — garanta o seu com frete grátis e pague no pix.",
                "destination_url": f"https://{domain}/produto", "media_type": media,
                "library_url": "https://www.facebook.com/ads/library/?active_status=active&ad_type=all&country=BR",
                "keyword": kw, "collected_at": datetime.now(timezone.utc).isoformat()}
    ads: list[dict] = []
    # Oferta A: 42 anúncios, mais antigo há 45 dias, 8 novos em 7d, 70% vídeo
    for i in range(42):
        ads.append(ad("Kit Organizador Pro", "lojaorganizadora.com.br",
                      random.choice([45, 30, 20, 3, 2, 1]), i,
                      "video" if i % 10 < 7 else "image", "organizador"))
    # Oferta B: 27 anúncios, mais antigo há 21 dias, 2 novos, 20% vídeo
    for i in range(27):
        ads.append(ad("Caixa de Som Blast", "somblast.shop",
                      random.choice([21, 18, 15, 5]), i,
                      "video" if i % 5 == 0 else "image", "caixa de som"))
    # Oferta C: 55 anúncios, mais antigo há 90 dias, 12 novos, 50% vídeo
    for i in range(55):
        ads.append(ad("Método Emagrecer Leve", "emagrecerleve.com.br",
                      random.choice([90, 60, 40, 4, 2]), i,
                      "video" if i % 2 == 0 else "image", "emagrecer"))
    # Rejeitada: só 8 anúncios
    for i in range(8):
        ads.append(ad("Fritadeira Turbo X", "turbox.shop", 30, i, "image", "fritadeira air fryer"))
    # Rejeitada: no ar há só 5 dias
    for i in range(25):
        ads.append(ad("Tênis Runner Max", "runnermax.com.br", 5, i, "video", "tênis"))
    return ads

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", action="store_true")
    ap.add_argument("--no-check", action="store_true")
    args = ap.parse_args()
    today = datetime.now(timezone.utc).date().isoformat()

    if args.sample:
        raw_path = ROOT / "data" / f"raw_ads_{today}.json"
        raw_path.write_text(json.dumps(sample_ads(), ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Amostra gerada: {raw_path}")
    else:
        r = subprocess.run([sys.executable, str(ROOT / "scraper" / "collect.py"), "--all"],
                           check=False)
        if r.returncode != 0:
            print("Coleta falhou — latest.json anterior foi preservado.")
            sys.exit(r.returncode)
        raw_path = ROOT / "data" / f"raw_ads_{today}.json"

    cmd = [sys.executable, str(ROOT / "scraper" / "pipeline.py"),
           "--input", str(raw_path), "--date", today]
    if args.no_check or args.sample:
        cmd.append("--no-check")  # na amostra, os domínios são fictícios
    subprocess.run(cmd, check=True)

    # Telegram opcional: só envia se as variáveis existirem
    # (no GitHub Actions isso roda como passo separado; aqui, local, também funciona)
    import os
    if os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID"):
        subprocess.run([sys.executable, str(ROOT / "scraper" / "telegram.py")], check=False)
    else:
        print("Telegram não configurado — pulando (veja scraper/telegram.py).")

if __name__ == "__main__":
    main()
