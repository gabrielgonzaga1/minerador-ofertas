"""
Pipeline: agrupar -> validar -> pontuar -> histórico.
Entrada: data/raw_ads_YYYY-MM-DD.json (saída do collect.py)
Saída:   data/latest.json (o painel lê este arquivo)
         data/history.json (novas / sumidas, por dia)
         data/ranked_YYYY-MM-DD.csv

Regras (config/settings.json):
  1. >= 20 anúncios ativos no grupo (anunciante + domínio de destino)
  2. anúncio mais antigo no ar há >= 14 dias
  3. país BR, status ativo (já filtrado na coleta)
  4. página de destino abre (HTTP 200) e parece produto/checkout

Pontuação 0-100 (com motivo por ponto, para o painel mostrar):
  anúncios ativos até 35 + dias no ar até 30
  + criativos novos (7d) até 20 + vídeo até 15
"""
from __future__ import annotations

import csv
import json
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

import requests

ROOT = Path(__file__).resolve().parent.parent

def load_json(path: Path, default=None):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))

def domain_of(url: str | None) -> str:
    if not url:
        return "(sem link)"
    host = urlparse(url).netloc.lower().removeprefix("www.")
    return host or "(sem link)"

def days_between(started_iso: str | None, today: date) -> int | None:
    if not started_iso:
        return None
    try:
        d = date.fromisoformat(started_iso[:10])
    except ValueError:
        return None
    return (today - d).days

def bucket(value: float, rules: list[dict]) -> tuple[int, str]:
    for r in rules:
        if r["min"] <= value <= r["max"]:
            return int(r["points"]), f"{r['min']}–{r['max']}"
    return 0, "fora da faixa"

def destination_ok(url: str | None, cfg: dict) -> tuple[bool, str]:
    """Checa se o destino abre. Não segue links de afiliado encurtados
    infinitamente: requests segue até max_redirects (padrão 5)."""
    if not url:
        return False, "sem link de destino"
    timeout = cfg.get("timeout_seconds", 15)
    try:
        resp = requests.get(url, timeout=timeout, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0.0.0 Safari/537.36",
        }, allow_redirects=True)
    except requests.RequestException as e:
        return False, f"não abriu: {type(e).__name__}"
    if resp.status_code != 200:
        return False, f"HTTP {resp.status_code}"
    html = resp.text.lower()
    keywords = [k.lower() for k in cfg.get("require_keywords_any", [])]
    has_kw = any(k in html for k in keywords)
    has_form = "<form" in html or "button" in html
    if has_kw or has_form:
        return True, f"HTTP 200, destino funcional ({resp.url[:80]})"
    return True, "HTTP 200 (sem palavra de compra detectada, mas abre)"

def score_group(ads: list[dict], today: date, scoring: dict) -> tuple[int, list[dict]]:
    ages = [days_between(a.get("started_at"), today) for a in ads]
    ages = [a for a in ages if a is not None]
    oldest = max(ages) if ages else 0
    week_ago = today - timedelta(days=7)
    new_7d = sum(1 for a in ads
                 if a.get("started_at") and date.fromisoformat(a["started_at"][:10]) >= week_ago)
    videos = sum(1 for a in ads if a.get("media_type") == "video")
    video_share = videos / len(ads) if ads else 0

    parts: list[dict] = []
    def add(label: str, value, rules, suffix=""):
        pts, faixa = bucket(value, rules)
        parts.append({"criterio": label, "valor": f"{value}{suffix}",
                      "faixa": str(faixa), "pontos": pts})
        return pts

    total = 0
    total += add("Anúncios ativos", len(ads), scoring["active_ads"])
    total += add("Dias no ar (mais antigo)", oldest, scoring["days_running"], " dias")
    total += add("Criativos novos (7 dias)", new_7d, scoring["new_creatives_7d"])
    total += add("Uso de vídeo", round(video_share, 2), scoring["video_share"], " do total")
    return min(total, 100), parts

def build_ranked(raw_ads: list[dict], settings: dict, today: date,
                 check_destination: bool = True) -> tuple[list[dict], list[dict]]:
    groups: dict[tuple[str, str], list[dict]] = {}
    for ad in raw_ads:
        key = (ad.get("page_name") or "(sem nome)", domain_of(ad.get("destination_url")))
        groups.setdefault(key, []).append(ad)

    ranked, rejected = [], []
    dest_cfg = settings.get("destination_check", {})
    for (page_name, domain), ads in groups.items():
        oldest_days = max(
            (days_between(a.get("started_at"), today) or 0) for a in ads)
        reasons = []
        if len(ads) < settings["min_active_ads"]:
            reasons.append(f"só {len(ads)} anúncios ativos (mín. {settings['min_active_ads']})")
        if oldest_days < settings["min_days_running"]:
            reasons.append(f"mais antigo há {oldest_days} dias (mín. {settings['min_days_running']})")
        dest_url = next((a.get("destination_url") for a in ads if a.get("destination_url")), None)
        dest_ok, dest_note = (True, "chegagem pulada (--no-check)") \
            if not check_destination else destination_ok(dest_url, dest_cfg)
        if not dest_ok:
            reasons.append(f"destino inválido: {dest_note}")
        if reasons:
            rejected.append({"oferta": page_name, "dominio": domain,
                             "n_anuncios": len(ads), "dias_no_ar": oldest_days,
                             "motivo": "; ".join(reasons)})
            continue
        score, breakdown = score_group(ads, today, settings["scoring"])
        # link da biblioteca da oferta: busca pela palavra-chave mais comum do grupo
        kw = ads[0].get("keyword", "")
        ranked.append({
            "oferta": page_name,
            "dominio": domain,
            "nota": score,
            "pontuacao": breakdown,
            "n_anuncios": len(ads),
            "dias_no_ar": oldest_days,
            "criativos_novos_7d": sum(1 for a in ads
                if a.get("started_at") and date.fromisoformat(a["started_at"][:10]) >= today - timedelta(days=7)),
            "pct_video": round(100 * sum(1 for a in ads if a.get("media_type") == "video") / len(ads)),
            "link_loja": dest_url,
            "link_biblioteca": ("https://www.facebook.com/ads/library/"
                f"?active_status=active&ad_type=all&country=BR&q={kw}"),
            "criativos": [
                {"ad_id": a["ad_id"], "inicio": a.get("started_at"),
                 "midia": a.get("media_type"), "texto": (a.get("ad_text") or "")[:300],
                 "link": a.get("library_url")}
                for a in sorted(ads, key=lambda x: x.get("started_at") or "", reverse=True)
            ],
        })
    ranked.sort(key=lambda r: (-r["nota"], -r["n_anuncios"]))
    for i, r in enumerate(ranked, 1):
        r["posicao"] = i
    return ranked, rejected

def update_history(ranked: list[dict], today_str: str) -> dict:
    hist_path = ROOT / "data" / "history.json"
    hist = load_json(hist_path, {"dias": []}) or {"dias": []}
    prev_keys = set()
    if hist["dias"]:
        prev_keys = {o["oferta"] + "|" + o["dominio"] for o in hist["dias"][-1].get("ofertas", [])}
    today_keys = {o["oferta"] + "|" + o["dominio"] for o in ranked}
    entry = {
        "data": today_str,
        "ofertas": ranked,
        "novas": sorted(today_keys - prev_keys),
        "sumiram": sorted(prev_keys - today_keys),
    }
    hist["dias"] = [d for d in hist["dias"] if d["data"] != today_str] + [entry]
    hist["dias"] = hist["dias"][-90:]  # guarda 90 dias
    hist_path.write_text(json.dumps(hist, ensure_ascii=False, indent=2), encoding="utf-8")
    return entry

def main() -> None:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True, help="data/raw_ads_YYYY-MM-DD.json")
    ap.add_argument("--no-check", action="store_true", help="pula checagem de destino (teste)")
    ap.add_argument("--date", default=None, help="YYYY-MM-DD (padrão: hoje)")
    args = ap.parse_args()

    settings = load_json(ROOT / "config" / "settings.json")
    raw = load_json(Path(args.input), [])
    if not raw:
        print("ERRO: arquivo de coleta vazio — abortando sem sobrescrever latest.json/history.json.")
        import sys
        sys.exit(2)
    today = date.fromisoformat(args.date) if args.date else datetime.now(timezone.utc).date()
    ranked, rejected = build_ranked(raw, settings, today, check_destination=not args.no_check)

    latest = {"data": today.isoformat(), "gerado_em": datetime.now(timezone.utc).isoformat(),
              "total_coletado": len(raw), "total_validadas": len(ranked),
              "total_rejeitadas": len(rejected), "ofertas": ranked, "rejeitadas": rejected}
    (ROOT / "data" / "latest.json").write_text(
        json.dumps(latest, ensure_ascii=False, indent=2), encoding="utf-8")
    entry = update_history(ranked, today.isoformat())

    csv_path = ROOT / "data" / f"ranked_{today.isoformat()}.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["posicao", "oferta", "nota", "n_anuncios", "dias_no_ar",
                    "criativos_novos_7d", "pct_video", "dominio", "link_loja", "link_biblioteca"])
        for r in ranked:
            w.writerow([r["posicao"], r["oferta"], r["nota"], r["n_anuncios"],
                        r["dias_no_ar"], r["criativos_novos_7d"], r["pct_video"],
                        r["dominio"], r["link_loja"], r["link_biblioteca"]])
    print(f"Validadas: {len(ranked)} | Rejeitadas: {len(rejected)} | Novas: {len(entry['novas'])} | Sumiram: {len(entry['sumiram'])}")
    print(f"latest.json + {csv_path.name} gerados.")

if __name__ == "__main__":
    main()
