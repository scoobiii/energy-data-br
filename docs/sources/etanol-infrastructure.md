# Fontes verificadas para infraestrutura de etanol

Status: catálogo de fontes consultadas em 26/12/2026. A disponibilidade de uma camada não significa que exista um dataset público de geometria de dutos de etanol.

## 1. Produtores de etanol — ANP

- Página oficial: https://www.gov.br/anp/pt-br/centrais-de-conteudo/paineis-dinamicos-da-anp/paineis-e-mapa-dinamicos-de-produtores-de-combustiveis-e-derivados/painel-dinamico-de-produtores-de-etanol
- Arquivo de dados ligado pela página (base atualizada em 17/12/2026): https://www.gov.br/anp/pt-br/assuntos/producao-e-fornecimento-de-biocombustiveis/etanol/arquivos-etanol/pb-da-etanol.zip
- A página informa que a base contém localização dos produtores regulados, capacidades autorizadas de etanol anidro/hidratado e dados de produção, matéria-prima e tancagem.
- Classificação: fonte oficial regulatória; preservar data de atualização e metadados do arquivo.

## 2. Plantas de etanol — EPE ArcGIS

- Camada: https://gisepeprd2.epe.gov.br/arcgis/rest/services/WMS_Webmap_EPE_Data/MapServer/29
- Query GeoJSON (paginar com resultOffset/resultRecordCount): https://gisepeprd2.epe.gov.br/arcgis/rest/services/WMS_Webmap_EPE_Data/MapServer/29/query
- Serviço de extração vetorial: https://gisepeprd2.epe.gov.br/arcgis/rest/services/Download_WebmapEPE_data/GPServer/Extract%20Data%20Task
- A camada 29 é uma Feature Layer de pontos, com campos de região, UF, nome, cidade, latitude, longitude, tipo, situação e capacidades de produção de etanol anidro/hidratado.
- CRS informado pelo serviço: EPSG:4674 (SIRGAS 2000).
- Classificação: fonte institucional EPE; registrar a data da consulta e o copyright indicado no serviço.

## 3. Terminais e tancagem — ANP

- Dados abertos: https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/capacidade-de-armazenagem-de-terminais
- A ANP publica relação de terminais autorizados e capacidade de armazenamento, com arquivos CSV/XLSX e metadados.
- Classificação: fonte oficial regulatória. Não presumir que todo terminal armazene etanol; cruzar produto autorizado e capacidade.

## 4. Dutos de etanol — LOGUM e EPE

- Documento de instalações da LOGUM (jan/2024): https://www.logum.com.br/downloads/MANAGER/php_upload/uploads/Instalacoes_Atualizado.pdf
- Termos e Condições Gerais de Serviço de Transporte de Etanol da LOGUM (2021): https://www.logum.com.br/downloads/TCG-Termos-e-Condicoes-Logum-2021.pdf
- Análise de Conjuntura dos Biocombustíveis 2019, EPE, com mapa do sistema LOGUM em operação: https://www.epe.gov.br/sites-pt/publicacoes-dados-abertos/publicacoes/PublicacoesArquivos/publicacao-489/Analise_de_Conjuntura_Ano_2019.pdf
- Análise de Conjuntura dos Biocombustíveis 2015, EPE, com mapa do sistema integrado: https://www.epe.gov.br/sites-pt/publicacoes-dados-abertos/publicacoes/PublicacoesArquivos/publicacao-398/An%C3%A1lise%20de%20Conjuntura%20dos%20Biocombust%C3%ADveis1%20-%20Ano%202015.pdf

Os documentos LOGUM confirmam o sistema de transporte de etanol e identificam instalações/pares origem-destino em seus respectivos períodos. Mapas de relatórios EPE são referências cartográficas, não necessariamente geometria vetorial atualizada.

**Importante:** a lista de camadas do serviço de extração vetorial do WEBMAP EPE consultada inclui plantas de etanol, terminais e camadas de oleodutos/infraestrutura de combustíveis líquidos, mas não oferece uma camada explicitamente identificada como duto de etanol/LOGUM. Não classificar oleodutos do PIO como dutos de etanol.

## 5. Dados georreferenciados ANP — limite de escopo

- Orientações ANP Resolução 52/2015: https://www.gov.br/anp/pt-br/assuntos/armazenamento-e-movimentacao-de-produtos-liquidos/terminais-de-petroleo-e-combustiveis-liquidos/orientacoes-sobre-os-arquivos-de-dados-georreferenciados-solicitados-para-atendimento-a-resolucao-anp-no-52-2015

A orientação define padrão ANP 04C e entrega de shapefile ou planilha para terminais e instalações, oleodutos e gasodutos. A seção de dutos descreve trechos lineares e atributos como código do duto, código do trecho, fluxo, ambiente, pigabilidade e enterramento. O texto consultado não deve ser interpretado como prova de que a ANP publica gratuitamente a geometria dos dutos de etanol. Para esse dado, obter confirmação/documento do operador e da ANP.

## Estratégia de ingestão

1. Importar produtores ANP e EPE como pontos independentes, preservando as duas fontes e seus IDs.
2. Importar terminais ANP, associando produto/capacidade somente quando explicitamente disponível.
3. Registrar rotas LOGUM por documento e versão. Se houver apenas mapa raster/PDF, qualquer digitalização será `derived`, com método, escala, erro estimado e estado `UNVERIFIED`.
4. Solicitar ao operador/ANP o traçado vetorial oficial dos trechos, atributos, status operacional e capacidade contratável.
5. Somente promover um trecho a `PASS` após validação documental/geoespacial independente. Proximidade entre usina e duto não prova conexão física ou direito de acesso.

## 6. Rotas identificadas em documentos LOGUM (referência histórica)

O TCG-ETANOL da LOGUM de 2021 lista, para o sistema dutoviário, os pares origem-destino:
- Terminal de Uberaba → tancagem de etanol em Paulínia.
- Terminal de Ribeirão Preto → tancagem de etanol em Paulínia.
- Guararema → Guarulhos.
- Guarulhos → São Caetano do Sul.

Um documento LOGUM de 2017 descreve o sistema proprietário planejado com origens em Jataí, Quirinópolis, Itumbiara, Uberaba, Ribeirão Preto ou Paulínia e destinos em Paulínia, Barueri, São José dos Campos, Caraguatatuba e saída marítima; também descreve o sistema pós-Paulínia. Esses pares não devem ser combinados como se fossem uma única rede simultaneamente operacional: são documentos de datas e escopos diferentes.

## 7. EPE WEBMAP: extração e limites

O serviço de extração vetorial do WEBMAP EPE aceita a camada “Ethanol plants” e disponibiliza exportação vetorial por área de interesse. A lista de camadas publicada também inclui infraestrutura de combustíveis líquidos e camadas do Plano Indicativo de Oleodutos (PIO). O PIO é planejamento de oleodutos, não a malha LOGUM de etanol. O coletor deve armazenar cada layer com seu nome oficial e nunca converter PIO em duto de etanol.

