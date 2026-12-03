# Roadmap

Ordem pensada para gerar receita o mais cedo possível e aprender o processo da loja com um módulo simples antes dos maiores.

## Fase 0: fundação (1 semana)
- [x] Repositório e ambiente Docker (Odoo 19 + Postgres)
- [ ] Conta de vendedor na Odoo App Store (apps.odoo.com, "Become a vendor")
- [ ] Script de scaffold de módulo e script de build do zip de publicação
- [ ] Modelo de página de app (descrição em inglês, screenshots, ícone)

## Fase 1: primeiro módulo publicado (2 a 3 semanas)
- [ ] `br_pix_qrcode`: PIX em faturas, orçamentos e POS
- [ ] Testes automatizados (payload BR Code validado contra o padrão)
- [ ] Publicar em 19.0, depois backport 18.0 e 17.0

## Fase 2: utilitários globais (6 a 8 semanas)
- [ ] `auto_backup_cloud`
- [ ] `access_control_pro`
- [ ] `login_audit_sessions`
- [ ] `scheduled_reports_mail`

## Fase 3: segunda leva brasileira (4 semanas)
- [ ] `br_partner_validation` (CPF/CNPJ/CEP)
- [ ] `lgpd_toolkit`
- [ ] `whatsapp_click_to_chat`

## Fase 4: manutenção e recorrência
- [ ] Portar todos para a próxima versão do Odoo em até 60 dias do lançamento
- [ ] Avaliar servidor de licenças para renovação anual (ver `monetizacao.md`)

## Convenções de nome
- Prefixo `br_` para módulos específicos do Brasil.
- Nomes técnicos em inglês, snake_case, no máximo 3 palavras.
- Um módulo = uma pasta na raiz = um zip na loja.
