# Ideias de módulos para a Odoo App Store

Critérios de seleção (todos os itens abaixo cumprem):

- **100% construível sozinho**: Python + XML + um pouco de JS/OWL. Sem API paga de terceiros, sem app mobile, sem infraestrutura obrigatória.
- **Testável localmente** com o `docker-compose.yml` deste repo.
- **Dor clara** que aparece em fóruns, reviews de módulos concorrentes e em implantações reais.
- **Community e Enterprise**: a maioria dos compradores da loja usa Community, que não tem vários recursos do Enterprise. Isso é a maior fonte de oportunidade.

Pontuação: Esforço (1 fácil a 5 difícil), Concorrência na loja (1 pouca a 5 muita), Potencial de venda (1 a 5).

## Tier 1: começar por aqui

| # | Módulo | Esforço | Concorrência | Potencial | Preço sugerido (USD) |
|---|--------|---------|--------------|-----------|----------------------|
| 1 | **PIX no Odoo** (QR Code BR Code em faturas, orçamentos e POS) | 2 | 2 | 5 (BR) | 79 |
| 2 | **Backup automático para nuvem** (S3, Google Drive, Dropbox, SFTP) | 3 | 4 | 4 | 99 |
| 3 | **Controle de acesso avançado** (ocultar campos, botões e menus por grupo, sem código) | 3 | 4 | 5 | 129 |
| 4 | **Auditoria de login e sessões** (IP, dispositivo, tentativas falhas, forçar logout, limite de sessões) | 2 | 3 | 4 | 69 |
| 5 | **Relatórios agendados por e-mail** (qualquer relatório PDF/XLSX, para qualquer contato, em cron) | 2 | 3 | 4 | 69 |

### 1. PIX no Odoo
Gera o payload EMV (BR Code) estático com chave PIX da empresa, valor e identificador da fatura, renderiza QR Code no PDF da fatura, no portal do cliente e na tela do POS. Opcional: "PIX copia e cola" no e-mail de cobrança. Não depende de banco nem de API: o padrão BR Code é público. Conciliação manual com botão "marcar como pago". Mercado brasileiro inteiro de Odoo Community carece disso. Expansões pagas depois: integração com API de bancos para PIX dinâmico.

### 2. Backup automático para nuvem
Cron que roda `pg_dump` + filestore, compacta, envia para o destino configurado, mantém N cópias, notifica por e-mail em falha. Há concorrentes, mas a maioria é feia, sem rotação e sem teste de conexão. Diferencial: interface limpa, botão "testar conexão", restauração guiada, log de execuções.

### 3. Controle de acesso avançado
Tela de configuração onde o admin escolhe modelo + grupo e marca: campos somente leitura/invisíveis, botões ocultos, menus ocultos, filtros de domínio por registro, bloquear export/arquivar/duplicar/criar. Odoo nativo exige código ou Studio (Enterprise). Um dos nichos mais vendidos da loja, mas os concorrentes têm UX ruim e quebram entre versões. Diferencial: funcionar bem com OWL do 17+ e ter testes.

### 4. Auditoria de login e sessões
Registra todo login (sucesso/falha) com IP, user-agent, geolocalização offline por faixa de IP opcional. Painel por usuário, limite de sessões simultâneas, encerrar sessão remotamente, alerta de login de IP novo. Exigência comum de auditoria e LGPD.

### 5. Relatórios agendados
Wizard: escolher relatório (qrweb ou export de lista), filtro salvo, formato, destinatários, periodicidade. Dispara por cron e anexa no e-mail. Odoo Enterprise tem "Spreadsheet" mas não isso; Community não tem nada.

## Tier 2: segunda leva (expande a vitrine)

| # | Módulo | Esforço | Concorrência | Potencial | Preço (USD) |
|---|--------|---------|--------------|-----------|-------------|
| 6 | **Validação CPF/CNPJ + busca de CEP e CNPJ** (ViaCEP e BrasilAPI, gratuitas) | 1 | 2 | 4 (BR) | 39 |
| 7 | **LGPD toolkit** (consentimento, exportar/anonimizar dados do contato, registro de solicitações) | 3 | 2 | 4 (BR) | 99 |
| 8 | **Aprovações multinível em compras e vendas** (faixas de valor, aprovadores por departamento, trilha) | 3 | 3 | 4 | 99 |
| 9 | **WhatsApp click-to-chat** (botão em contatos, vendas, faturas, portal; templates de mensagem com variáveis) | 1 | 4 | 3 | 39 |
| 10 | **Imagens de produto no PDF** de orçamento, pedido, fatura e entrega | 1 | 4 | 3 | 29 |
| 11 | **Designer de etiquetas** (ZPL/PDF, campos arrastáveis, código de barras, impressão em lote) | 4 | 3 | 4 | 149 |
| 12 | **Assinatura digital no portal e na entrega** (canvas, salva imagem no documento, Community) | 2 | 3 | 4 | 69 |
| 13 | **Bloqueio de edição de registros confirmados** (regras por modelo e estado, exceções por grupo) | 2 | 2 | 3 | 49 |
| 14 | **Dashboard de KPIs configurável** sem código (cards, gráficos, filtros) | 5 | 5 | 4 | 149 |

## Tier 3: ideias guardadas (maior esforço ou mercado incerto)

- Importador universal CSV/XLSX com mapeamento salvo e pré-visualização de erros.
- Gestão de contratos recorrentes para Community (o Enterprise tem Subscriptions).
- Integração com Mercado Livre (grande no BR, mas API extensa, 2+ meses).
- Portal de fornecedores (cotação e resposta de RFQ pelo portal).
- Impressão direta via PrintNode ou IPP sem diálogo do navegador.

## Por que começar pelo Tier 1

1. **PIX** é o mais defensável: nicho brasileiro, pouca concorrência boa, esforço baixo, e abre porta para serviços.
2. **Backup**, **Acesso** e **Auditoria** são categorias com demanda comprovada e global (vendem em dólar para o mundo).
3. **Relatórios agendados** é barato de fazer e complementa os outros (cross-sell).

Cinco módulos publicados em 3 versões (17, 18, 19) resultam em 15 listagens. Essa é a base para a "recorrência por versão" descrita em `monetizacao.md`.
