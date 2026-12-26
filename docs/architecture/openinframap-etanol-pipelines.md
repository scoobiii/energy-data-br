# OpenInfraMap, infraestrutura elétrica e corredores de etanol

Status: proposta de arquitetura / implementação incremental  
Repositório: `scoobiii/energy-data-br`  
Branch: `feat/openinframap-etanol-infra`

## Objetivo

Adicionar ao pipeline nacional de dados energéticos uma camada geoespacial de infraestrutura física, combinando OpenStreetMap/OpenInfraMap com fontes oficiais brasileiras. O sistema deve permitir analisar conectividade, proximidade e corredores de suprimento entre geração, redes elétricas, terminais, bases, dutos e consumidores industriais.

Esta entrega define o contrato de dados e os gates. Ela não afirma que os ativos já foram coletados, validados ou que existe cobertura completa.

## Responsabilidades no ecossistema

- `energy-data-br`: ingestão, normalização, armazenamento geoespacial, API e reconciliação.
- `energy-data-one`: mapas, filtros, pesquisa e visualização das camadas publicadas pela API.
- `mex-energia`: estudos de oportunidade, balanço de oferta/demanda, custos logísticos e viabilidade de projetos.
- `vuc`: proveniência, integridade, evidências e estados PASS / FAIL / UNVERIFIED.
- `parametrIX`: engenharia de implantação, CAD, layout e simulação quando houver projeto definido.

## Fontes e classificação

| Camada | Fonte inicial | Natureza | Regra |
|---|---|---|---|
| Linhas e subestações | OpenStreetMap via Overpass ou extratos Geofabrik; visualização OpenInfraMap | Colaborativa | Nunca classificar como cadastro oficial; preservar OSM element ID, tags, timestamp e licença |
| Usinas e geração centralizada | ANEEL SIGA / dados abertos | Oficial regulatória | Preservar identificador regulatório, situação e data de referência |
| Distribuição e concessões | ANEEL dados abertos e conjuntos geográficos disponíveis | Oficial regulatória | Não inferir traçado de rede de distribuição quando o dataset não o fornece |
| Operação elétrica | ONS dados abertos | Oficial operacional | Usar para contexto operacional; não inferir conexão física sem geometria ou documento |
| Dutos e terminais de etanol | ANP, autorizações, instalações e dados públicos aplicáveis; documentos de operadores | Oficial/documental, conforme fonte | Cada trecho precisa de fonte e evidência individual; não completar lacunas por interpolação |
| Produção de etanol | ANP e bases públicas oficiais pertinentes | Oficial | Separar capacidade autorizada, produção observada e estimativa |
| Terminais, bases e consumidores | ANP, órgãos públicos, licenças e documentos dos operadores | Mista | Registrar status de confirmação e data de validade |

OpenInfraMap é uma interface/camada de descoberta baseada em dados colaborativos do OpenStreetMap; não é autoridade regulatória nem prova de existência, capacidade, tensão ou operacionalidade de um ativo.

## Modelo canônico mínimo

Todos os ativos e trechos devem compartilhar:

- `asset_id`: UUID estável interno.
- `asset_type`: `power_line`, `substation`, `generation_plant`, `ethanol_pipeline`, `ethanol_terminal`, `ethanol_base`, `producer`, `industrial_offtaker`.
- `name`, `operator`, `status` e `status_confidence`.
- `geometry`: geometria em CRS declarado; armazenar no banco em EPSG:4326 e transformar para análise métrica conforme região.
- `source_id`, `source_name`, `source_url`, `source_record_id`.
- `source_class`: `official`, `collaborative`, `operator_document`, `derived`.
- `observed_at`, `retrieved_at`, `valid_from`, `valid_to`.
- `raw_sha256`, `record_sha256`, `license`, `attribution`.
- `verification_status`: `PASS`, `FAIL`, `UNVERIFIED`.

Não sobrescrever o registro bruto. Correções geram nova versão, preservando histórico e hash.

## Esquema SQLite sugerido

Criar tabelas separadas para:
- `infra_source`: catálogo, licença, periodicidade, URL e método de coleta.
- `infra_asset_raw`: payload original imutável e hash.
- `infra_asset`: atributos normalizados e geometria.
- `infra_asset_version`: histórico de mudanças.
- `infra_relation`: relações tipadas (conecta, abastece, pertence_a, cruza, próximo_de).
- `infra_evidence`: documentos, URLs, hashes, timestamps e estado VUC.
- `infra_ingestion_run`: início/fim, versão do coletor, contagens, erros e watermark.

Usar GeoPackage como formato portátil de intercâmbio quando a extensão espacial SQLite não estiver disponível. Não exigir SpatiaLite para a instalação mínima atual.

## Pipeline de ingestão

1. Registrar fonte, licença, cobertura geográfica, periodicidade e política de uso.
2. Baixar/extrair para landing zone sem modificar o original.
3. Calcular SHA-256 do arquivo e dos registros canônicos.
4. Validar schema, CRS, geometria, campos obrigatórios e duplicatas.
5. Normalizar sem perder tags/campos originais.
6. Fazer upsert versionado por chave de origem; nunca deduplicar apenas por nome.
7. Emitir relatório de qualidade, cobertura e lacunas.
8. Publicar GeoJSON/API somente após validação.
9. Enviar metadados e hashes ao VUC para verificação.

Falha de fonte, geometria inválida ou ausência de evidência não pode ser convertida em sucesso silencioso. O pipeline deve registrar FAIL ou UNVERIFIED com motivo.

## Análises prioritárias

### Infraestrutura elétrica

- Inventário de subestações e linhas de transmissão mapeadas.
- Associação a usinas e instalações apenas quando houver evidência de conexão.
- Consultas por município, corredor, concessionária e faixa de tensão quando a fonte declarar tensão.
- Não estimar tensão, capacidade ou disponibilidade a partir do desenho do mapa.

### Etanol e logística

- Inventário de trechos de dutos, terminais, bases, usinas e pontos de entrega.
- Grafo logístico: origem → trecho → terminal/base → consumidor.
- Distância geodésica e distância de rede devem ser métricas distintas.
- Identificar conexões documentadas e lacunas que exigem confirmação com operador/ANP.
- Estimar custo logístico somente com tarifa, capacidade, disponibilidade e contrato identificados; caso contrário, marcar como cenário não confirmado.

### Estudos híbridos de energia

Cruzar oferta de etanol, infraestrutura logística, demanda térmica/elétrica, rede e geração existente para selecionar locais candidatos a termogeração/trigeração híbrida. Resultado inicial é triagem territorial, não estudo de conexão nem autorização de operação.

## API proposta

Endpoints a implementar após o modelo e os testes:

- `GET /infra/assets?type=&bbox=&source=&status=`
- `GET /infra/assets/{asset_id}`
- `GET /infra/relations?asset_id=&relation_type=`
- `GET /infra/sources`
- `GET /infra/quality/summary`
- `GET /infra/export.geojson?type=&bbox=`

Toda resposta deve incluir `source_class`, `source_id`, `observed_at`, `retrieved_at` e `verification_status`.

## Critérios de aceite

- [ ] Coletores separados por fonte, com timeout, retry com backoff e rate limit.
- [ ] Licença e atribuição OSM documentadas; dados ODbL tratados conforme suas condições.
- [ ] Nenhum ativo oficial é inferido apenas de OSM/OpenInfraMap.
- [ ] Nenhum duto é declarado existente/operacional sem fonte identificável.
- [ ] Raw preservado e SHA-256 reproduzível.
- [ ] Importação idempotente e versionada.
- [ ] Geometrias inválidas e CRS ausente geram erro rastreável.
- [ ] Testes para paginação, falha de rede, duplicatas, atualização e rollback.
- [ ] API GeoJSON com filtros e metadados de proveniência.
- [ ] VUC retorna PASS/FAIL/UNVERIFIED por fonte e execução.
- [ ] energy-data-one consome a API; não replica ETL ou banco de origem.
- [ ] Nenhuma conexão elétrica ou dutoviária é presumida por proximidade geométrica.

## Fases

1. **Fase 0 — catálogo:** inventariar datasets oficiais e colaborativos, licença, schema e cobertura.
2. **Fase 1 — OSM/OpenInfraMap:** coletor de linhas/subestações com tags originais e atribuição.
3. **Fase 2 — etanol:** catálogo ANP/operadores e importação de geometrias/documentos comprovados.
4. **Fase 3 — relações:** grafo de conectividade com evidência explícita.
5. **Fase 4 — API e mapa:** publicar camadas no energy-data-one.
6. **Fase 5 — MEX:** análises de corredores, polos, demanda e viabilidade.

## Limites desta mudança

Esta especificação não altera dados existentes, não publica ativos fictícios, não declara dutos conectados, não realiza scraping de fontes sem política de acesso definida e não substitui validação regulatória, consulta ao operador ou estudo de acesso à rede.
