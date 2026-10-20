from kivy.app import App
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.tabbedpanel import TabbedPanel, TabbedPanelItem
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.button import Button
from kivy.clock import Clock
from kivy.utils import platform
from kivy.core.window import Window
import math
import csv
import os
import time
import traceback
import statistics

try:
    from kivy_garden.mapview import MapView, MapMarker
    MAPVIEW_OK = True
except Exception:
    MapView = None
    MapMarker = None
    MAPVIEW_OK = False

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


class RMSMapMarker(MapMarker if MapMarker is not None else object):
    """Marcador do mapa que exibe o RMS associado quando tocado."""
    def __init__(self, rms_value=None, **kwargs):
        self.rms_value = rms_value
        super().__init__(**kwargs)

    def on_touch_down(self, touch):
        if self.collide_point(*touch.pos):
            if self.rms_value is None:
                mensagem = "RMS indisponível para este ponto."
            else:
                mensagem = f"RMS: {self.rms_value:.4f} m/s²"
            Popup(
                title="Valor RMS do ponto",
                content=Label(text=mensagem, halign="center", valign="middle"),
                size_hint=(0.78, 0.25),
                auto_dismiss=True,
            ).open()
            return True
        return super().on_touch_down(touch)


class AccelerometerScreen(BoxLayout):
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
        self.ultimo_refresh_mapa = 0.0
        self._map_update_event = None
        self.map_markers = []
        self.map_marker_records = []  # (marcador, RMS associado ao ponto)
        self.map_rms_values = []
        self.ultimo_ponto_mapa = None
        # Só desenha pontos quando o veículo está realmente em movimento e o GPS é confiável.
        self.velocidade_minima_mapa_kmh = 10.0
        self.precisao_maxima_mapa_m = 15.0
        self.idade_maxima_gps_mapa_s = 3.0
        self.max_marcadores_mapa = 500
        self.map_view = None
        self.lbl_resultados = None

        # Estatísticas em tempo real por trechos de 10 metros.
        self.segmento_tamanho_m = 10.0
        self.distancia_acumulada_m = 0.0
        self.ultimo_tempo_distancia = None
        self.segmento_atual_id = 0
        self.segmento_atual = None
        self.segmentos_finalizados = []
        self.caminho_resumo_temporario = None

        # Filtro passa-alta de 1 Hz aplicado separadamente aos eixos.
        # RMS móvel calculado exclusivamente sobre o eixo Z filtrado (20 amostras).
        self.hp_cutoff_hz = 1.0
        self.rms_window_size = 20
        self.hp_prev_input = {"x": None, "y": None, "z": None}
        self.hp_prev_output = {"x": 0.0, "y": 0.0, "z": 0.0}
        self.hp_prev_time = None
        self.rms_window = []
        self.rms_magnitude = None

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

    def configurar_abas(self, mapa_tab):
        """Prepara a aba Mapa; os controles de coleta e exportação ficam na aba Coleta."""
        mapa_layout = BoxLayout(orientation="vertical", spacing=8, padding=8)
        if MAPVIEW_OK:
            try:
                self.map_view = MapView(zoom=16, lat=-23.55, lon=-46.63)
                mapa_layout.add_widget(self.map_view)
                self.lbl_mapa_status = Label(text="Aguardando localização GPS...", size_hint_y=None, height=36)
                mapa_layout.add_widget(self.lbl_mapa_status)
            except Exception as exc:
                self.map_view = None
                mapa_layout.add_widget(Label(text=f"Não foi possível iniciar o mapa: {exc}\nVerifique a conexão com a internet."))
        else:
            mapa_layout.add_widget(Label(text="Mapa não disponível nesta compilação.\nInclua kivy_garden.mapview nos requisitos do Buildozer e recompile."))
        mapa_tab.add_widget(mapa_layout)

    def _arquivo_icone_marcador(self, cor):
        return os.path.join(os.path.dirname(os.path.abspath(__file__)), f"marcador_{cor}.png")

    def _classificar_cor_rms(self, rms, valores=None):
        """Cores comparativas por quartis dos RMS observados na coleta (não são limites absolutos validados)."""
        if rms is None:
            return "cinza"
        valores = [float(v) for v in (valores if valores is not None else self.map_rms_values) if v is not None]
        if not valores:
            return "cinza"
        ordenados = sorted(valores)
        n = len(ordenados)
        q1 = ordenados[max(0, math.ceil(0.25 * n) - 1)]
        q2 = ordenados[max(0, math.ceil(0.50 * n) - 1)]
        q3 = ordenados[max(0, math.ceil(0.75 * n) - 1)]
        valor = float(rms)
        if valor <= q1:
            return "verde"
        if valor <= q2:
            return "amarelo"
        if valor <= q3:
            return "laranja"
        return "vermelho"

    def _atualizar_cores_marcadores(self):
        """Recalcula as cores dos pontos para que representem o RMS relativo da coleta."""
        if not self.map_marker_records:
            return
        valores = [rms for _, rms in self.map_marker_records if rms is not None]
        for marker, rms in self.map_marker_records:
            try:
                marker.source = self._arquivo_icone_marcador(self._classificar_cor_rms(rms, valores))
            except Exception:
                pass

    def _limpar_marcadores_mapa(self):
        if self.map_view is not None:
            for marker in self.map_markers:
                try:
                    self.map_view.remove_marker(marker)
                except Exception:
                    pass
        self.map_markers = []
        self.map_marker_records = []
        self.map_rms_values = []
        self.ultimo_ponto_mapa = None

    def _executar_atualizacao_mapa(self, dt):
        self._map_update_event = None
        self._atualizar_mapa()

    def _atualizar_mapa(self, dt=None):
        if self.map_view is None or self.gps_lat is None or self.gps_lon is None:
            return
        agora_mapa = time.monotonic()
        decorrido = agora_mapa - self.ultimo_refresh_mapa
        if decorrido < 1.0:
            if self._map_update_event is None:
                self._map_update_event = Clock.schedule_once(self._executar_atualizacao_mapa, max(0.05, 1.0 - decorrido))
            return
        self.ultimo_refresh_mapa = agora_mapa
        try:
            # Mantém a câmera acompanhando a posição mais recente do GPS.
            self.map_view.center_on(self.gps_lat, self.gps_lon)
            if self.lbl_mapa_status:
                self.lbl_mapa_status.text = (
                    f"GPS: {self.gps_lat:.6f}, {self.gps_lon:.6f} | "
                    f"Vel.: {self.fmt(None if self.gps_speed is None else self.gps_speed * 3.6)} km/h | "
                    f"Precisão: {self.fmt(self.gps_accuracy)} m | RMS: {self.fmt(self.rms_magnitude)} m/s²"
                )

            # Marcadores apenas durante deslocamento, com posição recente e GPS confiável.
            if not self.gravando or MapMarker is None:
                return
            if self.gps_speed is None or self.gps_speed * 3.6 < self.velocidade_minima_mapa_kmh:
                return
            if self.gps_accuracy is None or self.gps_accuracy > self.precisao_maxima_mapa_m:
                return
            if self.gps_timestamp is None or time.time() - self.gps_timestamp > self.idade_maxima_gps_mapa_s:
                return
            atual = (float(self.gps_lat), float(self.gps_lon))
            if self.ultimo_ponto_mapa is not None:
                distancia = self._distancia_m(
                    self.ultimo_ponto_mapa[0], self.ultimo_ponto_mapa[1],
                    atual[0], atual[1]
                )
                if distancia < 10.0:
                    return
            rms_ponto = self.rms_magnitude
            if rms_ponto is not None:
                self.map_rms_values.append(float(rms_ponto))
                # Mantém histórico de cores limitado; evita crescimento de memória em coletas longas.
                if len(self.map_rms_values) > self.max_marcadores_mapa:
                    self.map_rms_values.pop(0)
            cor = self._classificar_cor_rms(rms_ponto, self.map_rms_values)
            marker = RMSMapMarker(
                rms_value=None if rms_ponto is None else float(rms_ponto),
                lat=atual[0], lon=atual[1],
                source=self._arquivo_icone_marcador(cor),
                size=(10, 10), size_hint=(None, None)
            )
            marker.anchor_x = 0.5
            marker.anchor_y = 0.5
            self.map_view.add_marker(marker)
            self.map_markers.append(marker)
            self.map_marker_records.append((marker, rms_ponto))
            self.ultimo_ponto_mapa = atual
            while len(self.map_markers) > self.max_marcadores_mapa:
                antigo = self.map_markers.pop(0)
                try:
                    self.map_view.remove_marker(antigo)
                except Exception:
                    pass
                if self.map_marker_records:
                    self.map_marker_records.pop(0)
        except Exception as exc:
            if getattr(self, "lbl_mapa_status", None):
                self.lbl_mapa_status.text = f"Erro ao atualizar mapa: {exc}"

    def _atualizar_resultados(self):
        # Compatibilidade com chamadas antigas; a aba Resultados foi removida.
        return

    def limpar_dados_memoria(self):
        if self.gravando:
            self.ids.lbl_registro.text = "Pare a coleta antes de limpar os dados."
            return
        self.dados_brutos = []
        self.segmentos_finalizados = []
        self.segmento_atual = None
        self.total_amostras = 0
        self.distancia_acumulada_m = 0.0
        self.caminho_temporario = None
        self.caminho_resumo_temporario = None
        self.ids.lbl_registro.text = "Referências da coleta atual limpas."
        self.ids.lbl_caminho.text = ""

    def salvar_csvs_sob_demanda(self):
        if self.gravando:
            self.ids.lbl_registro.text = "Pare a coleta antes de salvar os CSVs."
            return
        if not self.caminho_temporario or not os.path.isfile(self.caminho_temporario):
            self.ids.lbl_registro.text = "Não há dados para salvar. Faça uma coleta primeiro."
            return
        try:
            caminho_resumo = self._gerar_csv_resumo_segmentos()
            destino_bruto = self._salvar_arquivo_na_pasta_downloads(self.caminho_temporario)
            destino_resumo = self._salvar_arquivo_na_pasta_downloads(caminho_resumo)
            if destino_bruto and destino_resumo:
                self.coleta_pendente_exportacao = False
                self.ids.lbl_caminho.text = "2 CSVs salvos em Downloads/RegistroGPS/"
                self.ids.lbl_registro.text = "CSV completo e resumo dos segmentos salvos com sucesso."
            else:
                self.ids.lbl_caminho.text = "Arquivos mantidos no armazenamento privado do app; falha ao copiar um ou ambos."
                self.ids.lbl_registro.text = "Não foi possível exportar os CSVs. Tente novamente."
        except Exception as exc:
            self.ids.lbl_registro.text = f"Erro ao salvar CSVs: {exc}"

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
            # Atualiza também a aba Mapa quando a localização vem do
            # Android LocationManager (caminho usado no Android).
            Clock.schedule_once(lambda dt: self._atualizar_mapa(), 0)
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
            self._atualizar_mapa()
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

    # ---------- SEGMENTAÇÃO POR DISTÂNCIA ----------
    def _novo_segmento(self, segmento_id):
        inicio = segmento_id * self.segmento_tamanho_m
        return {
            "segmento_id": segmento_id,
            "distancia_inicio_m": inicio,
            "distancia_fim_m": inicio + self.segmento_tamanho_m,
            "rms_valores": [],
            "velocidade_soma": 0.0, "velocidade_n": 0,
            "latitude_soma": 0.0, "latitude_n": 0,
            "longitude_soma": 0.0, "longitude_n": 0,
            "amostras": 0,
        }

    def _fechar_segmento_atual(self):
        seg = self.segmento_atual
        if not seg or seg["amostras"] == 0:
            self.segmento_atual = None
            return
        vals = seg["rms_valores"]
        if vals:
            ordenados = sorted(vals)
            p90 = ordenados[min(len(ordenados) - 1, math.ceil(0.90 * len(ordenados)) - 1)]
            media = statistics.fmean(vals)
            mediana = statistics.median(vals)
            desvio = statistics.pstdev(vals) if len(vals) > 1 else 0.0
        else:
            media = mediana = desvio = p90 = None
        self.segmentos_finalizados.append({
            "segmento_id": seg["segmento_id"],
            "distancia_inicio_m": seg["distancia_inicio_m"],
            "distancia_fim_m": min(seg["distancia_fim_m"], self.distancia_acumulada_m),
            "amostras": seg["amostras"],
            "amostras_com_rms": len(vals),
            "rms_medio_m_s2": media,
            "rms_mediano_m_s2": mediana,
            "rms_desvio_padrao_m_s2": desvio,
            "rms_p90_m_s2": p90,
            "velocidade_media_m_s": seg["velocidade_soma"] / seg["velocidade_n"] if seg["velocidade_n"] else None,
            "latitude_media": seg["latitude_soma"] / seg["latitude_n"] if seg["latitude_n"] else None,
            "longitude_media": seg["longitude_soma"] / seg["longitude_n"] if seg["longitude_n"] else None,
        })
        self.segmento_atual = None

    def _registrar_amostra_segmento(self, rms, agora):
        # Usa a velocidade fornecida pelo GPS (m/s), integrando-a no tempo.
        if self.ultimo_tempo_distancia is not None:
            dt = agora - self.ultimo_tempo_distancia
            gps_recente = self.gps_timestamp is not None and (time.time() - self.gps_timestamp) <= 2.5
            if 0 < dt <= 1.0 and gps_recente and self.gps_speed is not None:
                self.distancia_acumulada_m += max(0.0, self.gps_speed) * dt
        self.ultimo_tempo_distancia = agora
        novo_id = int(self.distancia_acumulada_m // self.segmento_tamanho_m)
        if self.segmento_atual is None:
            self.segmento_atual_id = novo_id
            self.segmento_atual = self._novo_segmento(novo_id)
        elif novo_id != self.segmento_atual_id:
            self._fechar_segmento_atual()
            self.segmento_atual_id = novo_id
            self.segmento_atual = self._novo_segmento(novo_id)
        seg = self.segmento_atual
        seg["amostras"] += 1
        if rms is not None:
            # Limita o histórico em RAM por segmento; o CSV bruto continua completo a 20 Hz.
            # Sem limite, ficar parado por muito tempo acumulava listas enormes e podia fechar o app.
            if len(seg["rms_valores"]) < 500:
                seg["rms_valores"].append(float(rms))
        if self.gps_speed is not None and self.gps_timestamp is not None and (time.time() - self.gps_timestamp) <= 2.5:
            seg["velocidade_soma"] += float(self.gps_speed)
            seg["velocidade_n"] += 1
        if self.gps_lat is not None:
            seg["latitude_soma"] += float(self.gps_lat)
            seg["latitude_n"] += 1
        if self.gps_lon is not None:
            seg["longitude_soma"] += float(self.gps_lon)
            seg["longitude_n"] += 1

    def _gerar_csv_resumo_segmentos(self):
        nome_base = os.path.basename(self.caminho_temporario or "coleta.csv")
        nome = nome_base.replace(".csv", "_resumo_segmentos.csv")
        self.caminho_resumo_temporario = os.path.join(App.get_running_app().user_data_dir, nome)
        with open(self.caminho_resumo_temporario, "w", newline="", encoding="utf-8") as f:
            campos = ["segmento_id", "distancia_inicio_m", "distancia_fim_m", "amostras", "amostras_com_rms", "rms_medio_m_s2", "rms_mediano_m_s2", "rms_desvio_padrao_m_s2", "rms_p90_m_s2", "velocidade_media_m_s", "latitude_media", "longitude_media"]
            writer = csv.DictWriter(f, fieldnames=campos)
            writer.writeheader()
            for seg in self.segmentos_finalizados:
                writer.writerow({k: ("" if seg.get(k) is None else f"{seg[k]:.6f}" if isinstance(seg.get(k), float) else seg.get(k)) for k in campos})
        return self.caminho_resumo_temporario

    # ---------- LEITURA / CSV ----------
    def get_acceleration(self, dt):
        if not self.sensor_ativo:
            return

        try:
            acceleration = accelerometer.acceleration
            if not acceleration or len(acceleration) < 3:
                return
            if any(v is None for v in acceleration[:3]):
                return

            x, y, z = [float(v) for v in acceleration[:3]]
            now = time.monotonic()
            current = {"x": x, "y": y, "z": z}

            # Filtro passa-alta IIR de primeira ordem, fc = 1 Hz,
            # aplicado separadamente aos eixos X, Y e Z.
            if self.hp_prev_time is None:
                filtered = {"x": 0.0, "y": 0.0, "z": 0.0}
            else:
                sample_dt = now - self.hp_prev_time
                if sample_dt <= 0:
                    sample_dt = 0.05
                rc = 1.0 / (2.0 * math.pi * self.hp_cutoff_hz)
                alpha = rc / (rc + sample_dt)
                filtered = {}
                for axis in ("x", "y", "z"):
                    previous_input = self.hp_prev_input[axis]
                    previous_output = self.hp_prev_output[axis]
                    if previous_input is None:
                        filtered[axis] = 0.0
                    else:
                        filtered[axis] = alpha * (
                            previous_output + current[axis] - previous_input
                        )

            self.hp_prev_input = current
            self.hp_prev_output = filtered.copy()
            self.hp_prev_time = now

            # Magnitude mantida apenas como dado informativo; não participa do RMS.
            filtered_magnitude = math.sqrt(
                filtered["x"] ** 2 + filtered["y"] ** 2 + filtered["z"] ** 2
            )
            magnitude = math.sqrt(x*x + y*y + z*z)

            # RMS móvel calculado EXCLUSIVAMENTE com as últimas 20 amostras do eixo Z filtrado.
            self.rms_window.append(filtered["z"])
            if len(self.rms_window) > self.rms_window_size:
                self.rms_window.pop(0)

            if len(self.rms_window) == self.rms_window_size:
                self.rms_magnitude = math.sqrt(
                    sum(value * value for value in self.rms_window)
                    / self.rms_window_size
                )
                rms_text = f"RMS eixo Z (20 amostras): {self.rms_magnitude:.4f} m/s²"
            else:
                self.rms_magnitude = None
                rms_text = f"RMS eixo Z: aguardando {self.rms_window_size - len(self.rms_window)} amostras"

            # A leitura e o cálculo continuam a 20 Hz; a tela é redesenhada no máximo 4 vezes/s.
            if now >= self.proxima_atualizacao_ui:
                self.ids.lbl_dados.text = (
                    f"Eixo X: {x:7.2f} m/s²\n"
                    f"Eixo Y: {y:7.2f} m/s²\n"
                    f"Eixo Z: {z:7.2f} m/s²"
                )
                self.ids.lbl_magnitude.text = f"Magnitude: {magnitude:.2f} m/s²"
                if "lbl_rms" in self.ids:
                    self.ids.lbl_rms.text = rms_text
                self.ids.lbl_acel_status.text = "Acelerômetro: DADOS RECEBIDOS"
                self.proxima_atualizacao_ui = now + 0.25

            if self.gravando:
                if self.modo_coleta == "completa":
                    self._registrar_amostra_segmento(self.rms_magnitude, time.monotonic())
                tempo = time.time() - self.inicio_gravacao
                linha = [
                    f"{tempo:.3f}", f"{x:.4f}", f"{y:.4f}", f"{z:.4f}", f"{magnitude:.4f}",
                    f"{filtered['x']:.4f}", f"{filtered['y']:.4f}", f"{filtered['z']:.4f}",
                    f"{filtered_magnitude:.4f}", "" if self.rms_magnitude is None else f"{self.rms_magnitude:.4f}",
                    "" if self.gps_lat is None else f"{self.gps_lat:.8f}",
                    "" if self.gps_lon is None else f"{self.gps_lon:.8f}",
                    "" if self.gps_alt is None else f"{self.gps_alt:.3f}",
                    "" if self.gps_speed is None else f"{self.gps_speed:.4f}",
                    "" if self.gps_accuracy is None else f"{self.gps_accuracy:.3f}",
                    f"{self.distancia_acumulada_m:.3f}", str(self.segmento_atual_id),
                    f"{self.distancia_acumulada_m - self.segmento_atual_id * self.segmento_tamanho_m:.3f}"
                ]
                if self.modo_coleta == "completa" and self.writer_coleta is not None:
                    self.writer_coleta.writerow(linha)
                    self.linhas_desde_flush += 1
                    # Força os dados ao armazenamento aproximadamente a cada segundo.
                    if self.linhas_desde_flush >= 20 or time.monotonic() - self.ultimo_flush >= 1.0:
                        self.arquivo_coleta.flush()
                        self.linhas_desde_flush = 0
                        self.ultimo_flush = time.monotonic()
                self.total_amostras += 1
                if now >= getattr(self, "proxima_atualizacao_status", 0.0):
                    self.ids.lbl_registro.text = (
                        f"Coletando: {self.total_amostras} amostras | "
                        f"GPS: {'OK' if self.gps_lat is not None else 'aguardando'} | dados sendo registrados"
                    )
                    self.proxima_atualizacao_status = now + 1.0

        except Exception as e:
            self.ids.lbl_acel_status.text = "Acelerômetro: erro na leitura"
            if not self.gravando:
                self.ids.lbl_registro.text = f"Erro na leitura: {e}"

    def iniciar_gravacao(self, modo="completa"):
        if not self.sensor_ativo:
            self.ids.lbl_registro.text = "Acelerômetro não está disponível."
            return
        try:
            # Não sobrescreve uma coleta anterior ainda não exportada.
            if self.gravando:
                self.ids.lbl_registro.text = "Já existe uma sessão em andamento. Pare-a antes de iniciar outra."
                return
            if getattr(self, "coleta_pendente_exportacao", False):
                self.ids.lbl_registro.text = "Salve a coleta anterior antes de iniciar outra, para não perder os dados."
                return
            self.modo_coleta = modo
            self.nome_csv_atual = time.strftime("acelerometro_gps_%Y%m%d_%H%M%S.csv")
            self._limpar_marcadores_mapa()
            self.dados_brutos = []
            self.inicio_gravacao = time.time()
            self.total_amostras = 0
            self.distancia_acumulada_m = 0.0
            self.ultimo_tempo_distancia = None
            self.segmento_atual_id = 0
            self.segmento_atual = self._novo_segmento(0)
            self.segmentos_finalizados = []
            self.caminho_resumo_temporario = None
            self.hp_prev_input = {"x": None, "y": None, "z": None}
            self.hp_prev_output = {"x": 0.0, "y": 0.0, "z": 0.0}
            self.hp_prev_time = None
            self.rms_window = []
            self.rms_magnitude = None
            self.proxima_atualizacao_status = 0.0
            self.caminho_temporario = None
            self.arquivo_coleta = None
            self.writer_coleta = None
            if modo == "completa":
                app = App.get_running_app()
                self.caminho_temporario = os.path.join(app.user_data_dir, self.nome_csv_atual)
                campos = ["tempo_s", "aceleracao_x_m_s2", "aceleracao_y_m_s2", "aceleracao_z_m_s2", "magnitude_m_s2", "aceleracao_x_filtrada_hp_1hz_m_s2", "aceleracao_y_filtrada_hp_1hz_m_s2", "aceleracao_z_filtrada_hp_1hz_m_s2", "magnitude_filtrada_hp_1hz_m_s2", "rms_eixo_z_filtrado_hp_1hz_20_amostras_m_s2", "gps_latitude", "gps_longitude", "gps_altitude_m", "gps_velocidade_m_s", "gps_precisao_m", "distancia_acumulada_estimada_m", "segmento_id_10m", "distancia_dentro_segmento_m"]
                self.arquivo_coleta = open(self.caminho_temporario, "w", newline="", encoding="utf-8")
                self.writer_coleta = csv.writer(self.arquivo_coleta)
                self.writer_coleta.writerow(campos)
                self.arquivo_coleta.flush()
                self.linhas_desde_flush = 0
                self.ultimo_flush = time.monotonic()
                self.coleta_pendente_exportacao = True
            self.gravando = True
            self.ids.btn_gravar.text = "PARAR COLETA COMPLETA" if modo == "completa" else "PARAR TESTE DO MAPA"
            self.ids.lbl_registro.text = ("Coleta completa iniciada. Dados serão registrados em CSV." if modo == "completa" else "Teste do mapa iniciado. Amostras temporárias não serão salvas em CSV.")
            self.ids.lbl_caminho.text = ""
        except Exception as e:
            self.gravando = False
            self.writer_coleta = None
            if self.arquivo_coleta is not None:
                try: self.arquivo_coleta.close()
                except Exception: pass
            self.arquivo_coleta = None
            self.ids.lbl_registro.text = f"Erro ao iniciar coleta: {e}"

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
        modo_finalizado = self.modo_coleta
        self.gravando = False
        try:
            if modo_finalizado == "completa":
                self._fechar_segmento_atual()
            if self.arquivo_coleta is not None:
                self.arquivo_coleta.flush()
                self.arquivo_coleta.close()
            self.arquivo_coleta = None
            self.writer_coleta = None
            self._atualizar_cores_marcadores()
            if modo_finalizado == "completa":
                self.ids.lbl_registro.text = (
                    f"Coleta completa parada: {self.total_amostras} amostras | "
                    f"{len(self.segmentos_finalizados)} segmentos. Toque em SALVAR CSVs para exportar."
                )
                self.ids.lbl_caminho.text = "Dados registrados no armazenamento do app; aguardando exportação."
            else:
                self.ids.lbl_registro.text = f"Teste do mapa finalizado: {len(self.map_markers)} marcadores visíveis. Nenhum CSV foi criado."
                self.ids.lbl_caminho.text = "Teste do mapa: dados temporários descartados."
        except Exception as e:
            self.ids.lbl_registro.text = f"Erro ao finalizar coleta: {e}"
        finally:
            self.ids.btn_gravar.text = "INICIAR COLETA COMPLETA"

    def iniciar_teste_mapa(self):
        if self.gravando:
            self.ids.lbl_registro.text = "Pare a sessão atual antes de iniciar outro modo."
            return
        self.iniciar_gravacao(modo="mapa")

    def alternar_gravacao(self):
        if self.gravando:
            self.parar_gravacao()
        else:
            self.iniciar_gravacao(modo="completa")

    def disable_sensor(self):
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
        tabs = TabbedPanel(do_default_tab=False, tab_width=Window.width / 2.0, background_color=(0.07, 0.10, 0.15, 1))
        coleta_tab = TabbedPanelItem(text="Coleta")
        mapa_tab = TabbedPanelItem(text="Mapa")
        self.screen = AccelerometerScreen()
        coleta_tab.add_widget(self.screen)
        tabs.add_widget(coleta_tab)
        tabs.add_widget(mapa_tab)
        self.screen.configurar_abas(mapa_tab)
        tabs.default_tab = coleta_tab
        tabs.switch_to(coleta_tab)
        return tabs

    def on_resume(self):
        self._ativar_tela_cheia_android()
        if hasattr(self, "screen"):
            Clock.schedule_once(lambda dt: self.screen.verificar_gps_ao_voltar(), 0.5)

    def on_stop(self):
        if hasattr(self, "screen"):
            self.screen.disable_sensor()


if __name__ == "__main__":
    AccelerometerApp().run()
