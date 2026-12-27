# Integração OpenInfraMap

## Objetivo

Adicionar ao dashboard uma camada de contexto de infraestrutura colaborativa OSM, sem substituir os dados regulatórios/operacionais do Energy Data BR nem criar uma base cartográfica própria.

## Implementação

O dashboard usa MapLibre GL JS e consome tiles vetoriais públicos do OpenInfraMap:

| Camada | Tile endpoint | Source-layer |
|---|---|---|
| Dutos petróleo/combustíveis | `https://openinframap.org/map/petroleum/{z}/{x}/{y}.pbf` | `petroleum_pipeline` |
| Outros dutos | `https://openinframap.org/map/other_pipeline/{z}/{x}/{y}.pbf` | `other_pipeline` |
| Rede elétrica | `https://openinframap.org/map/power/{z}/{x}/{y}.pbf` | `power_line` |

O fundo cartográfico usa tiles raster do OpenStreetMap. Os controles do dashboard ativam/desativam as três camadas; o clique em linhas mostra os atributos disponíveis, sem presumir que todos os objetos tenham todos os campos.

## Limites e classificação

- Os dados OpenInfraMap são derivados do OpenStreetMap e têm cobertura colaborativa variável.
- `petroleum_pipeline` é uma classificação cartográfica, não prova transporte de etanol.
- O atributo `substance` pode estar ausente, genérico ou desatualizado; ausência não deve ser interpretada como substância desconhecida com certeza nem como evidência de etanol.
- OpenInfraMap não é fonte oficial para comprovar operação, capacidade, titularidade, licenciamento ou traçado integral.
- Não desenhar rotas planejadas nesta camada. Projetos planejados devem ser dados próprios, separados por status e com referência documental, data de coleta e grau de confiança.
- A visualização depende de acesso externo aos CDNs e aos servidores de tiles; não é modo offline.

## Atribuição e licença

A interface exibe atribuição a OpenInfraMap e aos colaboradores do OpenStreetMap. Antes de redistribuir dados derivados ou armazenar extrações, respeitar os termos de uso e a licença ODbL aplicável. Esta integração consome tiles e não copia o banco de dados do OpenInfraMap.

## Referências técnicas

- OpenInfraMap: https://github.com/openinframap/openinframap
- Estilo oficial e fontes vetoriais: https://github.com/openinframap/openinframap/blob/main/web/src/style/style.ts
- Camadas de dutos: https://github.com/openinframap/openinframap/blob/main/web/src/style/style_oim_petroleum.ts
- Camadas de outros dutos: https://github.com/openinframap/openinframap/blob/main/web/src/style/style_oim_other_pipelines.ts
- MapLibre GL JS: https://maplibre.org/maplibre-gl-js/docs/
- OpenStreetMap copyright: https://www.openstreetmap.org/copyright
