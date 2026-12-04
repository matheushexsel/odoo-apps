# Checklist de publicação na Odoo App Store

## Vendor Guidelines da Odoo (obrigatório)
- [ ] `name` com no máximo 25 caracteres, sem adjetivos nem nome da empresa.
- [ ] `version` no formato `19.0.x.y.z`, incrementada a cada release. Beta usa `< 1.0`.
- [ ] `license` definida (OPL-1 para pago). Sem licença, o app perde pontos no ranking.
- [ ] `depends` só com módulos existentes: dependência inexistente derruba o scan do repositório inteiro.
- [ ] `price` (mínimo 9 EUR) e `currency` (só EUR ou USD; outra moeda quebra o scan).
- [ ] `support` com e-mail real: a Odoo exige que o autor resolva bugs de app pago.
- [ ] Descrição e screenshots em inglês.
- [ ] Nenhum link externo na descrição, exceto YouTube e Teams. Nada de promoção ou outra loja.
- [ ] Sem JavaScript, modais, widgets ou CSS nocivo na descrição. Só classes Bootstrap.
- [ ] Sem chave de ativação, sem servidor de licença, sem código ofuscado.
- [ ] Não clonar app Enterprise. Não alterar portal vs. interno nem a verificação de assinatura Enterprise.
- [ ] Instalável só copiando a pasta para o addons path.
- [ ] Se usar serviço externo, declarar na descrição e no manifesto e pedir opt-in.
- [ ] Mesmo nome técnico em todas as versões do Odoo, com o prefixo `hx_` (a loja recusa um nome já usado por outro vendedor na série).
- [ ] Ícone e capa presentes, descrição em HTML (critérios de pontuação 5/5).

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
