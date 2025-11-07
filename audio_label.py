import os
import pandas as pd
import numpy as np
from pydub import AudioSegment
# from pydub.playback import play  # 不再使用
import simpleaudio as sa
# import pyaudio
# import wave
import threading
import time
# import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.patches import Rectangle
import platform
import matplotlib as mpl
from pydub import AudioSegment
import soundfile as sf
from pathlib import Path
import traceback
import shutil, os

# ==================== 新增依赖 ====================
try:
    import librosa
    import librosa.display
except ImportError:
    print("="*50)
    print("警告：缺少 'librosa' 库。梅尔谱图功能将不可用。")
    print("请通过 'pip install librosa' 来安装它。")
    print("="*50)
    librosa = None
# ================================================


ffmpeg = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg" or "/usr/local/bin/ffmpeg"
ffprobe = shutil.which("ffprobe") or "/opt/homebrew/bin/ffprobe" or "/usr/local/bin/ffprobe"
if ffmpeg and os.path.exists(ffmpeg):
    AudioSegment.converter = ffmpeg
if ffprobe and os.path.exists(ffprobe):
    AudioSegment.ffprobe = ffprobe


if platform.system() == 'Darwin':  # Darwin 是 Mac OS 的内核名称
    mpl.rcParams['font.sans-serif'] = ['Arial Unicode MS']  
else:
    mpl.rcParams['font.sans-serif'] = ['SimHei']  # 或者使用 ['Noto Sans CJK']
mpl.rcParams['axes.unicode_minus'] = False    # 解决负号显示问题

class AudioMarkerTool:
    def __init__(self, root):
        self.root = root
        self.root.title("音频事件标记工具")
        # 设置窗口大小（可自定义）
        # window_width = 1800
        # window_height = 1200

        # 获取屏幕尺寸
        screen_width = self.root.winfo_screenwidth()
        screen_height = self.root.winfo_screenheight()

        # 使用屏幕 90% 宽度、85% 高度，留出任务栏/Dock 空间
        ratio_w = 0.90
        ratio_h = 0.85
        window_width  = int(screen_width  * ratio_w)
        window_height = int(screen_height * ratio_h)

        # 最小限制，防止笔记本小屏幕太挤
        window_width  = max(window_width,  1400)
        window_height = max(window_height, 900)

        # 计算居中坐标
        center_x = int((screen_width - window_width) / 2)
        center_y = int((screen_height - window_height) / 2)

        # 设置窗口位置和大小
        self.root.geometry(f"{window_width}x{window_height}+{center_x}+{center_y}")
        
        # 初始化变量
        self.audio_path = None
        self.audio = None
        self.sample_rate = 44100
        self.current_position = 0.0
        self.playing = False
        self.play_start_walltime = None
        self.play_start_position = 0.0
        self.cursor_line = None
        self.cursor_line_spec = None # <-- 新增：谱图的光标
        self.dragging = False
        self._sa_obj = None  # 在 __init__ 里新增

        self.markers = []  # 存储标记信息: (start_time, end_time, event_type)
        # self.event_types = ["狗叫", "枪声", "爆炸声", "鸡叫", "人声", "汽车喇叭", "其他"]
        self.event_types = ["枪", "爆炸", "赛车"]

        # 批量文件与导航
        self.file_list = []
        self.file_index = -1
        self.file_markers = {}

        self.setup_ui()
        
    def setup_ui(self):
        """配置UI样式"""
        style = ttk.Style()
        style.configure('TLabelframe.Label', 
                       font=('Arial', 16, 'bold'),  # 字体、大小、粗体
                       foreground='blue') 
        """设置用户界面"""
        # 主框架
        main_frame = ttk.Frame(self.root, padding="10")
        main_frame.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        
        # ==================== 3. 让 root 窗口的行列权重生效 ====================
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        # ==================================================================

        # 所有子容器都要设置 weight=1
        main_frame.columnconfigure(0, weight=1)
        main_frame.rowconfigure(0, weight=0)   # 文件操作区
        main_frame.rowconfigure(1, weight=0)   # 进度控制
        main_frame.rowconfigure(2, weight=0)   # 标记操作
        main_frame.rowconfigure(3, weight=1)   # 波形图（最占地方）
        main_frame.rowconfigure(4, weight=1)   # 标记列表
        main_frame.rowconfigure(5, weight=0)   # 底部按钮

        # 文件选择区域
        file_frame = ttk.LabelFrame(main_frame, text="文件操作", padding="5", style='Title.TLabelframe')
        file_frame.grid(row=0, column=0, columnspan=1, sticky=(tk.W, tk.E), pady=5)
        file_frame.columnconfigure(0, weight=1)  # 让内部内容可水平扩展

        # 创建一个内部Frame来容纳所有按钮（居中显示）
        button_container = ttk.Frame(file_frame)
        button_container.pack(anchor='center')
        
        # 使用pack布局将按钮横向排列
        ttk.Button(button_container, text="选择音频文件", command=self.load_audio).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_container, text="导入多个文件", command=self.load_audio_files).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_container, text="导入文件夹所有文件", command=self.load_audio_folder).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_container, text="上一个文件", command=self.prev_file).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_container, text="下一个文件", command=self.next_file).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_container, text="播放/暂停", command=self.toggle_playback).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_container, text="停止", command=self.stop_playback).pack(side=tk.LEFT, padx=5)
        
        self.nav_label = ttk.Label(button_container, text="")
        self.nav_label.pack(side=tk.LEFT, padx=8)
        
        self.file_label = ttk.Label(button_container, text="未选择文件")
        self.file_label.pack(side=tk.LEFT, padx=8)
        
        # 进度控制
        control_frame = ttk.Frame(main_frame, padding="8")
        control_frame.grid(row=1, column=0, columnspan=1, sticky=(tk.W, tk.E), pady=5)
        # 配置列权重：让进度条自动扩展填充
        control_frame.columnconfigure(1, weight=1)
        ttk.Label(control_frame, text="进度:").grid(row=0, column=0)
        self.progress_scale = ttk.Scale(control_frame, from_=0, to=100, orient=tk.HORIZONTAL, 
                                      command=self.on_progress_change)
        self.progress_scale.grid(row=0, column=1, sticky=(tk.W, tk.E), padx=5)
        
        self.time_label = ttk.Label(control_frame, text="00:00.00 / 00:00.00")
        self.time_label.grid(row=0, column=2, padx=5)
        
        # 标记操作区域
        marker_frame = ttk.LabelFrame(main_frame, text="标记操作", padding="5", style='Title.TLabelframe')
        marker_frame.grid(row=2, column=0, sticky=(tk.W, tk.E, tk.N, tk.S), pady=5)
        marker_container = ttk.Frame(marker_frame)
        marker_container.pack(anchor='center')
        
        # 事件类型标签
        ttk.Label(marker_container, text="事件类型:").pack(side=tk.LEFT, padx=5)
        
        # 单选按钮
        self.event_var = tk.StringVar(value=self.event_types[0])
        for name in self.event_types:
            ttk.Radiobutton(marker_container, text=name, value=name, 
                        variable=self.event_var).pack(side=tk.LEFT, padx=4)
        
        # 操作按钮
        ttk.Button(marker_container, text="标记开始", 
                command=self.mark_start).pack(side=tk.LEFT, padx=5)
        ttk.Button(marker_container, text="标记结束", 
                command=self.mark_end).pack(side=tk.LEFT, padx=5)
        ttk.Button(marker_container, text="添加即时标记", 
                command=self.add_instant_marker).pack(side=tk.LEFT, padx=5)
        
        # 波形显示区域
        # <-- 修改：标题
        wave_frame = ttk.LabelFrame(main_frame, text="音频波形与梅尔谱图", padding="5", style='Title.TLabelframe')
        wave_frame.grid(row=3, column=0, columnspan=2, sticky=(tk.W, tk.E, tk.N, tk.S), pady=5)
        
        # 创建matplotlib图形
        # <-- 修改：创建 2x1 子图，共享X轴
        self.fig, (self.ax, self.ax_spec) = plt.subplots(
            2, 1, 
            # figsize=(9, 8),  # 调整总高度
            sharex=True,     # 共享X轴
            gridspec_kw={'height_ratios': [1, 1]} # 两个图高度均分
        )
        # 调整布局，减少边距，hspance 调整子图间垂直间距
        self.fig.subplots_adjust(left=0.05, right=0.99, top=0.95, bottom=0.1, hspace=0.1) 

        self.canvas = FigureCanvasTkAgg(self.fig, wave_frame)
        self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        self.canvas.mpl_connect("button_press_event", self.on_wave_press)
        self.canvas.mpl_connect("motion_notify_event", self.on_wave_move)
        self.canvas.mpl_connect("button_release_event", self.on_wave_release)
        
        # 标记列表
        list_frame = ttk.LabelFrame(main_frame, text="标记列表", padding="5", style='Title.TLabelframe')
        list_frame.grid(row=4, column=0, columnspan=2, sticky=(tk.W, tk.E, tk.N, tk.S), pady=5)
        
        # 创建表格
        columns = ("开始时间", "结束时间", "事件类型", "操作")
        self.marker_tree = ttk.Treeview(list_frame, columns=columns, show="headings", height=8)
        
        for col in columns:
            self.marker_tree.heading(col, text=col)
            self.marker_tree.column(col, width=100)
        
        self.marker_tree.column("操作", width=80)
        
        # 添加滚动条
        scrollbar = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.marker_tree.yview)
        self.marker_tree.configure(yscrollcommand=scrollbar.set)
        
        self.marker_tree.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        scrollbar.grid(row=0, column=1, sticky=(tk.N, tk.S))
        
        # 操作按钮
        button_frame = ttk.Frame(main_frame)
        button_frame.grid(row=5, column=0, columnspan=2, pady=10)
        
        ttk.Button(button_frame, text="保存标记", command=self.save_markers).grid(row=0, column=0, padx=5)
        ttk.Button(button_frame, text="清除所有标记", command=self.clear_markers).grid(row=0, column=1, padx=5)
        ttk.Button(button_frame, text="跳转到标记", command=self.jump_to_marker).grid(row=0, column=2, padx=5)
        ttk.Button(button_frame, text="删除选中标记", command=self.delete_selected_marker).grid(row=0, column=3, padx=5)
        
        # 配置权重
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        main_frame.columnconfigure(0, weight=1)
        main_frame.rowconfigure(3, weight=3)  # 原来是 weight=1，增加波形图高度
        main_frame.rowconfigure(4, weight=1)  # 标记列表的权重
        wave_frame.columnconfigure(0, weight=1)
        wave_frame.rowconfigure(0, weight=1)
        list_frame.columnconfigure(0, weight=1)
        list_frame.rowconfigure(0, weight=1)
        self.marker_tree.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        scrollbar.grid(row=0, column=1, sticky=(tk.N, tk.S))
        
        # 初始化状态
        self.start_time = None
        self.current_event_type = None

        # UI 定时刷新
        self.root.after(16, self.ui_tick)
        
    def load_audio(self):
        """加载音频文件"""
        file_path = filedialog.askopenfilename(
            filetypes=[("音频文件", "*.wav *.mp3 *.ogg *.flac *.aac *.WAV *.mp4"), ("所有文件", "*.*")]
        )
        
        if file_path:
            self._persist_current_markers()
            self.file_list = [file_path]
            self.file_index = 0
            self.load_file_by_index(self.file_index)
    
    def load_audio_files(self):
        """批量导入多个音频文件（若同目录存在同名 .csv 标注则跳过）"""
        paths = filedialog.askopenfilenames(
            filetypes=[("音频文件", "*.wav *.mp3 *.ogg *.flac *.aac *.WAV *.mp4"), ("所有文件", "*.*")]
        )
        if not paths:
            return

        # 切换前保存当前文件的标记
        self._persist_current_markers()

        filtered, skipped = [], []
        for p in paths:
            if os.path.basename(p).startswith('._'):
                continue  # 跳过 macOS 隐藏文件
            base = os.path.splitext(os.path.basename(p))[0]
            csv_path = os.path.join(os.path.dirname(p), f"{base}.csv")
            if os.path.exists(csv_path):
                skipped.append(p)
                continue
            filtered.append(p)

        if not filtered:
            messagebox.showinfo("提示", "所选音频均已存在同名 .csv 标注，未导入。")
            return

        if skipped:
            messagebox.showinfo("提示", f"已跳过 {len(skipped)} 个已标注文件。")

        self.file_list = list(filtered)
        self.file_index = 0
        self.load_file_by_index(self.file_index)
        
    def load_audio_folder(self):
        folder_path = filedialog.askdirectory(title="选择音频文件夹")
        if not folder_path:
            return

        self._persist_current_markers()

        audio_extensions = {'.wav', '.mp3', '.ogg', '.flac', '.aac', '.mp4', '.WAV', '.MP3', '.OGG', '.FLAC', '.AAC', '.MP4'}

        all_audio_files = []
        try:
            for root, dirs, files in os.walk(folder_path):
                for file in files:
                    # 跳过 macOS 隐藏文件
                    if file.startswith('._'):
                        continue

                    file_ext = os.path.splitext(file)[1].lower()
                    if file_ext in audio_extensions:
                        full_path = os.path.join(root, file)
                        all_audio_files.append(full_path)
        except Exception as e:
            messagebox.showerror("错误", f"读取文件夹失败: {str(e)}")
            return

        # ==================== 关键修复：添加以下代码 ====================

        if not all_audio_files:
            messagebox.showinfo("提示", "该文件夹中没有找到音频文件。")
            return

        # 过滤掉已有标注的文件
        filtered, skipped = [], []
        for audio_path in all_audio_files:
            base = os.path.splitext(os.path.basename(audio_path))[0]
            csv_path = os.path.join(os.path.dirname(audio_path), f"{base}.csv")
            if os.path.exists(csv_path):
                skipped.append(audio_path)
                continue
            filtered.append(audio_path)

        if not filtered:
            messagebox.showinfo("提示", 
                f"文件夹中共找到 {len(all_audio_files)} 个音频文件，\n"
                f"但它们都已存在同名 .csv 标注，未导入。")
            return

        # 按文件名排序
        filtered.sort()

        # 更新文件列表并加载第一个文件
        self.file_list = filtered
        self.file_index = 0
        self.load_file_by_index(self.file_index)

        # 显示导入结果
        msg = f"成功导入 {len(filtered)} 个音频文件"
        if skipped:
            msg += f"\n已跳过 {len(skipped)} 个已标注文件"
        messagebox.showinfo("导入成功", msg)

    def prev_file(self):
        """上一个文件"""
        if not self.file_list:
            return
        self._persist_current_markers()
        idx = max(0, self.file_index - 1)
        if idx != self.file_index:
            self.load_file_by_index(idx)
    
    def next_file(self):
        """下一个文件"""
        if not self.file_list:
            return
        self._persist_current_markers()
        idx = min(len(self.file_list) - 1, self.file_index + 1)
        if idx != self.file_index:
            self.load_file_by_index(idx)
    
    def _persist_current_markers(self):
        """保存当前文件的标记到缓存"""
        if self.audio_path:
            self.file_markers[self.audio_path] = list(self.markers)
    
    def load_file_by_index(self, idx: int):
        """按索引加载文件并恢复其标记"""
        if idx < 0 or idx >= len(self.file_list):
            return
        self.stop_playback()
        path = self.file_list[idx]
        try:
            self.audio_path = path
            self.file_index = idx
            self.file_label.config(text=os.path.basename(path))
            self.nav_label.config(text=f"{idx+1}/{len(self.file_list)}")
            
            # 加载音频
            import soundfile as sf
            import numpy as np
            from pydub import AudioSegment

            try:
                data, sr = sf.read(path, always_2d=True, dtype="float32")  # (-1,1)
                if data.size == 0:
                    raise RuntimeError("文件音频数据为空")
                mono = data.mean(axis=1, keepdims=True)
                i16 = np.clip(mono * 32767.0, -32768, 32767).astype(np.int16)
                self.audio = AudioSegment(data=i16.tobytes(), sample_width=2, frame_rate=sr, channels=1)
                self.sample_rate = sr
            except Exception as e1:
                # 无 ffmpeg 或不支持的格式 → 尝试用 soundfile 兜底（支持 wav/flac/ogg/oga）
                ext = Path(path).suffix.lower()
                try:
                    if ext in [".wav", ".flac", ".ogg", ".oga",".WAV","*.mp4"]:
                        data, sr = sf.read(path, always_2d=True, dtype="float32")
                        if data.size == 0:
                            raise RuntimeError("文件音频数据为空")
                        mono = data.mean(axis=1, keepdims=True)
                        peak = float(np.max(np.abs(mono))) if mono.size else 0.0
                        if peak == 0.0:
                            # 可播放但可能是长静音，仍允许继续
                            pass
                        i16 = np.clip(mono * 32767.0, -32768, 32767).astype(np.int16)
                        seg = AudioSegment(data=i16.tobytes(), sample_width=2, frame_rate=sr, channels=1)
                        self.audio = seg
                        self.sample_rate = sr
                    else:
                        raise RuntimeError(f"不支持的格式且缺少 ffmpeg（扩展名: {ext}）")
                except Exception as e2:
                    msg = f"加载音频失败：\n{path}\n\nffmpeg错误: {e1}\n\nsoundfile错误: {e2}"
                    messagebox.showerror("错误", msg)
                    return

            # 仅检查长度为 0（不要用 RMS 判静音）
            if len(self.audio) <= 0:
                messagebox.showerror("错误", f"音频长度为 0：\n{path}")
                return
            
            # 恢复该文件的标记
            self.markers = list(self.file_markers.get(path, []))
            
            # 复位进度并刷新
            self.current_position = 0.0
            self.update_marker_list()
            self.plot_waveform() # <-- 修改后的函数会绘制两个图
            
            duration = len(self.audio) / 1000  # 秒
            self.progress_scale.config(to=duration)
            self.update_time_label()
        except Exception as e:
            messagebox.showerror("错误", f"加载音频失败: {str(e)}")
    
    def plot_waveform(self):
        """绘制音频波形图和梅尔谱图"""
        if self.audio:
            # 清空两个子图
            self.ax.clear()
            self.ax_spec.clear() 
            
            # --- 1. 绘制波形 (上半部分) ---
            samples = np.array(self.audio.get_array_of_samples())
            time_axis = np.linspace(0, len(self.audio) / 1000, num=len(samples))
            
            self.ax.plot(time_axis, samples, 'b-', alpha=0.7, linewidth=0.5)
            self.ax.set_ylabel('振幅')
            self.ax.set_title('音频波形')
            self.ax.grid(True, alpha=0.3)
            # 因为共享X轴，顶部图的X标签设置为空
            self.ax.set_xlabel('') 

            # --- 2. 绘制梅尔谱图 (下半部分) ---
            if librosa: # 检查 librosa 是否成功导入
                try:
                    # 将 pydub 的 int16 sample 转为 librosa 需要的 float32
                    y_float = samples.astype(np.float32) / 32768.0 
                    sr = self.audio.frame_rate
                    
                    # 计算梅尔谱图 (fmax 确保频率轴正确)
                    S = librosa.feature.melspectrogram(y=y_float, sr=sr, n_mels=128, fmax=sr/2)
                    S_db = librosa.power_to_db(S, ref=np.max)
                    
                    # 显示谱图
                    librosa.display.specshow(S_db, sr=sr, x_axis='time', y_axis='mel', 
                                             fmax=sr/2, ax=self.ax_spec,cmap='jet')
                    
                    self.ax_spec.set_ylabel('梅尔频率 (Hz)')
                except Exception as e:
                    self.ax_spec.text(0.5, 0.5, f"加载谱图失败: {e}", 
                                      horizontalalignment='center', verticalalignment='center')
                    print(f"Error plotting spectrogram: {e}")
            else:
                self.ax_spec.text(0.5, 0.5, "缺少 'librosa' 库，无法显示谱图", 
                                  horizontalalignment='center', verticalalignment='center')
            
            # 底部图显示X标签
            self.ax_spec.set_xlabel('时间 (秒)')
            self.ax_spec.grid(True, alpha=0.3, linestyle=':')

            # --- 3. 绘制现有标记 (在两个图上) ---
            ylim_wave = self.ax.get_ylim()
            ylim_spec = self.ax_spec.get_ylim()

            for start, end, event_type in self.markers:
                if end > start:  # 范围标记
                    width = end - start
                    # 波形图上的矩形
                    rect_wave = Rectangle((start, ylim_wave[0]), width, 
                                   ylim_wave[1] - ylim_wave[0],
                                   alpha=0.3, color='red')
                    self.ax.add_patch(rect_wave)
                    # 谱图上的矩形
                    rect_spec = Rectangle((start, ylim_spec[0]), width, 
                                   ylim_spec[1] - ylim_spec[0],
                                   alpha=0.3, color='red', fill=True)
                    self.ax_spec.add_patch(rect_spec)

                else:  # 即时标记
                    self.ax.axvline(x=start, color='green', linestyle='--', alpha=0.7)
                    self.ax_spec.axvline(x=start, color='green', linestyle='--', alpha=0.7) # <-- 新增
            
            # --- 4. 播放进度指针 (在两个图上) ---
            self.cursor_line = self.ax.axvline(x=self.current_position, color='red', linewidth=1.2)
            self.cursor_line_spec = self.ax_spec.axvline(x=self.current_position, color='red', linewidth=1.2) # <-- 新增
            
            self.canvas.draw()
    
    def toggle_playback(self):
        """播放/暂停音频"""
        if not self.audio:
            messagebox.showwarning("警告", "请先加载音频文件!")
            return

        if self.playing:
            self.stop_playback()
        else:
            # 若已到结尾，从头开始
            duration = len(self.audio) / 1000.0
            if self.current_position >= duration - 1e-3:
                self.current_position = 0.0
                self.progress_scale.set(0.0)
                self.update_time_label()
                if self.cursor_line is not None:
                    self.cursor_line.set_xdata([0.0, 0.0])
                    if self.cursor_line_spec is not None: # <-- 新增
                        self.cursor_line_spec.set_xdata([0.0, 0.0])
                    self.canvas.draw_idle()

            self.playing = True
            self.play_start_walltime = time.time()
            self.play_start_position = float(self.current_position)
            threading.Thread(target=self.play_audio, daemon=True).start()
    
    def play_audio(self):
        """播放音频线程（simpleaudio 后端，可被停止）"""
        try:
            total_ms = len(self.audio)
            start_ms = int(self.current_position * 1000)

            # 防止空片段/越界
            if start_ms >= total_ms:
                self.playing = False
                self.play_start_walltime = None
                return

            seg = self.audio[start_ms:]
            buf = seg.raw_data
            if not buf or len(buf) == 0:
                self.playing = False
                self.play_start_walltime = None
                return

            channels = seg.channels
            sample_width = seg.sample_width  # bytes per sample
            frame_rate = seg.frame_rate

            self._sa_obj = sa.play_buffer(buf, num_channels=channels,
                                          bytes_per_sample=sample_width,
                                          sample_rate=frame_rate)

            while self.playing and self._sa_obj.is_playing():
                time.sleep(0.05)

            # 自然播完：对齐到末尾
            if self.playing and not self._sa_obj.is_playing():
                self.current_position = total_ms / 1000.0

        except Exception as e:
            messagebox.showerror("播放错误", str(e))
        finally:
            self.playing = False
            self.play_start_walltime = None
            self._sa_obj = None

    def stop_playback(self):
        """停止播放"""
        if self.playing and self.play_start_walltime is not None and self.audio is not None:
            elapsed = time.time() - self.play_start_walltime
            self.current_position = min(self.play_start_position + elapsed, len(self.audio)/1000)
        self.playing = False
        self.play_start_walltime = None
        if self._sa_obj is not None:
            try:
                self._sa_obj.stop()
            except:
                pass
            self._sa_obj = None
    
    def mark_start(self):
        """标记事件开始"""
        if not self.audio:
            return
        
        self.start_time = self.current_position
        self.current_event_type = self.event_var.get()
        
        messagebox.showinfo("标记", f"开始标记 {self.current_event_type} 在 {self.start_time:.2f}秒")
    
    def mark_end(self):
        """标记事件结束"""
        if not self.audio or self.start_time is None:
            messagebox.showwarning("警告", "请先标记开始时间!")
            return
        
        end_time = self.current_position
        if end_time <= self.start_time:
            messagebox.showwarning("警告", "结束时间必须晚于开始时间!")
            return
        
        # 添加标记
        self.markers.append((self.start_time, end_time, self.current_event_type))
        self.update_marker_list()
        self.plot_waveform() # <-- 刷新两个图
        
        messagebox.showinfo("标记", f"标记完成: {self.current_event_type} ({self.start_time:.2f}-{end_time:.2f}秒)")
        
        # 重置
        self.start_time = None
    
    def add_instant_marker(self):
        """添加即时标记（单点事件）"""
        if not self.audio:
            return
        
        event_type = self.event_var.get()
        current_time = self.current_position
        
        # 添加即时标记（开始和结束时间相同）
        self.markers.append((current_time, current_time, event_type))
        self.update_marker_list()
        self.plot_waveform() # <-- 刷新两个图
        
        messagebox.showinfo("标记", f"添加即时标记: {event_type} 在 {current_time:.2f}秒")
    
    def update_marker_list(self):
        """更新标记列表"""
        # 清空现有列表
        for item in self.marker_tree.get_children():
            self.marker_tree.delete(item)
        
        # 添加新标记
        for i, (start, end, event_type) in enumerate(self.markers):
            self.marker_tree.insert("", "end", values=(
                f"{start:.2f}s",
                f"{end:.2f}s" if end > start else "即时",
                event_type,
                "删除"
            ), tags=(str(i),))
    
    def on_delete_marker(self, event):
        """删除标记"""
        item = self.marker_tree.identify_row(event.y)
        if item:
            index = int(self.marker_tree.item(item, "tags")[0])
            del self.markers[index]
            self.update_marker_list()
            self.plot_waveform() # <-- 刷新两个图
    
    def on_progress_change(self, value):
        """进度条变化回调"""
        if not self.audio:
            return
        self.current_position = float(value)
        # 播放中拖动：重置时间参考，保持同步（pydub 不支持实时 seek，仅同步指针与显示）
        if self.playing:
            self.play_start_walltime = time.time()
            self.play_start_position = self.current_position
        self.update_time_label()
        if self.cursor_line is not None:
            self.cursor_line.set_xdata([self.current_position, self.current_position])
            if self.cursor_line_spec is not None: # <-- 新增
                 self.cursor_line_spec.set_xdata([self.current_position, self.current_position])
            self.canvas.draw_idle()
    
    def update_time_label(self):
        """更新时间标签"""
        if self.audio:
            duration = len(self.audio) / 1000
            def fmt(t):
                m = int(t // 60); s = t - m*60
                return f"{m:02d}:{s:05.2f}"
            self.time_label.config(text=f"{fmt(self.current_position)} / {fmt(duration)}")
    
    def save_markers(self):
        """保存标记到当前音频同目录、同名的 CSV 文件"""
        if not self.audio_path:
            messagebox.showwarning("警告", "未加载音频文件，无法保存标记!")
            return
        if not self.markers:
            messagebox.showwarning("警告", "没有标记可保存!")
            return

        try:
            out_dir = os.path.dirname(self.audio_path)
            base = os.path.splitext(os.path.basename(self.audio_path))[0]
            file_path = os.path.join(out_dir, f"{base}.csv")

            # 准备数据
            data = []
            for start, end, event_type in self.markers:
                data.append({
                    "audio": os.path.basename(self.audio_path),
                    "start_time": start,
                    "end_time": end if end > start else start,  # 即时标记处理
                    "duration": end - start if end > start else 0,
                    "event_type": event_type,
                    "is_instant": start == end
                })

            df = pd.DataFrame(data)
            df.to_csv(file_path, index=False, encoding='utf-8')

            messagebox.showinfo("成功", f"标记已保存到: {file_path}\n共保存 {len(data)} 个标记")
        except Exception as e:
            messagebox.showerror("错误", f"保存失败: {str(e)}")
    
    def clear_markers(self):
        """清除所有标记"""
        if self.markers and messagebox.askyesno("确认", "确定要清除所有标记吗?"):
            self.markers = []
            self.update_marker_list()
            self.plot_waveform() # <-- 刷新两个图
    
    def jump_to_marker(self):
        """跳转到选中的标记"""
        selection = self.marker_tree.selection()
        if selection:
            item = selection[0]
            index = int(self.marker_tree.item(item, "tags")[0])
            start_time, _, _ = self.markers[index]
            
            self.current_position = start_time
            self.progress_scale.set(start_time)
            self.update_time_label()
            if self.cursor_line is not None:
                self.cursor_line.set_xdata([start_time, start_time])
                if self.cursor_line_spec is not None: # <-- 新增
                    self.cursor_line_spec.set_xdata([start_time, start_time])
                self.canvas.draw_idle()

    def delete_selected_marker(self):
        """删除表格中选中的标记"""
        selection = self.marker_tree.selection()
        if not selection:
            messagebox.showwarning("提示", "请先在列表中选中一条标记")
            return
        # 支持多选删除：按 tags 里的索引倒序删，避免下标错位
        idxs = []
        for item in selection:
            try:
                idxs.append(int(self.marker_tree.item(item, "tags")[0]))
            except Exception:
                pass
        if not idxs:
            return
        for i in sorted(idxs, reverse=True):
            if 0 <= i < len(self.markers):
                del self.markers[i]
        self.update_marker_list()
        self.plot_waveform() # <-- 刷新两个图

    # 波形拖动指针
    def _set_position_from_time(self, t):
        if not self.audio:
            return
        duration = len(self.audio) / 1000
        t = float(np.clip(t, 0, duration))
        self.current_position = t
        self.progress_scale.set(t)
        self.update_time_label()
        if self.cursor_line is not None:
            self.cursor_line.set_xdata([t, t])
            if self.cursor_line_spec is not None: # <-- 新增
                self.cursor_line_spec.set_xdata([t, t])
            self.canvas.draw_idle()

    def on_wave_press(self, event):
        # 修改：现在点击两个子图中的任何一个都有效
        if not self.audio or event.inaxes not in [self.ax, self.ax_spec] or event.xdata is None or event.button != 1:
            return
        self.stop_playback()
        self.dragging = True
        self._set_position_from_time(event.xdata)

    def on_wave_move(self, event):
        # 修改：现在点击两个子图中的任何一个都有效
        if not self.dragging or not self.audio or event.inaxes not in [self.ax, self.ax_spec] or event.xdata is None:
            return
        self._set_position_from_time(event.xdata)

    def on_wave_release(self, event):
        self.dragging = False

    # UI 定时刷新
    def ui_tick(self):
        if self.audio and self.playing and self.play_start_walltime is not None:
            duration = len(self.audio) / 1000
            elapsed = time.time() - self.play_start_walltime
            pos = min(self.play_start_position + elapsed, duration)
            self.current_position = pos
            self.progress_scale.set(pos)
            if self.cursor_line is not None:
                self.cursor_line.set_xdata([pos, pos])
                if self.cursor_line_spec is not None: # <-- 新增
                    self.cursor_line_spec.set_xdata([pos, pos])
            self.update_time_label()
            if pos >= duration:
                self.playing = False
                self.play_start_walltime = None
        self.root.after(16, self.ui_tick)

def main():
    """主函数"""
    if librosa is None:
        messagebox.showwarning("缺少依赖", "未找到 'librosa' 库。\n梅尔谱图功能将不可用。\n请通过 'pip install librosa' 来安装。")
    
    root = tk.Tk()
    app = AudioMarkerTool(root)
    root.mainloop()

if __name__ == "__main__":
    main()