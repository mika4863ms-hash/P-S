import tkinter as tk
from tkinter import ttk, messagebox
import serial
import serial.tools.list_ports
import sys
import glob
from datetime import datetime
from threading import Thread, Event
import time
import string
import re

class SimplePrinter:
    ESC = b'\x1b'
    GS = b'\x1d'
    LF = b'\x0a'

    def __init__(self, port, baudrate=115200):
        self.port = port
        self.baudrate = baudrate
        self.connection = None

    def connect(self):
        try:
            port_to_open = self.port
            if sys.platform.startswith('win') and self.port.upper().startswith('COM') and int(self.port[3:]) > 9:
                port_to_open = f'\\\\.\\{self.port}'
            self.connection = serial.Serial(
                port=port_to_open,
                baudrate=self.baudrate,
                timeout=2,
                write_timeout=2
            )
            self.connection.write(self.ESC)  # Initialize
            return True
        except Exception as e:
            print(f"打印机连接失败: {e}")
            return False

    def print_text(self, text, bold=True, large=True, align='center'):
     if not self.connection:
         return
         
    # 重置所有格式
     self.send_command(self.ESC + b'@')  # 使用 ESC @ 更可靠
    
    # 设置对齐方式
     if align == 'center':
         self.send_command(self.ESC + b'a\x01')
     elif align == 'right':
         self.send_command(self.ESC + b'a\x02')
    
     # 设置字符大小和粗体
     if large:
         self.send_command(self.ESC + b'!\x30')  # 双倍宽高+粗体
     if bold:
         self.send_command(self.ESC + b'\x01')  # 粗体开
    
    # 发送文本（不再添加初始换行）
     if isinstance(text, str):
         text = text.encode('gbk', errors='ignore')
     self.send_command(text + self.LF)  # 仅保留文本后的换行
    
    # 重置格式
     self.send_command(self.ESC + b'@')
    def send_command(self, cmd):
        if self.connection:
            try:
                self.connection.write(cmd)
                time.sleep(0.01)  # Small delay to ensure command is processed
            except Exception as e:
                print(f"命令发送失败: {e}")

    def cut_paper(self, feed_lines=3):
        # More feed lines for better separation with larger text
        for _ in range(feed_lines):
            self.send_command(self.LF)
        # Partial cut command (full cut might not work on all printers)
        self.send_command(self.GS + b'\x56' + b'\x41' + b'\x03')  # Partial cut with 3mm feed

    def disconnect(self):
        if self.connection:
            self.connection.close()
            self.connection = None

class AutoWeightPrinter(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("自动重量打印系统")
        self.geometry("400x200")
        
        self.scale_serial = None
        self.printer = None
        self.scale_stop_event = Event()
        self.last_printed_weight = None  # Prevent duplicate printing
        
        self.setup_ui()
        self.auto_connect_devices()

    def setup_ui(self):
        self.status_label = tk.Label(self, text="正在搜索设备...", font=("Arial", 14))
        self.status_label.pack(pady=20)
        
        self.weight_label = tk.Label(self, text="等待重量数据...", font=("Arial", 24))
        self.weight_label.pack(pady=20)

    def auto_connect_devices(self):
        Thread(target=self.find_and_connect_devices, daemon=True).start()

    def find_and_connect_devices(self):
        while True:
            try:
                # 获取所有可用串口
                available_ports = list(serial.tools.list_ports.comports())
                
                # 更新状态显示
                if self.scale_serial and self.printer:
                    self.after(0, lambda: self.status_label.config(
                        text="设备已全部连接"))
                elif self.scale_serial:
                    self.after(0, lambda: self.status_label.config(
                        text="电子秤已连接，正在搜索打印机..."))
                elif self.printer:
                    self.after(0, lambda: self.status_label.config(
                        text="打印机已连接，正在搜索电子秤..."))
                
                # 如果还没有连接打印机和秤，尝试连接
                if not self.printer or not self.scale_serial:
                    for port in available_ports:
                        if not self.scale_serial:
                            try:
                                # 尝试作为电子秤连接
                                serial_conn = serial.Serial(port.device, 9600, timeout=1)
                                time.sleep(2)  # 等待连接稳定
                                if serial_conn.in_waiting > 0:  # 如果有数据，可能是电子秤
                                    self.scale_serial = serial_conn
                                    self.after(0, lambda p=port.device: self.status_label.config(
                                        text=f"电子秤已连接: {p}"))
                                    Thread(target=self.read_scale_data, daemon=True).start()
                                else:
                                    serial_conn.close()
                            except:
                                pass

                        if not self.printer:
                            # 尝试作为打印机连接
                            printer = SimplePrinter(port.device)
                            if printer.connect():
                                self.printer = printer
                                self.after(0, lambda p=port.device: self.status_label.config(
                                    text=f"打印机已连接: {p}"))

                time.sleep(5)  # 每5秒检查一次连接状态
            except Exception as e:
                print(f"设备连接错误: {e}")
                time.sleep(5)

    def read_scale_data(self):
        while not self.scale_stop_event.is_set():
            try:
                if self.scale_serial and self.scale_serial.in_waiting > 0:
                    data = self.scale_serial.read_all()
                    ascii_str = data.decode('ascii', errors='replace')
                    self.process_scale_data(ascii_str)
            except Exception as e:
                print(f"读取电子秤数据错误: {e}")
                # Try to reconnect scale if error occurs
                if self.scale_serial:
                    try:
                        self.scale_serial.close()
                    except:
                        pass
                    self.scale_serial = None
            time.sleep(0.1)

    def process_scale_data(self, ascii_data):
        printable = ''.join([c if c in string.printable else '' for c in ascii_data])
        numbers = re.findall(r'[-+]?\d*\.?\d+', printable)
        for num_str in numbers:
            try:
                num = float(num_str)
                if 0.1 <= num <= 999.9:
                    weight_rounded = round(num, 1)
                    self.after(0, lambda w=weight_rounded: self.weight_label.config(
                        text=f"当前重量: {w} 磅"))
                    
                    # Only print if weight is different from last printed weight
                    if self.last_printed_weight != weight_rounded:
                        self.print_weight(weight_rounded)
                        self.last_printed_weight = weight_rounded
                    return
            except ValueError:
                continue

    def print_weight(self, weight):
        if self.printer:
            try:
                # 在打印时将重量增加1公斤
                printed_weight = weight + 1.0
                # Print the weight in very large text, centered
                self.printer.print_text(f"{printed_weight:.1f} ", bold=True, large=True, align='center')
                self.printer.print_text(f"", bold=True, large=True, align='center')
                self.printer.print_text(f"", bold=True, large=True, align='center')
                # Print timestamp in normal size
                now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                self.printer.print_text(now, bold=False, large=False, align='center')
                
                # Cut paper with extra feed
                self.printer.cut_paper(feed_lines=4)
                
                print(f"已打印重量: {printed_weight:.1f} kg (原始重量: {weight:.1f} kg)")
            except Exception as e:
                print(f"打印错误: {e}")

    def on_closing(self):
        self.scale_stop_event.set()
        if self.scale_serial:
            try:
                self.scale_serial.close()
            except:
                pass
        if self.printer:
            self.printer.disconnect()
        self.destroy()

if __name__ == "__main__":
    app = AutoWeightPrinter()
    app.protocol("WM_DELETE_WINDOW", app.on_closing)
    app.mainloop()