from kivy.app import App
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.button import Button
from kivy.uix.spinner import Spinner
from kivy.uix.textinput import TextInput
from kivy.uix.gridlayout import GridLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.widget import Widget
from kivy.uix.image import Image
from kivy.graphics import Color, RoundedRectangle, Line, Triangle, Ellipse
from kivy.uix.filechooser import FileChooserListView
import io
from kivy.clock import Clock, mainthread
from kivy.utils import platform
from kivy.core.window import Window
import math
import csv
import os
import time
import traceback
from datetime import datetime
from collections import deque
from kivy.metrics import dp, sp
from kivy.properties import BooleanProperty

APP_VERSION = "2.7.1"

try:
    from gps_correction import LocalTrajectoryCorrector
except Exception:
    LocalTrajectoryCorrector = None

try:
    from plyer import accelerometer
    PLYER_ACEL_OK = True
except Exception:
    PLYER_ACEL_OK = False


# O mapa é opcional no desktop, mas é incluído nas dependências do APK.
# Se a biblioteca não carregar, a coleta continua funcionando normalmente.
MAPVIEW_OK = False
MAPVIEW_IMPORT_ERROR = ""
try:
    from kivy_garden.mapview import MapView, MapMarker, MapSource
    # Identifica o aplicativo nas requisições de tiles, em vez do User-Agent
    # genérico da biblioteca MapView (exigência da política do servidor OSM).
    try:
        from kivy_garden.mapview import downloader as _mapview_downloader
        _mapview_downloader.USER_AGENT = f"DetectorDeIrregularidades/{APP_VERSION}"
    except Exception:
        pass
    MAPVIEW_OK = True
except Exception as exc:
    MAPVIEW_IMPORT_ERROR = str(exc)




class AccelerometerScreen(BoxLayout):
    # Disponível antes de o Kivy aplicar as regras do arquivo KV.
    gravando = BooleanProperty(False)

    # Parâmetros experimentais de detecção: média móvel de 10 amostras
    # e energia de 5 amostras, sem normalização.
    JANELA_MEDIA = 10
    JANELA_ENERGIA = 5
    GPS_IDADE_MAX_MAPA_S = 5.0
    DISTANCIA_MINIMA_PONTO_M = 2.0
    GPS_PREFERENCIA_GPS_ACURACIA_M = 10.0
    MAX_PONTOS_MAPA = 800
    LOTE_MARCADORES_MAPA = 10
    INTERVALO_LOTE_MAPA_S = 0.08
    CODIGO_SELECAO_CSV = 2678

    CORES_NOTAS = {
        0: ("sem marcador", None),
        1: ("verde", "#2ECC71"),
        2: ("amarelo", "#F1C40F"),
        3: ("laranja", "#E67E22"),
        4: ("vermelho", "#E74C3C"),
        5: ("roxo", "#800080"),
    }

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.sensor_ativo = False
        self.gps_ativo = False
        self.gravando = False
        self.modo_coleta = "completa"
        self.arquivo = None
        self.writer = None
        self.caminho_temporario = None
        self.coleta_pendente_exportacao = False
        self.inicio_gravacao = 0.0
        self.total_amostras = 0
        # Os dados brutos são gravados continuamente em arquivo privado do app,
        # evitando manter milhares de linhas na memória RAM.
        self.dados_brutos = []  # mantido por compatibilidade; não acumula amostras
        self.nome_csv_atual = None
        self.arquivo_coleta = None
        self.writer_coleta = None
        self.linhas_desde_flush = 0
        self.ultimo_flush = 0.0
        self.proxima_atualizacao_ui = 0.0
        # Controle temporal da aquisição bruta.
        self.ultimo_tempo_amostra = None

        # Processamento em tempo real (parâmetros experimentais 10/5):
        # média móvel da magnitude com 10 amostras e energia da sequência
        # corrigida em janela móvel de 5 amostras, sem normalização.
        self.janela_magnitude = deque(maxlen=self.JANELA_MEDIA)
        self.janela_corrigida = deque(maxlen=self.JANELA_ENERGIA)
        self.ultima_media_movel = None
        self.ultima_magnitude_corrigida = None
        self.ultima_energia = None
        self.ultima_nota = None
        self.ultima_cor = ""

        # O CSV guarda todas as amostras; a lista do mapa mantém apenas uma
        # quantidade limitada de pontos para evitar crescimento excessivo de RAM.
        self.pontos_mapa = []
        self._map_popup = None
        self._map_view = None
        # ModalView/Popup do Kivy 2.3.1 não expõe "is_open"; controlamos
        # explicitamente o estado usando os eventos open/dismiss do próprio popup.
        self._map_is_open = False
        self._map_markers = []
        # O popup/mapa e os marcadores permanecem em memória ao fechar a janela.
        # Assim, reabrir o mesmo conjunto não exige reconstruir os widgets.
        self._map_dataset_key = None
        self._map_points_source = None
        self._map_build_queue = []
        self._map_build_index = 0
        self._map_build_event = None
        self._map_generation = 0
        self._map_summary_label = None
        self._map_attribution_label = None
        self._map_scale_label = None
        self._map_scale_bar = None
        self._map_scale_event = None
        self._map_current_title = "Mapa de irregularidade do pavimento"
        self._pontos_csv_importado = []
        self._csv_picker_activity = None
        self._csv_picker_popup = None
        self._ultimo_gps_processado_mapa = None
        self._ultima_coord_mapa = None
        self._gps_corrector = LocalTrajectoryCorrector() if LocalTrajectoryCorrector else None
        self._gps_ajustes_por_timestamp = {}

        # Metadados definidos pelo pesquisador antes de cada passagem.
        self.metadados_coleta = {
            "qualidade_estrada": "média",
            "velocidade_planejada_kmh": "40",
            "geometria_trecho": "plano e reto",
            "numero_passagem": "1",
            "id_trecho": "",
            "id_veiculo": "",
            "posicao_celular": "suporte fixo",
            "orientacao_celular": "vertical",
        }
        self._metadata_inputs = {}
        self._metadata_popup = None
        self.metadados_sessao = dict(self.metadados_coleta)

        self.gps_lat = None
        self.gps_lon = None
        self.gps_alt = None
        self.gps_speed = None
        self.gps_accuracy = None
        self.gps_timestamp = None  # Horário Unix para exibição e CSV
        self.gps_fix_monotonic = None  # Instante da fixação convertido para time.monotonic()
        self.gps_source = "nenhuma"
        self.gps_provider = "desconhecido"
        self.gps_speed_source = "nenhuma"

        self.last_speed_lat = None
        self.last_speed_lon = None
        self.last_speed_time = None
        self.last_location_time = None
        self.last_gps_error = ""
        self._location_manager = None
        self._gps_listener = None
        self._gps_listener_registered = False
        self._gps_listener_providers = set()
        self._gps_starting = False
        self._gps_shutting_down = False
        self._gps_callback_generation = 0
        self._last_elapsed_ns_by_provider = {}
        self.last_csv_uri = None
        self._gps_poll_event = None
        self._last_android_location_ms = None  # compatibilidade com versões anteriores
        self._last_location_ms_by_provider = {}
        self._locations_by_provider = {}
        self._selected_location_key = None

        Clock.schedule_once(lambda dt: self.iniciar_sensores(), 0.2)
        Clock.schedule_once(lambda dt: self.iniciar_gps(), 0.5)
        Clock.schedule_once(lambda dt: self._atualizar_botoes_coleta(), 0.3)

    def limpar_dados_memoria(self):
        if self.gravando:
            self.ids.lbl_registro.text = "Pare a coleta antes de limpar os dados."
            return
        self.dados_brutos = []
        self.total_amostras = 0
        self.caminho_temporario = None
        self.ids.lbl_registro.text = "Referências da coleta atual limpas."
        self.ids.lbl_caminho.text = ""

    def salvar_csvs_sob_demanda(self):
        """Exporta somente o CSV bruto da coleta atual."""
        if self.gravando:
            self.ids.lbl_registro.text = "Pare a coleta antes de salvar o CSV."
            return
        if not self.caminho_temporario or not os.path.isfile(self.caminho_temporario):
            self.ids.lbl_registro.text = "Não há dados para salvar. Faça uma coleta primeiro."
            return
        try:
            destino = self._salvar_arquivo_na_pasta_downloads(self.caminho_temporario)
            if destino:
                self.coleta_pendente_exportacao = False
                self.ids.lbl_caminho.text = "CSV salvo em Downloads/RegistroGPS/"
                self.ids.lbl_registro.text = "Coleta salva. Você já pode iniciar outra coleta."
                self._atualizar_botoes_coleta()
            else:
                self.ids.lbl_caminho.text = "O CSV continua no armazenamento privado do app."
                self.ids.lbl_registro.text = "Não foi possível copiar o CSV. Tente novamente."
        except Exception as exc:
            self.ids.lbl_registro.text = f"Erro ao salvar CSV: {exc}"

    def _atualizar_botoes_coleta(self):
        """Mostra apenas as ações compatíveis com o estado atual da coleta."""
        try:
            pendente = bool(getattr(self, "coleta_pendente_exportacao", False))
            self.ids.btn_gravar.text = "FINALIZAR COLETA" if self.gravando else "INICIAR COLETA"
            self.ids.btn_salvar.disabled = self.gravando or not pendente
            self.ids.btn_descartar.disabled = self.gravando or not pendente
            self.ids.btn_salvar.opacity = 1 if (not self.gravando and pendente) else 0.42
            self.ids.btn_descartar.opacity = 1 if (not self.gravando and pendente) else 0.42
            self.ids.btn_gravar.disabled = not self.sensor_ativo
        except Exception:
            pass

    def confirmar_descarte_coleta(self):
        """Pede confirmação antes de apagar o CSV temporário da coleta atual."""
        if self.gravando:
            self.ids.lbl_registro.text = "Finalize a coleta antes de descartá-la."
            return
        if not getattr(self, "coleta_pendente_exportacao", False):
            self.ids.lbl_registro.text = "Não há coleta pendente para descartar."
            return
        # A mensagem usa largura limitada e quebra automática de linha para
        # permanecer inteiramente visível em telas menores.
        altura_popup = min(dp(230), max(dp(190), Window.height * 0.42))
        altura_conteudo = altura_popup - dp(44)  # reserva a barra de título
        layout = BoxLayout(
            orientation="vertical",
            spacing=dp(10),
            padding=(dp(14), dp(12)),
            size_hint=(1, 1),
        )
        mensagem = Label(
            text="Esta coleta será apagada e não poderá ser recuperada.\nDeseja continuar?",
            font_size="14sp",
            halign="center",
            valign="middle",
            text_size=(None, None),
            size_hint_y=1,
        )
        mensagem.bind(
            size=lambda widget, size: setattr(
                widget, "text_size", (max(0, size[0] - dp(8)), size[1])
            )
        )
        layout.add_widget(mensagem)

        botoes = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(10))
        cancelar = Button(text="CANCELAR", font_size="13sp")
        descartar = Button(
            text="DESCARTAR",
            font_size="13sp",
            background_normal="",
            background_down="",
            background_color=(0.72, 0.20, 0.20, 1),
        )
        botoes.add_widget(cancelar)
        botoes.add_widget(descartar)
        layout.add_widget(botoes)
        popup = Popup(
            title="Descartar coleta?",
            content=layout,
            size_hint=(0.90, None),
            height=altura_popup,
            auto_dismiss=False,
        )
        cancelar.bind(on_release=lambda *_: popup.dismiss())
        descartar.bind(on_release=lambda *_: (popup.dismiss(), self.descartar_coleta()))
        popup.open()

    def descartar_coleta(self):
        """Apaga o arquivo temporário e reinicia o estado para uma nova coleta."""
        if self.gravando:
            self.ids.lbl_registro.text = "Finalize a coleta antes de descartá-la."
            return
        try:
            caminho = self.caminho_temporario
            if caminho and os.path.isfile(caminho):
                os.remove(caminho)
            self.caminho_temporario = None
            self.nome_csv_atual = None
            self.coleta_pendente_exportacao = False
            self.total_amostras = 0
            self.ultimo_tempo_amostra = None
            self._reiniciar_processamento()
            self._limpar_pontos_mapa()
            self.ids.lbl_energia.text = "Energia: aguardando coleta"
            self.ids.lbl_classificacao.text = "Nota: --"
            self.ids.lbl_registro.text = "Coleta descartada. Você já pode iniciar uma nova."
            self.ids.lbl_caminho.text = ""
            self._atualizar_botoes_coleta()
        except Exception as exc:
            self.ids.lbl_registro.text = f"Não foi possível descartar a coleta: {exc}"

    # ---------- METADADOS DA COLETA ----------
    def abrir_configuracao_coleta(self):
        """Abre um formulário compacto para identificar a passagem antes de gravar."""
        if self.gravando:
            self.ids.lbl_registro.text = "Pare a coleta antes de alterar os metadados da passagem."
            return
        layout = BoxLayout(orientation="vertical", spacing=8, padding=10)
        layout.add_widget(Label(
            text="Identifique a estrada e as condições desta passagem",
            size_hint_y=None, height=38, halign="center", valign="middle"
        ))
        grid = GridLayout(cols=2, spacing=6, size_hint_y=None, row_default_height=42, row_force_default=True)
        campos = [
            ("Qualidade avaliada", "qualidade_estrada", ["boa", "média", "ruim"]),
            ("Velocidade planejada", "velocidade_planejada_kmh", ["30", "40", "45", "60", "variável/outro"]),
            ("Tipo do trecho", "geometria_trecho", ["plano e reto", "subida", "descida", "curva", "misto"]),
            ("Número da passagem", "numero_passagem", ["1", "2", "3", "4", "5", "outra"]),
            ("Posição do celular", "posicao_celular", ["suporte fixo", "painel", "console", "assento", "outra"]),
            ("Orientação do celular", "orientacao_celular", ["vertical", "horizontal", "inclinada", "outra"]),
        ]
        self._metadata_inputs = {}
        for rotulo, chave, opcoes in campos:
            grid.add_widget(Label(text=rotulo, halign="left", valign="middle"))
            valor = self.metadados_coleta.get(chave, opcoes[0])
            widget = Spinner(text=valor if valor in opcoes else opcoes[0], values=opcoes, size_hint_y=None, height=40)
            self._metadata_inputs[chave] = widget
            grid.add_widget(widget)
        grid.row_default_height = 42
        grid.height = len(campos) * 42
        layout.add_widget(grid)
        for rotulo, chave, dica in [
            ("ID/nome do trecho (opcional)", "id_trecho", "Ex.: Rua A - trecho 1"),
            ("ID do veículo (opcional)", "id_veiculo", "Ex.: carro 1"),
        ]:
            layout.add_widget(Label(text=rotulo, size_hint_y=None, height=20, halign="left"))
            campo = TextInput(text=self.metadados_coleta.get(chave, ""), hint_text=dica, multiline=False, size_hint_y=None, height=38)
            self._metadata_inputs[chave] = campo
            layout.add_widget(campo)
        botoes = BoxLayout(size_hint_y=None, height=44, spacing=8)
        cancelar = Button(text="Cancelar")
        salvar = Button(text="Salvar configuração")
        botoes.add_widget(cancelar); botoes.add_widget(salvar)
        layout.add_widget(botoes)
        popup = Popup(title="Configuração da coleta", content=layout, size_hint=(0.94, 0.92), auto_dismiss=False)
        cancelar.bind(on_release=lambda *_: popup.dismiss())
        salvar.bind(on_release=lambda *_: self.salvar_configuracao_coleta(popup))
        self._metadata_popup = popup
        popup.open()

    def salvar_configuracao_coleta(self, popup=None):
        for chave, widget in self._metadata_inputs.items():
            self.metadados_coleta[chave] = widget.text.strip()
        if popup:
            popup.dismiss()
        try:
            self.ids.lbl_metadados.text = (
                f"Trecho: {self.metadados_coleta['id_trecho'] or 'não informado'} | "
                f"Qualidade: {self.metadados_coleta['qualidade_estrada']} | "
                f"Velocidade planejada: {self.metadados_coleta['velocidade_planejada_kmh']} km/h"
            )
        except Exception:
            pass

    # ---------- ACELERÔMETRO ----------
    def iniciar_sensores(self):
        if not PLYER_ACEL_OK:
            self.ids.lbl_origem.text = "Acelerômetro indisponível"
            self.ids.lbl_dados.text = "Não foi possível carregar o acelerômetro."
            self._atualizar_botoes_coleta()
            return
        try:
            accelerometer.enable()
            self.sensor_ativo = True
            self.ids.lbl_origem.text = "Sistema pronto para coleta"
            self._atualizar_botoes_coleta()
            Clock.schedule_interval(self.get_acceleration, 0.05)
        except Exception as e:
            self.ids.lbl_origem.text = "Erro no acelerômetro"
            self.ids.lbl_dados.text = f"Erro: {e}"
            self._atualizar_botoes_coleta()

    # ---------- GPS / PERMISSÕES ----------
    def iniciar_gps(self):
        if platform != "android":
            self.ids.lbl_gps.text = "GPS: disponível somente no Android"
            return
        try:
            from android.permissions import request_permissions, Permission, check_permission
            fine = check_permission(Permission.ACCESS_FINE_LOCATION)
            coarse = check_permission(Permission.ACCESS_COARSE_LOCATION)
            if not (fine or coarse):
                self.ids.lbl_gps.text = "GPS: solicitando permissão..."
                request_permissions(
                    [Permission.ACCESS_FINE_LOCATION, Permission.ACCESS_COARSE_LOCATION],
                    self._gps_permission_callback,
                )
                return
            self._iniciar_gps_apos_permissao()
        except Exception as e:
            self.ids.lbl_gps.text = f"GPS: erro na permissão ({e})"
            Clock.schedule_once(lambda dt: self._iniciar_gps_apos_permissao(), 0.5)

    def _gps_permission_callback(self, permissions, grants):
        try:
            aceitou = any(bool(g) for g in grants)
        except Exception:
            aceitou = True
        if aceitou:
            self.ids.lbl_gps.text = "GPS: permissão aceita, iniciando..."
            Clock.schedule_once(lambda dt: self._iniciar_gps_apos_permissao(), 0.3)
        else:
            self.ids.lbl_gps.text = "GPS: permissão de localização negada"

    def _localizacao_ativa(self):
        try:
            from jnius import autoclass
            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            Context = autoclass("android.content.Context")
            LocationManager = autoclass("android.location.LocationManager")
            activity = PythonActivity.mActivity
            manager = activity.getSystemService(Context.LOCATION_SERVICE)
            return bool(
                manager.isProviderEnabled(LocationManager.GPS_PROVIDER)
                or manager.isProviderEnabled(LocationManager.NETWORK_PROVIDER)
            )
        except Exception:
            return True

    def _abrir_configuracoes_localizacao(self):
        try:
            from jnius import autoclass
            Intent = autoclass("android.content.Intent")
            Settings = autoclass("android.provider.Settings")
            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            intent = Intent(Settings.ACTION_LOCATION_SOURCE_SETTINGS)
            PythonActivity.mActivity.startActivity(intent)
            self.ids.lbl_gps.text = "GPS: ative a localização nas configurações e volte ao app."
        except Exception as e:
            self.ids.lbl_gps.text = f"GPS: erro ao abrir configurações ({e})"

    def _gps_callback_aceito(self, generation):
        return (
            not self._gps_shutting_down
            and generation == self._gps_callback_generation
        )

    def _parar_gps(self, final=False):
        """Desregistra o listener antigo antes de qualquer reinicialização."""
        self._gps_callback_generation += 1
        self._gps_shutting_down = bool(final)
        self.gps_ativo = False

        if self._gps_poll_event is not None:
            try:
                self._gps_poll_event.cancel()
            except Exception:
                pass
            self._gps_poll_event = None

        manager = self._location_manager
        listener = self._gps_listener
        # Limpa o estado antes de chamar a API Java, evitando reentrada duplicada.
        self._gps_listener_registered = False
        self._gps_listener_providers = set()
        if manager is not None and listener is not None:
            try:
                manager.removeUpdates(listener)
            except Exception as exc:
                self.last_gps_error = f"Não foi possível remover o listener GPS: {exc}"

        # Mantém a referência Python ao listener até o processo terminar.
        # Isso evita liberar o proxy enquanto o Android ainda pode estar
        # concluindo um callback que já estava enfileirado.

    def _gps_provedor_habilitado(self, provider, generation):
        if not self._gps_callback_aceito(generation):
            return
        if self._location_manager is None or self._gps_listener is None:
            self._iniciar_gps_apos_permissao()
            return
        try:
            from jnius import autoclass
            Looper = autoclass("android.os.Looper")
            provider = str(provider).lower()
            if provider not in self._gps_listener_providers:
                self._location_manager.requestLocationUpdates(
                    provider, 1000, 0.0, self._gps_listener, Looper.getMainLooper()
                )
                self._gps_listener_providers.add(provider)
            self._gps_listener_registered = bool(self._gps_listener_providers)
            self.gps_ativo = self._gps_listener_registered
            if self.gps_ativo and self._gps_poll_event is None:
                self._gps_poll_event = Clock.schedule_interval(
                    self._atualizar_gps_periodicamente, 1.0
                )
        except Exception as exc:
            self.last_gps_error = f"Erro ao reativar provedor GPS: {exc}"

    def _gps_provedor_desabilitado(self, provider, generation):
        if not self._gps_callback_aceito(generation):
            return
        provider = str(provider).lower()
        self._gps_listener_providers.discard(provider)
        self._gps_listener_registered = bool(self._gps_listener_providers)
        self.gps_ativo = self._gps_listener_registered
        if not self.gps_ativo and self._gps_poll_event is not None:
            try:
                self._gps_poll_event.cancel()
            except Exception:
                pass
            self._gps_poll_event = None
        if not self.gps_ativo:
            self._atualizar_status_gps_desligado()

    def _iniciar_gps_apos_permissao(self):
        if platform != "android" or self._gps_shutting_down or self._gps_starting:
            return
        if self.gps_ativo and self._gps_listener_registered and self._location_manager is not None:
            return

        self._gps_starting = True
        try:
            if not self._localizacao_ativa():
                self._parar_gps(final=False)
                self.ids.lbl_gps.text = "GPS: localização do celular está desligada."
                Clock.schedule_once(lambda dt: self._abrir_configuracoes_localizacao(), 0.4)
                return

            from jnius import autoclass, PythonJavaClass, java_method
            LocationManager = autoclass("android.location.LocationManager")
            Context = autoclass("android.content.Context")
            Looper = autoclass("android.os.Looper")
            activity = autoclass("org.kivy.android.PythonActivity").mActivity
            manager = activity.getSystemService(Context.LOCATION_SERVICE)

            # Caso exista uma inscrição anterior, ela é removida usando a
            # referência anterior antes de registrar novamente.
            if self._gps_listener is not None and self._location_manager is not None:
                self._parar_gps(final=False)

            if self._gps_listener is None:
                class LocationListener(PythonJavaClass):
                    __javainterfaces__ = ["android/location/LocationListener"]

                    def __init__(self, owner):
                        super().__init__()
                        self.owner = owner
                        self.generation = owner._gps_callback_generation

                    def _agendar_localizacao(self, location):
                        owner = self.owner
                        if owner._gps_shutting_down:
                            return
                        try:
                            dados = owner._extrair_dados_localizacao(location)
                            if dados is None:
                                return
                            generation = self.generation
                            Clock.schedule_once(
                                lambda dt, item=dados, gen=generation: (
                                    owner._receber_localizacao_android(item)
                                    if owner._gps_callback_aceito(gen) else None
                                ),
                                0,
                            )
                        except Exception as exc:
                            owner.last_gps_error = f"Erro no callback GPS: {exc}"

                    @java_method("(Landroid/location/Location;)V")
                    def onLocationChanged(self, location):
                        self._agendar_localizacao(location)

                    @java_method("(Ljava/util/List;)V", name="onLocationChanged")
                    def onLocationChangedBatch(self, locations):
                        try:
                            if locations is None:
                                return
                            for index in range(int(locations.size())):
                                location = locations.get(index)
                                if location is not None:
                                    self._agendar_localizacao(location)
                        except Exception as exc:
                            self.owner.last_gps_error = f"Erro no lote de localizações: {exc}"

                    @java_method("(Ljava/lang/String;)V")
                    def onProviderEnabled(self, provider):
                        generation = self.generation
                        Clock.schedule_once(
                            lambda dt, p=str(provider), gen=generation:
                                self.owner._gps_provedor_habilitado(p, gen),
                            0,
                        )

                    @java_method("(Ljava/lang/String;)V")
                    def onProviderDisabled(self, provider):
                        generation = self.generation
                        Clock.schedule_once(
                            lambda dt, p=str(provider), gen=generation:
                                self.owner._gps_provedor_desabilitado(p, gen),
                            0,
                        )

                    @java_method("(Ljava/lang/String;ILandroid/os/Bundle;)V")
                    def onStatusChanged(self, provider, status, extras):
                        pass

                self._gps_listener = LocationListener(self)

            self._location_manager = manager
            self._gps_callback_generation += 1
            self._gps_listener.generation = self._gps_callback_generation
            self._gps_shutting_down = False

            providers = []
            for provider in (LocationManager.GPS_PROVIDER, LocationManager.NETWORK_PROVIDER):
                try:
                    if manager.isProviderEnabled(provider):
                        manager.requestLocationUpdates(
                            provider, 1000, 0.0, self._gps_listener, Looper.getMainLooper()
                        )
                        providers.append(str(provider).lower())
                except Exception as exc:
                    self.last_gps_error = f"Falha ao registrar {provider}: {exc}"

            self._gps_listener_providers = set(providers)
            self._gps_listener_registered = bool(providers)
            self.gps_ativo = bool(providers)

            # Últimas posições conhecidas são convertidas para dados primitivos
            # antes de entrar no fluxo normal, sem manter proxies Java no estado.
            for provider in (LocationManager.GPS_PROVIDER, LocationManager.NETWORK_PROVIDER):
                try:
                    loc = manager.getLastKnownLocation(provider)
                    if loc is not None:
                        dados = self._extrair_dados_localizacao(loc)
                        if dados is not None:
                            self._receber_localizacao_android(dados)
                except Exception:
                    pass

            if providers:
                self.ids.lbl_gps.text = "GPS: aguardando posição..."
                if self._gps_poll_event is not None:
                    try:
                        self._gps_poll_event.cancel()
                    except Exception:
                        pass
                self._gps_poll_event = Clock.schedule_interval(
                    self._atualizar_gps_periodicamente, 1.0
                )
            else:
                self.ids.lbl_gps.text = "GPS: nenhum provedor disponível."

        except Exception as exc:
            self.gps_ativo = False
            self.ids.lbl_gps.text = f"GPS: erro ao iniciar ({exc})"
        finally:
            self._gps_starting = False

    def _extrair_dados_localizacao(self, location):
        """Extrai valores simples do objeto Java; não o retém entre callbacks."""
        try:
            provider = str(location.getProvider() or "desconhecido").lower()
        except Exception:
            provider = "desconhecido"
        if provider not in ("gps", "network"):
            provider = "gps" if provider in ("fused", "passive") else provider

        try:
            location_ms = int(location.getTime())
        except Exception:
            location_ms = 0
        try:
            timestamp = location_ms / 1000.0 if location_ms > 0 else time.time()
            lat = float(location.getLatitude())
            lon = float(location.getLongitude())
            if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
                return None
            alt = float(location.getAltitude()) if location.hasAltitude() else None
            accuracy = float(location.getAccuracy()) if location.hasAccuracy() else None
            speed = max(0.0, float(location.getSpeed())) if location.hasSpeed() else None
        except Exception:
            return None

        elapsed_fix_ns = 0
        elapsed_now_ns = 0
        try:
            elapsed_fix_ns = int(location.getElapsedRealtimeNanos())
            from jnius import autoclass
            elapsed_now_ns = int(autoclass("android.os.SystemClock").elapsedRealtimeNanos())
        except Exception:
            pass

        age_s = None
        if elapsed_fix_ns > 0 and elapsed_now_ns >= elapsed_fix_ns:
            age_s = (elapsed_now_ns - elapsed_fix_ns) / 1_000_000_000.0
        elif timestamp > 0:
            # Fallback para aparelhos/implementações sem relógio monotônico da Location.
            idade_epoch = time.time() - timestamp
            if 0.0 <= idade_epoch <= 86400.0:
                age_s = idade_epoch

        recebido_monotonic = time.monotonic() - age_s if age_s is not None else time.monotonic()
        return {
            "provider": provider,
            "lat": lat,
            "lon": lon,
            "alt": alt,
            "accuracy": accuracy,
            "speed": speed,
            "timestamp": timestamp,
            "location_ms": location_ms,
            "elapsed_realtime_ns": elapsed_fix_ns,
            "fix_monotonic": recebido_monotonic,
        }

    def _atualizar_gps_periodicamente(self, dt):
        """Busca continuamente a posição mais recente do Android.

        O LocationListener continua sendo a fonte principal. Esta consulta
        periódica é uma segunda camada para aparelhos em que o callback nativo
        fica sem novas chamadas depois da primeira localização.
        """
        if platform != "android" or not self.gps_ativo:
            return

        manager = self._location_manager
        if manager is None:
            return

        try:
            from jnius import autoclass
            LocationManager = autoclass("android.location.LocationManager")

            encontrou = False
            for provider in (
                LocationManager.GPS_PROVIDER,
                LocationManager.NETWORK_PROVIDER,
            ):
                try:
                    if not manager.isProviderEnabled(provider):
                        continue
                    location = manager.getLastKnownLocation(provider)
                    if location is not None:
                        dados = self._extrair_dados_localizacao(location)
                        if dados is not None:
                            self._receber_localizacao_android(dados)
                            encontrou = True
                except Exception:
                    continue

            if not encontrou:
                self._selecionar_localizacao_cache()
            self._atualizar_status_gps()

        except Exception as e:
            self.last_gps_error = str(e)

    def _atualizar_status_gps_desligado(self):
        try:
            self.ids.lbl_gps.text = "GPS: localização do celular está desligada."
        except Exception:
            pass

    def verificar_gps_ao_voltar(self):
        if platform != "android":
            return
        try:
            from android.permissions import check_permission, Permission
            fine = check_permission(Permission.ACCESS_FINE_LOCATION)
            coarse = check_permission(Permission.ACCESS_COARSE_LOCATION)
            if fine or coarse:
                if self._localizacao_ativa():
                    if not (self.gps_ativo and self._gps_listener_registered):
                        self._iniciar_gps_apos_permissao()
                else:
                    self._parar_gps(final=False)
                    self._atualizar_status_gps_desligado()
                    Clock.schedule_once(lambda dt: self._abrir_configuracoes_localizacao(), 0.2)
        except Exception:
            pass

    def _receber_localizacao_android(self, location):
        """Recebe apenas dados primitivos e seleciona a fixação mais confiável."""
        try:
            if not isinstance(location, dict):
                location = self._extrair_dados_localizacao(location)
                if location is None:
                    return
            provider = str(location.get("provider") or "desconhecido").lower()
            location_ms = int(location.get("location_ms") or 0)
            elapsed_ns = int(location.get("elapsed_realtime_ns") or 0)

            previous_elapsed = self._last_elapsed_ns_by_provider.get(provider, 0)
            previous_ms = self._last_location_ms_by_provider.get(provider, 0)
            if elapsed_ns > 0 and previous_elapsed > 0 and elapsed_ns <= previous_elapsed:
                self._selecionar_localizacao_cache()
                return
            if not elapsed_ns and location_ms > 0 and location_ms <= previous_ms:
                self._selecionar_localizacao_cache()
                return

            candidate = dict(location)
            self._locations_by_provider[provider] = candidate
            if elapsed_ns > 0:
                self._last_elapsed_ns_by_provider[provider] = elapsed_ns
            if location_ms > 0:
                self._last_location_ms_by_provider[provider] = location_ms
                self._last_android_location_ms = max(
                    self._last_android_location_ms or 0, location_ms
                )
            self._selecionar_localizacao_cache()
        except Exception as exc:
            self.last_gps_error = str(exc)

    def _idade_fixacao_monotonic(self, candidate):
        try:
            fix_monotonic = float(candidate["fix_monotonic"])
            idade = time.monotonic() - fix_monotonic
            return idade if idade >= 0.0 else None
        except (KeyError, TypeError, ValueError):
            return None

    def _selecionar_localizacao_cache(self):
        """Prefere GPS preciso; usa a rede como alternativa quando necessário."""
        candidates = []
        for provider, candidate in list(self._locations_by_provider.items()):
            if not candidate:
                continue
            age = self._idade_fixacao_monotonic(candidate)
            if age is None or age > 15.0:
                continue
            accuracy = candidate.get("accuracy")
            accuracy_score = float(accuracy) if accuracy is not None else 100.0
            provider_penalty = 0.0 if provider == "gps" else (8.0 if provider == "network" else 12.0)
            score = accuracy_score + age * 8.0 + provider_penalty
            candidates.append((score, candidate))

        if not candidates:
            return

        gps_candidate = self._locations_by_provider.get("gps")
        gps_age = self._idade_fixacao_monotonic(gps_candidate) if gps_candidate else None
        if gps_candidate:
            gps_accuracy = gps_candidate.get("accuracy")
            if gps_age is not None and gps_age <= 2.5 and gps_accuracy is not None and float(gps_accuracy) <= self.GPS_PREFERENCIA_GPS_ACURACIA_M:
                escolhido = gps_candidate
            else:
                escolhido = min(candidates, key=lambda item: item[0])[1]
        else:
            escolhido = min(candidates, key=lambda item: item[0])[1]

        chave = (
            escolhido.get("provider"),
            int(escolhido.get("elapsed_realtime_ns") or escolhido.get("location_ms") or round(escolhido["timestamp"] * 1000)),
        )
        if chave == self._selected_location_key:
            return
        self._selected_location_key = chave

        lat = float(escolhido["lat"])
        lon = float(escolhido["lon"])
        now = time.monotonic()
        speed = escolhido.get("speed")
        self.gps_lat = lat
        self.gps_lon = lon
        self.gps_alt = escolhido.get("alt")
        self.gps_accuracy = escolhido.get("accuracy")
        self.gps_provider = str(escolhido.get("provider", "desconhecido"))
        self.gps_source = f"Android LocationManager ({self.gps_provider})"

        if speed is not None and self.gps_provider == "gps":
            self.gps_speed = max(0.0, float(speed))
            self.gps_speed_source = "sensor GPS"
        else:
            calculated = self._calcular_velocidade_coordenadas(
                lat, lon, now, self.gps_accuracy
            )
            if calculated is not None:
                self.gps_speed = calculated
                self.gps_speed_source = "calculada pelas coordenadas"

        self.last_speed_lat = lat
        self.last_speed_lon = lon
        self.last_speed_time = now
        self.last_location_time = now
        self.gps_timestamp = float(escolhido["timestamp"])
        self.gps_fix_monotonic = float(escolhido["fix_monotonic"])
        Clock.schedule_once(lambda dt: self._atualizar_status_gps(), 0)

    @staticmethod
    def _distancia_m(lat1, lon1, lat2, lon2):
        r = 6371000.0
        p1 = math.radians(lat1)
        p2 = math.radians(lat2)
        dp = math.radians(lat2 - lat1)
        dl = math.radians(lon2 - lon1)
        a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
        return 2 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1 - a)))

    def _calcular_velocidade_coordenadas(self, lat, lon, agora, accuracy=None):
        """Calcula velocidade quando o LocationManager não fornece a velocidade."""
        if (self.last_speed_lat is None or self.last_speed_lon is None
                or self.last_speed_time is None):
            return None

        dt = agora - self.last_speed_time
        if dt <= 0.2 or dt > 30.0:
            return None

        distancia = self._distancia_m(
            self.last_speed_lat, self.last_speed_lon, lat, lon
        )

        # Pequenas oscilações do GPS parado são tratadas como 0 km/h.
        if distancia <= 1.0:
            return 0.0

        return max(0.0, distancia / dt)

    def _atualizar_status_gps(self):
        try:
            if self.gps_lat is None or self.gps_lon is None:
                self.ids.lbl_gps.text = "GPS: aguardando localização..."
                return
            age = (time.monotonic() - self.gps_fix_monotonic) if self.gps_fix_monotonic is not None else None
            age_txt = f"{age:.1f}s" if age is not None and age >= 0 else "--"
            speed_kmh = self.gps_speed * 3.6 if self.gps_speed is not None else None
            speed_txt = f"{self.gps_speed:.2f} m/s | {speed_kmh:.2f} km/h" if speed_kmh is not None else "--"
            acc_txt = f"±{self.gps_accuracy:.1f} m" if self.gps_accuracy is not None else "--"
            self.ids.lbl_gps.text = (
                f"GPS: {self.gps_lat:.6f}, {self.gps_lon:.6f}\n"
                f"Velocidade: {speed_txt} | Precisão: {acc_txt} | idade: {age_txt}"
            )
            self.ids.lbl_gps_detalhes.text = (
                f"Fonte: {self.gps_source}\n"
                f"Latitude: {self.gps_lat:.8f}\n"
                f"Longitude: {self.gps_lon:.8f}\n"
                f"Altitude: {self.fmt(self.gps_alt)} m\n"
                f"Velocidade: {self.fmt(self.gps_speed)} m/s ({self.fmt(speed_kmh)} km/h)\n"
                f"Fonte da velocidade: {self.gps_speed_source}\n"
                f"Precisão: {self.fmt(self.gps_accuracy)} m\n"
                f"Timestamp: {self.fmt(self.gps_timestamp)}"
            )
        except Exception:
            pass

    @staticmethod
    def fmt(value):
        if value is None:
            return "--"
        try:
            return f"{float(value):.3f}"
        except Exception:
            return str(value)

    # ---------- PROCESSAMENTO EM TEMPO REAL ----------
    def _reiniciar_processamento(self):
        self.janela_magnitude.clear()
        self.janela_corrigida.clear()
        self.ultima_media_movel = None
        self.ultima_magnitude_corrigida = None
        self.ultima_energia = None
        self.ultima_nota = None
        self.ultima_cor = ""
        try:
            self.ids.lbl_energia.text = "Energia: aguardando janela inicial"
            self.ids.lbl_classificacao.text = "Nota: --"
        except Exception:
            pass

    @classmethod
    def classificar_energia(cls, energia):
        if energia is None or not math.isfinite(energia):
            return None
        if energia <= 5.0:
            return 0
        if energia <= 10.0:
            return 1
        if energia <= 15.0:
            return 2
        if energia <= 20.0:
            return 3
        if energia <= 25.0:
            return 4
        return 5

    def processar_magnitude(self, magnitude):
        """Retorna média, sinal corrigido, energia e nota da amostra atual."""
        self.janela_magnitude.append(float(magnitude))

        media = None
        corrigida = None
        energia = None
        nota = None
        cor = ""

        if len(self.janela_magnitude) == self.JANELA_MEDIA:
            media = sum(self.janela_magnitude) / self.JANELA_MEDIA
            corrigida = float(magnitude) - media
            self.janela_corrigida.append(corrigida)

            if len(self.janela_corrigida) == self.JANELA_ENERGIA:
                energia = sum(valor * valor for valor in self.janela_corrigida)
                nota = self.classificar_energia(energia)
                cor = self.CORES_NOTAS[nota][0]

        self.ultima_media_movel = media
        self.ultima_magnitude_corrigida = corrigida
        self.ultima_energia = energia
        self.ultima_nota = nota
        self.ultima_cor = cor
        return media, corrigida, energia, nota, cor

    def _atualizar_interface_classificacao(self, energia, nota, cor):
        if energia is None or nota is None:
            self.ids.lbl_energia.text = (
                f"Energia: aguardando janela ({len(self.janela_corrigida)}/"
                f"{self.JANELA_ENERGIA})"
            )
            self.ids.lbl_classificacao.text = "—"
            self.ids.lbl_classificacao.color = (0.88, 0.91, 0.95, 1)
            return

        self.ids.lbl_energia.text = f"Energia: {energia:.2f}"
        self.ids.lbl_classificacao.text = str(nota)
        hex_cor = self.CORES_NOTAS.get(nota, ("", None))[1]
        if hex_cor:
            self.ids.lbl_classificacao.color = tuple(
                int(hex_cor[i:i+2], 16) / 255.0 for i in (1, 3, 5)
            ) + (1,)
        else:
            self.ids.lbl_classificacao.color = (0.90, 0.94, 1, 1)


    # ---------- MAPA ----------
    def _limpar_pontos_mapa(self):
        self.pontos_mapa = []
        self._ultimo_gps_processado_mapa = None
        self._ultima_coord_mapa = None
        self._gps_ajustes_por_timestamp = {}
        self._cancelar_lote_marcadores()
        if self._gps_corrector is not None:
            self._gps_corrector.reset()
        if self._map_view is not None:
            for marker in list(self._map_markers):
                try:
                    self._map_view.remove_marker(marker)
                except Exception:
                    pass
        self._map_markers = []
        # Invalida o cache visual. O MapView pode continuar aberto, mas a
        # próxima solicitação de mapa selecionará e construirá o novo conjunto.
        self._map_dataset_key = None
        self._map_points_source = None
        self._map_build_queue = []
        self._map_build_index = 0
        self._atualizar_resumo_mapa()

    def _arquivo_marcador_nota(self, nota):
        """Único ícone compacto de cada nota, reutilizado no mapa e nos detalhes."""
        return os.path.join(os.path.dirname(__file__), f"marcador_mapa_nota_{int(nota)}.png")

    def _criar_marcador(self, latitude, longitude, nota, ponto=None):
        marker = MapMarker(
            lat=float(latitude),
            lon=float(longitude),
            source=self._arquivo_marcador_nota(nota),
            anchor_x=0.5,
            anchor_y=0.5,
        )
        if ponto is not None:
            # MapMarker possui ButtonBehavior; o toque abre apenas uma janela
            # informativa e não interfere no processamento ou na gravação.
            marker.bind(on_release=lambda *_args, dados=ponto: self._abrir_detalhes_ponto(dados))
        self._map_view.add_marker(marker)
        self._map_markers.append(marker)

    @staticmethod
    def _formatar_horario_ponto(timestamp):
        try:
            return datetime.fromtimestamp(float(timestamp)).strftime("%d/%m/%Y %H:%M:%S")
        except (TypeError, ValueError, OSError, OverflowError):
            return "Não disponível"

    @staticmethod
    def _formatar_numero_ponto(valor, casas=2, sufixo=""):
        try:
            numero = float(valor)
            if not math.isfinite(numero):
                return "Não disponível"
            return f"{numero:.{casas}f}{sufixo}"
        except (TypeError, ValueError):
            return "Não disponível"

    @staticmethod
    def _descricao_confianca_ponto(confianca):
        descricoes = {
            "alta": "Alta",
            "estimada": "Estimativa",
            "baixa": "Baixa",
            "nao_avaliada": "Não avaliada",
        }
        chave = str(confianca or "nao_avaliada").strip().lower()
        return descricoes.get(chave, str(confianca or "Não avaliada"))

    @staticmethod
    def _descricao_metodo_ajuste_ponto(metodo):
        descricoes = {
            "gps_original_ancora_confiavel": "GPS original — âncora",
            "interpolacao_entre_fixes_confiaveis": "Interpolação temporal",
            "gps_original_sem_ancora_anterior": "GPS original — sem âncora anterior",
            "gps_original_intervalo_incompativel": "GPS original — intervalo incompatível",
            "gps_original_sem_ancora_proxima": "GPS original — sem âncora próxima",
            "gps_original_sem_ancora_final": "GPS original — sem âncora final",
            "gps_original_fora_de_ordem": "GPS original — fora de ordem",
            "gps_original_sem_corretor": "GPS original — sem correção",
        }
        chave = str(metodo or "").strip()
        return descricoes.get(chave, chave.replace("_", " ").capitalize() or "Não informado")

    def _abrir_detalhes_ponto(self, ponto):
        """Exibe metadados do ponto selecionado; não altera os dados da coleta."""
        try:
            nota = int(ponto.get("nota", 0))
            nome_cor = self.CORES_NOTAS.get(nota, ("", None))[1]
            cor_nota = (0.95, 0.95, 0.95, 1)
            if nome_cor:
                cor_nota = tuple(int(nome_cor[i:i + 2], 16) / 255.0 for i in (1, 3, 5)) + (1,)

            velocidade = ponto.get("velocidade_m_s")
            if velocidade is None:
                velocidade_txt = "Não disponível"
            else:
                try:
                    velocidade_kmh = max(0.0, float(velocidade)) * 3.6
                    velocidade_txt = f"{velocidade_kmh:.1f} km/h"
                except (TypeError, ValueError):
                    velocidade_txt = "Não disponível"

            precisao = ponto.get("precisao")
            precisao_txt = (
                f"±{self._formatar_numero_ponto(precisao, 1)} m"
                if precisao is not None else "Não informada"
            )
            energia_txt = self._formatar_numero_ponto(ponto.get("energia"), 2)
            horario_txt = self._formatar_horario_ponto(ponto.get("timestamp"))
            fontes_velocidade = {
                "sensor GPS": "Sensor GPS",
                "calculada pelas coordenadas": "Calculada por GPS",
                "nenhuma": "Não informada",
            }
            fonte_original = str(ponto.get("fonte_velocidade") or "Não informada")
            fonte_velocidade = fontes_velocidade.get(fonte_original, fonte_original)
            provedores = {"gps": "GPS", "network": "Rede"}
            provedor_original = str(ponto.get("provedor") or "Não informado").lower()
            provedor = provedores.get(provedor_original, provedor_original.upper())
            confianca_txt = self._descricao_confianca_ponto(ponto.get("confianca_ajuste"))
            metodo_txt = self._descricao_metodo_ajuste_ponto(ponto.get("metodo_ajuste"))
            coordenada_txt = f"{float(ponto['lat']):.6f}, {float(ponto['lon']):.6f}"

            conteudo = BoxLayout(
                orientation="vertical",
                padding=(dp(10), dp(8)),
                spacing=dp(4),
            )
            linha_indicador = BoxLayout(
                orientation="horizontal",
                size_hint_y=None,
                height=dp(24),
            )
            linha_indicador.add_widget(Widget())
            indicador_nota = Image(
                source=self._arquivo_marcador_nota(nota),
                size_hint=(None, None),
                size=(dp(18), dp(18)),
            )
            linha_indicador.add_widget(indicador_nota)
            linha_indicador.add_widget(Widget())
            conteudo.add_widget(linha_indicador)

            cabecalho = Label(
                text=f"NOTA {nota}",
                color=cor_nota,
                bold=True,
                font_size="18sp",
                size_hint_y=None,
                height=dp(27),
            )
            conteudo.add_widget(cabecalho)

            linhas = [
                ("Energia", energia_txt),
                ("Horário", horario_txt),
                ("Velocidade", velocidade_txt),
                ("Fonte da velocidade", fonte_velocidade),
                ("Precisão GPS", precisao_txt),
                ("Confiança da posição", confianca_txt),
                ("Provedor GPS", provedor),
                ("Coordenada no mapa", coordenada_txt),
                ("Ajuste da coordenada", metodo_txt),
            ]
            detalhes = GridLayout(
                cols=1,
                spacing=dp(2),
                size_hint_y=None,
                row_default_height=dp(29),
                row_force_default=True,
            )
            detalhes.height = dp(len(linhas) * 29 + (len(linhas) - 1) * 2)
            for rotulo, valor in linhas:
                linha = BoxLayout(orientation="horizontal", spacing=dp(6))
                label_rotulo = Label(
                    text=rotulo,
                    color=(0.62, 0.69, 0.78, 1),
                    font_size="10sp",
                    size_hint_x=0.40,
                    halign="left",
                    valign="middle",
                )
                label_rotulo.bind(size=lambda widget, size: setattr(widget, "text_size", size))
                label_valor = Label(
                    text=str(valor),
                    color=(0.93, 0.95, 0.98, 1),
                    font_size="10sp",
                    size_hint_x=0.60,
                    halign="right",
                    valign="middle",
                )
                label_valor.bind(size=lambda widget, size: setattr(widget, "text_size", size))
                linha.add_widget(label_rotulo)
                linha.add_widget(label_valor)
                detalhes.add_widget(linha)
            conteudo.add_widget(detalhes)

            fechar = Button(
                text="FECHAR",
                size_hint_y=None,
                height=dp(38),
                background_normal="",
                background_color=(0.16, 0.43, 0.63, 1),
            )
            conteudo.add_widget(fechar)
            # Altura próxima à soma dos elementos, evitando a grande área vazia
            # que existia na janela anterior.
            popup = Popup(
                title="Detalhes do ponto",
                content=conteudo,
                size_hint=(0.94, None),
                height=min(dp(445), Window.height * 0.88),
                auto_dismiss=True,
            )
            fechar.bind(on_release=lambda *_: popup.dismiss())
            popup.open()
        except Exception as exc:
            self.last_gps_error = f"Não foi possível abrir os detalhes do ponto: {exc}"

    def _adicionar_ponto_mapa_resolvido(self, ponto_resolvido):
        """Guarda a posição original e a posição usada para desenhar o marcador."""
        try:
            lat = float(ponto_resolvido["adjusted_lat"])
            lon = float(ponto_resolvido["adjusted_lon"])
            nota = int(ponto_resolvido.get("nota", 0))
            timestamp = float(ponto_resolvido["timestamp"])
            key = round(timestamp, 3)
            ajuste = {
                "lat": lat,
                "lon": lon,
                "metodo": ponto_resolvido.get("adjustment_method", "gps_original"),
                "confianca": ponto_resolvido.get("adjustment_confidence", "baixa"),
            }
            self._gps_ajustes_por_timestamp[key] = ajuste

            # A nota zero participa da trajetória como âncora, mas não cria marcador.
            if nota == 0:
                return

            if self._ultima_coord_mapa is not None:
                distancia = self._distancia_m(
                    self._ultima_coord_mapa[0], self._ultima_coord_mapa[1], lat, lon
                )
                if distancia < self.DISTANCIA_MINIMA_PONTO_M:
                    return

            ponto = {
                "lat": lat,
                "lon": lon,
                "lat_original": float(ponto_resolvido["lat"]),
                "lon_original": float(ponto_resolvido["lon"]),
                "nota": nota,
                "energia": ponto_resolvido.get("energia"),
                "velocidade_m_s": ponto_resolvido.get("velocidade_m_s"),
                "fonte_velocidade": ponto_resolvido.get("fonte_velocidade", "desconhecida"),
                "precisao": ponto_resolvido.get("accuracy"),
                "provedor": ponto_resolvido.get("provider", "desconhecido"),
                "timestamp": timestamp,
                "metodo_ajuste": ajuste["metodo"],
                "confianca_ajuste": ajuste["confianca"],
            }
            self.pontos_mapa.append(ponto)
            self._ultima_coord_mapa = (lat, lon)

            if len(self.pontos_mapa) > self.MAX_PONTOS_MAPA:
                removido = self.pontos_mapa.pop(0)
                if self._map_points_source is self.pontos_mapa and self._map_build_queue:
                    # A fila conserva a mesma ordem da lista de pontos. Ao
                    # descartar o mais antigo, ajusta também o índice e o
                    # marcador correspondente, sem deixar itens órfãos na fila.
                    if self._map_build_queue[0] is removido:
                        del self._map_build_queue[0]
                        if self._map_build_index > 0:
                            self._map_build_index -= 1
                            if self._map_markers and self._map_view is not None:
                                antigo = self._map_markers.pop(0)
                                try:
                                    self._map_view.remove_marker(antigo)
                                except Exception:
                                    pass

            if self._map_view is not None and self._map_points_source is self.pontos_mapa:
                # Com a janela do mapa fechada, apenas enfileira os novos pontos;
                # a renderização continua quando o usuário reabrir o mapa.
                mapa_aberto = bool(self._map_popup is not None and self._map_is_open)
                if (
                    self._map_build_event is not None
                    or not mapa_aberto
                    or self._map_build_index < len(self._map_build_queue)
                ):
                    self._map_build_queue.append(ponto)
                else:
                    try:
                        self._criar_marcador(lat, lon, nota, ponto=ponto)
                    except Exception as exc:
                        self.ids.lbl_registro.text = f"Ponto salvo; falha ao desenhar no mapa: {exc}"
                self._atualizar_resumo_mapa()
        except Exception as exc:
            self.last_gps_error = f"Erro ao corrigir ponto do mapa: {exc}"

    def _registrar_ponto_classificado(self, nota):
        """Processa cada fixação GPS uma vez, sem descartar baixa precisão."""
        if nota is None or self.gps_lat is None or self.gps_lon is None:
            return
        try:
            lat = float(self.gps_lat)
            lon = float(self.gps_lon)
            if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
                return
            gps_ts = self.gps_timestamp
            if gps_ts is None:
                return
            gps_age = (time.monotonic() - self.gps_fix_monotonic) if self.gps_fix_monotonic is not None else None
            if gps_age is None or gps_age < 0.0 or gps_age > self.GPS_IDADE_MAX_MAPA_S:
                return
            gps_key = round(float(gps_ts), 3)
            if gps_key == self._ultimo_gps_processado_mapa:
                return
            self._ultimo_gps_processado_mapa = gps_key

            fix = {
                "lat": lat,
                "lon": lon,
                "accuracy": self.gps_accuracy,
                "provider": self.gps_provider,
                "timestamp": float(gps_ts),
                "nota": int(nota),
                "energia": self.ultima_energia,
                "velocidade_m_s": self.gps_speed,
                "fonte_velocidade": self.gps_speed_source,
            }
            if self._gps_corrector is None:
                resultado = [{
                    **fix,
                    "adjusted_lat": lat,
                    "adjusted_lon": lon,
                    "adjustment_method": "gps_original_sem_corretor",
                    "adjustment_confidence": "nao_avaliada",
                }]
            else:
                resultado = self._gps_corrector.add_fix(fix)
            for ponto_resolvido in resultado:
                self._adicionar_ponto_mapa_resolvido(ponto_resolvido)
        except Exception as exc:
            self.last_gps_error = f"Erro ao registrar ponto: {exc}"

    def _finalizar_pontos_gps_pendentes(self):
        """Não deixa posições de baixa precisão pendentes ao finalizar a coleta."""
        try:
            if self._gps_corrector is not None:
                for ponto_resolvido in self._gps_corrector.finalize():
                    self._adicionar_ponto_mapa_resolvido(ponto_resolvido)
        except Exception as exc:
            self.last_gps_error = f"Erro ao finalizar correção GPS: {exc}"

    def _atualizar_csv_com_ajustes_gps(self):
        """Acrescenta ao CSV as coordenadas que foram usadas nos marcadores."""
        caminho = self.caminho_temporario
        if not caminho or not os.path.isfile(caminho):
            return
        temporario = caminho + ".ajuste.tmp"
        novas_colunas = [
            "gps_timestamp_fix_epoch_s",
            "gps_provedor",
            "gps_latitude_mapa",
            "gps_longitude_mapa",
            "gps_metodo_ajuste_mapa",
            "gps_confianca_ajuste_mapa",
        ]
        try:
            with open(caminho, "r", newline="", encoding="utf-8") as origem:
                leitor = csv.DictReader(origem)
                campos = list(leitor.fieldnames or [])
                for coluna in novas_colunas:
                    if coluna not in campos:
                        campos.append(coluna)
                with open(temporario, "w", newline="", encoding="utf-8") as destino:
                    escritor = csv.DictWriter(destino, fieldnames=campos)
                    escritor.writeheader()
                    for linha in leitor:
                        if "gps_timestamp_fix_epoch_s" in linha and linha.get("gps_timestamp_fix_epoch_s"):
                            try:
                                key = round(float(linha["gps_timestamp_fix_epoch_s"]), 3)
                            except (TypeError, ValueError):
                                key = None
                        else:
                            key = None
                        ajuste = self._gps_ajustes_por_timestamp.get(key) if key is not None else None
                        if ajuste:
                            linha["gps_latitude_mapa"] = f"{ajuste['lat']:.8f}"
                            linha["gps_longitude_mapa"] = f"{ajuste['lon']:.8f}"
                            linha["gps_metodo_ajuste_mapa"] = ajuste["metodo"]
                            linha["gps_confianca_ajuste_mapa"] = ajuste["confianca"]
                        else:
                            linha["gps_latitude_mapa"] = linha.get("gps_latitude", "")
                            linha["gps_longitude_mapa"] = linha.get("gps_longitude", "")
                            linha["gps_metodo_ajuste_mapa"] = "sem_correcao_aplicada"
                            linha["gps_confianca_ajuste_mapa"] = "nao_avaliada"
                        escritor.writerow(linha)
            os.replace(temporario, caminho)
        except Exception as exc:
            try:
                if os.path.exists(temporario):
                    os.remove(temporario)
            except Exception:
                pass
            self.last_gps_error = f"Não foi possível acrescentar ajustes ao CSV: {exc}"

    def _atualizar_resumo_mapa(self):
        pontos = self._map_points_source or []
        estimados = sum(
            1 for ponto in pontos
            if ponto.get("metodo_ajuste") == "interpolacao_entre_fixes_confiaveis"
        )
        if self._map_summary_label is not None:
            self._map_summary_label.text = f"Pontos: {len(pontos)} | Estimados: {estimados}"

    def _cancelar_lote_marcadores(self):
        self._map_generation += 1
        if self._map_build_event is not None:
            try:
                self._map_build_event.cancel()
            except Exception:
                pass
            self._map_build_event = None

    def _iniciar_lote_marcadores(self):
        if self._map_view is None or self._map_popup is None:
            return
        if not self._map_is_open:
            return
        if self._map_build_index >= len(self._map_build_queue):
            return
        if self._map_build_event is None:
            generation = self._map_generation
            self._map_build_event = Clock.schedule_interval(
                lambda dt, gen=generation: self._construir_lote_marcadores(dt, gen),
                self.INTERVALO_LOTE_MAPA_S,
            )

    def _construir_lote_marcadores(self, _dt, generation=None):
        """Adiciona poucos marcadores por quadro para evitar pico de renderização."""
        if (
            self._map_view is None
            or self._map_popup is None
            or not self._map_is_open
            or (generation is not None and generation != self._map_generation)
        ):
            self._cancelar_lote_marcadores()
            return False
        fim = min(
            self._map_build_index + self.LOTE_MARCADORES_MAPA,
            len(self._map_build_queue),
        )
        erros = 0
        while self._map_build_index < fim:
            ponto = self._map_build_queue[self._map_build_index]
            self._map_build_index += 1
            try:
                self._criar_marcador(
                    ponto["lat"], ponto["lon"], ponto["nota"], ponto=ponto
                )
            except Exception:
                erros += 1
        if erros:
            try:
                self.ids.lbl_registro.text = (
                    f"Mapa: {erros} marcador(es) não puderam ser desenhados neste lote."
                )
            except Exception:
                pass
        if self._map_build_index >= len(self._map_build_queue):
            self._map_build_event = None
            return False
        return True

    @staticmethod
    def _mercator_y_normalizado(latitude):
        """Converte latitude em coordenada Y normalizada da projeção Web Mercator."""
        latitude = max(-85.05112878, min(85.05112878, float(latitude)))
        phi = math.radians(latitude)
        return (1.0 - math.asinh(math.tan(phi)) / math.pi) / 2.0

    def _enquadrar_mapa_nos_pontos(self, pontos=None):
        """Centraliza e ajusta o zoom para enquadrar o conjunto de pontos."""
        mapa = self._map_view
        if mapa is None:
            return
        pontos = self._map_points_source if pontos is None else pontos
        coordenadas = []
        for ponto in (pontos or []):
            try:
                lat = float(ponto.get("lat"))
                lon = float(ponto.get("lon"))
                if math.isfinite(lat) and math.isfinite(lon) and -90 <= lat <= 90 and -180 <= lon <= 180:
                    coordenadas.append((lat, lon))
            except (TypeError, ValueError, AttributeError):
                continue

        if not coordenadas:
            if self.gps_lat is not None and self.gps_lon is not None:
                try:
                    mapa.center_on(float(self.gps_lat), float(self.gps_lon))
                    mapa.zoom = 17
                except Exception:
                    pass
            return

        latitudes = [item[0] for item in coordenadas]
        longitudes = [item[1] for item in coordenadas]
        centro_lat = (min(latitudes) + max(latitudes)) / 2.0
        centro_lon = (min(longitudes) + max(longitudes)) / 2.0

        zoom = 17
        if len(coordenadas) > 1 and mapa.width > dp(80) and mapa.height > dp(80):
            largura_normalizada = max((max(longitudes) - min(longitudes)) / 360.0, 1e-9)
            y_values = [self._mercator_y_normalizado(lat) for lat in latitudes]
            altura_normalizada = max(max(y_values) - min(y_values), 1e-9)

            largura_util = max(dp(80), mapa.width - dp(64))
            altura_util = max(dp(80), mapa.height - dp(96))
            zoom_x = math.log2(largura_util / (256.0 * largura_normalizada))
            zoom_y = math.log2(altura_util / (256.0 * altura_normalizada))
            # Um nível de zoom de folga evita que os pontos extremos encostem
            # nas bordas do mapa depois que os tiles forem carregados.
            zoom = int(math.floor(min(zoom_x, zoom_y)) - 1)
            zoom = max(3, min(18, zoom))

        try:
            mapa.center_on(centro_lat, centro_lon)
            mapa.zoom = zoom
            # Reaplica o centro após o primeiro ciclo de layout do MapView.
            Clock.schedule_once(
                lambda _dt, lat=centro_lat, lon=centro_lon: (
                    mapa.center_on(lat, lon) if self._map_view is mapa else None
                ),
                0.20,
            )
        except Exception:
            pass

    def _trocar_conjunto_mapa(self, pontos, chave, titulo):
        self._cancelar_lote_marcadores()
        if self._map_view is not None:
            for marker in list(self._map_markers):
                try:
                    self._map_view.remove_marker(marker)
                except Exception:
                    pass
        self._map_markers = []
        self._map_dataset_key = chave
        self._map_points_source = pontos
        self._map_build_queue = list(pontos)
        self._map_build_index = 0
        self._map_current_title = titulo
        if self._map_popup is not None:
            self._map_popup.title = titulo
        if self._map_view is not None:
            Clock.schedule_once(
                lambda _dt, dados=pontos: self._enquadrar_mapa_nos_pontos(dados),
                0.25,
            )
        self._atualizar_resumo_mapa()

    def fechar_mapa(self):
        """Fecha o mapa e retorna à tela principal sem descartar os marcadores."""
        popup = self._map_popup
        if popup is not None and self._map_is_open:
            try:
                popup.dismiss()
            except Exception:
                # Mantém o retorno seguro mesmo se a janela já tiver sido fechada.
                self._map_is_open = False
                self._cancelar_lote_marcadores()

    def _configurar_fundo_overlay_mapa(self, widget, cor):
        """Aplica um fundo discreto aos elementos sobrepostos ao mapa."""
        with widget.canvas.before:
            Color(*cor)
            fundo = RoundedRectangle(
                pos=widget.pos, size=widget.size, radius=[dp(7)]
            )
        widget.bind(
            pos=lambda instancia, valor: setattr(fundo, "pos", valor),
            size=lambda instancia, valor: setattr(fundo, "size", valor),
        )

    @staticmethod
    def _formatar_distancia_escala(distancia_m):
        if distancia_m >= 1000:
            return f"{distancia_m / 1000.0:.0f} km"
        return f"{distancia_m:.0f} m"

    def _atualizar_escala_mapa(self, *_args):
        """Atualiza a escala medindo coordenadas reais no MapView."""
        mapa = self._map_view
        etiqueta = self._map_scale_label
        barra = self._map_scale_bar
        if mapa is None or etiqueta is None or barra is None:
            return
        try:
            largura_maxima = max(dp(25), min(barra.width - dp(8), dp(112)))
            x0 = barra.x + dp(3)
            y = barra.y + barra.height * 0.5
            # Coordenadas de consulta são locais ao MapView. A escala fica no
            # canto inferior esquerdo, portanto medimos nessa mesma região.
            x_mapa = dp(16)
            y_mapa = dp(21)
            coord_inicio = mapa.get_latlon_at(x_mapa, y_mapa)
            coord_fim = mapa.get_latlon_at(x_mapa + largura_maxima, y_mapa)
            lat1, lon1 = float(coord_inicio.lat), float(coord_inicio.lon)
            lat2, lon2 = float(coord_fim.lat), float(coord_fim.lon)
            raio = 6371008.8
            phi1, phi2 = math.radians(lat1), math.radians(lat2)
            dphi = math.radians(lat2 - lat1)
            dlambda = math.radians(lon2 - lon1)
            a = (
                math.sin(dphi / 2.0) ** 2
                + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
            )
            distancia_janela = 2.0 * raio * math.asin(min(1.0, math.sqrt(a)))
            metros_por_dp = distancia_janela / largura_maxima
            if not math.isfinite(metros_por_dp) or metros_por_dp <= 0:
                return
            distancia_maxima = largura_maxima * metros_por_dp
            expoente = int(math.floor(math.log10(distancia_maxima)))
            candidatos = [
                fator * (10 ** e)
                for e in range(expoente - 1, expoente + 2)
                for fator in (1, 2, 5)
            ]
            distancia = max(
                (valor for valor in candidatos if valor <= distancia_maxima),
                default=10 ** max(-3, expoente - 1),
            )
            largura_linha = max(dp(5), distancia / metros_por_dp)
            largura_linha = min(largura_linha, largura_maxima)

            etiqueta.text = self._formatar_distancia_escala(distancia)
            barra.canvas.clear()
            x1 = x0 + largura_linha
            altura_traco = dp(5)
            with barra.canvas:
                Color(0.08, 0.12, 0.17, 1)
                Line(points=[x0, y, x1, y], width=dp(2))
                Line(points=[x0, y - altura_traco, x0, y + altura_traco], width=dp(1.5))
                Line(points=[x1, y - altura_traco, x1, y + altura_traco], width=dp(1.5))
        except Exception:
            # A falha na atualização da escala não deve impedir a navegação no mapa.
            return

    def _atualizar_escala_mapa_periodica(self, _dt):
        if not self._map_is_open:
            self._map_scale_event = None
            return False
        self._atualizar_escala_mapa()
        return True

    def _iniciar_atualizacao_escala_mapa(self):
        if self._map_scale_event is not None:
            self._map_scale_event.cancel()
        self._atualizar_escala_mapa()
        self._map_scale_event = Clock.schedule_interval(
            self._atualizar_escala_mapa_periodica, 0.35
        )

    def _parar_atualizacao_escala_mapa(self):
        if self._map_scale_event is not None:
            try:
                self._map_scale_event.cancel()
            except Exception:
                pass
            self._map_scale_event = None

    # ---------- MAPA PADRÃO (OPENSTREETMAP) ----------
    @staticmethod
    def _fonte_mapa_padrao():
        """Retorna exclusivamente a camada padrão do OpenStreetMap."""
        atribuicao = "© OpenStreetMap contributors"
        fonte = MapSource(
            url="https://tile.openstreetmap.org/{z}/{x}/{y}.png",
            cache_key="detector_osm_standard",
            min_zoom=0,
            max_zoom=19,
            tile_size=256,
            image_ext="png",
            attribution=atribuicao,
            subdomains="abc",
        )
        return fonte, atribuicao

    def abrir_mapa(self, pontos=None, titulo=None, chave=None):
        if not MAPVIEW_OK:
            mensagem = (
                "A biblioteca de mapa não foi carregada. Recompile o APK com as "
                "dependências kivy_garden.mapview, requests e openssl.\n\n"
                f"Detalhe: {MAPVIEW_IMPORT_ERROR[:220]}"
            )
            Popup(
                title="Mapa indisponível",
                content=Label(text=mensagem, halign="center", valign="middle"),
                size_hint=(0.9, 0.45),
            ).open()
            return

        if pontos is None:
            pontos = self.pontos_mapa
        if titulo is None:
            titulo = "Mapa da coleta atual"
        if chave is None:
            chave = "coleta_atual"

        # Mapa já criado: reaproveita MapView e os próprios objetos MapMarker.
        if self._map_popup is not None and self._map_view is not None:
            if chave != self._map_dataset_key or pontos is not self._map_points_source:
                self._trocar_conjunto_mapa(pontos, chave, titulo)
            self._map_is_open = True
            self._map_popup.open()
            self._iniciar_atualizacao_escala_mapa()
            Clock.schedule_once(
                lambda _dt, dados=pontos: self._enquadrar_mapa_nos_pontos(dados),
                0.25,
            )
            Clock.schedule_once(lambda dt: self._iniciar_lote_marcadores(), 0.25)
            return

        centro_lat = self.gps_lat if self.gps_lat is not None else 0.0
        centro_lon = self.gps_lon if self.gps_lon is not None else 0.0
        if pontos:
            centro_lat = pontos[len(pontos) // 2].get("lat", centro_lat)
            centro_lon = pontos[len(pontos) // 2].get("lon", centro_lon)

        layout = BoxLayout(orientation="vertical", spacing=dp(5), padding=dp(7))
        topo = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(6))

        voltar = Button(
            text="VOLTAR",
            size_hint_x=None,
            width=dp(105),
            font_size="10sp",
            bold=True,
            background_normal="",
            background_down="",
            background_color=(0.12, 0.39, 0.52, 1),
        )
        topo.add_widget(voltar)

        self._map_summary_label = Label(
            text=f"{len(pontos)} pontos no mapa",
            halign="left",
            valign="middle",
            font_size="11sp",
            color=(0.16, 0.22, 0.29, 1),
        )
        self._map_summary_label.bind(
            size=lambda w, size: setattr(w, "text_size", size)
        )
        topo.add_widget(self._map_summary_label)

        centralizar = Button(
            text="CENTRAR GPS",
            size_hint_x=None,
            width=dp(105),
            font_size="10sp",
            bold=True,
            background_normal="",
            background_down="",
            background_color=(0.12, 0.39, 0.52, 1),
        )
        topo.add_widget(centralizar)
        layout.add_widget(topo)

        fonte_mapa, atribuicao_mapa = self._fonte_mapa_padrao()
        area_mapa = FloatLayout()
        mapa = MapView(
            map_source=fonte_mapa,
            zoom=17,
            lat=float(centro_lat),
            lon=float(centro_lon),
            size_hint=(1, 1),
            pos_hint={"x": 0, "y": 0},
        )
        self._map_view = mapa
        area_mapa.add_widget(mapa)

        # Indicador fixo de orientação: o mapa OSM é apresentado com o norte
        # para cima, sem rotação da visualização.
        bussola = BoxLayout(
            orientation="vertical",
            size_hint=(None, None),
            size=(dp(43), dp(54)),
            padding=(dp(3), dp(2)),
            spacing=0,
            pos_hint={"right": 0.985, "top": 0.985},
        )
        self._configurar_fundo_overlay_mapa(bussola, (1, 1, 1, 0.92))
        norte = Label(
            text="N", font_size=sp(13), bold=True,
            color=(0.08, 0.12, 0.17, 1),
            size_hint_y=None, height=dp(19),
        )
        seta_norte = Widget()
        def desenhar_seta_norte(widget, *_args):
            widget.canvas.clear()
            cx = widget.x + widget.width * 0.5
            base_y = widget.y + widget.height * 0.18
            ponta_y = widget.y + widget.height * 0.88
            meia_largura = min(dp(7), widget.width * 0.22)
            with widget.canvas:
                Color(0.12, 0.39, 0.52, 1)
                Line(
                    points=[cx, base_y, cx, ponta_y - dp(7)],
                    width=dp(2),
                    cap="round",
                )
                Triangle(points=[
                    cx, ponta_y,
                    cx - meia_largura, ponta_y - dp(12),
                    cx + meia_largura, ponta_y - dp(12),
                ])
        seta_norte.bind(pos=desenhar_seta_norte, size=desenhar_seta_norte)
        Clock.schedule_once(lambda _dt: desenhar_seta_norte(seta_norte), 0)
        bussola.add_widget(norte)
        bussola.add_widget(seta_norte)
        area_mapa.add_widget(bussola)

        # Escala gráfica recalculada de acordo com o zoom e a latitude central.
        painel_escala = BoxLayout(
            orientation="vertical",
            size_hint=(None, None),
            size=(dp(145), dp(42)),
            padding=(dp(7), dp(3)),
            spacing=dp(1),
            pos_hint={"x": 0.02, "y": 0.02},
        )
        self._configurar_fundo_overlay_mapa(painel_escala, (1, 1, 1, 0.92))
        self._map_scale_label = Label(
            text="",
            font_size=sp(10), bold=True,
            color=(0.08, 0.12, 0.17, 1),
            halign="left", valign="middle",
            size_hint_y=None, height=dp(17),
        )
        self._map_scale_label.bind(
            size=lambda w, size: setattr(w, "text_size", size)
        )
        self._map_scale_bar = Widget(
            size_hint_y=None, height=dp(14)
        )
        painel_escala.add_widget(self._map_scale_label)
        painel_escala.add_widget(self._map_scale_bar)
        area_mapa.add_widget(painel_escala)
        layout.add_widget(area_mapa)

        mapa.bind(
            zoom=lambda *_: Clock.schedule_once(lambda dt: self._atualizar_escala_mapa(), 0),
            lat=lambda *_: Clock.schedule_once(lambda dt: self._atualizar_escala_mapa(), 0),
            size=lambda *_: Clock.schedule_once(lambda dt: self._atualizar_escala_mapa(), 0),
            on_map_relocated=lambda *_: Clock.schedule_once(
                lambda dt: self._atualizar_escala_mapa(), 0
            ),
        )

        legenda = BoxLayout(
            orientation="vertical",
            size_hint_y=None,
            height=dp(57),
            padding=(dp(7), dp(4)),
            spacing=dp(2),
        )
        self._configurar_fundo_overlay_mapa(legenda, (1, 1, 1, 0.97))

        linha_cores = BoxLayout(
            orientation="horizontal",
            size_hint_y=None,
            height=dp(24),
            spacing=dp(2),
        )
        for numero, (nome, hexadecimal) in sorted(self.CORES_NOTAS.items()):
            if numero == 0 or not hexadecimal:
                continue
            item = BoxLayout(
                orientation="horizontal",
                size_hint_x=1,
                spacing=dp(3),
            )
            bolinha = Widget(size_hint=(None, None), size=(dp(10), dp(10)))
            rgba = tuple(int(hexadecimal[i:i + 2], 16) / 255.0 for i in (1, 3, 5)) + (1,)
            with bolinha.canvas:
                Color(*rgba)
                circulo = Ellipse(pos=bolinha.pos, size=bolinha.size)
            bolinha.bind(
                pos=lambda widget, valor, forma=circulo: setattr(forma, "pos", valor),
                size=lambda widget, valor, forma=circulo: setattr(forma, "size", valor),
            )
            item.add_widget(bolinha)
            texto_cor = Label(
                text=f"{numero} {nome.capitalize()}",
                color=(0.05, 0.08, 0.12, 1),
                bold=True,
                font_size=sp(8.5),
                halign="left",
                valign="middle",
                shorten=True,
                shorten_from="right",
            )
            texto_cor.bind(size=lambda widget, valor: setattr(widget, "text_size", valor))
            item.add_widget(texto_cor)
            linha_cores.add_widget(item)
        legenda.add_widget(linha_cores)

        observacao_legenda = Label(
            text="Nota 0: sem marcador  |  GPS impreciso: posição estimada pela trajetória",
            size_hint_y=None,
            height=dp(19),
            font_size=sp(8.5),
            bold=True,
            halign="center",
            valign="middle",
            color=(0.05, 0.08, 0.12, 1),
        )
        observacao_legenda.bind(
            size=lambda widget, valor: setattr(widget, "text_size", valor)
        )
        legenda.add_widget(observacao_legenda)
        layout.add_widget(legenda)
        atribuicao_label = Label(
            text=atribuicao_mapa, size_hint_y=None, height=dp(18),
            font_size=sp(9), halign="center", valign="middle",
            color=(0.32, 0.39, 0.47, 1),
        )
        atribuicao_label.bind(size=lambda w, size: setattr(w, "text_size", size))
        self._map_attribution_label = atribuicao_label
        layout.add_widget(atribuicao_label)

        popup = Popup(
            title=titulo,
            content=layout,
            size_hint=(0.98, 0.98),
            auto_dismiss=True,
        )
        self._map_popup = popup
        self._map_dataset_key = chave
        self._map_points_source = pontos
        self._map_build_queue = list(pontos)
        self._map_build_index = 0
        centralizar.bind(
            on_release=lambda *_: mapa.center_on(self.gps_lat, self.gps_lon)
            if self.gps_lat is not None and self.gps_lon is not None else None
        )

        def ao_fechar(*_):
            # Não descarrega o mapa nem destrói marcadores. A próxima abertura
            # reutiliza os widgets; se a carga ainda não terminou, ela é pausada.
            self._map_is_open = False
            self._cancelar_lote_marcadores()
            self._parar_atualizacao_escala_mapa()

        popup.bind(on_dismiss=ao_fechar)
        voltar.bind(on_release=lambda *_: self.fechar_mapa())
        self._map_is_open = True
        popup.open()
        self._iniciar_atualizacao_escala_mapa()
        self._atualizar_resumo_mapa()
        Clock.schedule_once(
            lambda _dt, dados=pontos: self._enquadrar_mapa_nos_pontos(dados),
            0.35,
        )
        Clock.schedule_once(lambda dt: self._iniciar_lote_marcadores(), 0.25)

    # ---------- IMPORTAÇÃO DE CSV PARA MAPA ----------
    @staticmethod
    def _numero_csv(valor, padrao=None):
        try:
            if valor is None or str(valor).strip() == "":
                return padrao
            numero = float(str(valor).strip().replace(",", "."))
            return numero if math.isfinite(numero) else padrao
        except (TypeError, ValueError):
            return padrao

    def _pontos_a_partir_do_csv(self, arquivo_texto):
        """Lê pontos de um CSV e calcula notas ausentes apenas em memória.

        Prioridade quando a coluna de notas não existe:
        1. Recalcular o processamento 10/5 a partir da aceleração bruta;
        2. Se os dados brutos não existirem, classificar a energia já registrada.

        O arquivo recebido é somente lido; este método nunca grava ou altera o CSV.
        """
        leitor = csv.DictReader(arquivo_texto)
        if not leitor.fieldnames:
            raise ValueError("O arquivo está vazio ou não possui cabeçalho CSV.")

        # Normaliza espaços e capitalização do cabeçalho sem alterar os valores.
        mapa_colunas = {
            str(nome).strip().casefold(): nome
            for nome in leitor.fieldnames
            if nome is not None and str(nome).strip()
        }

        def localizar_coluna(*nomes):
            for nome in nomes:
                original = mapa_colunas.get(nome.casefold())
                if original is not None:
                    return original
            return None

        def obter(linha, coluna):
            return linha.get(coluna) if coluna is not None else None

        coluna_nota = localizar_coluna("nota_irregularidade", "nota")
        coluna_energia = localizar_coluna(
            "energia_janela_5_amostras", "energia", "energy",
            "energia_janela", "energia_sinal"
        )
        coluna_magnitude = localizar_coluna(
            "magnitude_bruta_m_s2", "magnitude_m_s2", "magnitude_bruta",
            "magnitude"
        )
        colunas_eixos = (
            localizar_coluna("aceleracao_x_bruta_m_s2", "aceleracao_x_m_s2", "aceleracao_x", "accel_x_m_s2", "accel_x", "acceleration_x_m_s2", "acceleration_x", "accelerometer_x", "ax"),
            localizar_coluna("aceleracao_y_bruta_m_s2", "aceleracao_y_m_s2", "aceleracao_y", "accel_y_m_s2", "accel_y", "acceleration_y_m_s2", "acceleration_y", "accelerometer_y", "ay"),
            localizar_coluna("aceleracao_z_bruta_m_s2", "aceleracao_z_m_s2", "aceleracao_z", "accel_z_m_s2", "accel_z", "acceleration_z_m_s2", "acceleration_z", "accelerometer_z", "az"),
        )
        possui_sinal_bruto = coluna_magnitude is not None or all(colunas_eixos)

        coluna_lat_mapa = localizar_coluna("gps_latitude_mapa", "latitude_mapa")
        coluna_lon_mapa = localizar_coluna("gps_longitude_mapa", "longitude_mapa")
        coluna_lat = localizar_coluna("gps_latitude", "latitude", "lat")
        coluna_lon = localizar_coluna("gps_longitude", "longitude", "lon")
        if not ((coluna_lat_mapa and coluna_lon_mapa) or (coluna_lat and coluna_lon)):
            raise ValueError(
                "Não encontrei pares de latitude e longitude no CSV. "
                "São necessárias gps_latitude/gps_longitude ou as coordenadas do mapa."
            )

        # Sem coluna de nota, preferimos recalcular 10/5 com o sinal bruto.
        # Assim não reaproveitamos por engano energias de versões antigas.
        recalcular_sinal = coluna_nota is None and possui_sinal_bruto
        if coluna_nota is None and not possui_sinal_bruto and coluna_energia is None:
            raise ValueError(
                "Este CSV não possui coluna de notas, energia ou aceleração bruta. "
                "Para calcular as notas, o arquivo precisa conter magnitude_bruta_m_s2 "
                "ou as três componentes de aceleração, além das coordenadas."
            )

        janela_magnitude = deque(maxlen=self.JANELA_MEDIA)
        janela_corrigida = deque(maxlen=self.JANELA_ENERGIA)
        pontos = deque(maxlen=self.MAX_PONTOS_MAPA)
        ultima_coord = None
        total_notas_calculadas = 0
        origem_calculo = None

        for linha in leitor:
            # Gera a nota em memória a partir do processamento experimental 10/5.
            nota_recalculada = None
            energia_recalculada = None
            if possui_sinal_bruto and (recalcular_sinal or coluna_nota is not None):
                magnitude = self._numero_csv(obter(linha, coluna_magnitude), None)
                if magnitude is None and all(colunas_eixos):
                    componentes = [
                        self._numero_csv(obter(linha, coluna), None)
                        for coluna in colunas_eixos
                    ]
                    if all(valor is not None for valor in componentes):
                        magnitude = math.sqrt(sum(valor * valor for valor in componentes))
                if magnitude is not None:
                    janela_magnitude.append(float(magnitude))
                    if len(janela_magnitude) == self.JANELA_MEDIA:
                        media = sum(janela_magnitude) / self.JANELA_MEDIA
                        corrigida = float(magnitude) - media
                        janela_corrigida.append(corrigida)
                        if len(janela_corrigida) == self.JANELA_ENERGIA:
                            energia_recalculada = sum(valor * valor for valor in janela_corrigida)
                            nota_recalculada = self.classificar_energia(energia_recalculada)

            nota_original = self._numero_csv(obter(linha, coluna_nota), None)
            nota = None
            nota_calculada = False
            energia = self._numero_csv(obter(linha, coluna_energia), None)

            if nota_original is not None:
                nota_inteira = int(round(nota_original))
                if abs(nota_original - nota_inteira) < 1e-6 and 0 <= nota_inteira <= 5:
                    nota = nota_inteira
            if nota is None and recalcular_sinal and nota_recalculada is not None:
                nota = nota_recalculada
                energia = energia_recalculada
                nota_calculada = True
                origem_calculo = "aceleracao_bruta_10_5"
            elif nota is None and energia is not None:
                nota = self.classificar_energia(energia)
                nota_calculada = True
                origem_calculo = origem_calculo or "energia_presente_no_csv"
            elif nota is None and nota_recalculada is not None:
                nota = nota_recalculada
                energia = energia_recalculada
                nota_calculada = True
                origem_calculo = "aceleracao_bruta_10_5"

            if nota is None:
                continue

            lat_mapa = self._numero_csv(obter(linha, coluna_lat_mapa), None)
            lon_mapa = self._numero_csv(obter(linha, coluna_lon_mapa), None)
            lat_original = self._numero_csv(obter(linha, coluna_lat), None)
            lon_original = self._numero_csv(obter(linha, coluna_lon), None)
            if lat_mapa is not None and lon_mapa is not None:
                lat, lon = lat_mapa, lon_mapa
            else:
                lat, lon = lat_original, lon_original

            if lat is None or lon is None or not (
                -90 <= lat <= 90 and -180 <= lon <= 180
            ):
                continue
            if nota not in self.CORES_NOTAS:
                continue
            # Nota 0 não cria marcador, como na coleta em tempo real.
            if nota == 0:
                continue
            if ultima_coord is not None and self._distancia_m(
                ultima_coord[0], ultima_coord[1], lat, lon
            ) < self.DISTANCIA_MINIMA_PONTO_M:
                continue

            def numero_coluna(*nomes):
                return self._numero_csv(obter(linha, localizar_coluna(*nomes)), None)

            timestamp = (
                numero_coluna("gps_timestamp_fix_epoch_s")
                or numero_coluna("timestamp_epoch_s", "timestamp", "tempo_epoch_s")
                or time.time()
            )
            ponto = {
                "lat": lat,
                "lon": lon,
                "lat_original": lat_original if lat_original is not None else lat,
                "lon_original": lon_original if lon_original is not None else lon,
                "nota": int(nota),
                "energia": energia,
                "velocidade_m_s": numero_coluna("gps_velocidade_m_s", "velocidade_m_s", "speed_m_s"),
                "fonte_velocidade": obter(linha, localizar_coluna("gps_fonte_velocidade")) or "desconhecida",
                "precisao": numero_coluna("gps_precisao_m", "precisao_gps_m"),
                "provedor": obter(linha, localizar_coluna("gps_provedor")) or "desconhecido",
                "timestamp": timestamp,
                "metodo_ajuste": obter(linha, localizar_coluna("gps_metodo_ajuste_mapa")) or "csv_importado",
                "confianca_ajuste": obter(linha, localizar_coluna("gps_confianca_ajuste_mapa")) or "nao_informada",
                "nota_calculada_importacao": bool(nota_calculada),
                "origem_nota_importacao": origem_calculo if nota_calculada else "coluna_nota_csv",
            }
            pontos.append(ponto)
            ultima_coord = (lat, lon)
            if nota_calculada:
                total_notas_calculadas += 1

        if not pontos:
            raise ValueError(
                "Não encontrei pontos classificados com coordenadas válidas neste CSV. "
                "As notas 0 não geram marcadores; verifique também se as coordenadas "
                "estão preenchidas e se o arquivo possui dados de aceleração ou energia."
            )

        # Informação para diagnóstico/testes; não é gravada no arquivo selecionado.
        self._ultima_importacao_notas_calculadas = total_notas_calculadas
        self._ultima_importacao_origem_notas = origem_calculo
        return list(pontos)

    @mainthread
    def _atualizar_status_importacao_csv(self, mensagem):
        """Atualiza a interface somente na thread principal do Kivy."""
        try:
            self.ids.lbl_registro.text = mensagem
        except Exception:
            pass

    @mainthread
    def _mostrar_erro_importacao_csv(self, mensagem):
        """Cria o aviso gráfico de erro na thread principal do Kivy."""
        try:
            self.ids.lbl_registro.text = f"Erro ao importar CSV: {mensagem}"
            Popup(
                title="Não foi possível gerar o mapa",
                content=Label(text=str(mensagem), halign="center", valign="middle"),
                size_hint=(0.9, 0.42),
            ).open()
        except Exception:
            # Evita que uma falha no próprio aviso provoque outro crash.
            pass

    @mainthread
    def _abrir_mapa_csv_pontos(self, pontos, identificador):
        try:
            self._pontos_csv_importado = pontos
            nome = os.path.basename(str(identificador)) or "CSV importado"
            calculadas = sum(
                1 for ponto in pontos
                if ponto.get("nota_calculada_importacao", False)
            )
            if calculadas:
                origem = getattr(self, "_ultima_importacao_origem_notas", None)
                if origem == "aceleracao_bruta_10_5":
                    detalhe = "notas recalculadas em memória pelo processamento 10/5"
                else:
                    detalhe = "notas calculadas em memória a partir da energia do CSV"
                self.ids.lbl_registro.text = (
                    f"CSV carregado: {len(pontos)} marcadores. "
                    f"{detalhe}; arquivo original preservado."
                )
            else:
                self.ids.lbl_registro.text = (
                    f"CSV carregado para o mapa: {len(pontos)} marcadores exibíveis."
                )
            self.abrir_mapa(
                pontos=pontos,
                titulo=f"Mapa do CSV: {nome}",
                chave=f"csv:{identificador}",
            )
        except Exception as exc:
            self._mostrar_erro_importacao_csv(str(exc))

    def _abrir_mapa_csv_texto(self, texto, identificador):
        """Compatibilidade para conteúdo textual já carregado em memória."""
        try:
            texto = texto.lstrip("\ufeff")
            pontos = self._pontos_a_partir_do_csv(io.StringIO(texto))
            self._abrir_mapa_csv_pontos(pontos, identificador)
        except Exception as exc:
            self._mostrar_erro_importacao_csv(str(exc))

    def selecionar_csv_para_mapa(self):
        if self.gravando:
            self.ids.lbl_registro.text = "Finalize a coleta antes de importar um CSV."
            return
        if platform == "android":
            try:
                from android import activity
                from jnius import autoclass
                Intent = autoclass("android.content.Intent")
                PythonActivity = autoclass("org.kivy.android.PythonActivity")

                intent = Intent(Intent.ACTION_OPEN_DOCUMENT)
                intent.addCategory(Intent.CATEGORY_OPENABLE)
                intent.setType("text/*")
                intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)

                # O módulo android.activity gerencia o evento on_activity_result,
                # mas não possui startActivityForResult. A abertura do seletor
                # deve ser solicitada à Activity Java do Kivy.
                self._csv_picker_activity = activity
                activity.bind(on_activity_result=self._resultado_selecao_csv)
                try:
                    PythonActivity.mActivity.startActivityForResult(
                        intent, self.CODIGO_SELECAO_CSV
                    )
                except Exception:
                    activity.unbind(
                        on_activity_result=self._resultado_selecao_csv
                    )
                    self._csv_picker_activity = None
                    raise
                self.ids.lbl_registro.text = "Selecione um arquivo CSV salvo no dispositivo."
            except Exception as exc:
                self.ids.lbl_registro.text = f"Não foi possível abrir os arquivos: {exc}"
            return

        conteudo = BoxLayout(orientation="vertical", spacing=dp(8), padding=dp(8))
        seletor = FileChooserListView(
            path=os.path.expanduser("~/Downloads"),
            filters=["*.csv"],
            multiselect=False,
        )
        conteudo.add_widget(seletor)
        botoes = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        cancelar = Button(text="CANCELAR")
        abrir = Button(text="ABRIR CSV")
        botoes.add_widget(cancelar)
        botoes.add_widget(abrir)
        conteudo.add_widget(botoes)
        popup = Popup(title="Selecionar CSV salvo", content=conteudo, size_hint=(0.94, 0.90))
        cancelar.bind(on_release=lambda *_: popup.dismiss())
        def abrir_selecionado(*_):
            if not seletor.selection:
                return
            caminho = seletor.selection[0]
            popup.dismiss()
            try:
                with open(caminho, "r", newline="", encoding="utf-8-sig") as arquivo:
                    pontos = self._pontos_a_partir_do_csv(arquivo)
                self._abrir_mapa_csv_pontos(pontos, caminho)
            except Exception as exc:
                self.ids.lbl_registro.text = f"Erro ao ler CSV: {exc}"
        abrir.bind(on_release=abrir_selecionado)
        self._csv_picker_popup = popup
        popup.open()

    def _resultado_selecao_csv(self, request_code, result_code, intent):
        if int(request_code) != self.CODIGO_SELECAO_CSV:
            return
        try:
            if self._csv_picker_activity is not None:
                self._csv_picker_activity.unbind(on_activity_result=self._resultado_selecao_csv)
        except Exception:
            pass
        self._csv_picker_activity = None
        if int(result_code) != -1 or intent is None:
            self._atualizar_status_importacao_csv("Importação de CSV cancelada.")
            return
        stream = None
        reader = None
        try:
            uri = intent.getData()
            if uri is None:
                raise ValueError("O seletor não retornou um arquivo.")
            from jnius import autoclass
            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            InputStreamReader = autoclass("java.io.InputStreamReader")
            BufferedReader = autoclass("java.io.BufferedReader")
            resolver = PythonActivity.mActivity.getContentResolver()
            stream = resolver.openInputStream(uri)
            reader = BufferedReader(InputStreamReader(stream, "UTF-8"))
            primeira_linha = reader.readLine()
            if primeira_linha is None:
                raise ValueError("O arquivo CSV está vazio.")
            primeira_linha = str(primeira_linha).lstrip("\ufeff")

            def linhas_csv():
                yield primeira_linha
                while True:
                    linha = reader.readLine()
                    if linha is None:
                        break
                    yield str(linha)

            pontos = self._pontos_a_partir_do_csv(linhas_csv())
            nome = str(uri.getLastPathSegment() or "arquivo.csv")
            Clock.schedule_once(
                lambda dt, dados=pontos, arquivo=nome:
                    self._abrir_mapa_csv_pontos(dados, arquivo),
                0,
            )
        except Exception as exc:
            # Este callback pode não estar na thread gráfica; não tocar em
            # widgets diretamente. O método decorado agenda a atualização.
            self._mostrar_erro_importacao_csv(str(exc))
        finally:
            try:
                if reader is not None:
                    reader.close()
                elif stream is not None:
                    stream.close()
            except Exception:
                pass

    def get_acceleration(self, dt):
        """Lê o acelerômetro, processa a energia e registra a amostra quando gravando."""
        if not self.sensor_ativo:
            return

        try:
            acceleration = accelerometer.acceleration
            if not acceleration or len(acceleration) < 3:
                return
            if any(value is None for value in acceleration[:3]):
                return

            x, y, z = (float(value) for value in acceleration[:3])
            magnitude = math.sqrt(x * x + y * y + z * z)
            now = time.monotonic()
            sample_interval = (
                now - self.ultimo_tempo_amostra
                if self.ultimo_tempo_amostra is not None else 0.05
            )
            if sample_interval <= 0:
                sample_interval = 0.05
            self.ultimo_tempo_amostra = now

            if not self.gravando:
                if now >= self.proxima_atualizacao_ui:
                    self.ids.lbl_dados.text = (
                        f"Eixo X: {x:7.2f} m/s²\n"
                        f"Eixo Y: {y:7.2f} m/s²\n"
                        f"Eixo Z: {z:7.2f} m/s²"
                    )
                    self.ids.lbl_magnitude.text = f"Magnitude: {magnitude:.2f} m/s²"
                    self.ids.lbl_acel_status.text = "Acelerômetro: DADOS RECEBIDOS"
                    self.proxima_atualizacao_ui = now + 0.10
                return

            media, corrigida, energia, nota, cor = self.processar_magnitude(magnitude)

            if now >= self.proxima_atualizacao_ui:
                self.ids.lbl_dados.text = (
                    f"Eixo X: {x:7.2f} m/s²\n"
                    f"Eixo Y: {y:7.2f} m/s²\n"
                    f"Eixo Z: {z:7.2f} m/s²"
                )
                self.ids.lbl_magnitude.text = f"Magnitude: {magnitude:.2f} m/s²"
                self.ids.lbl_acel_status.text = "Acelerômetro: PROCESSANDO EM TEMPO REAL"
                self._atualizar_interface_classificacao(energia, nota, cor)
                self.proxima_atualizacao_ui = now + 0.10

            if energia is not None:
                self._registrar_ponto_classificado(nota)

            timestamp = time.time()
            tempo = timestamp - self.inicio_gravacao
            gps_age = (
                time.monotonic() - self.gps_fix_monotonic
                if self.gps_fix_monotonic is not None else None
            )
            if gps_age is not None and gps_age < 0.0:
                gps_age = None

            linha = [
                str(self.total_amostras + 1),
                f"{timestamp:.3f}",
                f"{tempo:.4f}",
                f"{sample_interval:.5f}",
                f"{(1.0 / sample_interval):.3f}",
                f"{x:.5f}",
                f"{y:.5f}",
                f"{z:.5f}",
                f"{magnitude:.5f}",
                "" if media is None else f"{media:.6f}",
                "" if corrigida is None else f"{corrigida:.6f}",
                "" if energia is None else f"{energia:.6f}",
                "" if nota is None else str(nota),
                "" if not cor else cor,
                "" if self.gps_lat is None else f"{self.gps_lat:.8f}",
                "" if self.gps_lon is None else f"{self.gps_lon:.8f}",
                "" if self.gps_alt is None else f"{self.gps_alt:.3f}",
                "" if self.gps_speed is None else f"{self.gps_speed:.5f}",
                "" if self.gps_accuracy is None else f"{self.gps_accuracy:.3f}",
                "" if gps_age is None else f"{gps_age:.3f}",
                self.gps_source,
                self.gps_speed_source,
                "" if self.gps_timestamp is None else f"{self.gps_timestamp:.3f}",
                self.gps_provider,
                "",
                "",
                "pendente_ou_nao_processado",
                "",
            ]

            self.writer_coleta.writerow(linha)
            self.linhas_desde_flush += 1
            if (
                self.linhas_desde_flush >= 20
                or time.monotonic() - self.ultimo_flush >= 1.0
            ):
                self.arquivo_coleta.flush()
                self.linhas_desde_flush = 0
                self.ultimo_flush = time.monotonic()

            self.total_amostras += 1
            if now >= getattr(self, "proxima_atualizacao_status", 0.0):
                status_nota = f" | nota atual: {nota}" if nota is not None else " | calculando janela"
                self.ids.lbl_registro.text = (
                    f"Coletando: {self.total_amostras} amostras | "
                    f"Pontos no mapa: {len(self.pontos_mapa)}"
                    f"{status_nota}"
                )
                self.proxima_atualizacao_status = now + 1.0

        except Exception as exc:
            self.ids.lbl_acel_status.text = "Acelerômetro: erro na leitura"
            if not self.gravando:
                self.ids.lbl_registro.text = f"Erro na leitura: {exc}"

    def iniciar_gravacao(self, modo="completa"):
        if not self.sensor_ativo:
            self.ids.lbl_registro.text = "Acelerômetro não está disponível."
            return
        try:
            if self.gravando:
                self.ids.lbl_registro.text = "Já existe uma coleta em andamento."
                return
            if getattr(self, "coleta_pendente_exportacao", False):
                self.ids.lbl_registro.text = "Salve a coleta anterior antes de iniciar outra."
                return

            self.modo_coleta = "completa"
            self.nome_csv_atual = time.strftime("acelerometro_gps_%Y%m%d_%H%M%S.csv")
            self.inicio_gravacao = time.time()
            self.total_amostras = 0
            self.ultimo_tempo_amostra = None
            self._reiniciar_processamento()
            self._limpar_pontos_mapa()
            self.proxima_atualizacao_ui = 0.0
            self.proxima_atualizacao_status = 0.0
            self.caminho_temporario = None
            self.arquivo_coleta = None
            self.writer_coleta = None

            app = App.get_running_app()
            self.caminho_temporario = os.path.join(app.user_data_dir, self.nome_csv_atual)
            campos = [
                "numero_amostra",
                "timestamp_epoch_s",
                "tempo_desde_inicio_s",
                "intervalo_amostra_s",
                "frequencia_amostragem_hz",
                "aceleracao_x_bruta_m_s2",
                "aceleracao_y_bruta_m_s2",
                "aceleracao_z_bruta_m_s2",
                "magnitude_bruta_m_s2",
                "media_movel_magnitude_m_s2",
                "magnitude_corrigida_m_s2",
                "energia_janela_5_amostras",
                "nota_irregularidade",
                "cor_classificacao",
                "gps_latitude",
                "gps_longitude",
                "gps_altitude_m",
                "gps_velocidade_m_s",
                "gps_precisao_m",
                "gps_idade_s",
                "gps_fonte_localizacao",
                "gps_fonte_velocidade",
                "gps_timestamp_fix_epoch_s",
                "gps_provedor",
                "gps_latitude_mapa",
                "gps_longitude_mapa",
                "gps_metodo_ajuste_mapa",
                "gps_confianca_ajuste_mapa",
            ]

            self.arquivo_coleta = open(
                self.caminho_temporario, "w", newline="", encoding="utf-8"
            )
            self.writer_coleta = csv.writer(self.arquivo_coleta)
            self.writer_coleta.writerow(campos)
            self.arquivo_coleta.flush()
            self.linhas_desde_flush = 0
            self.ultimo_flush = time.monotonic()
            self.coleta_pendente_exportacao = True

            self.gravando = True
            self._atualizar_botoes_coleta()
            self.ids.lbl_registro.text = (
                "Coleta iniciada. Energia e nota estão sendo calculadas no celular em tempo real."
            )
            self.ids.lbl_caminho.text = ""

        except Exception as exc:
            self.gravando = False
            self.writer_coleta = None
            if self.arquivo_coleta is not None:
                try:
                    self.arquivo_coleta.close()
                except Exception:
                    pass
            self.arquivo_coleta = None
            self.ids.lbl_registro.text = f"Erro ao iniciar coleta: {exc}"
            self._atualizar_botoes_coleta()

    def _salvar_arquivo_na_pasta_downloads(self, caminho_origem):
        if not caminho_origem or not os.path.isfile(caminho_origem):
            return False
        try:
            nome = os.path.basename(caminho_origem)
            if platform != "android":
                pasta = os.path.join(os.path.expanduser("~"), "Downloads", "RegistroGPS")
                os.makedirs(pasta, exist_ok=True)
                destino = os.path.join(pasta, nome)
                with open(caminho_origem, "rb") as src, open(destino, "wb") as dst:
                    while True:
                        bloco = src.read(1024 * 1024)
                        if not bloco:
                            break
                        dst.write(bloco)
                return destino

            from jnius import autoclass
            BuildVersion = autoclass("android.os.Build$VERSION")
            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            ContentValues = autoclass("android.content.ContentValues")
            Uri = autoclass("android.net.Uri")
            Environment = autoclass("android.os.Environment")
            activity = PythonActivity.mActivity
            resolver = activity.getContentResolver()

            if int(BuildVersion.SDK_INT) >= 29:
                values = ContentValues()
                values.put("_display_name", nome)
                values.put("mime_type", "text/csv")
                values.put("relative_path", "Download/RegistroGPS")
                collection = Uri.parse("content://media/external/downloads")
                uri = resolver.insert(collection, values)
                if uri is None:
                    return False
                inp = open(caminho_origem, "rb")
                out = resolver.openOutputStream(uri)
                try:
                    while True:
                        bloco = inp.read(1024 * 1024)
                        if not bloco:
                            break
                        out.write(bloco)
                    out.flush()
                finally:
                    inp.close()
                    out.close()
                self.last_csv_uri = uri
                return "Downloads/RegistroGPS/"

            pasta = os.path.join(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS).getAbsolutePath(), "RegistroGPS")
            os.makedirs(pasta, exist_ok=True)
            destino = os.path.join(pasta, nome)
            with open(caminho_origem, "rb") as src, open(destino, "wb") as dst:
                dst.write(src.read())
            return destino
        except Exception:
            return False

    def _salvar_csv_na_pasta_downloads(self):
        return self._salvar_arquivo_na_pasta_downloads(self.caminho_temporario)

    def parar_gravacao(self):
        self.gravando = False
        try:
            self._finalizar_pontos_gps_pendentes()
            if self.arquivo_coleta is not None:
                self.arquivo_coleta.flush()
                self.arquivo_coleta.close()
            self.arquivo_coleta = None
            self.writer_coleta = None
            self._atualizar_csv_com_ajustes_gps()
            self.ids.lbl_registro.text = (
                f"Coleta finalizada: {self.total_amostras} amostras. "
                "Toque em SALVAR CSV para exportar."
            )
            self.ids.lbl_caminho.text = "CSV bruto no armazenamento do app; aguardando exportação."
        except Exception as exc:
            self.ids.lbl_registro.text = f"Erro ao finalizar coleta: {exc}"
        finally:
            self._atualizar_botoes_coleta()

    def alternar_gravacao(self):
        if self.gravando:
            self.parar_gravacao()
        else:
            self.iniciar_gravacao(modo="completa")

    def disable_sensor(self):
        # Primeiro invalida callbacks e remove o listener Java. Isso evita que
        # uma atualização GPS tente alterar o mapa durante o descarregamento.
        self._parar_gps(final=True)
        self._cancelar_lote_marcadores()

        popup = self._map_popup
        mapa = self._map_view
        self._map_popup = None
        self._map_is_open = False
        self._map_view = None
        self._map_markers = []
        self._map_points_source = None
        self._map_build_queue = []
        self._map_build_index = 0
        self._map_dataset_key = None
        self._map_summary_label = None
        self._map_attribution_label = None
        self._parar_atualizacao_escala_mapa()
        self._map_scale_label = None
        self._map_scale_bar = None
        self._map_scale_event = None
        try:
            if popup is not None:
                popup.dismiss()
        except Exception:
            pass
        try:
            if mapa is not None:
                mapa.unload()
        except Exception:
            pass

        try:
            if self.gravando:
                self.gravando = False
            self._finalizar_pontos_gps_pendentes()
            if self.arquivo_coleta is not None:
                self.arquivo_coleta.flush()
                self.arquivo_coleta.close()
            self.arquivo_coleta = None
            self.writer_coleta = None
            self._atualizar_csv_com_ajustes_gps()
        except Exception:
            pass
        try:
            if self.sensor_ativo:
                accelerometer.disable()
                self.sensor_ativo = False
        except Exception:
            pass


class AccelerometerApp(App):
    def _ativar_tela_cheia_android(self):
        if platform != "android":
            return
        try:
            from jnius import autoclass
            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            View = autoclass("android.view.View")
            decor = PythonActivity.mActivity.getWindow().getDecorView()
            flags = (
                View.SYSTEM_UI_FLAG_FULLSCREEN
                | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
                | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
                | View.SYSTEM_UI_FLAG_LAYOUT_STABLE
            )
            decor.setSystemUiVisibility(flags)
        except Exception:
            Window.fullscreen = True

    def build(self):
        self._ativar_tela_cheia_android()
        self.screen = AccelerometerScreen()
        return self.screen

    def on_resume(self):
        self._ativar_tela_cheia_android()
        if hasattr(self, "screen"):
            Clock.schedule_once(lambda dt: self.screen.verificar_gps_ao_voltar(), 0.5)

    def on_stop(self):
        if hasattr(self, "screen"):
            self.screen.disable_sensor()


if __name__ == "__main__":
    AccelerometerApp().run()
