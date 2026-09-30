# App_Android_Medidor_de_Qualidade_de_Estradas
Aplicativo para medição e avaliação da qualidade de estradas usando o acelerômetro e gps nativos do disposivo móvel Android.

Utilizando Python para a lógica e o framework Kivy, o app propõe utilizar o aceletrômetro e o gps do aparelho môvel para fazer a leitura da vibração do aparelho enquanto está dentro de um automóvel, preferencialmente posicionado no console central, e partir disso, realisar o processamento do sinal e avaliar a qualidade da estrada com uma nota de 0 a 100, sendo 0 uma estrada intransitável, e 100 uma estrada perfeita. Um próximo passo seria linkar essa avaliação com um aplicativo de mapas para classificar, utilizando o gps, as estradas como uma camada extra de informação no mapa.

O arquivo "icon.png" é apenas a imagem utilizada como ícone do aplicativo no dispositivo móvel.

Para gerar o APK, está sendo utilizado o "buildozer" no Google Collab, pois é necessário um ambiente Linux. O arquivo .spec serve para configuração do APK que será gerado. O arquivo .ipynb usado para geração do APK: [Build_APK_Funcionando.ipynb](https://github.com/user-attachments/files/32836047/Build_APK_Funcionando.ipynb)
