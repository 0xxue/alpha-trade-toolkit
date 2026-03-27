# -*- coding: utf-8 -*-
"""
Token检测与QR刷新面板
"""
import customtkinter as ctk
from tkinter import messagebox
import tkinter as tk
from tkinter import ttk
import threading
import logging
from typing import List, Dict
import os
from pathlib import Path

from core.config_manager import ConfigManager
from core.user_manager import UserManager
from core.server_manager import ServerManager

logger = logging.getLogger(__name__)

class TokenCheckPanel:
    """Token检测与QR刷新面板"""

    def __init__(self, parent, config_manager: ConfigManager, user_manager: UserManager, server_manager: ServerManager):
        self.parent = parent
        self.config_manager = config_manager
        self.user_manager = user_manager
        self.server_manager = server_manager

        self.checking_in_progress = False
        self.user_status = {}  # {username: {'server': '', 'status': 'ok'/'expired'/'unknown', 'url': ''}}

        # 导入team_manager
        from core.team_manager import TeamManager
        self.team_manager = TeamManager()

        self.create_widgets()

    def create_widgets(self):
        """创建组件"""
        # 主框架
        self.main_frame = ctk.CTkFrame(self.parent)
        self.main_frame.pack(fill="both", expand=True, padx=5, pady=5)

        # 顶部操作框架
        self.top_frame = ctk.CTkFrame(self.main_frame)
        self.top_frame.pack(fill="x", padx=10, pady=5)

        self.create_top_controls()

        # 用户列表框架
        self.list_frame = ctk.CTkFrame(self.main_frame)
        self.list_frame.pack(fill="both", expand=True, padx=10, pady=5)

        self.create_user_list()

        # 底部操作框架
        self.bottom_frame = ctk.CTkFrame(self.main_frame)
        self.bottom_frame.pack(fill="x", padx=10, pady=5)

        self.create_bottom_controls()

    def create_top_controls(self):
        """创建顶部控制区域"""
        title_label = ctk.CTkLabel(self.top_frame, text="Token检测与QR刷新", font=ctk.CTkFont(size=16, weight="bold"))
        title_label.pack(pady=5)

        # 操作按钮框架
        btn_frame = ctk.CTkFrame(self.top_frame)
        btn_frame.pack(fill="x", pady=5)

        self.load_users_btn = ctk.CTkButton(btn_frame, text="批量加载用户", command=self.load_users,
                                           font=ctk.CTkFont(size=14, weight="bold"))
        self.load_users_btn.pack(side="left", padx=5)

        self.check_selected_btn = ctk.CTkButton(btn_frame, text="检测选中用户Token", command=self.check_selected_users,
                                                font=ctk.CTkFont(size=14, weight="bold"))
        self.check_selected_btn.pack(side="left", padx=5)

        self.check_all_btn = ctk.CTkButton(btn_frame, text="检测所有用户Token", command=self.check_all_users,
                                          font=ctk.CTkFont(size=14))
        self.check_all_btn.pack(side="left", padx=5)

    def create_user_list(self):
        """创建用户列表"""
        # 标题
        list_title = ctk.CTkLabel(self.list_frame, text="用户列表", font=ctk.CTkFont(size=14, weight="bold"))
        list_title.pack(pady=5)

        # 创建Treeview
        tree_frame = ctk.CTkFrame(self.list_frame)
        tree_frame.pack(fill="both", expand=True, padx=5, pady=5)

        # 滚动条
        scrollbar_y = ttk.Scrollbar(tree_frame, orient="vertical")
        scrollbar_x = ttk.Scrollbar(tree_frame, orient="horizontal")

        # 表格
        self.user_tree = ttk.Treeview(tree_frame,
                                      columns=("username", "server", "status", "url"),
                                      show="tree headings",
                                      yscrollcommand=scrollbar_y.set,
                                      xscrollcommand=scrollbar_x.set)

        scrollbar_y.config(command=self.user_tree.yview)
        scrollbar_x.config(command=self.user_tree.xview)

        # 列定义
        self.user_tree.column("#0", width=50, minwidth=50, anchor="center")
        self.user_tree.column("username", width=200, minwidth=150, anchor="w")
        self.user_tree.column("server", width=200, minwidth=150, anchor="w")
        self.user_tree.column("status", width=100, minwidth=80, anchor="center")
        self.user_tree.column("url", width=300, minwidth=200, anchor="w")

        # 列标题
        self.user_tree.heading("#0", text="☑", anchor="center")
        self.user_tree.heading("username", text="用户名", anchor="w")
        self.user_tree.heading("server", text="服务器", anchor="w")
        self.user_tree.heading("status", text="Token状态", anchor="center")
        self.user_tree.heading("url", text="扫码链接", anchor="w")

        # 布局
        self.user_tree.pack(side="left", fill="both", expand=True)
        scrollbar_y.pack(side="right", fill="y")
        scrollbar_x.pack(side="bottom", fill="x")

        # 双击复制链接
        self.user_tree.bind('<Double-1>', self.on_double_click)

    def create_bottom_controls(self):
        """创建底部控制区域"""
        # 过期用户操作框架
        expired_frame = ctk.CTkFrame(self.bottom_frame)
        expired_frame.pack(fill="x", pady=5)

        self.start_qr_btn = ctk.CTkButton(expired_frame, text="为过期用户启动QR扫码",
                                         command=self.start_qr_for_expired,
                                         font=ctk.CTkFont(size=14, weight="bold"),
                                         fg_color="orange")
        self.start_qr_btn.pack(side="left", padx=5)

        self.download_headers_btn = ctk.CTkButton(expired_frame, text="下载已刷新的Headers到本地",
                                                 command=self.download_headers,
                                                 font=ctk.CTkFont(size=14))
        self.download_headers_btn.pack(side="left", padx=5)

        self.team_management_btn = ctk.CTkButton(expired_frame, text="👥 团队管理",
                                                command=self.open_team_management,
                                                font=ctk.CTkFont(size=14, weight="bold"),
                                                fg_color="blue")
        self.team_management_btn.pack(side="left", padx=5)

        # 状态栏
        self.status_label = ctk.CTkLabel(self.bottom_frame, text="准备就绪", font=ctk.CTkFont(size=12))
        self.status_label.pack(pady=5)

    def load_users(self):
        """批量加载用户"""
        try:
            self.update_status("正在加载用户...")

            # 清空现有列表
            for item in self.user_tree.get_children():
                self.user_tree.delete(item)

            self.user_status.clear()

            # 从account目录加载所有用户
            account_dir = Path("account")
            if not account_dir.exists():
                messagebox.showwarning("警告", "account 目录不存在！")
                self.update_status("加载失败")
                return

            # 扫描所有 headers 文件
            headers_files = list(account_dir.glob("new_account_headers_*.txt"))

            if not headers_files:
                messagebox.showinfo("提示", "未找到任何用户配置文件")
                self.update_status("未找到用户")
                return

            # 获取所有服务器配置
            servers = self.config_manager.get_all_servers()
            server_map = {s['username']: s for s in servers}

            # 加载用户
            loaded_count = 0
            for headers_file in headers_files:
                # 提取用户名
                filename = headers_file.stem
                username = filename.replace("new_account_headers_", "")

                # 获取对应的服务器
                server_info = server_map.get(username)
                server_str = f"{server_info['host']}:{server_info['port']}" if server_info else "未配置"

                # 添加到列表
                self.user_tree.insert("", "end", text="☐", values=(username, server_str, "未检测", ""))

                # 保存到状态字典
                self.user_status[username] = {
                    'server': server_str,
                    'server_info': server_info,
                    'status': 'unknown',
                    'url': ''
                }

                loaded_count += 1

            self.update_status(f"已加载 {loaded_count} 个用户")
            messagebox.showinfo("成功", f"成功加载 {loaded_count} 个用户")

        except Exception as e:
            logger.error(f"加载用户失败: {str(e)}")
            messagebox.showerror("错误", f"加载用户失败: {str(e)}")
            self.update_status("加载失败")

    def check_token_via_api(self, server_info, username):
        """通过SSH连接到服务器，调用API检测Token是否过期"""
        try:
            # 使用服务器管理器执行命令
            # 读取headers文件并检测
            check_command = f"""
cd ~/trading &&
python3 << 'PYTHON_EOF'
import requests
import os

headers_file = 'account/new_account_headers_{username}.txt'
if not os.path.exists(headers_file):
    print('FILE_NOT_FOUND')
    exit(1)

# 读取headers文件
with open(headers_file, 'r', encoding='utf-8') as f:
    lines = f.readlines()

# 解析headers
headers = {{}}
i = 0
while i < len(lines):
    line = lines[i].strip()
    if line and not line.startswith('#'):
        if ':' in line and i + 1 < len(lines):
            key = line.rstrip(':')
            value = lines[i + 1].strip()
            headers[key] = value
            i += 2
        else:
            i += 1
    else:
        i += 1

# 调用用户信息API测试
try:
    response = requests.post(
        'https://www.binance.com/bapi/accounts/v1/public/account/me',
        headers=headers,
        timeout=10
    )
    if response.status_code == 401:
        print('EXPIRED')
    elif response.status_code == 200:
        print('OK')
    else:
        print(f'UNKNOWN:{{response.status_code}}')
except Exception as e:
    print(f'ERROR:{{str(e)}}')
PYTHON_EOF
"""

            success, stdout, stderr = self.server_manager.execute_command(server_info, check_command)

            if success:
                output = stdout.strip()
                logger.info(f"[{username}] Token检测结果: {output}")

                if 'EXPIRED' in output:
                    return True  # Token过期
                elif 'OK' in output:
                    return False  # Token有效
                else:
                    logger.warning(f"[{username}] Token检测返回未知结果: {output}")
                    return False  # 默认认为未过期
            else:
                logger.error(f"[{username}] 执行检测命令失败: {stderr}")
                return False  # 执行失败，默认未过期

        except Exception as e:
            logger.error(f"[{username}] Token检测异常: {str(e)}")
            return False  # 异常情况，默认未过期

    def check_selected_users(self):
        """检测选中用户的Token"""
        selected_items = self.user_tree.selection()
        if not selected_items:
            messagebox.showwarning("提示", "请先选择要检测的用户")
            return

        usernames = []
        for item in selected_items:
            values = self.user_tree.item(item, 'values')
            if values:
                usernames.append(values[0])

        self.check_users_token(usernames)

    def check_all_users(self):
        """检测所有用户的Token"""
        if not self.user_status:
            messagebox.showwarning("提示", "请先加载用户列表")
            return

        usernames = list(self.user_status.keys())
        self.check_users_token(usernames)

    def check_users_token(self, usernames: List[str]):
        """检测指定用户的Token是否过期"""
        if self.checking_in_progress:
            messagebox.showwarning("提示", "检测正在进行中...")
            return

        def check_thread():
            try:
                self.checking_in_progress = True
                self.update_status(f"正在检测 {len(usernames)} 个用户的Token...")

                for i, username in enumerate(usernames):
                    # 更新进度
                    self.update_status(f"检测中 ({i+1}/{len(usernames)}): {username}")

                    server_info = self.user_status[username].get('server_info')
                    if not server_info:
                        logger.warning(f"用户 {username} 未配置服务器，跳过")
                        self.user_status[username]['status'] = 'unknown'
                        continue

                    # 实际检测Token是否过期
                    is_expired = self.check_token_via_api(server_info, username)

                    status = "过期" if is_expired else "正常"
                    self.user_status[username]['status'] = 'expired' if is_expired else 'ok'

                    # 更新列表显示
                    for item in self.user_tree.get_children():
                        values = self.user_tree.item(item, 'values')
                        if values[0] == username:
                            self.user_tree.item(item, values=(values[0], values[1], status, values[3]))
                            # 如果过期，标记为红色
                            if is_expired:
                                self.user_tree.item(item, tags=('expired',))
                            break

                # 配置标签颜色
                self.user_tree.tag_configure('expired', background='#ffcccc')

                expired_count = sum(1 for s in self.user_status.values() if s['status'] == 'expired')
                self.update_status(f"检测完成！{expired_count} 个用户Token已过期")

                messagebox.showinfo("完成", f"Token检测完成\n过期用户: {expired_count}\n正常用户: {len(usernames) - expired_count}")

            except Exception as e:
                logger.error(f"检测Token失败: {str(e)}")
                messagebox.showerror("错误", f"检测失败: {str(e)}")
                self.update_status("检测失败")
            finally:
                self.checking_in_progress = False

        thread = threading.Thread(target=check_thread)
        thread.daemon = True
        thread.start()

    def start_qr_service_on_server(self, server_info, username):
        """在服务器上启动QR服务"""
        try:
            # 1. 停止可能存在的旧QR服务
            stop_command = "pkill -f 'qr_server.py' || true"
            self.server_manager.execute_command(server_info, stop_command)
            logger.info(f"[{username}] 已停止旧QR服务（如果存在）")

            # 2. 启动新的QR服务（后台运行）
            start_command = f"""
cd ~/trading &&
nohup python3 qr_service/qr_server.py --username="{username}" --port=5000 > qr_service/qr.log 2>&1 &
echo $! > qr_service/qr.pid
"""
            success, stdout, stderr = self.server_manager.execute_command(server_info, start_command)

            if success:
                logger.info(f"[{username}] QR服务启动命令已执行")

                # 3. 等待1秒后检查服务是否真的启动了
                import time
                time.sleep(1)

                check_command = "ps aux | grep 'qr_server.py' | grep -v grep | wc -l"
                success2, stdout2, stderr2 = self.server_manager.execute_command(server_info, check_command)

                if success2:
                    count = int(stdout2.strip())
                    if count > 0:
                        logger.info(f"[{username}] QR服务已成功启动（进程数: {count}）")
                        return True
                    else:
                        logger.error(f"[{username}] QR服务启动失败，未找到进程")
                        return False
                else:
                    logger.warning(f"[{username}] 无法确认QR服务状态，默认认为成功")
                    return True
            else:
                logger.error(f"[{username}] 启动QR服务命令失败: {stderr}")
                return False

        except Exception as e:
            logger.error(f"[{username}] 启动QR服务异常: {str(e)}")
            return False

    def start_qr_for_expired(self):
        """为过期用户启动QR扫码服务"""
        # 找出所有过期的用户
        expired_users = [username for username, info in self.user_status.items()
                        if info['status'] == 'expired']

        if not expired_users:
            messagebox.showinfo("提示", "没有检测到过期的用户")
            return

        # 确认
        result = messagebox.askyesno("确认",
                                    f"将为以下 {len(expired_users)} 个用户启动QR扫码服务：\n" +
                                    "\n".join(expired_users[:5]) +
                                    (f"\n... (共{len(expired_users)}个)" if len(expired_users) > 5 else "") +
                                    "\n\n确定继续？")
        if not result:
            return

        def start_qr_thread():
            try:
                self.update_status(f"正在为 {len(expired_users)} 个用户启动QR服务...")

                for i, username in enumerate(expired_users):
                    server_info = self.user_status[username].get('server_info')
                    if not server_info:
                        logger.warning(f"用户 {username} 未配置服务器，跳过")
                        continue

                    self.update_status(f"启动QR服务 ({i+1}/{len(expired_users)}): {username}")

                    # SSH连接到服务器，启动QR服务
                    success = self.start_qr_service_on_server(server_info, username)

                    if success:
                        # 生成访问链接
                        qr_url = f"http://{server_info.ip}:5000"
                        self.user_status[username]['url'] = qr_url
                        logger.info(f"[{username}] QR服务已启动: {qr_url}")
                    else:
                        logger.error(f"[{username}] QR服务启动失败")
                        self.user_status[username]['url'] = "启动失败"

                    # 更新列表显示
                    for item in self.user_tree.get_children():
                        values = self.user_tree.item(item, 'values')
                        if values[0] == username:
                            self.user_tree.item(item, values=(values[0], values[1], "QR已启动", qr_url))
                            break

                self.update_status(f"QR服务已全部启动！")

                # 显示链接列表
                links_text = "\n".join([f"{u}: {self.user_status[u]['url']}" for u in expired_users])
                messagebox.showinfo("QR服务已启动",
                                   f"以下用户的QR扫码服务已启动：\n\n{links_text}\n\n请将对应链接发送给用户")

            except Exception as e:
                logger.error(f"启动QR服务失败: {str(e)}")
                messagebox.showerror("错误", f"启动失败: {str(e)}")
                self.update_status("启动失败")

        thread = threading.Thread(target=start_qr_thread)
        thread.daemon = True
        thread.start()

    def download_headers(self):
        """下载已刷新的Headers到本地"""
        # 找出状态为completed或有URL的用户
        completed_users = []
        for username, info in self.user_status.items():
            if info.get('url') and info['url'] not in ['', '启动失败']:
                completed_users.append(username)

        if not completed_users:
            messagebox.showinfo("提示", "没有找到已完成扫码的用户")
            return

        # 确认
        result = messagebox.askyesno("确认",
                                    f"将下载以下 {len(completed_users)} 个用户的Headers到本地：\n" +
                                    "\n".join(completed_users[:5]) +
                                    (f"\n... (共{len(completed_users)}个)" if len(completed_users) > 5 else "") +
                                    "\n\n确定继续？")
        if not result:
            return

        def download_thread():
            try:
                self.update_status(f"正在下载 {len(completed_users)} 个用户的Headers...")

                success_count = 0
                failed_count = 0

                for i, username in enumerate(completed_users):
                    server_info = self.user_status[username].get('server_info')
                    if not server_info:
                        logger.warning(f"用户 {username} 未配置服务器，跳过")
                        failed_count += 1
                        continue

                    self.update_status(f"下载Headers ({i+1}/{len(completed_users)}): {username}")

                    try:
                        # 使用paramiko SFTP下载文件
                        import paramiko

                        ssh = paramiko.SSHClient()
                        ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
                        ssh.connect(
                            server_info.ip,
                            username=server_info.ssh_user,
                            password=server_info.ssh_password,
                            timeout=15,
                            banner_timeout=10,
                            auth_timeout=10
                        )

                        sftp = ssh.open_sftp()

                        # 远程文件路径
                        remote_file = f"~/trading/account/new_account_headers_{username}.txt"
                        # 本地文件路径
                        local_file = f"account/new_account_headers_{username}.txt"

                        # 确保本地account目录存在
                        os.makedirs("account", exist_ok=True)

                        # 下载文件
                        sftp.get(remote_file, local_file)

                        sftp.close()
                        ssh.close()

                        logger.info(f"[{username}] Headers文件已下载到: {local_file}")
                        success_count += 1

                    except Exception as e:
                        logger.error(f"[{username}] 下载失败: {str(e)}")
                        failed_count += 1
                        continue

                # 完成提示
                result_msg = f"Headers下载完成\n\n✅ 成功: {success_count}\n❌ 失败: {failed_count}"
                self.update_status(f"下载完成: 成功 {success_count}/{len(completed_users)}")
                messagebox.showinfo("下载完成", result_msg)

            except Exception as e:
                logger.error(f"下载Headers失败: {e}")
                messagebox.showerror("错误", f"下载失败:\n{e}")

        thread = threading.Thread(target=download_thread)
        thread.daemon = True
        thread.start()

    def on_double_click(self, event):
        """双击复制链接"""
        item = self.user_tree.selection()[0]
        values = self.user_tree.item(item, 'values')

        if len(values) > 3 and values[3]:
            # 复制链接到剪贴板
            self.parent.clipboard_clear()
            self.parent.clipboard_append(values[3])
            messagebox.showinfo("提示", f"已复制链接到剪贴板：\n{values[3]}")

    def update_status(self, message: str):
        """更新状态栏"""
        self.status_label.configure(text=message)
        logger.info(f"[TokenCheck] {message}")

    def open_team_management(self):
        """打开团队管理页面"""
        try:
            # 获取所有团队长（有下级的用户）
            all_leaders = self.team_manager.get_all_leaders()

            if not all_leaders:
                messagebox.showinfo("提示", "暂无团队长\n\n请先在【用户管理】中为用户设置上下级关系")
                return

            # 弹出对话框选择团队长
            dialog = ctk.CTkToplevel(self.parent)
            dialog.title("选择团队长")
            dialog.geometry("400x500")
            dialog.transient(self.parent)
            dialog.grab_set()

            # 标题
            title_label = ctk.CTkLabel(dialog, text="👥 选择要查看的团队长",
                                      font=ctk.CTkFont(size=16, weight="bold"))
            title_label.pack(pady=15)

            # 提示
            tip_label = ctk.CTkLabel(dialog, text="选择一个团队长，查看其下级管理",
                                   font=ctk.CTkFont(size=12))
            tip_label.pack(pady=5)

            # 团队长列表框架
            list_frame = ctk.CTkFrame(dialog)
            list_frame.pack(fill="both", expand=True, padx=15, pady=15)

            # 创建滚动列表
            import tkinter
            leader_listbox = tkinter.Listbox(list_frame, font=("Arial", 12), height=15)
            leader_listbox.pack(fill="both", expand=True)

            # 填充团队长列表
            leader_info_list = []
            for leader in sorted(all_leaders):
                stats = self.team_manager.get_stats(leader)
                display_text = f"{leader} (下级: {stats['direct_subordinates']}人, 团队: {stats['total_subordinates']}人)"
                leader_listbox.insert("end", display_text)
                leader_info_list.append(leader)

            # 按钮框架
            btn_frame = ctk.CTkFrame(dialog)
            btn_frame.pack(fill="x", padx=15, pady=15)

            def open_dashboard():
                selection = leader_listbox.curselection()
                if not selection:
                    messagebox.showwarning("提示", "请选择一个团队长")
                    return

                leader_username = leader_info_list[selection[0]]
                dialog.destroy()

                # 启动Flask服务并打开浏览器
                self.launch_team_dashboard(leader_username)

            open_btn = ctk.CTkButton(btn_frame, text="打开团队管理页面", command=open_dashboard,
                                   fg_color="green", width=200)
            open_btn.pack(side="left", padx=5, expand=True)

            cancel_btn = ctk.CTkButton(btn_frame, text="取消", command=dialog.destroy, width=100)
            cancel_btn.pack(side="left", padx=5)

        except Exception as e:
            logger.error(f"打开团队管理失败: {e}")
            messagebox.showerror("错误", f"打开团队管理失败:\n{e}")

    def launch_team_dashboard(self, leader_username: str):
        """启动团队管理Web服务"""
        try:
            import webbrowser
            import threading
            import time

            # 检查Flask服务是否已启动
            port = 5001
            url = f"http://localhost:{port}/team/{leader_username}"

            # 启动Flask服务（在后台线程）
            def start_flask():
                try:
                    from web.team_dashboard import app, set_managers
                    # 传递manager实例
                    set_managers(self.team_manager, self.config_manager, self.user_manager, self.server_manager)
                    app.run(host='0.0.0.0', port=port, debug=False, use_reloader=False)
                except Exception as e:
                    logger.error(f"Flask服务启动失败: {e}")

            # 检查服务是否已运行
            import socket
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            result = sock.connect_ex(('localhost', port))
            sock.close()

            if result != 0:
                # 服务未运行，启动它
                flask_thread = threading.Thread(target=start_flask, daemon=True)
                flask_thread.start()
                logger.info(f"Flask服务启动中... 端口: {port}")

                # 等待服务启动
                for _ in range(10):
                    time.sleep(0.5)
                    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                    result = sock.connect_ex(('localhost', port))
                    sock.close()
                    if result == 0:
                        break
            else:
                logger.info(f"Flask服务已运行，端口: {port}")

            # 打开浏览器
            webbrowser.open(url)
            messagebox.showinfo("成功", f"团队管理页面已在浏览器中打开\n\n{url}")

        except Exception as e:
            logger.error(f"启动团队管理服务失败: {e}")
            messagebox.showerror("错误", f"启动团队管理服务失败:\n{e}")
