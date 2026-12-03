# Como a Odoo App Store paga (e como ter receita recorrente mesmo assim)

## A realidade: pagamento único por versão

A App Store **não oferece assinatura anual nativa**. Cada compra é um pagamento
único que dá direito ao módulo em **uma versão específica do Odoo** (desde a 13.0,
cada versão é vendida separadamente). O cliente recebe atualizações de bug dessa
versão; migrar para a versão seguinte é uma nova compra.

Fontes: [fórum Odoo sobre precificação na loja](https://www.odoo.com/forum/help-1/odd-app-store-pricing-190062),
[exemplo de listagem Viindoo explicando a regra por série](https://apps.odoo.com/apps/modules/18.0/viin_sale_subscription).

## Três formas de transformar isso em renda recorrente

### 1. Recorrência "natural" por versão (a mais simples)
O Odoo lança uma versão major por ano (19.0 saiu em set/2025). Publicar o módulo
em 17.0, 18.0 e 19.0 multiplica as listagens, e cada cliente que migra recompra.
Na prática funciona como uma licença anual para quem acompanha as versões.

Esforço: portar o módulo a cada versão (normalmente 1 a 3 dias por módulo pequeno).

### 2. Chave de licença: PROIBIDO
As Vendor Guidelines da Odoo vetam explicitamente: "your app cannot require an
activation key to be executed". Nenhum módulo deste repositório pode validar
chave, chamar servidor de licença ou degradar funções após um prazo. A
recorrência vem só das versões (item 1) e dos serviços (item 3).

### 3. Serviços em volta do módulo
Instalação, customização e suporte prioritário vendidos à parte. Converte bem
em módulos de integração (backup em nuvem, PIX, WhatsApp).

## Faixa de preço observada na loja (dez/2026)

| Tipo de módulo                         | Faixa típica (USD) |
|----------------------------------------|--------------------|
| Utilitário pequeno (1 feature)         | 29 a 79            |
| Utilitário médio (configurável, cron)  | 79 a 199           |
| Integração / conector completo         | 300 a 650          |

Referência: Shopify Connector (Emipro) ~USD 615, Mobile App Builder (Webkul)
USD 399, maioria dos utilitários entre USD 30 e 200
([loja, filtro Paid](https://apps.odoo.com/apps/modules/browse?price=Paid)).

## Comissão e recebimento (Vendor Guidelines, dez/2026)

- A Odoo retém **30%** de cada venda. Em 49,90 USD, ficam cerca de 34,93 USD.
- As vendas acumulam numa ordem de compra no painel. A Odoo fecha e paga quando
  o acumulado passa de **400 EUR**.
- Duas formas de receber: enviar fatura manual todo mês com a referência gerada
  pelo botão "Redeem", ou habilitar fatura automática nas preferências do painel.
  Confirmar com o contador se receber sem emitir nota é permitido no Brasil.
- Pagamento por transferência SWIFT internacional, que pode levar semanas fora da
  Europa. Ter conta que receba USD/EUR.
- A loja vende na moeda do cliente, então o valor recebido varia com o câmbio.

## Preço

- Se o módulo for vendido fora da loja (site próprio), o preço na loja deve ser
  igual ou menor. Promoções fora da loja obrigam o mesmo desconto na loja.
- Preço mínimo: 9 EUR.

## Regras práticas da loja que afetam receita

- Licença de apps pagos: `OPL-1`. Código fica visível para o comprador.
- Versões suportadas vendem mais: publicar nas 3 últimas (17, 18, 19).
- Página do app pesa muito: screenshots, GIF curto, descrição em inglês.
- Avaliações: responder rápido a suporte nas primeiras semanas gera reviews.
- Preço em USD; clientes brasileiros compram em dólar na loja. Para vender em
  BRL use canal direto (site próprio) em paralelo.
