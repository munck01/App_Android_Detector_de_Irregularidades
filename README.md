# Teste Acelerometro — v2.6.1 Processamento em tempo real

## Alteração da versão 2.6.1
- A localização GPS utiliza exclusivamente o Android LocationManager (Pyjnius). O GPS do Plyer foi removido.
- O Plyer continua nas dependências e é utilizado somente para a leitura do acelerômetro.

## O que esta versão faz
- Lê o acelerômetro nominalmente a 20 amostras por segundo.
- Calcula a magnitude: `sqrt(x² + y² + z²)`.
- Calcula a média móvel da magnitude em uma janela de 20 amostras.
- Subtrai a média móvel da magnitude para obter o sinal corrigido.
- Calcula a energia como a soma dos quadrados de 20 amostras consecutivas do sinal corrigido.
- Classifica a energia em notas de 0 a 5 no próprio smartphone.
- Associa as classificações às posições GPS e mostra marcadores coloridos em um mapa no aplicativo.
- Registra dados brutos, valores intermediários, energia, nota, cor e dados GPS em um CSV por coleta.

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

As cores são aplicadas diretamente a partir da nota. Não há linha conectando os pontos. Para evitar duplicações, o aplicativo usa uma coordenada GPS por atualização e exige pelo menos 2 m entre marcadores exibidos. Posições GPS com mais de 5 s são consideradas desatualizadas para o mapa. Esses dois filtros afetam somente a visualização espacial, não as amostras do acelerômetro nem os valores gravados no CSV. Para controlar o consumo de memória, a lista visual mantém no máximo 1.500 marcadores recentes por coleta; o CSV continua registrando todas as amostras.

O mapa usa tiles do OpenStreetMap e precisa de conexão com a internet para carregar o fundo cartográfico. A atribuição © OpenStreetMap contributors é mostrada na tela do mapa.

## Como usar
1. Fixe o celular com segurança e mantenha a mesma posição durante as passagens.
2. Aguarde o GPS localizar o aparelho.
3. Toque em **INICIAR COLETA**. A energia e a nota passam a ser calculadas no próprio celular.
4. Toque em **VER MAPA** para acompanhar os pontos classificados; a tela pode ser aberta e fechada durante a coleta.
5. Toque em **PARAR COLETA** e depois em **SALVAR CSV** para exportar o arquivo para `Downloads/RegistroGPS/`.

A nota 0 é mantida no CSV, mas não recebe marcador no mapa. Os marcadores das notas 1 a 5 usam amarelo-claro, amarelo-escuro, laranja, vermelho e roxo, respectivamente.

## Colunas principais do CSV
- Amostra, timestamp, tempo desde o início, intervalo e frequência estimada.
- Aceleração bruta X/Y/Z e magnitude bruta.
- Média móvel da magnitude e magnitude corrigida.
- Energia da janela de 20 amostras, nota e cor da classificação.
- Latitude, longitude, altitude, velocidade, precisão e idade do GPS.

## Compilação no Google Colab
Faça upload do ZIP e execute:
```python
!pip install buildozer cython==0.29.37
!buildozer android clean
!buildozer -v android debug
!ls -lh bin/
```

Configuração base: Python/HostPython 3.11.9, Kivy 2.3.1, Plyer, Pyjnius, Kivy Garden MapView, Requests, OpenSSL, Certifi, Android API 35, minAPI 24 e arquitetura arm64-v8a.
