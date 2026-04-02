import sys
import os
import traceback

log_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "error.log")
f = open(log_path, 'a', encoding='utf-8')
sys.stderr = f
sys.stdout = f

def exc_handler(exctype, value, tb):
    print("КРИТИЧЕСКАЯ ОШИБКА:", file=f)
    traceback.print_exception(exctype, value, tb, file=f)
    f.flush()
sys.excepthook = exc_handler

import json
import keyboard
from PyQt6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, 
                             QHBoxLayout, QLabel, QSlider, QComboBox, 
                             QPushButton, QSystemTrayIcon, QMenu, QLineEdit, QCheckBox,
                             QFileDialog)
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QIcon, QAction

from audio_engine import AudioEngine

CONFIG_FILE = "config.json"

class EQApp(QMainWindow):
    apply_preset_signal = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.apply_preset_signal.connect(self.apply_preset)
        self.engine = AudioEngine()
        self.config = {
            "input_device": None,
            "output_device": None,
            "monitor_device": None,
            "monitor_enabled": False,
            "gains": [0.0]*10,
            "hotkey": "F9",
            "bypass": False,
            "pitch_shift": 0.0,
            "formant_shift": 0.0,
            "low_cut": 0.0,
            "high_shelf": 0.0,
            "vst_path": ""
        }
        
        self.presets_data = {}
        if os.path.exists("presets.json"):
            try:
                with open("presets.json", "r", encoding="utf-8") as pf:
                    self.presets_data = json.load(pf)
            except Exception as e:
                print("Error loading presets.json:", e)
                
        self.load_config()
        
        self.bypass_state = self.config["bypass"]
        self.engine.bypass = self.bypass_state
        self.engine.enable_monitor = self.config.get("monitor_enabled", False)
        self.engine.set_gains(self.config["gains"])
        self.engine.set_params(
            self.config.get("pitch_shift", 0.0),
            self.config.get("formant_shift", 0.0),
            self.config.get("gate_threshold", -100.0),
            self.config.get("low_cut", 0.0),
            self.config.get("high_shelf", 0.0)
        )
        if self.config.get("vst_path"):
            self.engine.set_vst(self.config["vst_path"])
        
        self.init_ui()
        self.init_tray()
        self.setup_hotkey()
        
        if self.config["input_device"] is not None and self.config["output_device"] is not None:
            self.start_audio()
            
    def load_config(self):
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, 'r') as f:
                    self.config.update(json.load(f))
            except Exception as e:
                print("Config error:", e)
                
    def save_config(self):
        with open(CONFIG_FILE, 'w') as f:
            json.dump(self.config, f)
            
    def init_ui(self):
        self.setWindowTitle("Virtual Voice EQ")
        self.resize(800, 500)
        
        main_widget = QWidget()
        layout = QVBoxLayout()
        
        # Настройки устройств
        dev_layout = QHBoxLayout()
        
        in_layout = QVBoxLayout()
        in_layout.addWidget(QLabel("Мой микрофон (Вход):"))
        self.input_combo = QComboBox()
        in_layout.addWidget(self.input_combo)
        dev_layout.addLayout(in_layout)
        
        out_layout = QVBoxLayout()
        out_layout.addWidget(QLabel("Виртуальный Кабель (Выход):"))
        self.output_combo = QComboBox()
        out_layout.addWidget(self.output_combo)
        dev_layout.addLayout(out_layout)
        
        # Мониторинг временно скрыт
        self.monitor_combo = QComboBox()
        self.monitor_combo.hide()
        
        layout.addLayout(dev_layout)
        
        self.populate_devices()
        
        # Ползунки эквалайзера (10 полос)
        eq_layout = QHBoxLayout()
        self.sliders = []
        self.val_labels = []
        
        for i, freq in enumerate(self.engine.frequencies):
            vbox = QVBoxLayout()
            
            lbl = QLabel(f"{freq}Hz")
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            
            slider = QSlider(Qt.Orientation.Vertical)
            slider.setRange(-20, 20)
            slider.setValue(int(self.config["gains"][i]))
            slider.setTickPosition(QSlider.TickPosition.TicksBothSides)
            slider.setTickInterval(5)
            slider.setInvertedAppearance(False)
            
            slider.valueChanged.connect(self.on_eq_change)
            self.sliders.append(slider)
            
            val_lbl = QLabel(f"{slider.value()} dB")
            val_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.val_labels.append(val_lbl)
            
            vbox.addWidget(val_lbl)
            vbox.addWidget(slider)
            vbox.addWidget(lbl)
            
            eq_layout.addLayout(vbox)
            
        layout.addLayout(eq_layout)
        
        # Дополнительные эффекты
        fx_layout = QHBoxLayout()
        self.pitch_slider = self.create_fx_slider("Pitch", -12, 12, int(self.config.get("pitch_shift", 0.0)), fx_layout, interval=1)
        self.formant_slider = self.create_fx_slider("Formant", -12, 12, int(self.config.get("formant_shift", 0.0)), fx_layout, interval=1)
        self.gate_slider = self.create_fx_slider("Gate", -100, 0, int(self.config.get("gate_threshold", -100.0)), fx_layout, interval=5)
        self.lowcut_slider = self.create_fx_slider("Low-cut HZ", 0, 500, int(self.config.get("low_cut", 0.0)), fx_layout, interval=10)
        self.highshelf_slider = self.create_fx_slider("Hi-shelf dB", -20, 20, int(self.config.get("high_shelf", 0.0)), fx_layout, interval=1)
        layout.addLayout(fx_layout)
        
        # Пресеты
        preset_layout = QHBoxLayout()
        preset_layout.addWidget(QLabel("Пресеты стилей (работают из presets.json):"))
        
        for p_key, p_val in self.presets_data.items():
            btn = QPushButton(f"{p_val['name']} ({p_val['hotkey']})")
            
            # Замыкание для коллбека в цикле
            def make_click_handler(k):
                return lambda: self.apply_preset(k)
                
            btn.clicked.connect(make_click_handler(p_key))
            preset_layout.addWidget(btn)
        
        layout.addLayout(preset_layout)
        
        # Горячая клавиша и статус
        hk_layout = QHBoxLayout()
        hk_layout.addWidget(QLabel("Вкл/Выкл EQ:"))
        
        self.hk_input = QLineEdit(self.config["hotkey"])
        self.hk_input.setFixedWidth(80)
        hk_layout.addWidget(self.hk_input)
        
        hk_btn = QPushButton("Сохранить клавишу")
        hk_btn.clicked.connect(self.update_hotkey)
        hk_layout.addWidget(hk_btn)
        
        self.status_lbl = QLabel()
        self.update_status_label()
        hk_layout.addWidget(self.status_lbl)
        
        # Мониторинг временно скрыт
        self.monitor_check = QCheckBox("Слушать себя (Мониторинг)")
        self.monitor_check.hide()
        self.config["monitor_enabled"] = False
        self.engine.enable_monitor = False
        
        layout.addLayout(hk_layout)
        
        # Выбор VST
        vst_layout = QHBoxLayout()
        vst_btn = QPushButton("Выбрать VST3 плагин (AutoTune, Форманта и др.)")
        vst_btn.clicked.connect(self.choose_vst)
        vst_layout.addWidget(vst_btn)
        
        self.vst_lbl = QLabel(self.config.get("vst_path", "VST не выбран"))
        vst_layout.addWidget(self.vst_lbl)
        layout.addLayout(vst_layout)
        
        start_btn = QPushButton("Применить настройки и перезапустить звук")
        start_btn.clicked.connect(self.start_audio)
        layout.addWidget(start_btn)
        
        main_widget.setLayout(layout)
        self.setCentralWidget(main_widget)
        
    def choose_vst(self):
        path, _ = QFileDialog.getOpenFileName(self, "Выбрать VST3 Плагин", "", "VST3 Files (*.vst3)")
        if path:
            self.config["vst_path"] = path
            self.vst_lbl.setText(path)
            self.save_config()
            self.engine.set_vst(path)
            
    def create_fx_slider(self, label, min_val, max_val, current_val, parent_layout, interval=1):
        vbox = QVBoxLayout()
        lbl = QLabel(label)
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        slider = QSlider(Qt.Orientation.Vertical)
        slider.setRange(min_val, max_val)
        slider.setValue(current_val)
        slider.setTickPosition(QSlider.TickPosition.TicksBothSides)
        slider.setTickInterval(interval)
        
        val_lbl = QLabel(str(slider.value()))
        val_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        # Custom closure wrapper
        def make_update(sl, vl):
            def update_val():
                vl.setText(str(sl.value()))
                self.on_fx_change()
            return update_val
            
        slider.valueChanged.connect(make_update(slider, val_lbl))
        
        vbox.addWidget(val_lbl)
        vbox.addWidget(slider)
        vbox.addWidget(lbl)
        
        parent_layout.addLayout(vbox)
        return slider

    def apply_preset(self, preset_name):
        if preset_name not in self.presets_data:
            return
            
        p = self.presets_data[preset_name]
        pitch = p.get("pitch", 0.0)
        gate = p.get("gate", -100.0)
        low_cut = p.get("low_cut", 20.0)
        high_shelf = p.get("high_shelf", 0.0)
        gains = p.get("gains", [0.0] * 10)
            
        # Блокируем авто-сигналы от ползунков, чтобы не спамить движок
        self.pitch_slider.blockSignals(True)
        self.gate_slider.blockSignals(True)
        self.lowcut_slider.blockSignals(True)
        self.highshelf_slider.blockSignals(True)
        
        self.pitch_slider.setValue(int(pitch))
        self.gate_slider.setValue(int(gate))
        self.lowcut_slider.setValue(int(low_cut))
        self.highshelf_slider.setValue(int(high_shelf))
        
        # Не забываем обновить ручками метки
        self.pitch_slider.parentWidget().findChildren(QLabel)[0].setText(str(int(pitch)))
        self.gate_slider.parentWidget().findChildren(QLabel)[0].setText(str(int(gate)))
        self.lowcut_slider.parentWidget().findChildren(QLabel)[0].setText(str(int(low_cut)))
        self.highshelf_slider.parentWidget().findChildren(QLabel)[0].setText(str(int(high_shelf)))
        
        for i, val in enumerate(gains):
            if i < len(self.sliders):
                self.sliders[i].blockSignals(True)
                self.sliders[i].setValue(int(val))
                self.val_labels[i].setText(f"{int(val)} dB")
                self.sliders[i].blockSignals(False)
                
        self.pitch_slider.blockSignals(False)
        self.gate_slider.blockSignals(False)
        self.lowcut_slider.blockSignals(False)
        self.highshelf_slider.blockSignals(False)
        
        # Применяем новые значения
        self.on_fx_change()
        self.on_eq_change()
        
        if self.bypass_state:
            self.toggle_eq_hotkey()

    def on_fx_change(self):
        pitch = float(self.pitch_slider.value())
        formant = float(self.formant_slider.value())
        gate = float(self.gate_slider.value())
        low_cut = float(self.lowcut_slider.value())
        high_shelf = float(self.highshelf_slider.value())
        
        self.config["pitch_shift"] = pitch
        self.config["formant_shift"] = formant
        self.config["gate_threshold"] = gate
        self.config["low_cut"] = low_cut
        self.config["high_shelf"] = high_shelf
        
        self.engine.set_params(pitch, formant, gate, low_cut, high_shelf)
        self.save_config()

    def update_status_label(self):
        text = "Эквалайзер: " + ("Выключен (Bypass)" if self.bypass_state else "Включен")
        color = "red" if self.bypass_state else "green"
        self.status_lbl.setText(text)
        self.status_lbl.setStyleSheet(f"font-weight: bold; color: {color}")
        
    def populate_devices(self):
        inputs, outputs = self.engine.get_devices()
        import sounddevice as sd
        try:
            hostapis = sd.query_hostapis()
        except:
            hostapis = []

        self.input_combo.clear()
        self.output_combo.clear()
        self.monitor_combo.clear()
        
        self.monitor_combo.addItem("Не выбрано", userData=-1)
        
        for dev in inputs:
            api_name = hostapis[dev['hostapi']]['name'] if dev['hostapi'] < len(hostapis) else str(dev['hostapi'])
            name = f"{dev['name']} [{api_name}]"
            self.input_combo.addItem(name, userData=dev['index'])
            if self.config.get("input_device") == dev['index']:
                self.input_combo.setCurrentIndex(self.input_combo.count() - 1)
                
        for dev in outputs:
            api_name = hostapis[dev['hostapi']]['name'] if dev['hostapi'] < len(hostapis) else str(dev['hostapi'])
            name = f"{dev['name']} [{api_name}]"
            self.output_combo.addItem(name, userData=dev['index'])
            self.monitor_combo.addItem(name, userData=dev['index'])
            
            if self.config.get("output_device") == dev['index']:
                self.output_combo.setCurrentIndex(self.output_combo.count() - 1)
            if self.config.get("monitor_device") == dev['index']:
                self.monitor_combo.setCurrentIndex(self.monitor_combo.count() - 1)
                
        self.input_combo.currentIndexChanged.connect(self.on_device_change)
        self.output_combo.currentIndexChanged.connect(self.on_device_change)
        self.monitor_combo.currentIndexChanged.connect(self.on_device_change)
        
    def on_device_change(self):
        if self.input_combo.currentIndex() >= 0:
            self.config["input_device"] = self.input_combo.currentData()
        if self.output_combo.currentIndex() >= 0:
            self.config["output_device"] = self.output_combo.currentData()
        if self.monitor_combo.currentIndex() > 0:
            self.config["monitor_device"] = self.monitor_combo.currentData()
        elif self.monitor_combo.currentIndex() <= 0:
            self.config["monitor_device"] = None
            
        self.save_config()
        
    def on_monitor_toggle(self, state):
        self.config["monitor_enabled"] = self.monitor_check.isChecked()
        self.engine.enable_monitor = self.config["monitor_enabled"]
        self.save_config()
        
    def on_eq_change(self):
        gains = []
        for i, slider in enumerate(self.sliders):
            val = slider.value()
            gains.append(float(val))
            self.val_labels[i].setText(f"{val} dB")
            
        self.config["gains"] = gains
        self.engine.set_gains(gains)
        self.save_config()
        
    def update_hotkey(self):
        new_hk = self.hk_input.text()
        self.config["hotkey"] = new_hk
        self.save_config()
        self.setup_hotkey()
        
    def setup_hotkey(self):
        keyboard.unhook_all()
        try:
            keyboard.add_hotkey(self.config["hotkey"], self.toggle_eq_hotkey, suppress=False)
            
            for p_key, p_val in self.presets_data.items():
                if p_val.get("hotkey"):
                    def make_emit_handler(k):
                        return lambda: self.apply_preset_signal.emit(k)
                    keyboard.add_hotkey(p_val["hotkey"], make_emit_handler(p_key), suppress=False)
                    
        except Exception as e:
            print("Ошибка привязки клавиши:", e)
            
    def toggle_eq_hotkey(self):
        self.bypass_state = not self.bypass_state
        self.engine.bypass = self.bypass_state
        self.config["bypass"] = self.bypass_state
        self.save_config()
        self.update_status_label()
        
    def start_audio(self):
        if self.config.get("input_device") is None or self.config.get("output_device") is None:
            return
        try:
            mon_id = self.config.get("monitor_device")
            self.engine.start(
                self.config["input_device"], 
                self.config["output_device"], 
                self.bypass_state,
                monitor_id=mon_id,
                enable_monitor=self.config.get("monitor_enabled", False)
            )
            print("Аудио запущено")
        except Exception as e:
            err_str = str(e)
            print(f"Ошибка запуска аудио: {err_str}")
            from PyQt6.QtWidgets import QMessageBox
            msg = QMessageBox(self)
            msg.setWindowTitle("Ошибка звука")
            if "Illegal combination of I/O devices" in err_str or "-9993" in err_str:
                msg.setText("Несовместимая комбинация устройств (Ошибка -9993).")
                msg.setInformativeText("Для корректной работы Вход (Микрофон) и Выход (Кабель) должны использовать **один и тот же звуковой драйвер**!\n\nПожалуйста, выберите оба устройства с одинаковой пометкой в скобках. Рекомендуется выбрать оба устройства с пометкой [Windows WASAPI] или оба с [MME].")
            else:
                msg.setText("Не удалось запустить аудио.")
                msg.setInformativeText(err_str)
            msg.setIcon(QMessageBox.Icon.Warning)
            msg.exec()
            
    def init_tray(self):
        self.tray_icon = QSystemTrayIcon(self)
        try:
            icon = self.style().standardIcon(self.style().StandardPixmap.SP_MediaVolume)
            self.tray_icon.setIcon(icon)
        except:
            pass
            
        tray_menu = QMenu()
        show_action = QAction("Панель Настроек", self)
        show_action.triggered.connect(self.show)
        
        quit_action = QAction("Выход", self)
        quit_action.triggered.connect(self.close_app)
        
        tray_menu.addAction(show_action)
        tray_menu.addAction(quit_action)
        
        self.tray_icon.setContextMenu(tray_menu)
        self.tray_icon.show()
        
        self.tray_icon.activated.connect(self.on_tray_click)
        
    def on_tray_click(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            if self.isHidden():
                self.show()
            else:
                self.hide()
                
    def closeEvent(self, event):
        event.ignore()
        self.hide()
        self.tray_icon.showMessage(
            "Virtual Voice EQ",
            "Программа работает в фоновом режиме",
            QSystemTrayIcon.MessageIcon.Information,
            2000
        )
        
    def close_app(self):
        self.engine.stop()
        self.tray_icon.hide()
        QApplication.quit()

if __name__ == '__main__':
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    window = EQApp()
    window.show()
    sys.exit(app.exec())
