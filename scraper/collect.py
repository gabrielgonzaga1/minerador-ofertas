"""
Coleta na Biblioteca de Anúncios da Meta — Brasil, ativos.
Fonte: https://www.facebook.com/ads/library/

Como funciona:
  1. Abre a URL de busca por palavra-chave (sem login).
  2. Faz scroll com pausas aleatórias de 2 a 5 s (config/settings.json).
  3. Extrai de cada card: página, ID, data de início, texto, link de destino,
     tipo de mídia e link da biblioteca.
  4. Salva tudo em data/raw_ads_YYYY-MM-DD.json (sem filtrar ainda).

Anti-bloqueio (gratuito, sem proxy pago):
  - pausas aleatórias, scroll humano, user-agent de navegador real
  - 1 palavra-chave por vez, sem paralelismo agressivo
  - se a Meta devolver página vazia / captcha, o run falha com log claro
    em vez de inventar dados — o histórico do dia anterior é preservado.

Uso:
  python scraper/collect.py --keyword "frete grátis"
  python scraper/collect.py --all          # todas as keywords do config
"""
from __future__ import annotations

import argparse
import json
import random
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, urlparse

ROOT = Path(__file__).resolve().parent.parent

def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))

def ads_library_url(keyword: str) -> str:
    # Parâmetros oficiais da Biblioteca: país BR, ativos, todos os tipos,
    # busca por palavra-chave sem ordem.
    return (
        "https://www.facebook.com/ads/library/"
        "?active_status=active&ad_type=all&country=BR"
        f"&media_type=all&q={quote(keyword)}&search_type=keyword_unordered"
    )

START_MARKERS = [
    "Veiculação iniciada em",  # pt-BR ATUAL (confirmado 08/12/2026) — era este o bug:
    "Em veiculação desde",   # pt-BR antigo — a 1ª coleta real zerou porque
    "Started running on",    # en — a Meta serve a Biblioteca em inglês
    "Active since",          # en (variante)
    "Em circulação desde",  # pt variante
    "En circulación desde", # es
]

def parse_started(text: str) -> str | None:
    """'Em veiculação desde 12 de nov. de 2025' -> '2025-11-12' (ISO).
    Também entende inglês: 'Started running on Nov 12, 2025'."""
    months_pt = {"jan": 1, "fev": 2, "mar": 3, "abr": 4, "mai": 5, "jun": 6,
              "jul": 7, "ago": 8, "set": 9, "out": 10, "nov": 11, "dez": 12}
    m = re.search(r"(\d{1,2})\s+de\s+([a-z]{3})\.?\s+de\s+(\d{4})", text, re.I)
    if m:
        day, mon, year = int(m.group(1)), months_pt.get(m.group(2).lower()[:3]), int(m.group(3))
        if mon:
            return f"{year:04d}-{mon:02d}-{day:02d}"
    months_en = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
                 "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}
    m = re.search(r"([A-Za-z]{3,9})\.?\s+(\d{1,2}),\s+(\d{4})", text)
    if m:
        mon = months_en.get(m.group(1).lower()[:3])
        if mon:
            return f"{int(m.group(3)):04d}-{mon:02d}-{int(m.group(2)):02d}"
    m = re.search(r"(\d{1,2})\s+([A-Za-z]{3,9})\.?\s+(\d{4})", text)
    if m:
        mon = months_en.get(m.group(2).lower()[:3])
        if mon:
            return f"{int(m.group(3)):04d}-{mon:02d}-{int(m.group(1)):02d}"
    return None

def extract_ads(page) -> list[dict]:
    """Lê os cards já carregados no DOM. Seletores tolerantes a mudanças
    de layout: procuram por texto, não por classes geradas pela Meta.
    Testa vários marcadores (pt/en/es) — a causa mais provável de 0 anúncios
    na 1ª coleta real (08/12) foi a Biblioteca vir em inglês no IP do
    GitHub Actions, onde 'Em veiculação desde' não existe no DOM."""
    ads: list[dict] = []
    seen: set[str] = set()
    # Cada card contém a data de início — é a âncora mais estável.
    # Usa o marcador mais interno possível: divs aninhadas repetem o texto,
    # então deduplica pelo hash do texto.
    for marker in START_MARKERS:
        try:
            cards = page.locator(f"div:has-text('{marker}')").all()
        except Exception:
            continue
        for card in cards:
            try:
                text = card.inner_text(timeout=2000)
            except Exception:
                continue
            if not any(mk in text for mk in START_MARKERS):
                continue
            # Descarta containers grandes demais (a página inteira também
            # contém o marcador): um card real tem < 4000 caracteres.
            if len(text) > 4000:
                continue
            # ID do anúncio: aparece no link "Ver detalhes do anúncio" / URL da biblioteca
            ad_id = None
            try:
                hrefs = card.locator("a[href*='ads/library']").all()
                for a in hrefs:
                    href = a.get_attribute("href") or ""
                    m = re.search(r"id=(\d+)", href)
                    if m:
                        ad_id = m.group(1)
                        break
            except Exception:
                pass
            if not ad_id:
                # fallback: hash do texto (evita duplicar o mesmo card em scrolls)
                ad_id = f"hash-{abs(hash(text)) % 10**12}"
            if ad_id in seen:
                continue
            seen.add(ad_id)

            started = parse_started(text)
            # Link de destino: primeiro link externo que não seja facebook.com
            dest = None
            try:
                for a in card.locator("a[href^='http']").all():
                    href = a.get_attribute("href") or ""
                    host = urlparse(href).netloc
                    if host and "facebook.com" not in host and "fb.com" not in host:
                        dest = href
                        break
            except Exception:
                pass
            # Nome da página: primeira linha útil do card (pula marcadores,
            # "Patrocinado"/"Sponsored" e "Ver detalhes")
            skip = ("Patrocinado", "Sponsored", "Ver detalhes", "See details")
            lines = [ln.strip() for ln in text.splitlines() if ln.strip()
                     and not any(mk in ln for mk in START_MARKERS)
                     and not ln.startswith(skip)]
            page_name = lines[0] if lines else ""
            # Tipo de mídia: vídeo se houver <video> no card
            try:
                media = "video" if card.locator("video").count() > 0 else "image"
            except Exception:
                media = "unknown"
            ads.append({
                "ad_id": ad_id,
                "page_name": page_name,
                "started_at": started,
                "ad_text": text[:2000],
                "destination_url": dest,
                "media_type": media,
                "library_url": f"https://www.facebook.com/ads/library/?id={ad_id}" if ad_id.startswith("1") or ad_id.isdigit() else "https://www.facebook.com/ads/library/?active_status=active&ad_type=all&country=BR",
                "collected_at": datetime.now(timezone.utc).isoformat(),
            })
    return ads

def diagnose_page(page, keyword: str) -> None:
    """Log de diagnóstico quando 0 anúncios são encontrados — aparece
    nos logs do GitHub Actions e diz exatamente o que a página mostrou."""
    try:
        title = page.title()
        body = page.locator("body").inner_text(timeout=5000)
    except Exception as e:
        print(f"  DIAGNÓSTICO [{keyword}]: não consegui ler a página: {e}")
        return
    lib_links = 0
    try:
        lib_links = page.locator("a[href*='ads/library']").count()
    except Exception:
        pass
    markers = {mk: body.count(mk) for mk in START_MARKERS if mk in body}
    print(f"  DIAGNÓSTICO [{keyword}]: título='{title}' | texto={len(body)} chars "
          f"| links biblioteca={lib_links} | marcadores={markers or 'nenhum'}")
    print(f"  DIAGNÓSTICO [{keyword}]: início do texto: {body[:400]!r}")

def collect_keyword(keyword: str, settings: dict, max_ads: int, scrolls: int) -> list[dict]:
    from playwright.sync_api import sync_playwright

    pause_min, pause_max = settings.get("request_pause_seconds", [2, 5])
    all_ads: dict[str, dict] = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--no-sandbox"])
        ctx = browser.new_context(
            viewport={"width": 1280, "height": 900},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            locale="pt-BR",
        )
        page = ctx.new_page()
        page.goto(ads_library_url(keyword), wait_until="domcontentloaded", timeout=60_000)
        time.sleep(random.uniform(3, 5))
        # Banner de cookies, se aparecer: aceita para não tapar a lista.
        for label in ["Permitir todos os cookies", "Allow all cookies", "Aceitar tudo"]:
            try:
                page.get_by_role("button", name=label).click(timeout=3000)
                break
            except Exception:
                pass
        for i in range(scrolls):
            page.mouse.wheel(0, 2500)
            time.sleep(random.uniform(pause_min, pause_max))
            # A Biblioteca carrega ~24 cards e depois exige o botão
            # "Ver mais" / "See more" — scroll sozinho não basta.
            for label in ["Ver mais", "See more", "Mostrar mais"]:
                try:
                    page.get_by_role("button", name=label).click(timeout=2000)
                    time.sleep(random.uniform(2, 3))
                    break
                except Exception:
                    pass
            for ad in extract_ads(page):
                ad["keyword"] = keyword
                all_ads[ad["ad_id"]] = ad
            if len(all_ads) >= max_ads:
                break
            # Se não carregou nada novo em 3 scrolls seguidos, diagnostica e para.
            if i >= 3 and len(all_ads) == 0:
                diagnose_page(page, keyword)
                break
        if len(all_ads) == 0:
            diagnose_page(page, keyword)
        browser.close()
    print(f"  [{keyword}] {len(all_ads)} anúncios únicos coletados")
    return list(all_ads.values())

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keyword", help="uma palavra-chave")
    ap.add_argument("--all", action="store_true", help="todas do config/keywords.json")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    cfg = load_json(ROOT / "config" / "keywords.json")
    settings = load_json(ROOT / "config" / "settings.json")
    keywords = cfg["keywords"] if args.all else [args.keyword or cfg["keywords"][0]]
    max_ads = int(cfg.get("max_ads_per_keyword", 120))
    scrolls = int(cfg.get("scrolls_per_keyword", 25))

    today = datetime.now(timezone.utc).date().isoformat()
    out = Path(args.out) if args.out else ROOT / "data" / f"raw_ads_{today}.json"
    out.parent.mkdir(parents=True, exist_ok=True)

    results: list[dict] = []
    for kw in keywords:
        print(f"Coletando: {kw}")
        try:
            results.extend(collect_keyword(kw, settings, max_ads, scrolls))
        except Exception as e:
            print(f"  ERRO em '{kw}': {e} — continuando com as próximas")
        time.sleep(random.uniform(2, 5))

    # dedup global por ad_id
    dedup = {a["ad_id"]: a for a in results}
    out.write_text(json.dumps(list(dedup.values()), ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Salvo: {out} ({len(dedup)} anúncios)")
    if len(dedup) == 0:
        # Guarda: 0 anúncios = coleta falhou, não é "não há ofertas".
        # Aborta aqui para o pipeline NÃO sobrescrever latest.json/history
        # com dados vazios (foi o que apagou o painel em 08/12).
        print("ERRO: 0 anúncios coletados em todas as palavras-chave — abortando antes do pipeline para preservar o latest.json anterior.")
        import sys
        sys.exit(2)

if __name__ == "__main__":
    main()
