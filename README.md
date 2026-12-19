# Detector de Irregularidades — v2.7.0

## Alterações da versão 2.7.0
- Adicionada visualização de energia ao longo do tempo, com limites de intensidade destacados.
- O gráfico utiliza o Canvas do Kivy e mantém uma quantidade limitada de pontos em memória; o CSV continua registrando as amostras originais sem alterações.
- Adicionado seletor de estilo do mapa: OpenStreetMap padrão, estilo humanitário HOT e estilo OSM França.
- Mantido o OpenStreetMap padrão como opção inicial e incluída a atribuição correspondente ao provedor selecionado.
- Configurado um User-Agent que identifica o aplicativo nas solicitações de tiles do MapView.
- Atualizado o nome exibido do aplicativo para Detector de Irregularidades.
- Mantidos o processamento 10/5, os limites de classificação, o GPS, a correção local de trajetória e o formato do CSV.

# Detector de Irregularidades — v2.6.14 Importação flexível de CSV e ajustes de interface

## Alterações da versão 2.6.14
- Botão **VOLTAR** do mapa padronizado para ter as mesmas dimensões, tipografia e cor do botão **CENTRAR GPS**.
- A importação de CSV agora aceita arquivos sem coluna de notas. Quando há aceleração bruta, o aplicativo recalcula magnitude, média móvel de 10 amostras, energia em janela de 5 amostras e notas em memória, usando a configuração experimental atual.
- Quando o CSV não contém notas nem os dados brutos necessários ao recálculo, mas contém uma coluna de energia, as notas são calculadas a partir dessa energia.
- As notas geradas durante a importação são usadas somente para montar os marcadores; o arquivo CSV selecionado não é alterado nem um novo CSV é criado.
- A janela de confirmação de descarte foi reorganizada com texto centralizado e quebra automática de linha, botões menores e altura adaptada à tela.
- Mantidos aquisição, processamento durante a coleta, GPS, correção da trajetória, armazenamento e exportação do CSV.

# Teste Acelerometro — v2.6.13 Interface renovada e retorno do mapa

## Alterações da versão 2.6.13
- Renovação visual da tela principal, com hierarquia mais clara entre leitura do acelerômetro, localização, ações de coleta e mensagens do sistema.
- Padronização de cores, espaçamentos, tipografia e cartões de informação, mantendo os mesmos identificadores e ações da interface.
- Adicionado botão **VOLTAR** na barra superior do mapa para retornar diretamente à tela principal.
- O botão de retorno fecha a janela do mapa sem descartar os marcadores já carregados; a reutilização do mapa ao reabrir permanece preservada.
- Mantidos o processamento 10/5, os limites de classificação, a aquisição de sensores, a integração GPS, a correção local da trajetória e a estrutura de exportação CSV.

## Correção da versão 2.6.12
- Corrigida a renderização dos marcadores: o Kivy 2.3.1 não possui a propriedade pública `Popup.is_open`; a versão 2.6.11 usava essa verificação e interrompia a construção dos lotes antes de adicionar qualquer marcador.
- O estado de abertura do mapa agora é controlado pelo próprio aplicativo e sincronizado com a abertura/fechamento do popup.
- O encerramento do aplicativo também fecha o popup sem depender de uma propriedade inexistente.
- Mantidos o limite visual de 800 marcadores, a renderização em lotes, o gerenciamento do GPS, a importação de CSV e o processamento 10/5.


## Alterações da versão 2.6.11
- Corrigido o ciclo de vida do GPS: o listener anterior é removido antes de uma nova inscrição, as inscrições são idempotentes ao retornar ao app e o listener é mantido vivo enquanto o Android pode concluir callbacks pendentes.
- Os callbacks do Android extraem os dados da localização e passam apenas valores simples ao loop do Kivy, reduzindo o uso de objetos Java entre threads.
- A idade do GPS passa a usar o relógio monotônico da própria localização (`Location.getElapsedRealtimeNanos`) e `SystemClock.elapsedRealtimeNanos`; o timestamp Unix continua separado para exibição e registro no CSV.
- O mapa limita a janela visual a 800 marcadores e os adiciona em lotes menores e mais espaçados. Os pontos novos ficam em fila quando o mapa está fechado.
- A importação Android e desktop percorre o CSV em fluxo, sem manter simultaneamente uma lista de todas as linhas e uma cópia integral do texto.
- Mantidos média móvel 10, energia 5, limites de classificação, conteúdo do CSV bruto e correção local da trajetória.

## Histórico da versão 2.6.10
- O callback Android de retorno do seletor permanece separado da criação de widgets e da atualização da interface.
- Mantida a importação de CSV em thread gráfica para a abertura do mapa.

# Teste Acelerometro — v2.6.9 Processamento experimental 10/5

## Alterações da versão 2.6.9

- Corrigida a abertura do seletor de CSV no Android: `startActivityForResult` agora é chamado na `PythonActivity.mActivity`, enquanto `android.activity` permanece responsável por receber `on_activity_result`.
- Adicionada a flag de permissão de leitura da URI selecionada.
- Mantidas a renderização gradual/reutilização de marcadores e a importação de CSV da versão 2.6.8.

## Histórico da versão 2.6.8
- Abertura do mapa antes da criação dos marcadores, com construção gradual em lotes de 25 por ciclo.
- Reaproveitamento do mesmo MapView e dos marcadores já criados ao fechar e reabrir o mapa; se a construção for interrompida, continua do ponto em que parou.
- Troca do conjunto exibido remove os marcadores anteriores sem alterar o CSV da coleta.
- Nova função **MAPA DE CSV SALVO**, com seletor de documentos no Android e seletor de arquivos no desktop.
- Importação dos pontos classificados a partir das colunas de coordenadas do mapa, com alternativa para as coordenadas GPS originais.
- Importação mantinha o limite visual de 1.500 marcadores e respeita o espaçamento mínimo de 2 m; o CSV original não é modificado.
- Os parâmetros de processamento permanecem inalterados: média móvel 10 e energia 5, sem normalização.

## Histórico da versão 2.6.7
- Atualização experimental do processamento em tempo real para média móvel de 10 amostras e janela de energia de 5 amostras.
- Energia calculada sem normalização: soma dos quadrados das 5 amostras corrigidas.
- Novos limites experimentais de intensidade: 5, 10, 15, 20 e 25.
- A primeira classificação válida aparece na 14ª amostra, após completar as duas janelas.
- Velocidade planejada padrão alterada para 40 km/h no formulário de metadados. Essa velocidade é apenas uma referência de coleta; o aplicativo não impõe nem bloqueia a velocidade.
- Título da tela principal ajustado para enfatizar a detecção de irregularidades, e não a classificação global da qualidade da via.
- Mantidas as funcionalidades de GPS, correção local de trajetória, mapa, detalhes dos pontos, coleta e exportação CSV da versão 2.6.6.

## Objetivo da classificação
O aplicativo procura detectar e localizar eventos de resposta dinâmica que possam estar associados a irregularidades do pavimento. As notas 0 a 5 representam **intensidade do evento detectado**, não uma classificação direta da rua como boa, média ou ruim. A avaliação global de um trecho é uma análise posterior, que pode considerar a frequência, intensidade e distribuição espacial dos eventos.

## O que o aplicativo faz
- Lê o acelerômetro nominalmente a 20 amostras por segundo.
- Calcula a magnitude: `sqrt(x² + y² + z²)`.
- Calcula a média móvel da magnitude em uma janela de 10 amostras.
- Subtrai a média móvel da magnitude para obter o sinal corrigido.
- Calcula a energia como a soma dos quadrados de 5 amostras consecutivas do sinal corrigido.
- Não divide a energia pela quantidade de amostras e não calcula raiz quadrada: não utiliza normalização, RMS nem aprendizado de máquina.
- Classifica a energia em notas de intensidade de 0 a 5 no próprio smartphone.
- Associa as classificações às posições GPS e mostra marcadores coloridos em um mapa no aplicativo.
- Registra dados brutos, valores intermediários, energia, nota, cor, dados GPS originais e coordenadas usadas no mapa em um CSV por coleta.

## Processamento e classificação

As duas janelas são móveis e são atualizadas a cada amostra válida do acelerômetro.

A média móvel é:

`M_t = média das últimas 10 magnitudes brutas`

O sinal corrigido é:

`C_t = magnitude_bruta_t - M_t`

A energia é:

`E_t = soma(C²) das últimas 5 amostras corrigidas`

A energia **não é normalizada**. Os limites abaixo são experimentais e devem continuar sendo validados em campo, especialmente quanto à detecção de eventos reais e à geração de marcações em condições normais de deslocamento.

| Nota | Energia | Cor no mapa |
|---:|---:|---|
| 0 | 0 ≤ E ≤ 5 | Sem marcador |
| 1 | 5 < E ≤ 10 | Amarelo-claro |
| 2 | 10 < E ≤ 15 | Amarelo-escuro |
| 3 | 15 < E ≤ 20 | Laranja |
| 4 | 20 < E ≤ 25 | Vermelho |
| 5 | E > 25 | Roxo |

A nota 0 participa da trajetória como uma possível âncora, mas não recebe marcador. Como a média móvel precisa acumular 10 amostras e a janela de energia precisa acumular outras 5 amostras corrigidas, as primeiras 13 amostras ficam sem energia/nota; o primeiro resultado válido é calculado na 14ª amostra (aproximadamente 0,65–0,70 s a 20 Hz).

Não há linha conectando os marcadores. Para evitar sobreposição visual, o aplicativo mantém a distância mínima de 2 m entre marcadores exibidos. Para controlar o consumo de memória, a lista visual mantém no máximo 800 marcadores recentes por coleta; o CSV continua registrando todas as amostras.

## Velocidade de referência para coletas
O formulário inicia com velocidade planejada de 40 km/h. Essa velocidade é uma referência experimental para facilitar a comparação entre passagens, não uma exigência do aplicativo. Realize coletas nessa faixa somente quando o limite da via, o trânsito e as condições de segurança permitirem. Em trechos nos quais 40 km/h não seja adequado, registre a velocidade planejada/real e analise essas passagens separadamente.

## GPS e mapa
- A localização recebida do Android é armazenada separadamente por provedor (`gps` e `network`).
- A seleção da posição atual considera precisão e idade, em vez de aceitar automaticamente a posição com timestamp mais recente. Uma posição GPS recente com precisão de até 10 m tem prioridade.
- O provedor usado passa a ser registrado no CSV (`gps_provedor`).
- Posições com precisão acima de 10 m não são descartadas do mapa: ficam pendentes para tentar interpolação entre duas posições confiáveis próximas no tempo.
- Quando as duas âncoras são compatíveis (intervalo de até 6 s e distância de até 100 m), a posição do ponto impreciso é estimada pela trajetória entre elas.
- Se não houver âncoras compatíveis, a posição original é mantida e marcada como baixa confiança. Ao finalizar a coleta, todas as posições pendentes são liberadas; nenhuma é apagada por baixa precisão.
- A correção da trajetória é local e funciona sem conexão. O mapa visual usa tiles do OpenStreetMap e precisa de internet para carregar o fundo cartográfico.

Esta versão faz correção local da trajetória por interpolação temporal, não encaixe geométrico (map matching) sobre o eixo real das ruas. Portanto, não garante que todos os marcadores fiquem exatamente sobre o centro das ruas.


### Estilos de mapa disponíveis (v2.7.0)
- **Padrão (OSM):** camada padrão do OpenStreetMap.
- **Humanitário (HOT):** estilo cartográfico Humanitarian OpenStreetMap Team.
- **OSM França:** variante cartográfica do OpenStreetMap França.

O estilo pode ser alterado pelo seletor na própria janela do mapa. As alternativas usam tiles raster e dependem de conexão à internet; a disponibilidade e o tempo de resposta podem variar conforme o serviço. A atribuição é exibida abaixo do mapa. O aplicativo identifica suas requisições pelo User-Agent `DetectorDeIrregularidades/2.7.0`.

## Uso e validação
1. Fixe o celular com segurança e mantenha a mesma posição durante as passagens.
2. Aguarde o GPS localizar o aparelho.
3. Abra a configuração da coleta e informe o trecho, a passagem e a velocidade planejada.
4. Toque em **INICIAR COLETA**.
5. Toque em **VER MAPA** para acompanhar os pontos classificados; a tela pode ser aberta e fechada durante a coleta.
6. Toque em **FINALIZAR COLETA** e depois em **SALVAR CSV** para exportar o arquivo para `Downloads/RegistroGPS/`.
7. Compare no CSV `gps_latitude`/`gps_longitude` (originais) com `gps_latitude_mapa`/`gps_longitude_mapa` (posições usadas no mapa), observando `gps_metodo_ajuste_mapa` e `gps_confianca_ajuste_mapa`.

## Colunas principais do CSV
- Amostra, timestamp, tempo desde o início, intervalo e frequência estimada.
- Aceleração bruta X/Y/Z e magnitude bruta.
- Média móvel da magnitude (10 amostras) e magnitude corrigida.
- Energia da janela de 5 amostras (`energia_janela_5_amostras`), nota de intensidade e cor.
- Latitude, longitude, altitude, velocidade, precisão, idade e provedor do GPS.
- Timestamp da fixação, latitude/longitude utilizadas no mapa, método e confiança do ajuste.

## Compilação no Google Colab
Faça upload do ZIP e execute:

```python
!pip install buildozer cython==0.29.37
!buildozer android clean
!buildozer -v android debug
!ls -lh bin/
```

Configuração base: Python/HostPython 3.11.9, Kivy 2.3.1, Plyer, Pyjnius, Kivy Garden MapView, Requests, OpenSSL, Certifi, Android API 35, minAPI 24 e arquitetura arm64-v8a.

## Visualização de CSV salvo
Na tela principal, toque em **MAPA DE CSV SALVO** e escolha um arquivo CSV. O mapa utiliza `gps_latitude_mapa` e `gps_longitude_mapa` quando disponíveis, recorrendo às coordenadas GPS originais quando necessário. Se o arquivo contiver uma coluna de notas, os valores válidos são utilizados. Se não houver coluna de notas, o aplicativo recalcula a classificação em memória a partir da aceleração bruta, utilizando magnitude, média móvel de 10 amostras e energia de 5 amostras; quando não houver aceleração bruta, mas existir uma coluna de energia, as notas são calculadas a partir desses valores. Somente pontos com nota maior que zero e coordenadas válidas geram marcadores. A importação é apenas de leitura: não altera o arquivo selecionado nem cria um novo CSV com as notas calculadas.
