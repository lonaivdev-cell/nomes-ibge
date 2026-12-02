# nomes-ibge

Todos os nomes e sobrenomes do **Censo 2022 (IBGE)**, para o Brasil e cada UF, baixados da API pública de nomes:

```
https://servicodados.ibge.gov.br/api/v3/nomes/2022/localidade/{localidade}/ranking/{nome|sobrenome}
```

Útil como lista de referência para detectar nomes próprios em texto (ex.: anonimização/redação de documentos), NLP e ML.

## Dados (`dados_nomes/`)

| Arquivo | Conteúdo |
|---|---|
| `nomes_por_uf.csv` | Formato largo: 1 linha por token (306.670 tokens), com a frequência como nome e como sobrenome no Brasil e em cada UF |
| `ranking_long.csv` | Formato longo: rank, frequência e percentual de cada token em cada localidade (1.168.903 linhas) |

Colunas de `nomes_por_uf.csv`:

- `token`: minúsculo, sem acento (como o IBGE entrega)
- `e_nome` / `e_sobrenome`: 1 se aparece como primeiro nome / sobrenome em alguma localidade
- `nome_BR`, `nome_AC` … `nome_TO`: frequência como primeiro nome
- `sobrenome_BR`, `sobrenome_AC` … `sobrenome_TO`: frequência como sobrenome
- `n_ufs_nome`, `n_ufs_sobrenome`: em quantas UFs o token aparece

**Célula vazia = não divulgado, não zero.** O IBGE só publica nomes com pelo menos 20 ocorrências no Brasil e 15 na UF, então trate vazio como "raro ou ausente". Pelo mesmo motivo, nomes muito raros não estão na base.

## Gerar de novo

Só usa a biblioteca padrão do Python (3.9+):

```bash
python3 nomes_ibge.py
```

Opções:

```
--tipo nome|sobrenome|ambos   (padrão: ambos)
--sexo F|M                    filtra os primeiros nomes por sexo
--localidades 35 3523909      só essas (código IBGE; 0 = Brasil)
--workers 4                   requisições simultâneas
--saida dados_nomes           pasta de saída
```

O download é retomável: cada localidade vai para `dados_nomes/cache/`, e uma nova execução pula o que já foi baixado. Se a API limitar (403/429), espere e rode de novo com `--workers 1`.

## Fonte

Dados: IBGE, Censo Demográfico 2022, via [API de serviços de dados do IBGE](https://servicodados.ibge.gov.br/api/docs/nomes?versao=3).

## Licença

Código sob a licença [MIT](LICENSE). Os dados são do IBGE; cite a fonte ao reutilizá-los.
