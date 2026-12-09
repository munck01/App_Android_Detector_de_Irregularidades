from kivy.app import App
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.button import Button
from kivy.uix.spinner import Spinner
from kivy.uix.textinput import TextInput
from kivy.uix.gridlayout import GridLayout
from kivy.clock import Clock
from kivy.utils import platform
from kivy.core.window import Window
import math
import csv
import os
import time
import traceback
from collections import deque
from kivy.metrics import dp

try:
    from plyer import accelerometer
    PLYER_ACEL_OK = True
except Exception:
    PLYER_ACEL_OK = False

try:
    from plyer import gps
    PLYER_GPS_OK = True
except Exception:
    PLYER_GPS_OK = False

# O mapa é opcional no desktop, mas é incluído nas dependências do APK.
# Se a biblioteca não carregar, a coleta continua funcionando normalmente.
MAPVIEW_OK = False
MAPVIEW_IMPORT_ERROR = ""
try:
    from kivy_garden.mapview import MapView, MapMarker, MapSource
    MAPVIEW_OK = True
except Exception as exc:
    MAPVIEW_IMPORT_ERROR = str(exc)


class AccelerometerScreen(BoxLayout):
    JANELA_MEDIA = 20
    JANELA_ENERGIA = 20
    GPS_IDADE_MAX_MAPA_S = 5.0
    DISTANCIA_MINIMA_PONTO_M = 2.0
    MAX_PONTOS_MAPA = 1500

    CORES_NOTAS = {
        0: ("sem marcador", None),
        1: ("amarelo-claro", "#FFFF66"),
        2: ("amarelo-escuro", "#DDAA00"),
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

        # Processamento em tempo real: média móvel de 20 amostras e energia
        # da sequência corrigida em outra janela móvel de 20 amostras.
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
        self._map_markers = []
        self._ultimo_gps_processado_mapa = None
        self._ultima_coord_mapa = None

        # Metadados definidos pelo pesquisador antes de cada passagem.
        self.metadados_coleta = {
            "qualidade_estrada": "média",
            "velocidade_planejada_kmh": "45",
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
        self.gps_timestamp = None
        self.gps_source = "nenhuma"
        self.gps_speed_source = "nenhuma"

        self.last_speed_lat = None
        self.last_speed_lon = None
        self.last_speed_time = None
        self.last_location_time = None
        self.last_gps_error = ""
        self._location_manager = None
        self._gps_listener = None
        self.last_csv_uri = None
        self._gps_poll_event = None
        self._last_android_location_ms = None

        Clock.schedule_once(lambda dt: self.iniciar_sensores(), 0.2)
        Clock.schedule_once(lambda dt: self.iniciar_gps(), 0.5)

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
                self.ids.lbl_caminho.text = "1 CSV salvo em Downloads/RegistroGPS/"
                self.ids.lbl_registro.text = "CSV bruto salvo com sucesso. Pode iniciar a próxima coleta."
            else:
                self.ids.lbl_caminho.text = "O CSV continua no armazenamento privado do app."
                self.ids.lbl_registro.text = "Não foi possível copiar o CSV. Tente novamente."
        except Exception as exc:
            self.ids.lbl_registro.text = f"Erro ao salvar CSV: {exc}"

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
            ("Velocidade planejada", "velocidade_planejada_kmh", ["30", "45", "60", "variável/outro"]),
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
            self.ids.lbl_origem.text = "Status: acelerômetro indisponível"
            self.ids.lbl_dados.text = "Não foi possível carregar o acelerômetro."
            return
        try:
            accelerometer.enable()
            self.sensor_ativo = True
            self.ids.lbl_origem.text = "Status: acelerômetro ativado"
            Clock.schedule_interval(self.get_acceleration, 0.05)
        except Exception as e:
            self.ids.lbl_origem.text = "Status: erro no acelerômetro"
            self.ids.lbl_dados.text = f"Erro: {e}"

    # ---------- GPS / PERMISSÕES ----------
    def iniciar_gps(self):
        if platform != "android":
            self.ids.lbl_gps.text = "GPS: disponível somente no Android"
            return
        if not PLYER_GPS_OK:
            self.ids.lbl_gps.text = "GPS: Plyer indisponível"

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

    def _iniciar_gps_apos_permissao(self):
        if platform != "android":
            return
        try:
            if not self._localizacao_ativa():
                self.gps_ativo = False
                self.ids.lbl_gps.text = "GPS: localização do celular está desligada."
                Clock.schedule_once(lambda dt: self._abrir_configuracoes_localizacao(), 0.4)
                return

            from jnius import autoclass, PythonJavaClass, java_method
            LocationManager = autoclass("android.location.LocationManager")
            Context = autoclass("android.content.Context")
            Looper = autoclass("android.os.Looper")

            class LocationListener(PythonJavaClass):
                __javainterfaces__ = ["android/location/LocationListener"]

                def __init__(self, owner):
                    super().__init__()
                    self.owner = owner

                @java_method("(Landroid/location/Location;)V")
                def onLocationChanged(self, location):
                    self.owner._receber_localizacao_android(location)

                @java_method("(Ljava/lang/String;)V")
                def onProviderEnabled(self, provider):
                    Clock.schedule_once(lambda dt: self.owner._iniciar_gps_apos_permissao(), 0)

                @java_method("(Ljava/lang/String;)V")
                def onProviderDisabled(self, provider):
                    self.owner.gps_ativo = False
                    Clock.schedule_once(lambda dt: self.owner._atualizar_status_gps_desligado(), 0)

                @java_method("(Ljava/lang/String;ILandroid/os/Bundle;)V")
                def onStatusChanged(self, provider, status, extras):
                    pass

            self._gps_listener = LocationListener(self)
            activity = autoclass("org.kivy.android.PythonActivity").mActivity
            self._location_manager = activity.getSystemService(Context.LOCATION_SERVICE)

            # Evita listeners duplicados quando o app volta das configurações.
            try:
                self._location_manager.removeUpdates(self._gps_listener)
            except Exception:
                pass

            if self._gps_poll_event is not None:
                try:
                    self._gps_poll_event.cancel()
                except Exception:
                    pass
                self._gps_poll_event = None

            providers = []
            for provider in (LocationManager.GPS_PROVIDER, LocationManager.NETWORK_PROVIDER):
                try:
                    if self._location_manager.isProviderEnabled(provider):
                        self._location_manager.requestLocationUpdates(
                            provider, 1000, 0.0, self._gps_listener, Looper.getMainLooper()
                        )
                        providers.append(provider)
                except Exception:
                    pass

            # Última localização conhecida acelera a primeira resposta.
            for provider in (LocationManager.GPS_PROVIDER, LocationManager.NETWORK_PROVIDER):
                try:
                    loc = self._location_manager.getLastKnownLocation(provider)
                    if loc is not None:
                        self._receber_localizacao_android(loc)
                        break
                except Exception:
                    pass

            if providers:
                self.gps_ativo = True
                self.ids.lbl_gps.text = "GPS: aguardando posição..."

                # Alguns aparelhos/versões do Android podem entregar o primeiro
                # callback e depois atrasar os próximos. O polling abaixo consulta
                # a última posição conhecida continuamente, funcionando como
                # complemento ao LocationListener.
                self._gps_poll_event = Clock.schedule_interval(
                    self._atualizar_gps_periodicamente, 1.0
                )
            else:
                self.gps_ativo = False
                self.ids.lbl_gps.text = "GPS: nenhum provedor disponível."

            # Plyer continua como segunda fonte.
            if PLYER_GPS_OK:
                try:
                    gps.configure(on_location=self.on_location, on_status=self.on_gps_status)
                    gps.start(minTime=1000, minDistance=0)
                except Exception:
                    pass

        except Exception as e:
            self.gps_ativo = False
            self.ids.lbl_gps.text = f"GPS: erro ao iniciar ({e})"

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

            melhor = None
            melhor_tempo = -1

            for provider in (
                LocationManager.GPS_PROVIDER,
                LocationManager.NETWORK_PROVIDER,
            ):
                try:
                    if not manager.isProviderEnabled(provider):
                        continue
                    location = manager.getLastKnownLocation(provider)
                    if location is None:
                        continue

                    try:
                        tempo = int(location.getTime())
                    except Exception:
                        tempo = 0

                    if tempo > melhor_tempo:
                        melhor = location
                        melhor_tempo = tempo
                except Exception:
                    continue

            if melhor is not None:
                self._receber_localizacao_android(melhor)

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
                    self._iniciar_gps_apos_permissao()
                else:
                    self.gps_ativo = False
                    self._atualizar_status_gps_desligado()
                    Clock.schedule_once(lambda dt: self._abrir_configuracoes_localizacao(), 0.2)
        except Exception:
            pass

    def _receber_localizacao_android(self, location):
        try:
            now = time.time()

            try:
                location_ms = int(location.getTime())
            except Exception:
                location_ms = 0

            # Não reprocessa a mesma posição que o polling encontrou.
            if location_ms > 0 and location_ms <= (self._last_android_location_ms or 0):
                return

            lat = float(location.getLatitude())
            lon = float(location.getLongitude())
            alt = float(location.getAltitude()) if location.hasAltitude() else None
            accuracy = float(location.getAccuracy()) if location.hasAccuracy() else None

            speed = None
            if location.hasSpeed():
                speed = max(0.0, float(location.getSpeed()))
                self.gps_speed_source = "sensor GPS"
            else:
                speed = self._calcular_velocidade_coordenadas(
                    lat, lon, now, accuracy
                )
                if speed is not None:
                    self.gps_speed_source = "calculada pelas coordenadas"

            self.gps_lat = lat
            self.gps_lon = lon
            self.gps_alt = alt
            self.gps_accuracy = accuracy
            self.gps_source = "Android LocationManager"

            if speed is not None:
                self.gps_speed = speed

            self.last_speed_lat = lat
            self.last_speed_lon = lon
            self.last_speed_time = now
            self.last_location_time = now
            self.gps_timestamp = (location_ms / 1000.0) if location_ms > 0 else now

            if location_ms > 0:
                self._last_android_location_ms = location_ms

            Clock.schedule_once(lambda dt: self._atualizar_status_gps(), 0)
            # Android LocationManager (caminho usado no Android).
        except Exception as e:
            self.last_gps_error = str(e)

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
        """Calcula velocidade quando o Android/Plyer não fornece a velocidade."""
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
            age = time.time() - self.gps_timestamp if self.gps_timestamp else 0
            speed_kmh = self.gps_speed * 3.6 if self.gps_speed is not None else None
            speed_txt = f"{self.gps_speed:.2f} m/s | {speed_kmh:.2f} km/h" if speed_kmh is not None else "--"
            acc_txt = f"±{self.gps_accuracy:.1f} m" if self.gps_accuracy is not None else "--"
            self.ids.lbl_gps.text = (
                f"GPS: {self.gps_lat:.6f}, {self.gps_lon:.6f}\n"
                f"Velocidade: {speed_txt} | Precisão: {acc_txt} | idade: {age:.1f}s"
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

    def on_location(self, **kwargs):
        try:
            agora = time.time()
            self.gps_lat = float(kwargs.get("lat")) if kwargs.get("lat") is not None else self.gps_lat
            self.gps_lon = float(kwargs.get("lon")) if kwargs.get("lon") is not None else self.gps_lon
            self.gps_alt = float(kwargs.get("altitude")) if kwargs.get("altitude") is not None else self.gps_alt
            self.gps_accuracy = float(kwargs.get("accuracy")) if kwargs.get("accuracy") is not None else self.gps_accuracy

            if kwargs.get("speed") is not None:
                self.gps_speed = max(0.0, float(kwargs.get("speed")))
                self.gps_speed_source = "Plyer GPS"
            elif self.gps_lat is not None and self.gps_lon is not None:
                speed = self._calcular_velocidade_coordenadas(
                    self.gps_lat, self.gps_lon, agora, self.gps_accuracy
                )
                if speed is not None:
                    self.gps_speed = speed
                    self.gps_speed_source = "calculada pelas coordenadas"

            if self.gps_lat is not None and self.gps_lon is not None:
                self.last_speed_lat = self.gps_lat
                self.last_speed_lon = self.gps_lon
                self.last_speed_time = agora

            self.gps_timestamp = agora
            self.gps_source = "Plyer GPS"
            self.last_location_time = agora
            self._atualizar_status_gps()
        except Exception:
            pass

    def on_gps_status(self, stype, status):
        try:
            if status == "provider-disabled":
                self.gps_ativo = False
                self.ids.lbl_gps.text = "GPS: desativado"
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
        if energia <= 20.0:
            return 0
        if energia <= 40.0:
            return 1
        if energia <= 60.0:
            return 2
        if energia <= 80.0:
            return 3
        if energia <= 100.0:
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
            self.ids.lbl_classificacao.text = "Nota: aguardando processamento"
            return

        self.ids.lbl_energia.text = f"Energia: {energia:.2f}"
        if nota == 0:
            self.ids.lbl_classificacao.text = "Nota: 0 | Sem marcador no mapa"
        else:
            self.ids.lbl_classificacao.text = f"Nota: {nota} | Cor: {cor}"

    # ---------- MAPA ----------
    def _limpar_pontos_mapa(self):
        self.pontos_mapa = []
        self._ultimo_gps_processado_mapa = None
        self._ultima_coord_mapa = None
        if self._map_view is not None:
            for marker in list(self._map_markers):
                try:
                    self._map_view.remove_marker(marker)
                except Exception:
                    pass
        self._map_markers = []

    def _cor_arquivo_marcador(self, nota):
        return os.path.join(os.path.dirname(__file__), f"marcador_nota_{int(nota)}.png")

    def _criar_marcador(self, latitude, longitude, nota):
        marker = MapMarker(
            lat=float(latitude),
            lon=float(longitude),
            source=self._cor_arquivo_marcador(nota),
            anchor_x=0.5,
            anchor_y=0.5,
            size=(dp(20), dp(20)),
        )
        self._map_view.add_marker(marker)
        self._map_markers.append(marker)

    def _registrar_ponto_classificado(self, nota):
        """Associa uma classificação à posição GPS mais recente, sem duplicá-la."""
        if nota is None or self.gps_lat is None or self.gps_lon is None:
            return

        try:
            lat = float(self.gps_lat)
            lon = float(self.gps_lon)
        except (TypeError, ValueError):
            return

        if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
            return

        gps_ts = self.gps_timestamp
        if gps_ts is None:
            return
        try:
            gps_age = max(0.0, time.time() - float(gps_ts))
        except Exception:
            return
        if gps_age > self.GPS_IDADE_MAX_MAPA_S:
            return

        # O GPS pode atualizar a uma frequência menor que o acelerômetro.
        # Uma posição só pode gerar um marcador uma vez.
        gps_key = round(float(gps_ts), 3)
        if gps_key == self._ultimo_gps_processado_mapa:
            return
        self._ultimo_gps_processado_mapa = gps_key

        # Nota zero é registrada no CSV, mas deliberadamente não vira marcador.
        if int(nota) == 0:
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
            "nota": int(nota),
            "energia": self.ultima_energia,
            "precisao": self.gps_accuracy,
            "timestamp": float(gps_ts),
        }
        self.pontos_mapa.append(ponto)
        self._ultima_coord_mapa = (lat, lon)

        if len(self.pontos_mapa) > self.MAX_PONTOS_MAPA:
            self.pontos_mapa.pop(0)
            if self._map_view is not None and self._map_markers:
                antigo = self._map_markers.pop(0)
                try:
                    self._map_view.remove_marker(antigo)
                except Exception:
                    pass

        if self._map_view is not None:
            try:
                self._criar_marcador(lat, lon, nota)
            except Exception as exc:
                self.ids.lbl_registro.text = f"Ponto salvo; falha ao desenhar no mapa: {exc}"

    def abrir_mapa(self):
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

        if self._map_popup is not None:
            try:
                self._map_popup.open()
                return
            except Exception:
                self._map_popup = None

        centro_lat = self.gps_lat if self.gps_lat is not None else 0.0
        centro_lon = self.gps_lon if self.gps_lon is not None else 0.0

        layout = BoxLayout(orientation="vertical", spacing=dp(4), padding=dp(6))
        topo = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(6))
        resumo = Label(
            text=f"Pontos classificados: {len(self.pontos_mapa)}",
            halign="left", valign="middle"
        )
        resumo.bind(size=lambda w, s: setattr(w, "text_size", s))
        topo.add_widget(resumo)
        centralizar = Button(text="CENTRAR GPS", size_hint_x=None, width=dp(112))
        topo.add_widget(centralizar)
        layout.add_widget(topo)

        fonte_mapa = MapSource(
            url="https://tile.openstreetmap.org/{z}/{x}/{y}.png",
            cache_key="osm_tcc",
            tile_size=256,
            image_ext="png",
            attribution="© OpenStreetMap contributors",
        )
        mapa = MapView(
            map_source=fonte_mapa,
            zoom=17,
            lat=float(centro_lat),
            lon=float(centro_lon),
        )
        self._map_view = mapa
        layout.add_widget(mapa)

        legenda = Label(
            text=(
                "1 Amarelo-claro   2 Amarelo-escuro   3 Laranja   "
                "4 Vermelho   5 Roxo\n"
                "Nota 0: sem marcador  |  © OpenStreetMap contributors"
            ),
            size_hint_y=None,
            height=dp(42),
            font_size="10sp",
            halign="center",
            valign="middle",
        )
        legenda.bind(size=lambda w, s: setattr(w, "text_size", s))
        layout.add_widget(legenda)

        popup = Popup(
            title="Mapa de irregularidade do pavimento",
            content=layout,
            size_hint=(0.98, 0.98),
            auto_dismiss=True,
        )
        self._map_popup = popup
        centralizar.bind(
            on_release=lambda *_: mapa.center_on(self.gps_lat, self.gps_lon)
            if self.gps_lat is not None and self.gps_lon is not None else None
        )

        # Reconstroi os pontos da coleta atual. Não existe linha ligando marcadores.
        for ponto in self.pontos_mapa:
            try:
                self._criar_marcador(ponto["lat"], ponto["lon"], ponto["nota"])
            except Exception:
                pass

        def ao_fechar(*_):
            try:
                mapa.unload()
            except Exception:
                pass
            self._map_view = None
            self._map_markers = []
            self._map_popup = None

        popup.bind(on_dismiss=ao_fechar)
        popup.open()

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
                timestamp - self.gps_timestamp
                if self.gps_timestamp is not None else None
            )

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
                "energia_janela_20_amostras",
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
            self.ids.btn_gravar.text = "PARAR COLETA"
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
            if self.arquivo_coleta is not None:
                self.arquivo_coleta.flush()
                self.arquivo_coleta.close()
            self.arquivo_coleta = None
            self.writer_coleta = None
            self.ids.lbl_registro.text = (
                f"Coleta finalizada: {self.total_amostras} amostras. "
                "Toque em SALVAR CSV para exportar."
            )
            self.ids.lbl_caminho.text = "CSV bruto no armazenamento do app; aguardando exportação."
        except Exception as exc:
            self.ids.lbl_registro.text = f"Erro ao finalizar coleta: {exc}"
        finally:
            self.ids.btn_gravar.text = "INICIAR COLETA"

    def alternar_gravacao(self):
        if self.gravando:
            self.parar_gravacao()
        else:
            self.iniciar_gravacao(modo="completa")

    def disable_sensor(self):
        try:
            if self._map_view is not None:
                self._map_view.unload()
                self._map_view = None
                self._map_markers = []
                self._map_popup = None
        except Exception:
            pass
        try:
            if self._gps_poll_event is not None:
                self._gps_poll_event.cancel()
                self._gps_poll_event = None
        except Exception:
            pass
        try:
            if self.gravando:
                self.gravando = False
            if self.arquivo_coleta is not None:
                self.arquivo_coleta.flush()
                self.arquivo_coleta.close()
            self.arquivo_coleta = None
            self.writer_coleta = None
        except Exception:
            pass
        try:
            if self.sensor_ativo:
                accelerometer.disable()
        except Exception:
            pass
        try:
            if self._location_manager is not None and self._gps_listener is not None:
                self._location_manager.removeUpdates(self._gps_listener)
        except Exception:
            pass
        try:
            if PLYER_GPS_OK:
                gps.stop()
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
