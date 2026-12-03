# Ideias de módulos para a Odoo App Store (foco global)

Critérios de seleção (todos os itens cumprem):

- **Uso global**: nada específico de país, moeda ou legislação. Interface em inglês, traduções depois.
- **Pagamento único** na loja, sem servidor de licença, sem assinatura escondida.
- **100% construível sozinho**: Python + XML + OWL/JS. Sem app mobile nativo, sem API paga obrigatória (quando usa API, o cliente informa a própria chave).
- **Testável localmente** com o `docker-compose.yml` deste repo.

## Onde está o dinheiro na loja

1. **Recursos que só existem no Enterprise.** A maioria dos compradores roda Community e paga para fechar lacunas: Helpdesk, Approvals, Documents, Sign, Barcode, Gantt, Studio e, desde o 19, os recursos de IA. Fonte: comparativos [Cybrosys Odoo 20](https://www.cybrosys.com/blog/odoo-20-community-vs-enterprise-features-by-department) e [VentorTech](https://ventor.tech/odoo/odoo-17-community-vs-enterprise/).
2. **Utilitários de TI e segurança** (backup, auditoria, controle de acesso). Compram em qualquer país, decisão rápida, pouca customização.
3. **IA com chave própria.** "Kami AI Agent Pro" aparece entre os mais baixados pagos da loja ([filtro Paid](https://apps.odoo.com/apps?price=Paid)). Demanda nova e ainda pouco saturada.

Pontuação: Esforço (1 fácil a 5 difícil), Concorrência (1 pouca a 5 muita), Potencial (1 a 5).

## Tier 1: utilitários globais de venda rápida

| # | Módulo | Esforço | Conc. | Pot. | USD |
|---|--------|---------|-------|------|-----|
| 1 | **Access Control Pro**: ocultar/travar campos, botões, menus, ações (export, duplicar, arquivar) por grupo, sem código | 3 | 4 | 5 | 129 |
| 2 | **Auto Backup Cloud** (feito): pasta local, SFTP, S3 e compatíveis (MinIO, B2, R2, Wasabi); rotação, criptografia AES-256, alerta por e-mail, teste de conexão, download e restauração em novo banco. Google Drive e Dropbox ficam para uma versão futura (exigem OAuth) | 3 | 4 | 4 | 69 |
| 3 | **Login Audit & Sessions**: IP, dispositivo, falhas, limite de sessões, logout remoto, alerta de IP novo | 2 | 3 | 4 | 69 |
| 4 | **Field Audit Trail** (feito): quem mudou o quê, valor antigo/novo, em qualquer modelo; criação, atualização e exclusão com snapshot; origem (web, API, importação, cron) e IP; botão Histórico; retenção; multiempresa. Publicado a 59 USD para entrar abaixo dos concorrentes | 2 | 3 | 4 | 59 |
| 5 | **Scheduled Reports**: qualquer PDF ou export de lista por e-mail em cron, com filtro salvo | 2 | 3 | 4 | 69 |
| 6 | **Security Pack**: política de senha, OTP por e-mail, whitelist de IP, expiração de sessão por inatividade | 2 | 3 | 3 | 59 |

### Por que estes primeiro
Decisão de compra é do admin de TI, sem depender de processo da empresa. Esforço baixo a médio, dá para publicar um por semana após o primeiro. Juntos formam um **"Admin Toolkit"** vendável como bundle.

## Aviso das Vendor Guidelines sobre "lacunas do Enterprise"

A Odoo escreve: "The module cannot be a clone of our Enterprise modules - i.e.
built with the clear intention to duplicate the functionalities of an Enterprise
module. We reserve the right to unpublish such module at any moment."

Isso coloca em risco os itens que replicam um app Enterprise inteiro: Helpdesk,
Approvals, Documents, Gantt, Barcode. Eles continuam listados porque existem na
loja e vendem, mas a Odoo pode despublicar a qualquer momento. Estratégia:

- Priorizar módulos que **complementam** o Odoo em vez de clonar um app
  (controle de acesso, backup, auditoria, relatórios agendados, IA com chave
  própria, assinatura no portal, import/export).
- Se fizer um "clone", posicionar com escopo e nome próprios, sem citar o app
  Enterprise na descrição, e aceitar o risco.

## Tier 2: lacunas do Enterprise (ticket maior)

| # | Módulo | Esforço | Conc. | Pot. | USD |
|---|--------|---------|-------|------|-----|
| 7 | **AI Assistant (BYO key)**: resumo de chatter, rascunho de resposta, descrição de produto, classificação de lead, tradução. Compatível com Anthropic e OpenAI, cliente usa a própria chave | 3 | 2 | 5 | 149 |
| 8 | **Helpdesk Community** (risco: clone de Enterprise): tickets por e-mail/portal/site, SLA, estágios, equipes, avaliação do cliente | 4 | 4 | 5 | 149 |
| 9 | **Approvals Community** (risco: clone de Enterprise): tipos de aprovação configuráveis, multinível por faixa de valor, aplica a compras, vendas, despesas e modelos custom | 3 | 3 | 4 | 99 |
| 10 | **Portal & Delivery Signature**: assinatura em canvas no portal (orçamento, fatura) e na entrega, salva no PDF | 2 | 3 | 4 | 69 |
| 11 | **Documents Lite (DMS)** (risco: clone de Enterprise): pastas, tags, versões, vínculo a qualquer registro, pré-visualização, compartilhamento por link | 4 | 3 | 4 | 129 |
| 12 | **Import/Export Pro**: XLSX com mapeamento salvo, pré-visualização de erros, atualização por chave externa, export agendado | 3 | 3 | 4 | 99 |

## Tier 3: alto valor, esforço alto (depois de ter caixa e reviews)

| # | Módulo | Esforço | Conc. | Pot. | USD |
|---|--------|---------|-------|------|-----|
| 13 | **Gantt View Community** (risco: clone de Enterprise): view Gantt OWL para Projeto, Manufatura e qualquer modelo com datas | 5 | 3 | 5 | 149 |
| 14 | **Barcode Community** (risco: clone de Enterprise): recepção, entrega, inventário e transferência por leitor de código de barras no navegador | 4 | 4 | 5 | 129 |
| 15 | **Dynamic Dashboards**: cards, gráficos, filtros e metas sem código | 5 | 5 | 4 | 149 |
| 16 | **Label Designer**: etiquetas ZPL/PDF com campos arrastáveis, código de barras, impressão em lote | 4 | 3 | 4 | 149 |
| 17 | **Shipping Connectors** (DHL, UPS, FedEx): cotação e etiqueta. APIs gratuitas, mas exige conta sandbox e dá muito suporte | 4 | 4 | 4 | 199 |

## Pequenos (vitrine e cross-sell, 1 a 3 dias cada)

| Módulo | USD |
|--------|-----|
| Product Images in PDF (orçamento, pedido, fatura, entrega) | 29 |
| Record Lock (bloquear edição de registros confirmados, exceções por grupo) | 49 |
| Mass Edit & Mass Delete com confirmação e log | 39 |
| Chatter Attachments Preview/Download all | 29 |
| Custom Sequences (numeração por empresa, diário, ano) | 39 |
| List View Sticky Header + Column Totals | 29 |

## Nicho regional (guardado para depois)

Mantidos como ideia, fora do foco atual:
- PIX QR Code (BR), validação CPF/CNPJ e CEP (BR), LGPD toolkit (BR).

## Ordem recomendada

1. Access Control Pro (maior potencial, prova o processo da loja).
2. Auto Backup Cloud.
3. Field Audit Trail (feito) e Login Audit & Sessions.
4. Scheduled Reports + Security Pack.
5. AI Assistant (demanda em alta, pouca concorrência boa).
6. Approvals, Signature, Helpdesk.

Seis módulos de Tier 1 em 3 versões (17, 18, 19) são 18 listagens em cerca de 3 meses. Depois disso, cada módulo Tier 2 adiciona ticket médio maior.
