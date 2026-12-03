# Checklist de publicação na Odoo App Store

## Código
- [ ] `__manifest__.py` com `name`, `summary`, `version` (`19.0.1.0.0`), `license: 'OPL-1'`, `price`, `currency: 'USD'`, `author`, `website`, `support`, `images` (capa), `category`.
- [ ] `LICENSE` com o texto da OPL-1 dentro da pasta do módulo.
- [ ] Sem dependência de módulos Enterprise, salvo quando declarado no título.
- [ ] Sem bibliotecas Python fora da lista padrão do Odoo (se precisar, declarar em `external_dependencies` e documentar).
- [ ] Testes em `tests/` passam: `odoo -d test --test-enable -i <modulo> --stop-after-init`.
- [ ] Instala, atualiza e desinstala limpo (sem erro de desinstalação é requisito da loja).
- [ ] Traduções: `i18n/pt_BR.po` no mínimo; strings em inglês no código.

## Página do app
- [ ] `static/description/icon.png` (128x128 ou maior, fundo transparente ou sólido).
- [ ] `static/description/index.html` com: problema, solução, 4 a 8 screenshots, passo a passo de configuração, FAQ, contato de suporte.
- [ ] Capa `static/description/banner.png` (1200x600 aproximado) referenciada em `images` do manifest.
- [ ] Vídeo ou GIF curto (opcional, mas aumenta conversão).

## Loja
- [ ] Repositório git acessível pela loja (a loja puxa de uma branch por versão).
- [ ] Preço definido em USD.
- [ ] Changelog na descrição.
- [ ] Primeira semana: responder tickets em menos de 24h.
