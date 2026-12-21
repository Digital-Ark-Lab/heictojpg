# -*- coding: utf-8 -*-
import sys
import os
from concurrent.futures import ThreadPoolExecutor
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
                             QHBoxLayout, QPushButton, QFileDialog, QLabel,
                             QProgressBar, QListWidget, QMessageBox, QDialog)
from PySide6.QtGui import QIcon
from PIL import Image, ImageOps
import pillow_heif
import piexif

# 注册支持 HEIF 格式
pillow_heif.register_heif_opener()

# 仅保留移动端 HEIF/HEIC 格式及标准图像后缀定义
SUPPORTED_EXTS = ('.heic', '.heif', '.jpg', '.jpeg', '.png')

def resource_path(relative_path):
    if hasattr(sys, '_MEIPASS'):
        return os.path.join(sys._MEIPASS, relative_path)
    return os.path.join(os.path.abspath("."), relative_path)


class DragDropListWidget(QListWidget):
    filesDropped = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setSelectionMode(QListWidget.ExtendedSelection)

        self.label = QLabel("把 HEIC/HEIF文件夹或照片拖拽到这里", self)
        self.label.setAlignment(Qt.AlignCenter)
        self.label.setStyleSheet("color: #999; border: 2px dashed #ccc; font-size: 24px; font-weight: bold; background-color: transparent;")
        self.label.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setStyleSheet("QListWidget { border: 2px dashed #ccc; }")

    def resizeEvent(self, event):
        self.label.setGeometry(0, 0, self.width(), self.height())
        super().resizeEvent(event)
        self.label.setVisible(self.count() == 0)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.accept()
            self.setStyleSheet("QListWidget { border: 2px solid #1976D2; background-color: #f0f7ff; }")
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.setDropAction(Qt.CopyAction)
            event.accept()
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        self.setStyleSheet("QListWidget { border: 2px dashed #ccc; }")
        event.accept()

    def dropEvent(self, event):
        self.setStyleSheet("QListWidget { border: 2px dashed #ccc; }")
        files = []
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if os.path.isdir(path):
                for f in os.listdir(path):
                    if f.lower().endswith(SUPPORTED_EXTS):
                        files.append(os.path.join(path, f))
            elif path.lower().endswith(SUPPORTED_EXTS):
                files.append(path)
        
        files = list(dict.fromkeys(files))
        if files:
            self.filesDropped.emit(files)
            event.acceptProposedAction()


class ConverterThread(QThread):
    progress = Signal(int)
    finished = Signal(str)

    def __init__(self, files):
        super().__init__()
        self.files = files
        self.completed_count = 0

    def convert_image(self, file_path):
        """主转换函数 - 专注于 HEIF/HEIC 格式的高效分流与转换"""
        output_dir = None
        try:
            base_dir = os.path.dirname(file_path)
            output_dir = os.path.join(base_dir, "格式转换已完成")
            if not os.path.exists(output_dir):
                os.makedirs(output_dir, exist_ok=True)

            file_ext = os.path.splitext(file_path)[1].lower()
            file_name = os.path.basename(file_path)
            target_path = os.path.join(output_dir, os.path.splitext(file_name)[0] + ".jpg")
            
            raw_exif_bytes = None
            img = None

            # ========== 核心格式分流处理（仅保留 HEIF/HEIC 及标准图像逻辑） ==========
            if file_ext in ('.heic', '.heif'):
                try:
                    heif_file = pillow_heif.read_heif(file_path)
                    raw_exif_bytes = heif_file.info.get("exif")
                    img = Image.frombytes(heif_file.mode, heif_file.size, heif_file.data, 
                                         "raw", heif_file.mode, heif_file.stride)
                    img = ImageOps.exif_transpose(img)
                    
                    # 物理转正后重置 EXIF 方向标志为 1
                    if raw_exif_bytes:
                        try:
                            exif_dict = piexif.load(raw_exif_bytes)
                            if "0th" in exif_dict:
                                exif_dict["0th"][piexif.ImageIFD.Orientation] = 1
                                raw_exif_bytes = piexif.dump(exif_dict)
                        except:
                            pass
                except Exception as e:
                    print(f"HEIF 读取错误 {file_path}: {e}")
                    return None

            elif file_ext in ('.jpg', '.jpeg', '.png'):
                # 标准图像格式通道（保留无损转正及 EXIF 穿透）
                try:
                    img = Image.open(file_path)
                    if hasattr(img, 'info') and img.info.get("exif"):
                        raw_exif_bytes = img.info.get("exif")
                    img = ImageOps.exif_transpose(img)
                    
                    if raw_exif_bytes:
                        try:
                            exif_dict = piexif.load(raw_exif_bytes)
                            if "0th" in exif_dict:
                                exif_dict["0th"][piexif.ImageIFD.Orientation] = 1
                                raw_exif_bytes = piexif.dump(exif_dict)
                        except:
                            pass
                except Exception as e:
                    print(f"图像读取错误 {file_path}: {e}")
                    return None
            else:
                return None

            # ========== 最高画质无损保存 ==========
            if img:
                if img.mode not in ('RGB', 'L'):
                    img = img.convert('RGB')
                
                if raw_exif_bytes:
                    img.save(target_path, "JPEG", quality=100, exif=raw_exif_bytes, subsampling=0)
                else:
                    img.save(target_path, "JPEG", quality=100, subsampling=0)
                
                return output_dir
            return None
            
        except Exception as e:
            print(f"转换失败 {file_path}: {e}")
            return output_dir

    def run(self):
        last_dir = ""
        total = len(self.files)
        
        with ThreadPoolExecutor(max_workers=4) as executor:
            futures = [executor.submit(self.convert_image, f) for f in self.files]
            for future in futures:
                try:
                    res = future.result()
                    if res:
                        last_dir = res
                except Exception as e:
                    print(f"线程执行错误: {e}")
                
                self.completed_count += 1
                self.progress.emit(self.completed_count)

        if last_dir and os.path.exists(last_dir):
            try:
                os.startfile(last_dir)
            except:
                pass
        
        self.finished.emit(f"转换完成！共处理 {total} 个文件。")


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("heic/heif格式转换工具")
        self.setMinimumSize(550, 650)

        logo_path = resource_path("logo.png")
        if os.path.exists(logo_path):
            self.setWindowIcon(QIcon(logo_path))

        self.selected_files = []
        layout = QVBoxLayout()

        self.list_widget = DragDropListWidget()
        self.list_widget.filesDropped.connect(self.handle_files)
        layout.addWidget(self.list_widget)

        btn_box = QHBoxLayout()
        self.btn_select = QPushButton("选择部分照片")
        self.btn_select.setFixedHeight(40)
        self.btn_select.clicked.connect(self.select_files)
        self.btn_select_dir = QPushButton("选择整个文件夹")
        self.btn_select_dir.setFixedHeight(40)
        self.btn_select_dir.clicked.connect(self.select_directory)
        btn_box.addWidget(self.btn_select)
        btn_box.addWidget(self.btn_select_dir)
        layout.addLayout(btn_box)

        self.progress_bar = QProgressBar()
        self.progress_bar.setAlignment(Qt.AlignCenter)
        self.progress_bar.setStyleSheet("""
            QProgressBar {
                border: 1px solid grey;
                border-radius: 5px;
                text-align: center;
                height: 25px;
                font-weight: bold;
            }
            QProgressBar::chunk {
                background-color: #1976D2;
            }
        """)
        layout.addWidget(self.progress_bar)

        self.btn_start = QPushButton("开始转换")
        self.btn_start.setFixedHeight(50)
        self.btn_start.setStyleSheet("background-color: #1976D2; color: white; font-weight: bold; font-size: 14px;")
        self.btn_start.clicked.connect(self.start_process)
        layout.addWidget(self.btn_start)

        self.btn_info = QPushButton("软件介绍与开发背景")
        self.btn_info.setFixedHeight(35)
        self.btn_info.setStyleSheet("background-color: #f0f0f0; border: 1px dashed #999; color: #555;")
        self.btn_info.clicked.connect(self.show_tutorial)
        layout.addWidget(self.btn_info)

        widget = QWidget()
        widget.setLayout(layout)
        self.setCentralWidget(widget)

    def handle_files(self, files):
        if files:
            self.selected_files = files
            self.list_widget.clear()
            self.list_widget.addItems([os.path.basename(f) for f in files])
            self.progress_bar.setMaximum(len(files))
            self.progress_bar.setValue(0)

    def select_files(self):
        filter_str = "Images (" + " ".join(["*" + ext for ext in SUPPORTED_EXTS]) + ")"
        files, _ = QFileDialog.getOpenFileNames(self, "选择图片", "", filter_str)
        if files:
            self.handle_files(files)

    def select_directory(self):
        dir_path = QFileDialog.getExistingDirectory(self, "选择文件夹")
        if dir_path:
            found = [os.path.join(dir_path, f) for f in os.listdir(dir_path) if f.lower().endswith(SUPPORTED_EXTS)]
            if found:
                self.handle_files(found)

    def show_tutorial(self):
        tutorial_dialog = QDialog(self)
        tutorial_dialog.setWindowTitle("软件介绍与开发背景")
        
        logo_path = resource_path("logo.png")
        if os.path.exists(logo_path):
            tutorial_dialog.setWindowIcon(QIcon(logo_path))

        screen = self.screen() if hasattr(self, 'screen') else QApplication.primaryScreen()
        dpr = screen.devicePixelRatio() if screen else 1.0
        logical_width = int(1000 / dpr)
        
        tutorial_dialog.setMinimumWidth(logical_width)
        tutorial_dialog.setMaximumWidth(logical_width)
        
        tutorial_dialog.setWindowFlags(Qt.Window | Qt.WindowTitleHint | Qt.WindowCloseButtonHint)
        tutorial_dialog.setStyleSheet("background-color: #ffffff; border-radius: 0px;")
        
        main_v_layout = QVBoxLayout(tutorial_dialog)
        main_v_layout.setContentsMargins(0, 0, 0, 0)
        main_v_layout.setSpacing(0)

        content_label = QLabel()
        content_label.setWordWrap(True)
        content_label.setOpenExternalLinks(True)
        content_label.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.LinksAccessibleByMouse)
        content_label.setMaximumWidth(logical_width)
        content_label.setStyleSheet("background: white; padding: 30px; border: none; line-height: 150%;")

        content = """
<div style='font-family: "微软雅黑", "Microsoft YaHei", sans-serif; color: #333; line-height: 1.6; padding: 5px;'>
    <h2 style='color: #2E7D32; text-align: center; margin-top: 0;'>heic/heif格式转换工具 - 软件介绍与开发背景</h2>
    <hr style='border: none; border-top: 1px solid #eee; margin-bottom: 20px;'>

    <section>
        <p><b>一、 开发者信息</b><br>
        制作单位：01数字化与共享中心<br>
        开发者：阿冰<br>
        联系方式：imliubing123（微信，如有建议、bug、欢迎与我沟通）<br>
        开发语言：基于 Python 构建。</p>
    </section>

    <section>
        <p><b>二、 软件介绍</b><br>
        本软件旨在解决移动设备（iPhone/安卓）HEIC/HEIF 格式在 Windows 上查看不便的问题；<br><br>
        
        <b>软件优势：</b><br>
        1. <b>100% 全像素无损画质：</b>拒绝任何分辨率缩水，完美调用传感器最高物理像素进行转换。<br>
        2. <b>元数据完整性：</b>完美保留拍摄时间、光圈、快门、GPS 定位等 <b>EXIF 信息</b>，方便照片归档。<br>
        3. <b>纯粹高效：</b>界面简洁，支持多线程快速并发处理，支持拖拽和批量文件夹操作。<br><br>
        
        本软件不支持相机原文件转换 JPG，请使用 Photoshop 或Lightroom 等专业软件进行格式转换。</p>
    </section>

    <section>
        <p><b>三、 使用指南（重要避坑！）</b><br>
        为了确保照片能生成正确的时间戳，请务必保证照片 <b>元数据（EXIF）</b> 的完整性</p>
        <p><b>不同的拍摄设备，获取原图方法：</b></p>
        <div style='background-color: #f9f9f9; padding: 15px; border-left: 4px solid #2E7D32; margin-bottom: 15px;'>
            <p style='margin: 0 0 10px 0;'><b>1、上传</b><br>直接上传到阿里或百度网盘，元数据完整保存。</p>
            <p style='margin: 0 0 10px 0;'><b>2、拷贝</b><br>● <b>苹果手机（Windows）：</b>数据线连接手机 &gt; 此电脑 &gt; Apple iPhone &gt; Internal Storage &gt; 找到对应文件夹拷贝<br>● <b>安卓手机（Windows）：</b>数据线连接电脑 &gt; 手机下拉菜单选"传输文件" &gt; 此电脑 &gt; [手机型号] &gt; 内部存储 &gt; DCIM &gt; Camera &gt; 拷贝<br>● <b>相机（Windows）：</b>取出 SD 卡 &gt; 插入读卡器 &gt; 接入电脑 &gt; 此电脑 &gt; USB 驱动器 &gt; DCIM &gt; 100XXXXX &gt; 拷贝</p>
        </div>
        <p><span style='color: #d32f2f;'>● 避坑指南：请勿使用 QQ 或微信等即时聊天工具传输照片</span></p>
    </section>

    <section>
        <p><b>四、 授权与法律说明</b><br>
        ● <b>防骗提醒：</b>本软件由阿冰个人出于爱好开发，完全免费分享，如果您是付费购买，请联系商家。<br>
        ● <b>软件属性：</b>自由软件 (Free Software)。支持个人及商业用户免费使用、自由分发。<br>
    </section>

    <section>
        <p><b>五、 开发者心声</b><br>
        <b>● 背景介绍</b><br>
        阿冰是 90 后 IT 佬，也是一个社工 social worker（转行做了 4 年社工，也是物质到精神的历程，很开心）拍摄爱好者，10 多年来拍摄了几十万张照片，后兼职开了淘宝小店，做高质量照片印制，部分顾客也有为照片做后期处理的需求，很多软件不允许商用。 为了解决这个问题，我自己开发了这些小软件。</p>

        <p style='margin-top: 20px;'><b>● 高高质量兼职业务：</b></p>
        
        <div style='margin-bottom: 18px; padding: 12px 15px; background-color: #f0f4f0; border-radius: 4px; border-left: 3px solid #2E7D32;'>
            <p style='margin: 0;'><span style='background-color: #2E7D32; color: white; padding: 2px 6px; border-radius: 3px; font-size: 0.9em; margin-right: 8px;'>高质量印照片</span><br>
            <span style='display: block; margin-top: 5px;'>微喷打印，原装进口耗材，自费做了 SGS 无毒认证，色彩和分辨率都远超一般冲印技术。</span></p>
        </div>

        <div style='margin-bottom: 18px; padding: 12px 15px; background-color: #f0f4f0; border-radius: 4px; border-left: 3px solid #2E7D32;'>
            <p style='margin: 0;'><span style='background-color: #2E7D32; color: white; padding: 2px 6px; border-radius: 3px; font-size: 0.9em; margin-right: 8px;'>高质量扫描</span><br>
            <span style='display: block; margin-top: 5px;'>全系进口扫描设备、独立数字化工作室、硬核科普先行者（扫描行业中第一个做 DPI 科普的）。</span></p>
        </div>

        <p style='color: #2E7D32; font-style: italic; margin-left: 15px; margin-bottom: 25px;'>照片印了 20万张，扫描了 10多万张，口碑极佳。</p>

        <div style='border-top: 1px dashed #ccc; padding-top: 15px;'>
            <p><b>● 个人与社会责任：</b><br>
            关注环保 10 多年，现店里面的发货（打包）物料 80% 由全降解材料组成，尽可能降低环境负担。</p>
        </div>

        <p><b>● 非营利：</b><br>
        如果您觉得好用，欢迎关注我淘宝小店
        <a href='https://shop183295350.taobao.com/' style='color: #0000FF; text-decoration: underline; font-weight: bold;'>『小三洗照片』</a>
        给予支持（无需消费，点个关注即是最大的鼓励）。</p>
        
        <p style='text-align: center; margin-top: 30px; color: #888; font-size: 0.9em;'>后续，我应该还会陆续开发相关小软件共享出来，独乐乐不如众乐乐( ^ω^)</p>
    </section>
</div>"""
        content_label.setText(content)
        main_v_layout.addWidget(content_label)

        btn_container = QWidget()
        btn_container.setMaximumWidth(logical_width)
        btn_layout = QVBoxLayout(btn_container)
        btn_layout.setContentsMargins(30, 10, 30, 30)
        
        close_btn = QPushButton("确 定")
        close_btn.setFixedHeight(45)
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.setStyleSheet("background-color: #1976D2; color: white; font-weight: bold; border: none;")
        close_btn.clicked.connect(tutorial_dialog.accept)
        btn_container.setStyleSheet("background-color: white;")
        btn_layout.addWidget(close_btn)
        
        main_v_layout.addWidget(btn_container)
        tutorial_dialog.adjustSize()
        tutorial_dialog.exec()

    def start_process(self):
        if not self.selected_files:
            return
        self.btn_start.setEnabled(False)
        self.thread = ConverterThread(self.selected_files)
        self.thread.progress.connect(self.progress_bar.setValue)
        self.thread.finished.connect(lambda msg: (QMessageBox.information(self, "完成", msg), self.btn_start.setEnabled(True)))
        self.thread.start()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())