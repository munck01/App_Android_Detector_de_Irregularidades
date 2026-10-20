# Teste Acelerometro 2.3

Baseado na versão 2.2 que já funciona no aparelho.

## Alterações
- Interface reorganizada para mostrar os dados recebidos.
- X, Y, Z e magnitude do acelerômetro visíveis.
- Latitude, longitude, altitude, velocidade, precisão, timestamp e fonte do GPS visíveis.
- Velocidade mostrada em m/s e km/h.
- Se o Android não fornecer `Location.hasSpeed()`, a velocidade é estimada pela distância entre posições consecutivas.
- GPS mantém `Plyer` e `LocationManager` via `pyjnius`.
- Verificação da localização ligada/desligada e abertura das configurações do Android.
- CSV continua sendo criado no diretório privado do app e copiado para `Downloads/RegistroGPS` usando MediaStore no Android 10+.

## Compilação no Google Colab

```python
!pip install buildozer cython==0.29.37
!buildozer android clean
!buildozer -v android debug
!ls -lh bin/
```

O projeto não contém código Java explícito. `pyjnius` é usado apenas para acessar APIs do Android.


## Versão 2.4.6 — estabilidade em coletas longas
- Grava cada amostra diretamente em CSV no armazenamento privado do app; não mantém todo o histórico bruto na RAM.
- Descarrega o arquivo para armazenamento aproximadamente a cada segundo para reduzir perda se houver encerramento inesperado.
- Mantém a coleta do acelerômetro em 20 Hz; limita atualizações visuais a 4 por segundo e atualização do mapa a aproximadamente 1 por segundo.
- Evita recalcular as cores de todos os marcadores a cada novo ponto.
- Remove a aba Resultados; o botão SALVAR CSVs permanece na aba Coleta.
- Mantém a exportação do CSV completo e do resumo dos segmentos de 10 m após parar a coleta.

## Modos de coleta (v2.4.8)
- **INICIAR COLETA COMPLETA**: registra amostras do acelerômetro e GPS em CSV privado, além de desenhar os pontos no mapa. Ao parar, use **SALVAR CSVs** para exportar os arquivos.
- **TESTAR SOMENTE O MAPA**: calcula o RMS e desenha os pontos no mapa, mas não cria CSV nem mantém a lista de amostras brutas. As amostras de cada janela RMS são reutilizadas e descartadas normalmente.
- Ambos os modos usam os filtros de mapa: velocidade mínima de 10 km/h, precisão GPS máxima de 15 m, idade máxima da localização de 3 s e distância mínima de 10 m entre pontos. O mapa mantém no máximo 500 marcadores visíveis.
- Para evitar perda acidental, é necessário exportar uma coleta completa pendente antes de iniciar outro modo.
