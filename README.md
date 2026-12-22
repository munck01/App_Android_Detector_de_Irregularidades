# Detector de Irregularidades

Aplicativo Android desenvolvido em Python e Kivy para registrar variações de aceleração durante o deslocamento de um veículo e associar os resultados às informações de localização disponibilizadas pelo Android.

**Versão do projeto:** 2.7.1  
**Plataforma:** Android  
**Arquitetura prevista para o APK:** arm64-v8a  
**Repositório:** [App_Android_Detector_de_Irregularidades](https://github.com/munck01/App_Android_Detector_de_Irregularidades)

O aplicativo apresenta um indicador experimental da intensidade das variações de aceleração. As notas não constituem uma avaliação padronizada da condição do pavimento, não identificam isoladamente o tipo de defeito e não correspondem ao Índice Internacional de Irregularidade (IRI).

> **Segurança no trânsito:** configure o aparelho e inicie a coleta com o veículo estacionado. O condutor não deve manusear o telefone durante o deslocamento. Acompanhe a tela somente por um passageiro ou consulte os registros depois de estacionar em local seguro.

## Instalação

Quando houver uma publicação de versão, o APK correspondente deverá ser disponibilizado na página [Releases do repositório](https://github.com/munck01/App_Android_Detector_de_Irregularidades/releases). Confira o número da versão antes da instalação.

1. Baixe o APK correspondente à versão desejada em um dispositivo Android compatível.
2. Abra o arquivo baixado e siga as orientações apresentadas pelo Android para concluir a instalação.
3. Na primeira execução, conceda as permissões de localização solicitadas pelo aplicativo.
4. Mantenha o serviço de localização do dispositivo ativado. A conexão com a internet é necessária para carregar o mapa-base.

O projeto está configurado para Android com API mínima 24 e arquitetura arm64-v8a. O APK gerado em modo `debug` é uma compilação de desenvolvimento.

## Como utilizar

### Preparação

1. Fixe o telefone celular de maneira firme no veículo e mantenha a mesma posição durante toda a coleta. Nas coletas descritas no trabalho, o dispositivo foi colocado no painel central.
2. Ative a localização do Android e permita que o aplicativo acesse a localização do dispositivo.
3. Aguarde a inicialização dos sensores. A tela principal apresenta o estado do acelerômetro e as informações de localização disponíveis.

### Realização de uma coleta

1. Toque em **INICIAR COLETA** para começar o registro dos dados.
2. Durante a coleta, acompanhe a nota e a energia apresentadas na tela principal, respeitando as orientações de segurança acima.
3. Toque em **VER MAPA** para visualizar os marcadores associados às posições geográficas. O mapa utiliza exclusivamente a camada padrão do OpenStreetMap.
4. Ao terminar o percurso, toque novamente no botão de coleta para finalizá-la.
5. Toque em **SALVAR CSV** para exportar os registros para a pasta `Downloads/RegistroGPS/`.

O botão **DESCARTAR** permite excluir a coleta temporária que ainda não foi exportada. Utilize-o somente quando não precisar preservar os dados daquela coleta.

### Consulta de uma coleta salva

Na tela principal, toque em **MAPA CSV** e selecione um arquivo CSV previamente exportado. O aplicativo utiliza as coordenadas do mapa quando estão disponíveis e recorre às coordenadas GPS originais quando necessário. A importação é realizada para visualização e não altera o arquivo selecionado.

## Interpretação das notas

O processamento combina as três componentes do acelerômetro em uma magnitude, subtrai a média móvel de dez amostras e calcula a soma dos quadrados de cinco amostras consecutivas do sinal resultante. A energia não é normalizada e não corresponde ao cálculo RMS.

| Nota | Intervalo de energia | Cor do marcador |
|---:|---|---|
| 0 | 0 ≤ E ≤ 5 | Sem marcador |
| 1 | 5 < E ≤ 10 | Verde |
| 2 | 10 < E ≤ 15 | Amarelo |
| 3 | 15 < E ≤ 20 | Laranja |
| 4 | 20 < E ≤ 25 | Vermelho |
| 5 | E > 25 | Roxo |

As notas representam faixas experimentais de intensidade do sinal processado. A nota 0 não recebe marcador individual no mapa; as notas de 1 a 5 são apresentadas como marcadores coloridos. Os marcadores são exibidos individualmente, em tamanho reduzido para minimizar a sobreposição visual e sem uma linha conectando os pontos. Ao selecionar um marcador, a janela de detalhes reutiliza o mesmo ícone compacto e a mesma cor correspondente à nota.

## Mapa e localização

- O mapa utiliza somente a camada padrão do OpenStreetMap e requer conexão com a internet para carregar as imagens cartográficas.
- A atribuição aos colaboradores do OpenStreetMap é exibida abaixo do mapa.
- O canto superior direito do mapa apresenta a indicação do norte (N), com seta vetorial desenhada pelo próprio aplicativo.
- O canto inferior esquerdo apresenta uma escala gráfica que se ajusta ao nível de zoom e à região visualizada.
- Na abertura de um conjunto de pontos, o centro e o zoom iniciais são calculados para enquadrar a extensão geográfica dos registros.
- Os marcadores representam registros associados às coordenadas selecionadas pelo aplicativo.
- A nota 0 não gera marcador próprio.
- O aplicativo considera a precisão e a atualidade das posições disponibilizadas pelo Android. Algumas posições podem ser estimadas pelo procedimento local de correção de trajetória; isso não equivale a um procedimento de correspondência geométrica com o eixo da rua (*map matching*).
- A posição dos marcadores depende da qualidade do sinal de localização e não deve ser interpretada como um levantamento topográfico.

## Arquivo CSV

Cada coleta exportada contém registros de aceleração, grandezas calculadas durante o processamento, energia, nota atribuída e informações de localização disponíveis. Entre os principais campos estão:

- número da amostra, instante do registro, tempo desde o início, intervalo entre consultas e frequência estimada;
- aceleração bruta nos eixos X, Y e Z e magnitude bruta;
- média móvel da magnitude e magnitude corrigida;
- energia calculada na janela de cinco amostras, nota de intensidade e cor;
- latitude, longitude, velocidade, precisão, idade e provedor da localização;
- coordenadas utilizadas na visualização do mapa, método de ajuste e indicação de confiança, quando disponíveis.

Os arquivos CSV permitem conferir os dados e realizar análises posteriores em ferramentas compatíveis com esse formato.

## Limitações de uso

As leituras podem ser influenciadas pela velocidade, pelas características do veículo, pela suspensão, pelos pneus, pela posição e fixação do telefone e pelas condições de condução. Para comparações entre passagens, procure manter constantes as condições de aquisição e registre as diferenças relevantes. Respeite sempre as condições de circulação e os limites de velocidade da via.

O indicador deve ser interpretado como ferramenta complementar de monitoramento. Uma nota elevada indica maior intensidade da variação de aceleração calculada, mas não confirma, por si só, a presença de um defeito no pavimento.

## Código-fonte e compilação

O código-fonte está disponível em [GitHub – App_Android_Detector_de_Irregularidades](https://github.com/munck01/App_Android_Detector_de_Irregularidades).

O projeto utiliza Python 3.11.9 no pacote Android, Kivy 2.3.1, Plyer, Pyjnius e Kivy Garden MapView. A configuração efetiva da compilação é definida no arquivo `buildozer.spec` do projeto.

### Compilação pelo Google Colab

O notebook [Build_APK_Colab.ipynb](./Build_APK_Colab.ipynb) automatiza a preparação do ambiente, a organização do projeto, a compilação em modo debug e o download do APK. Para utilizá-lo:

1. Abra o notebook no Google Colab.
2. Execute as células na ordem apresentada, ou selecione **Ambiente de execução → Executar tudo**.
3. Quando solicitado, envie um ZIP do projeto Android contendo `main.py`, `accelerometer.kv`, `buildozer.spec`, `icon.png` e os demais módulos e recursos necessários. O notebook aceita uma pasta interna no ZIP e procura a pasta que contém `main.py`.
4. Confira os parâmetros exibidos a partir de `buildozer.spec` antes da compilação.
5. Aguarde a compilação e o download do APK. Se não houver APK, consulte a saída da etapa de compilação para identificar o erro.

A primeira compilação pode demorar e exige acesso à internet para baixar dependências. A limpeza executada pelo notebook remove arquivos temporários de compilações anteriores na sessão do Colab. O APK gerado é de depuração, não um pacote de lançamento assinado para distribuição.

### Compilação em ambiente local

Em um ambiente configurado com Buildozer, execute os comandos na pasta que contém `buildozer.spec`:

```bash
buildozer android clean
buildozer -v android debug
```

O APK gerado é salvo na pasta `bin/`.
