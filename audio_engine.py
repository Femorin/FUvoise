import numpy as np
import sounddevice as sd
import queue
from pedalboard import Pedalboard, NoiseGate, HighpassFilter, HighShelfFilter, PeakFilter, load_plugin

class GranularPitchShifter:
    def __init__(self, channels=2, fs=48000, N=4096):
        self.channels = channels
        self.fs = fs
        self.N = N
        self.buffer = np.zeros((channels, N), dtype=np.float32)
        self.w_current = 0
        self.d1_current = 0.0
        
    def process(self, chunk, semitones):
        frames = chunk.shape[1]
        
        # Расширение буфера на случай гигантских чанков драйвера
        if frames * 2 > self.N:
            new_N = max(self.N * 2, frames * 2)
            self.buffer = np.zeros((self.channels, new_N), dtype=np.float32)
            self.N = new_N
            self.w_current = 0
            self.d1_current = 0.0

        if semitones == 0.0:
            write_idx = (self.w_current + np.arange(frames)) % self.N
            self.buffer[:, write_idx] = chunk
            self.w_current = (self.w_current + frames) % self.N
            return chunk
            
        speed = 2.0 ** (semitones / 12.0)
        r = 1.0 - speed
        
        delays_1 = (self.d1_current + np.arange(frames) * r) % self.N
        delays_2 = (delays_1 + self.N / 2) % self.N
        self.d1_current = (self.d1_current + frames * r) % self.N
        
        # Запись
        write_idx = (self.w_current + np.arange(frames)) % self.N
        self.buffer[:, write_idx] = chunk
        
        # Чтение 1
        read_1 = (self.w_current + np.arange(frames) - delays_1) % self.N
        idx1_1 = np.floor(read_1).astype(int)
        idx1_2 = (idx1_1 + 1) % self.N
        frac1 = read_1 - idx1_1
        val1 = self.buffer[:, idx1_1] * (1 - frac1) + self.buffer[:, idx1_2] * frac1
        
        # Чтение 2
        read_2 = (self.w_current + np.arange(frames) - delays_2) % self.N
        idx2_1 = np.floor(read_2).astype(int)
        idx2_2 = (idx2_1 + 1) % self.N
        frac2 = read_2 - idx2_1
        val2 = self.buffer[:, idx2_1] * (1 - frac2) + self.buffer[:, idx2_2] * frac2
        
        # Сдвигаем курсор записи
        self.w_current = (self.w_current + frames) % self.N
        
        # Кросс-фейд двух "головок" чтения (огибающая)
        fade_1 = 1.0 - np.abs(delays_1 - self.N / 2) / (self.N / 2)
        fade_2 = 1.0 - np.abs(delays_2 - self.N / 2) / (self.N / 2)
        
        out = val1 * fade_1 + val2 * fade_2
        return out.astype(np.float32)

class AudioEngine:
    def __init__(self):
        self.input_device = None
        self.output_device = None
        self.stream = None
        self.monitor_stream = None
        self.monitor_q = None
        self.bypass = False
        self.enable_monitor = False
        
        # 10 Band Frequencies
        self.frequencies = [31.5, 63, 125, 250, 500, 1000, 2000, 4000, 8000, 16000]
        self.gains = [0.0] * 10 # in dB
        
        # New parameters
        self.pitch_shift = 0.0
        self.formant_shift = 0.0
        self.noise_gate_threshold = -100.0 # dB, -100 is effectively off
        self.low_cut_hz = 0.0
        self.high_shelf_gain = 0.0
        
        self.vst_path = None
        self.vst_plugin = None
        
        self.fs = 48000
        self.channels = 2
        
        # Создаем фиксированные экземпляры плагинов для живого изменения (без ребилда)
        self.pitch_shifter = GranularPitchShifter(channels=self.channels, fs=self.fs, N=4096)
        self.noise_gate = NoiseGate(threshold_db=-100.0, ratio=10.0, attack_ms=1.0, release_ms=100.0)
        self.low_cut_plugin = HighpassFilter(cutoff_frequency_hz=20.0)
        self.eq_plugins = [PeakFilter(cutoff_frequency_hz=f, gain_db=0.0, q=1.0) for f in self.frequencies]
        self.high_shelf_plugin = HighShelfFilter(cutoff_frequency_hz=8000.0, gain_db=0.0)
        
        self.board = Pedalboard([])
        self.rebuild_board()
        self.update_board()
        
    def get_devices(self):
        devices = sd.query_devices()
        inputs = [d for d in devices if d['max_input_channels'] > 0]
        outputs = [d for d in devices if d['max_output_channels'] > 0]
        return inputs, outputs
        
    def set_gains(self, gains):
        self.gains = gains
        self.update_board()

    def set_params(self, pitch, formant, gate, low_cut, high_shelf):
        self.pitch_shift = pitch
        self.formant_shift = formant
        self.noise_gate_threshold = gate
        self.low_cut_hz = low_cut
        self.high_shelf_gain = high_shelf
        self.update_board()
        
    def set_vst(self, path):
        if path == self.vst_path:
            return
        self.vst_path = path
        if path and path.endswith('.vst3'):
            try:
                self.vst_plugin = load_plugin(path)
                print(f"VST loaded: {path}")
            except Exception as e:
                print(f"Failed to load VST: {e}")
                self.vst_plugin = None
        else:
            self.vst_plugin = None
        self.rebuild_board()
        self.update_board()
        
    def rebuild_board(self):
        # Вызывается только 1 раз при старте или при добавлении внешнего тяжелого VST3 плагина
        plugins = [self.noise_gate]
        
        if self.vst_plugin is not None:
            plugins.append(self.vst_plugin)
            
        plugins.append(self.low_cut_plugin)
        plugins.extend(self.eq_plugins)
        plugins.append(self.high_shelf_plugin)
        
        self.board = Pedalboard(plugins)
        
    def update_board(self):
        # Обновляет параметры плагинов В РЕАЛЬНОМ ВРЕМЕНИ без пересоздания буферов!
        # Noise Gate
        self.noise_gate.threshold_db = float(self.noise_gate_threshold) if self.noise_gate_threshold > -99.0 else -100.0
        
        # Formant VST
        if self.vst_plugin is not None:
            for param in self.vst_plugin.parameters.keys():
                if "formant" in param.lower() or "shift" in param.lower():
                    try:
                        setattr(self.vst_plugin, param, self.formant_shift)
                    except:
                        pass
            
        # Low Cut
        self.low_cut_plugin.cutoff_frequency_hz = max(20.0, float(self.low_cut_hz))
            
        # 10-Band EQ
        for i, f0 in enumerate(self.frequencies):
            self.eq_plugins[i].gain_db = float(self.gains[i])
                
        # High Shelf
        self.high_shelf_plugin.gain_db = float(self.high_shelf_gain)

    def in_callback(self, indata, frames, time, status):
        try:
            if self.bypass:
                processed = indata.copy()
                if processed.shape[1] == 1 and self.channels == 2:
                    processed = np.hstack((processed, processed))
            else:
                data_in = indata.T.copy()
                if data_in.shape[0] == 1 and self.channels == 2:
                    data_in = np.vstack((data_in, data_in))
                    
                data_in = self.pitch_shifter.process(data_in, float(self.pitch_shift))
                
                try:
                    out = self.board(data_in, self.fs, reset=False) 
                except Exception:
                    out = data_in
                    
                if out.ndim == 1:
                    out = out.reshape(1, -1)
                    
                if out.shape[0] != self.channels:
                    if out.shape[0] > self.channels:
                        out = out[:self.channels, :]
                    elif out.shape[0] == 1 and self.channels == 2:
                        out = np.vstack((out, out))
                    else:
                        out = data_in
                
                processed = out.T.copy()

            if self.out_q is not None and not self.out_q.full():
                self.out_q.put_nowait(processed)
                
            if self.enable_monitor and self.monitor_stream and self.monitor_q is not None and not self.monitor_q.full():
                self.monitor_q.put_nowait(processed.copy())

        except Exception as e:
            pass

    def _drain_queue(self, q, buf, frames):
        while not q.empty():
            try:
                data = q.get_nowait()
                if buf.shape[0] == 0:
                    buf = data
                else:
                    buf = np.concatenate((buf, data), axis=0)
            except queue.Empty:
                break
                
        # Limit buffer to avoid large latency buildup
        if buf.shape[0] > 8192:
            buf = buf[-8192:, :]
            
        out = np.zeros((frames, self.channels), dtype=np.float32)
        if buf.shape[0] >= frames:
            out[:] = buf[:frames, :]
            buf = buf[frames:, :]
        else:
            available = buf.shape[0]
            if available > 0:
                out[:available, :] = buf
            buf = np.zeros((0, self.channels), dtype=np.float32)
            
        return out, buf

    def out_callback(self, outdata, frames, time, status):
        try:
            if self.out_q is None:
                outdata.fill(0)
                return
            
            out, self.main_out_buffer = self._drain_queue(self.out_q, self.main_out_buffer, frames)
            outdata[:] = out
        except Exception:
            outdata.fill(0)

    def monitor_callback(self, outdata, frames, time, status):
        try:
            if not self.enable_monitor or self.monitor_q is None:
                if self.monitor_q is not None:
                    while not self.monitor_q.empty():
                        try: self.monitor_q.get_nowait()
                        except: break
                self.monitor_out_buffer = np.zeros((0, self.channels), dtype=np.float32)
                outdata.fill(0)
                return
                
            out, self.monitor_out_buffer = self._drain_queue(self.monitor_q, self.monitor_out_buffer, frames)
            outdata[:] = out
        except Exception:
            outdata.fill(0)
        
    def start(self, input_id, output_id, bypass=False, monitor_id=None, enable_monitor=False):
        self.stop()
        self.bypass = bypass
        self.enable_monitor = enable_monitor
        self.input_device = input_id
        self.output_device = output_id
        
        try:
            device_info = sd.query_devices(input_id, 'input')
            self.fs = int(device_info['default_samplerate'])
            
            self.in_channels = int(device_info['max_input_channels'])
            if self.in_channels <= 0:
                self.in_channels = 1
            elif self.in_channels > 2:
                self.in_channels = 2
                
            self.channels = 2 # Внутренняя обработка и вывод всегда в Стерео
            self.pitch_shifter = GranularPitchShifter(channels=self.channels, fs=self.fs, N=4096)
            
            self.update_board() 
            
            self.out_q = queue.Queue(maxsize=32)
            self.main_out_buffer = np.zeros((0, self.channels), dtype=np.float32)
            self.monitor_out_buffer = np.zeros((0, self.channels), dtype=np.float32)
            
            self.in_stream = sd.InputStream(
                device=input_id,
                samplerate=self.fs, blocksize=1024,
                dtype='float32', latency='low',
                channels=self.in_channels, callback=self.in_callback
            )
            
            self.out_stream = sd.OutputStream(
                device=output_id,
                samplerate=self.fs, blocksize=1024,
                dtype='float32', latency='low',
                channels=self.channels, callback=self.out_callback
            )
            
            self.in_stream.start()
            self.out_stream.start()
            
            if monitor_id is not None and monitor_id != -1:
                self.monitor_q = queue.Queue(maxsize=32)
                self.monitor_stream = sd.OutputStream(
                    device=monitor_id,
                    samplerate=self.fs, blocksize=1024,
                    dtype='float32', latency='low',
                    channels=self.channels, callback=self.monitor_callback
                )
                self.monitor_stream.start()
                
        except Exception as e:
            print(f"Ошибка аудио-сопряжения: {e}")
            self.stop()
            raise e
            
    def stop(self):
        if hasattr(self, 'in_stream') and self.in_stream:
            self.in_stream.stop()
            self.in_stream.close()
            self.in_stream = None
        if hasattr(self, 'out_stream') and self.out_stream:
            self.out_stream.stop()
            self.out_stream.close()
            self.out_stream = None
        if hasattr(self, 'monitor_stream') and self.monitor_stream:
            self.monitor_stream.stop()
            self.monitor_stream.close()
            self.monitor_stream = None
            
        self.out_q = None
        self.monitor_q = None

