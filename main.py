from kivy.app import App
from kivy.clock import Clock
from kivy.properties import StringProperty
from kivy.uix.boxlayout import BoxLayout
from plyer import accelerometer


class MainLayout(BoxLayout):
    x_value = StringProperty("0.00")
    y_value = StringProperty("0.00")
    z_value = StringProperty("0.00")
    magnitude = StringProperty("0.00")
    status = StringProperty("Iniciando acelerômetro...")

    def start_accelerometer(self):
        try:
            accelerometer.enable()
            self.status = "Acelerômetro ativo"
        except Exception as e:
            self.status = "Acelerômetro indisponível"
            print("Erro ao iniciar acelerômetro:", e)

    def update_accelerometer(self, dt):
        try:
            value = accelerometer.acceleration

            if value and len(value) >= 3:
                x = value[0] if value[0] is not None else 0.0
                y = value[1] if value[1] is not None else 0.0
                z = value[2] if value[2] is not None else 0.0

                self.x_value = f"{x:.2f}"
                self.y_value = f"{y:.2f}"
                self.z_value = f"{z:.2f}"

                import math
                self.magnitude = f"{math.sqrt(x*x + y*y + z*z):.2f}"

                self.status = "Acelerômetro ativo"
        except Exception as e:
            print("Erro na leitura:", e)

    def on_kv_post(self, base_widget):
        self.start_accelerometer()
        Clock.schedule_interval(self.update_accelerometer, 0.1)


class AcelerometroApp(App):
    title = "Teste Acelerometro"

    def build(self):
        return MainLayout()

    def on_stop(self):
        try:
            accelerometer.disable()
        except Exception:
            pass


if __name__ == "__main__":
    AcelerometroApp().run()
