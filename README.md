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


## Versão 2.4.8 — classificação absoluta preliminar por segmento
- Classifica o RMS médio de cada segmento de 10 m com limites fixos: Bom (RMS <= 0,80 m/s²), Médio (0,80 < RMS <= 1,05 m/s²) e Ruim (RMS > 1,05 m/s²).
- O CSV de resumo dos segmentos inclui a coluna `classe_pavimento`.
- Os marcadores do mapa são atualizados com o RMS médio do segmento correspondente quando o segmento é finalizado.
- Os limites são experimentais e devem ser reavaliados após novas coletas, especialmente em velocidades semelhantes.
