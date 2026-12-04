# odoo-apps

Coleção de módulos para a [Odoo App Store](https://apps.odoo.com), desenvolvidos
para venda. Foco em módulos pequenos, autocontidos, sem dependência de APIs pagas
de terceiros, que resolvem uma dor clara e cabem em 1 a 3 semanas de trabalho cada.

## Como este repositório é organizado

Segue a convenção da comunidade Odoo: **uma branch por versão do Odoo**.

| Branch  | Versão Odoo | Status        |
|---------|-------------|---------------|
| `main`  | 19.0        | desenvolvimento |
| `18.0`  | 18.0        | a criar (backport) |
| `17.0`  | 17.0        | a criar (backport) |

A raiz do repositório é um `addons_path`: cada pasta de primeiro nível é um módulo.

```
odoo-apps/
├── docs/                 # ideias, monetização, roadmap, checklist de publicação
├── tools/                # scripts de apoio (scaffold de módulo, build do zip)
├── docker-compose.yml    # Odoo 19 + Postgres para testar localmente
└── <nome_do_modulo>/     # um diretório por módulo (manifest, models, views, static)
```

## Módulos

| Módulo | Versão | Status | Preço (USD) |
|--------|--------|--------|-------------|
| [`access_control_pro`](access_control_pro/) | 19.0 | pronto para publicar | 49.90 |
| [`hx_auto_backup_cloud`](hx_auto_backup_cloud/) | 19.0 | pronto para publicar | 69.00 |
| [`hx_field_audit_trail`](hx_field_audit_trail/) | 19.0 | pronto para publicar | 59.00 |

Os nomes técnicos levam o prefixo `hx_`: a App Store recusa um nome que já pertença a outro vendedor na mesma série (foi o caso de `auto_backup_cloud` e `field_audit_trail`), e o prefixo evita a colisão de uma vez. O nome exibido na loja (`name` do manifest) não leva prefixo.

## Documentos

- [`docs/ideias-de-modulos.md`](docs/ideias-de-modulos.md): lista priorizada de módulos, com dificuldade, concorrência e preço sugerido.
- [`docs/monetizacao.md`](docs/monetizacao.md): como a App Store realmente paga (não é assinatura anual) e como obter receita recorrente mesmo assim.
- [`docs/roadmap.md`](docs/roadmap.md): ordem de execução proposta.
- [`docs/checklist-publicacao.md`](docs/checklist-publicacao.md): o que cada módulo precisa ter antes de subir na loja.

## Rodando localmente

```bash
docker compose up -d
```

Odoo fica em http://localhost:8069 com este repositório montado como addons extra.
Após alterar um módulo:

```bash
docker compose exec odoo odoo -d dev -u <nome_do_modulo> --stop-after-init
```

## Criando um módulo novo

```bash
python3 tools/new_module.py nome_tecnico "Nome Bonito" --summary "Uma linha de resumo"
```

## Licença

Módulos pagos usam `OPL-1` (Odoo Proprietary License v1.0), a licença padrão
exigida pela App Store para apps comerciais. Veja o `LICENSE` de cada módulo.
