#!/usr/bin/env python3
"""
Baixa TODOS os nomes e sobrenomes do Censo 2022 (IBGE), para o Brasil e
cada UF, e monta uma tabela pronta para ML / redação de nomes.

Um comando:
  python3 nomes_ibge.py

Saída (pasta ./dados_nomes):
  nomes_por_uf.csv   ← o arquivo principal: 1 linha por token (nome ou sobrenome)
      token            minúsculo, sem acento (como o IBGE entrega)
      e_nome           1 se aparece como primeiro nome em alguma localidade
      e_sobrenome      1 se aparece como sobrenome em alguma localidade
      nome_BR, nome_AC ... nome_TO                 frequência como nome
      sobrenome_BR, sobrenome_AC ... sobrenome_TO  frequência como sobrenome
      n_ufs_nome, n_ufs_sobrenome                  em quantas UFs aparece
    Célula VAZIA = não divulgado (o IBGE só publica com ≥20 no Brasil e ≥15
    na UF). Não é zero: trate como "raro ou ausente".
  ranking_long.csv   formato longo, com rank e percent de cada localidade
  cache/             um CSV por localidade; se o download cair, rode de novo
                     e ele continua de onde parou

Opções:
  --tipo nome|sobrenome|ambos   (padrão: ambos)
  --sexo F|M                    filtra os primeiros nomes por sexo
  --localidades 35 3523909      só essas (código IBGE; 0 = Brasil)
  --workers 4                   requisições simultâneas

Só usa a biblioteca padrão do Python (3.9+).
"""
import argparse
import csv
import json
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

BASE = "https://servicodados.ibge.gov.br/api/v3/nomes/2022/localidade/{loc}/ranking/{tipo}"
HEADERS = {
    "User-Agent": "nomes-ibge-script/1.1 (python-urllib)",
    "Accept": "application/json",
}

# código IBGE -> sigla (0 = Brasil)
LOCALIDADES = {
    0: "BR",
    12: "AC", 27: "AL", 16: "AP", 13: "AM", 29: "BA", 23: "CE", 53: "DF", 32: "ES", 52: "GO",
    21: "MA", 51: "MT", 50: "MS", 31: "MG", 15: "PA", 25: "PB", 41: "PR", 26: "PE", 22: "PI",
    33: "RJ", 24: "RN", 43: "RS", 11: "RO", 14: "RR", 42: "SC", 35: "SP", 28: "SE", 17: "TO",
}
PADRAO = [0] + sorted((c for c in LOCALIDADES if c), key=lambda c: LOCALIDADES[c])

CAMPOS_LONG = ["localidade", "sigla", "tipo", "sexo", "rank", "nome", "frequencia", "percent"]
def repetivel(code):
    # 403/429 = rate limit; 5xx inclui os 52x do Cloudflare (520 "unknown error" etc.)
    return code in (403, 408, 429) or code >= 500


def sigla_de(loc):
    return LOCALIDADES.get(loc, str(loc))


# ---------------------------------------------------------------- download

def montar_url(loc, tipo, sexo, pagina):
    url = BASE.format(loc=loc, tipo=tipo) + f"?page={pagina}"
    if sexo:
        url += f"&sexo={sexo}"
    return url


def get_json(url, tentativas=6):
    """GET com backoff exponencial para erros temporários."""
    req = Request(url, headers=HEADERS)
    erro = None
    for i in range(tentativas):
        try:
            with urlopen(req, timeout=30) as r:
                return json.load(r)
        except HTTPError as e:
            if not repetivel(e.code):
                raise
            erro = f"HTTP {e.code}"
        except (URLError, TimeoutError, ConnectionError, HTTPException, json.JSONDecodeError) as e:
            erro = repr(e)
        if i < tentativas - 1:
            espera = min(60, 2 ** (i + 1)) + random.random()
            print(f"  ! {erro} em {url} — nova tentativa em {espera:.0f}s", file=sys.stderr)
            time.sleep(espera)
    raise RuntimeError(
        f"Falhou {tentativas}x ({erro}): {url}\n"
        "Se for 403/429, a API está limitando: espere um pouco e rode de novo com --workers 1 "
        "(o que já foi baixado fica salvo no cache)."
    )


def baixar_localidade(loc, tipo, sexo, workers, cache):
    sigla = sigla_de(loc)
    arquivo = cache / f"{tipo}_{sexo or 'todos'}_{sigla}.csv"
    if arquivo.exists():
        print(f"[{tipo} {sigla}] no cache, pulando")
        return arquivo

    primeira = get_json(montar_url(loc, tipo, sexo, 1))
    total_paginas, total_itens = primeira["totalPages"], primeira["count"]
    print(f"[{tipo} {sigla}] {total_itens:,} itens em {total_paginas:,} páginas".replace(",", "."))

    paginas = {1: primeira["items"]}
    ex = ThreadPoolExecutor(max_workers=workers)
    try:
        futuros = {
            ex.submit(get_json, montar_url(loc, tipo, sexo, p)): p
            for p in range(2, total_paginas + 1)
        }
        for feitas, fut in enumerate(as_completed(futuros), start=2):
            paginas[futuros[fut]] = fut.result()["items"]
            if feitas % 200 == 0 or feitas == total_paginas:
                print(f"  [{tipo} {sigla}] {feitas}/{total_paginas} páginas")
    finally:
        ex.shutdown(wait=False, cancel_futures=True)

    linhas, vistos = [], set()
    for p in sorted(paginas):
        for item in paginas[p]:
            if item["nome"] in vistos:
                continue
            vistos.add(item["nome"])
            linhas.append({
                "localidade": loc, "sigla": sigla, "tipo": tipo, "sexo": sexo or "todos",
                "rank": item["rank"], "nome": item["nome"],
                "frequencia": item["frequencia"], "percent": item["percent"],
            })

    if len(linhas) != total_itens:
        print(f"  ! [{tipo} {sigla}] esperado {total_itens}, veio {len(linhas)}", file=sys.stderr)

    tmp = arquivo.with_suffix(".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CAMPOS_LONG)
        w.writeheader()
        w.writerows(linhas)
    tmp.replace(arquivo)  # só vira .csv quando está completo
    return arquivo


# ---------------------------------------------------------------- saídas

def ler(arquivos):
    for arq in arquivos:
        with arq.open(newline="", encoding="utf-8") as f:
            yield from csv.DictReader(f)


def escrever_long(arquivos, destino):
    with destino.open("w", newline="", encoding="utf-8") as out:
        w = csv.DictWriter(out, fieldnames=CAMPOS_LONG)
        w.writeheader()
        n = 0
        for linha in ler(arquivos):
            w.writerow(linha)
            n += 1
    print(f"→ {destino} ({n:,} linhas)".replace(",", "."))


def escrever_wide(arquivos, tipos, locs, destino):
    siglas = [sigla_de(l) for l in locs]
    ufs = [sigla_de(l) for l in locs if l in LOCALIDADES and l != 0]

    tabela = {}
    for linha in ler(arquivos):
        tabela.setdefault(linha["nome"], {})[f"{linha['tipo']}_{linha['sigla']}"] = int(linha["frequencia"])

    colunas_freq = [f"{t}_{s}" for t in tipos for s in siglas]
    colunas = (["token"]
               + [f"e_{t}" for t in tipos]
               + colunas_freq
               + [f"n_ufs_{t}" for t in tipos])

    # mais frequentes primeiro
    ordem = sorted(tabela, key=lambda tok: (-max(tabela[tok].values()), tok))

    with destino.open("w", newline="", encoding="utf-8") as out:
        w = csv.writer(out)
        w.writerow(colunas)
        for tok in ordem:
            freq = tabela[tok]
            linha = [tok]
            linha += [int(any(k.startswith(f"{t}_") for k in freq)) for t in tipos]
            linha += [freq.get(c, "") for c in colunas_freq]
            linha += [sum(f"{t}_{u}" in freq for u in ufs) for t in tipos]
            w.writerow(linha)
    print(f"→ {destino} ({len(tabela):,} tokens × {len(colunas)} colunas)".replace(",", "."))


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description="Nomes e sobrenomes do Censo 2022 (IBGE) por UF.")
    ap.add_argument("--tipo", choices=["nome", "sobrenome", "ambos"], default="ambos")
    ap.add_argument("--sexo", choices=["F", "M"], help="filtra os primeiros nomes por sexo")
    ap.add_argument("--localidades", nargs="+", type=int,
                    help="códigos IBGE (0=Brasil, 35=SP, 3523909=Itu...). Padrão: Brasil + 27 UFs")
    ap.add_argument("--workers", type=int, default=4, help="requisições simultâneas (padrão 4)")
    ap.add_argument("--saida", default="dados_nomes", help="pasta de saída")
    args = ap.parse_args()

    pasta = Path(args.saida)
    cache = pasta / "cache"
    cache.mkdir(parents=True, exist_ok=True)
    locs = args.localidades or PADRAO
    tipos = ["nome", "sobrenome"] if args.tipo == "ambos" else [args.tipo]

    arquivos = []
    for tipo in tipos:
        sexo = args.sexo if tipo == "nome" else None
        arquivos += [baixar_localidade(loc, tipo, sexo, args.workers, cache) for loc in locs]

    escrever_long(arquivos, pasta / "ranking_long.csv")
    escrever_wide(arquivos, tipos, locs, pasta / "nomes_por_uf.csv")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("\nInterrompido. Rode de novo: o que já foi baixado está no cache.")