# Minerador de Ofertas Validadas — Biblioteca de Anúncios da Meta (Brasil)

Encontra ofertas que **já provaram que vendem**, minerando a Biblioteca de Anúncios da Meta, e entrega uma lista ranqueada todo dia. **100% gratuito: sem API paga, sem cartão de crédito.**

- **Coleta:** Playwright no GitHub Actions (1x/dia, cron)
- **Armazenamento:** JSON/CSV no próprio repositório (nada de banco pago; Supabase é opcional)
- **Painel:** página estática — GitHub Pages ou Vercel, grátis
- **Alerta:** Telegram opcional, grátis

## Filtros obrigatórios (uma oferta só entra se cumprir todos)

| # | Regra | Onde está |
|---|-------|-----------|
| 1 | ≥ **20 anúncios ativos** do mesmo anunciante + mesmo domínio de destino | `scraper/pipeline.py` + `config/settings.json` (`min_active_ads`) |
| 2 | Pelo menos 1 anúncio no ar há ≥ **14 dias** ("Em veiculação desde") | `min_days_running` |
| 3 | País **Brasil**, status **ativo** | URL da coleta em `scraper/collect.py` |
| 4 | Página de destino **abre** (HTTP 200) e parece produto/checkout | `destination_ok()` em `pipeline.py` |

## Pontuação (0–100, com motivo por ponto)

| Critério | Até | Lógica |
|---|---|---|
| Anúncios ativos | 35 | 20–29 → 15 · 30–49 → 25 · 50+ → 35 |
| Dias no ar (mais antigo) | 30 | 14–20 → 15 · 21–30 → 22 · 31–60 → 27 · 61+ → 30 |
| Criativos novos nos últimos 7 dias | 20 | 0 → 0 · 1–2 → 8 · 3–5 → 14 · 6+ → 20 |
| Uso de vídeo | 15 | 0% → 0 · 1–29% → 5 · 30–70% → 10 · 71%+ → 15 |

Os pesos e as faixas estão em `config/settings.json` — mude sem tocar no código. O painel mostra o motivo de cada ponto em "ver criativos".

## Estrutura

```
minerador-ofertas/
├── config/
│   ├── keywords.json      # ← EDITE AQUI: palavras-chave de nicho
│   └── settings.json      # limites, pausas, pesos da nota
├── scraper/
│   ├── collect.py         # Playwright: Biblioteca de Anúncios -> data/raw_ads_*.json
│   ├── pipeline.py        # agrupa, valida, pontua, gera latest.json + CSV + history.json
│   ├── telegram.py        # top 10 do dia no Telegram (opcional)
│   └── run.py             # orquestrador: coleta -> pipeline -> telegram
├── dashboard/index.html   # painel estático (tabela ranqueada, busca, exportar CSV)
├── data/
│   ├── latest.json        # o painel lê este arquivo
│   ├── history.json       # novas / sumidas por dia (90 dias)
│   └── ranked_YYYY-MM-DD.csv
└── .github/workflows/daily.yml   # roda todo dia às 08:00 (Brasília)
```

## Teste em 1 minuto (sem coletar nada)

```bash
cd minerador-ofertas
pip install requests          # só para o teste; a coleta usa Playwright
python scraper/run.py --sample
# Validadas: 3 | Rejeitadas: 2 | Novas: 3 | Sumiram: 0
python -m http.server 8000 --directory dashboard
# abra http://localhost:8000  (o painel lê ../data/latest.json)
```

A amostra inclui 3 ofertas validadas e 2 rejeitadas (8 anúncios só; e 25 anúncios mas só 5 dias no ar), para você ver os filtros funcionando.

## Rodar a coleta real (local)

```bash
pip install -r requirements.txt
python -m playwright install chromium
python scraper/run.py
```

Isso abre a Biblioteca de Anúncios por palavra-chave, faz scroll com pausas aleatórias de 2–5 s e salva `data/raw_ads_<hoje>.json`, depois valida e pontua. Demora alguns minutos (20 palavras × ~25 scrolls). Não rode em paralelo nem acelere as pausas — é isso que evita bloqueio.

## Publicar de graça (recomendado)

### 1. GitHub (coleta automática todo dia)

1. Crie um repositório **público** no GitHub e suba esta pasta.
2. Pronto: `.github/workflows/daily.yml` já agenda a coleta às **08:00 (Brasília)** e commita o resultado em `data/`. Para rodar agora: **Actions → Minerador de ofertas → Run workflow**.

### 2. Painel no GitHub Pages (grátis)

Repo → **Settings → Pages → Source: Deploy from a branch → Branch: main, pasta `/dashboard`**. O painel fica em `https://<seu-usuario>.github.io/<repo>/`. Ele lê `data/latest.json` do mesmo repositório.

Alternativa: **Vercel** (grátis, sem cartão) — importe o repo, root directory `dashboard`, e aponte o fetch para o `latest.json` publicado (ou suba `data/` junto).

### 3. Telegram — top 10 do dia (opcional)

1. Fale com **@BotFather** no Telegram, crie um bot, copie o token.
2. Envie qualquer mensagem ao bot e abra `https://api.telegram.org/bot<TOKEN>/getUpdates` para copiar o `chat.id`.
3. Repo → **Settings → Secrets → Actions**: crie `TELEGRAM_BOT_TOKEN` e `TELEGRAM_CHAT_ID`. O workflow envia o top 10 sozinho. Local: `export TELEGRAM_BOT_TOKEN=... TELEGRAM_CHAT_ID=...` e rode `python scraper/telegram.py`.

## Editar as palavras-chave

Abra `config/keywords.json` e edite a lista — uma por linha. Vale misturar:

- **Intenção de compra:** `"frete grátis"`, `"compre agora"`, `"garanta o seu"`, `"pix"`, `"pague na entrega"`, `"12x sem juros"`
- **Produto:** `"caixa de som"`, `"fritadeira air fryer"`, `"organizador"`, `"kit"`
- **Nicho:** `"emagrecer"`, `"curso online"`, `"renda extra"`

`max_ads_per_keyword` e `scrolls_per_keyword` controlam o volume por palavra. O commit da edição já vale na próxima execução diária.

## Histórico: novas e sumidas

Todo dia o pipeline compara com o dia anterior e grava em `data/history.json`:
- **novas:** ofertas que apareceram hoje
- **sumiram:** ofertas que estavam ontem e pararam de rodar

O painel mostra as duas listas. Uma oferta que some depois de semanas no ar é sinal de saturação ou problema — e uma nova que já nasce com 20+ anúncios é sinal de escala agressiva.

## Limites honestos (leia antes de confiar cegamente)

- **A Meta muda o layout da Biblioteca com frequência.** Os seletores em `collect.py` usam o texto "Em veiculação desde" como âncora (mais estável que classes CSS), mas se a coleta voltar vazia, o run falha com log claro e o `latest.json` anterior é preservado — nunca inventa dados.
- **Não é prova de lucro**, é prova de *esforço de mídia*: quem mantém 20+ anúncios por 14+ dias está gastando para manter aquilo no ar. Valide margem, ticket e checkout antes de copiar qualquer oferta.
- **Não acelere as pausas** nem rode várias palavras em paralelo a partir do mesmo IP: a Biblioteca é pública, mas comportamento de robô agressivo leva a bloqueio temporário.
- **Destino funcional ≠ oferta boa:** a checagem só descarta link quebrado/404. O resto é com você: abra a loja, veja o preço, o checkout e a reputação.
- **Classificação de nicho é por regras** (palavra-chave de origem + domínio), sem IA paga, como pedido. Se quiser refinar, edite `keywords.json` por nicho em vez de uma lista única.

## Custo

| Item | Custo |
|---|---|
| GitHub Actions (2.000 min/mês no free) | R$ 0 — 1 run/dia de ~10–20 min cabe folgado |
| GitHub Pages / Vercel (hobby) | R$ 0 |
| Telegram Bot API | R$ 0 |
| Playwright / Chromium | R$ 0 |
| **Total** | **R$ 0, sem cartão** |
