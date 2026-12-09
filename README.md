# Teste Acelerometro — v2.6.6 Detalhes dos pontos no mapa

## Alterações da versão 2.6.6
- Os marcadores do mapa agora podem ser tocados para abrir uma janela com os detalhes do ponto.
- A janela exibe nota, energia, data e horário local, velocidade em km/h, fonte da velocidade, precisão GPS, confiança do ajuste, provedor e coordenada exibida no mapa.
- A velocidade e sua fonte são associadas à fixação GPS correspondente e preservadas quando a correção local da trajetória interpola a coordenada.
- A mudança é exclusivamente informativa: não altera aquisição do acelerômetro, frequência de amostragem, filtragem, cálculo da energia, classificação, correção GPS nem gravação das demais colunas do CSV.


## Alterações da versão 2.6.5
- A localização recebida do Android é armazenada separadamente por provedor (`gps` e `network`).
- A seleção da posição atual considera precisão e idade, em vez de aceitar automaticamente a posição com timestamp mais recente. Uma posição GPS recente com precisão de até 10 m tem prioridade.
- O provedor usado passa a ser registrado no CSV (`gps_provedor`).
- Posições com precisão acima de 10 m não são descartadas do mapa: ficam pendentes para tentar interpolação entre duas posições confiáveis próximas no tempo.
- Quando as duas âncoras são compatíveis (intervalo de até 6 s e distância de até 100 m), a posição do ponto impreciso é estimada pela trajetória entre elas.
- Se não houver âncoras compatíveis, a posição original é mantida e marcada como baixa confiança. Ao finalizar a coleta, todas as posições pendentes são liberadas; nenhuma é apagada por baixa precisão.
- O CSV passa a incluir as coordenadas usadas no mapa, o método de ajuste e a confiança. As coordenadas GPS originais continuam preservadas nas colunas originais.

## Limitação importante desta primeira etapa
Esta versão faz **correção local da trajetória por interpolação temporal**, sem internet e sem descartar pontos. Ela reduz saltos isolados de baixa precisão quando existem posições confiáveis antes e depois.

Ela ainda **não faz encaixe geométrico (map matching) sobre o eixo real das ruas**. Para isso é necessário incluir no aplicativo uma malha viária offline da região da coleta. O ZIP original não continha essa malha. Portanto, esta versão é uma primeira etapa de correção e teste, não uma garantia de que todos os marcadores ficarão exatamente sobre o centro das ruas.

O mapa visual continua usando tiles do OpenStreetMap e precisa de internet para carregar o fundo cartográfico. A correção da trajetória em si funciona sem conexão.

## Parâmetros atuais do ajuste local
- Âncora confiável: precisão informada de até 10 m.
- Intervalo máximo entre âncoras: 6 segundos.
- Distância máxima entre âncoras: 100 m.
- Posições sem âncora resolvida após 10 segundos são mantidas na coordenada original com baixa confiança.

Esses limites são parâmetros iniciais para validação em campo e podem ser ajustados após os testes.

## O que o aplicativo faz
- Lê o acelerômetro nominalmente a 20 amostras por segundo.
- Calcula a magnitude: `sqrt(x² + y² + z²)`.
- Calcula a média móvel da magnitude em uma janela de 20 amostras.
- Subtrai a média móvel da magnitude para obter o sinal corrigido.
- Calcula a energia como a soma dos quadrados de 20 amostras consecutivas do sinal corrigido.
- Classifica a energia em notas de 0 a 5 no próprio smartphone.
- Associa as classificações às posições GPS e mostra marcadores coloridos em um mapa no aplicativo.
- Registra dados brutos, valores intermediários, energia, nota, cor, dados GPS originais e coordenadas usadas no mapa em um CSV por coleta.

Não utiliza RMS nem aprendizado de máquina. A energia é a soma dos quadrados, sem divisão pela quantidade de amostras nem raiz quadrada.

## Processamento e classificação

As janelas são móveis e possuem 20 amostras. Como é necessário completar primeiro a janela da média móvel e depois a janela de energia, as primeiras 38 amostras ficam sem energia/nota; o primeiro resultado válido é calculado na 39ª amostra (aproximadamente 1,95 s a 20 Hz).

| Nota | Energia | Cor no mapa |
|---:|---:|---|
| 0 | 0 ≤ E ≤ 20 | Sem marcador |
| 1 | 20 < E ≤ 40 | Amarelo-claro |
| 2 | 40 < E ≤ 60 | Amarelo-escuro |
| 3 | 60 < E ≤ 80 | Laranja |
| 4 | 80 < E ≤ 100 | Vermelho |
| 5 | E > 100 | Roxo |

A nota 0 participa da trajetória como uma possível âncora, mas não recebe marcador. Não há linha conectando os marcadores. Para evitar sobreposição visual, o aplicativo mantém a distância mínima de 2 m entre marcadores exibidos. Para controlar o consumo de memória, a lista visual mantém no máximo 1.500 marcadores recentes por coleta; o CSV continua registrando todas as amostras.

## Uso e validação
1. Fixe o celular com segurança e mantenha a mesma posição durante as passagens.
2. Aguarde o GPS localizar o aparelho.
3. Toque em **INICIAR COLETA**.
4. Toque em **VER MAPA** para acompanhar os pontos classificados; a tela pode ser aberta e fechada durante a coleta.
5. Toque em **FINALIZAR COLETA** e depois em **SALVAR CSV** para exportar o arquivo para `Downloads/RegistroGPS/`.
6. Compare no CSV `gps_latitude`/`gps_longitude` (originais) com `gps_latitude_mapa`/`gps_longitude_mapa` (posições usadas no mapa), observando `gps_metodo_ajuste_mapa` e `gps_confianca_ajuste_mapa`.

## Colunas principais do CSV
- Amostra, timestamp, tempo desde o início, intervalo e frequência estimada.
- Aceleração bruta X/Y/Z e magnitude bruta.
- Média móvel da magnitude e magnitude corrigida.
- Energia da janela de 20 amostras, nota e cor.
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
