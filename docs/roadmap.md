# Roadmap

Ordem pensada para gerar receita cedo, com módulos de uso global e pagamento único.

## Fase 0: fundação (1 semana)
- [x] Repositório e ambiente Docker (Odoo 19 + Postgres)
- [ ] Conta de vendedor na Odoo App Store (apps.odoo.com, "Become a vendor")
- [x] Script de scaffold de módulo e script de build do zip
- [ ] Modelo de página de app (descrição em inglês, screenshots, ícone)

## Fase 1: Admin Toolkit (6 a 8 semanas)
- [x] `access_control_pro` (19.0, 21 testes, validado no navegador)
- [x] `hx_auto_backup_cloud` (19.0, 54 testes, validado no navegador, restauração real testada)
- [ ] `login_audit_sessions`
- [x] `hx_field_audit_trail` (19.0, 82 testes, validado no navegador, botão Histórico em qualquer modelo)
- [ ] `scheduled_reports`
- [ ] `security_pack`
- [ ] Publicar cada um em 19.0, depois backport 18.0 e 17.0
- [x] Prefixo `hx_` nos nomes técnicos novos (a loja recusou `auto_backup_cloud` e `field_audit_trail` por já existirem em outro repositório)

## Fase 2: lacunas do Enterprise (8 a 10 semanas)
- [ ] `ai_assistant` (chave própria do cliente)
- [ ] `approvals_community`
- [ ] `portal_signature`
- [ ] `helpdesk_community`

## Fase 3: alto valor
- [ ] `gantt_view_community`
- [ ] `barcode_community`
- [ ] `documents_lite`

## Fase 4: manutenção
- [ ] Portar todos para a próxima versão do Odoo em até 60 dias do lançamento
- [ ] Bundle "Admin Toolkit" com desconto na página de cada módulo

## Convenções de nome
- Nomes técnicos em inglês, snake_case, no máximo 3 palavras.
- Sufixo `_community` quando o módulo substitui um app Enterprise.
- Um módulo = uma pasta na raiz = um zip na loja.
