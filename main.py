from kivy.app import App
from kivy.uix.boxlayout import BoxLayout
from kivy.clock import Clock
import math
import random
import sys

PLATAFORMA_ANDROID = sys.platform == "android"

if PLATAFORMA_ANDROID:
    try:
        from plyer import accelerometer, gps
    except ImportError:
        PLATAFORMA_ANDROID = False

if PLATAFORMA_ANDROID:
    try:
        from android.permissions import request_permissions, Permission
    except ImportError:
        request_permissions = None


class AccelerometerScreen(BoxLayout):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)

        self.sensor_ativo = False
        self.gps_ativo = False
        self.lat = None
        self.lon = None
        self.alt = None
        self.speed = None

        if PLATAFORMA_ANDROID:
            self.iniciar_sensores()
        else:
            Clock.schedule_interval(self.simular_aceleracao, 1.0 / 20)
            Clock.schedule_interval(self.simular_gps, 1.0)
            self.ids.lbl_status.text = "Status: Simulação (PC)"

    def iniciar_sensores(self):
        try:
            if request_permissions:
                request_permissions([
                    Permission.ACCESS_FINE_LOCATION,
                    Permission.ACCESS_COARSE_LOCATION
                ])

            accelerometer.enable()
            Clock.schedule_interval(self.get_acceleration, 1.0 / 20)
            self.sensor_ativo = True
            self.ids.lbl_status.text = "Acelerômetro: ativo"
        except Exception:
            self.ids.lbl_status.text = "Acelerômetro: erro ao iniciar"

        try:
            gps.configure(
                on_location=self.on_location,
                on_status=self.on_gps_status
            )
            gps.start(minTime=1000, minDistance=0)
            self.gps_ativo = True
            self.ids.lbl_gps_status.text = "GPS: procurando sinal..."
        except Exception:
            self.ids.lbl_gps_status.text = "GPS: erro ao iniciar"

    def get_acceleration(self, dt):
        if not self.sensor_ativo:
            return
        try:
            val = accelerometer.acceleration
            if val and val != (None, None, None):
                self.atualizar_aceleracao(*val)
            else:
                self.ids.lbl_dados.text = "Aguardando acelerômetro..."
        except Exception:
            self.ids.lbl_dados.text = "Erro na leitura do acelerômetro"

    def atualizar_aceleracao(self, x, y, z):
        magnitude = math.sqrt(x**2 + y**2 + z**2)
        self.ids.lbl_dados.text = (
            f"Eixo X: {x:6.2f} m/s²\n"
            f"Eixo Y: {y:6.2f} m/s²\n"
            f"Eixo Z: {z:6.2f} m/s²"
        )
        self.ids.lbl_magnitude.text = f"Magnitude: {magnitude:.2f} m/s²"

    def on_location(self, **kwargs):
        self.lat = kwargs.get("lat")
        self.lon = kwargs.get("lon")
        self.alt = kwargs.get("altitude")
        self.speed = kwargs.get("speed")

        lat = "—" if self.lat is None else f"{self.lat:.6f}"
        lon = "—" if self.lon is None else f"{self.lon:.6f}"
        alt = "—" if self.alt is None else f"{self.alt:.1f} m"
        speed = "—" if self.speed is None else f"{self.speed:.2f} m/s"

        self.ids.lbl_gps.text = (
            f"Latitude: {lat}\n"
            f"Longitude: {lon}\n"
            f"Altitude: {alt}\n"
            f"Velocidade GPS: {speed}"
        )
        self.ids.lbl_gps_status.text = "GPS: sinal recebido"

    def on_gps_status(self, stype, status):
        self.ids.lbl_gps_status.text = f"GPS: {status}"

    def simular_aceleracao(self, dt):
        x = random.uniform(-2.0, 2.0)
        y = random.uniform(9.0, 10.5)
        z = random.uniform(-1.0, 1.0)
        self.atualizar_aceleracao(x, y, z)

    def simular_gps(self, dt):
        self.lat = -21.7642 + random.uniform(-0.0001, 0.0001)
        self.lon = -43.3503 + random.uniform(-0.0001, 0.0001)
        self.alt = 680.0
        self.speed = random.uniform(0, 15)
        self.on_location(
            lat=self.lat,
            lon=self.lon,
            altitude=self.alt,
            speed=self.speed
        )

    def on_stop(self):
        if PLATAFORMA_ANDROID:
            try:
                if self.sensor_ativo:
                    accelerometer.disable()
            except Exception:
                pass
            try:
                if self.gps_ativo:
                    gps.stop()
            except Exception:
                pass


class AccelerometerApp(App):
    def build(self):
        return AccelerometerScreen()


if __name__ == "__main__":
    AccelerometerApp().run()
