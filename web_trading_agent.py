# -*- coding: utf-8 -*-
"""
Web交易代理程序 - 服务器端运行
这是部署到服务器上的Web交易程序
自己管理Playwright浏览器，通过DOM操作执行交易
"""
import sys
import os
import logging
import time
import json
import requests
import threading
from datetime import datetime
from playwright.sync_api import sync_playwright
from wear_manager import get_wear_manager

# 强制Python不缓冲输出，确保日志实时输出且格式正确
os.environ['PYTHONUNBUFFERED'] = '1'
sys.stdout.reconfigure(line_buffering=True) if hasattr(sys.stdout, 'reconfigure') else None
sys.stderr.reconfigure(line_buffering=True) if hasattr(sys.stderr, 'reconfigure') else None

# 设置日志 - 确保输出到stderr，便于SSH捕获
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('web_trading_agent.log', mode='a', encoding='utf-8'),
        logging.StreamHandler(sys.stderr)  # 明确输出到stderr
    ],
    force=True  # 强制重新配置logging
)

logger = logging.getLogger(__name__)


class WebTradingAgent:
    """Web交易代理 - 通过DOM操作执行交易"""

    def __init__(self):
        self.running = False
        self.username = None
        self.trading_thread = None
        self.trading_config = {}
        self.session = None  # requests session
        self.token_cache = {}  # 代币信息缓存
        self.web_port = None  # Web服务端口（从deployment_mode_manager获取）

        # Playwright相关
        self.playwright = None
        self.browser = None
        self.page = None

        # 🚨 2FA API验证相关
        self.last_biz_no = None  # 最后一次捕获的bizNo
        self.last_order_response = None  # 最后一次下单响应

        # 🚨 2FA重试计数器（实例变量，用于跨方法跟踪）
        self.current_buy_2fa_count = 0  # 当前买单2FA次数
        self.current_sell_2fa_count = 0  # 当前卖单2FA次数

        # 🚨 错误记录标志（避免重复记录）
        self.has_phone_verification_error = False  # 是否已记录手机验证错误
        self.has_2fa_error = False  # 是否已记录2FA错误
        self.has_session_expiration_error = False  # 是否已记录会话过期错误

        # 📊 磨损管理器
        self.wear_manager = get_wear_manager()
        self.initial_balance = 0.0  # 初始余额（用于磨损计算）

        logger.debug("Web交易代理初始化完成")

    def load_2fa_secret(self) -> str:
        """加载2FA秘钥"""
        try:
            secret_file = f"/root/2fa_secret_{self.username}.txt"
            logger.info(f"🔍 查找2FA秘钥文件: {secret_file}")

            if os.path.exists(secret_file):
                with open(secret_file, 'r', encoding='utf-8') as f:
                    secret = f.read().strip()
                    if secret:
                        logger.info(f"✅ 已加载2FA秘钥 (长度: {len(secret)})")
                        return secret
            logger.warning(f"⚠️ 未找到2FA秘钥文件")
            return None
        except Exception as e:
            logger.error(f"加载2FA秘钥失败: {e}")
            return None

    def generate_2fa_code(self, secret: str) -> str:
        """生成6位2FA验证码"""
        try:
            import pyotp
            totp = pyotp.TOTP(secret)
            code = totp.now()

            current_time = time.time()
            time_step = 30
            remaining = time_step - (current_time % time_step)

            logger.info(f"🔐 生成2FA验证码: {code} (剩余有效时间: {remaining:.1f}秒)")
            return code
        except Exception as e:
            logger.error(f"生成2FA验证码失败: {e}")
            return None

    def auto_verify_2fa_api(self, biz_no: str) -> bool:
        """通过API自动完成2FA验证"""
        try:
            logger.info(f"🔐 开始API方式2FA验证 (bizNo: {biz_no})")

            # 1. 加载秘钥
            secret = self.load_2fa_secret()
            if not secret:
                logger.error("❌ 未找到2FA秘钥")
                return False

            # 2. 生成验证码
            verify_code = self.generate_2fa_code(secret)
            if not verify_code:
                logger.error("❌ 生成验证码失败")
                return False

            # 3. 调用验证API
            url = "https://www.binance.com/bapi/accounts/v1/private/risk/challenge/verifySingleFactor"
            payload = {
                "bizNo": biz_no,
                "bizType": "DEX_ALPHA_LIMIT",
                "verifyType": "GOOGLE",
                "verifyCode": verify_code
            }

            headers = self.session.headers.copy()
            headers.update({
                "content-type": "application/json",
                "mfa-flag": "1"
            })

            logger.info(f"📤 提交2FA验证码...")
            response = self.session.post(url, headers=headers, json=payload, timeout=10)

            if response.status_code == 200:
                result = response.json()
                if result.get('success'):
                    logger.info(f"✅ 2FA验证成功")

                    # 4. 等待1秒后获取challengeToken
                    time.sleep(1)
                    token_url = f"https://www.binance.com/bapi/accounts/v1/private/risk/challenge/getChallengeToken?bizNo={biz_no}"
                    logger.info(f"📤 获取challengeToken...")

                    token_headers = headers.copy()
                    token_response = self.session.get(token_url, headers=token_headers, timeout=10)

                    if token_response.status_code == 200:
                        token_result = token_response.json()
                        if token_result.get('success'):
                            challenge_token = token_result.get('data', {}).get('challengeToken')
                            if challenge_token:
                                # 5. 设置token到session headers
                                self.session.headers['risk-challenge-token'] = challenge_token
                                logger.info(f"✅ 已设置challengeToken: {challenge_token[:16]}...")
                                return True
                            else:
                                logger.error(f"❌ challengeToken为空")
                        else:
                            error_msg = token_result.get('message', '未知')
                            logger.error(f"❌ 获取challengeToken失败: {error_msg}")
                            # 🚨 检测是否需要手机验证/人脸识别
                            if 'step flows have not finish' in error_msg.lower() or 'step flows' in error_msg.lower():
                                logger.warning(f"⚠️ 检测到需要额外验证步骤（手机验证/人脸识别）")
                                self._record_phone_verification(f"检测到手机验证弹窗，需要完成手机验证（错误: {error_msg}）")
                                # 设置标志，避免记录其他错误
                                self.has_phone_verification_error = True
                    else:
                        logger.error(f"❌ 获取challengeToken HTTP错误: {token_response.status_code}")
                else:
                    error_msg = result.get('message', '未知错误')
                    logger.error(f"❌ 2FA验证失败: {error_msg}")
                    # 🚨 记录2FA验证失败（未绑定、验证码错误等）- 只记录一次
                    if not self.has_2fa_error and not self.has_phone_verification_error:
                        self._record_2fa_required(f"2FA验证失败: {error_msg}")
                        self.has_2fa_error = True
            else:
                logger.error(f"❌ 2FA验证HTTP错误: {response.status_code}")
                # 🚨 记录2FA HTTP错误 - 只记录一次
                if not self.has_2fa_error and not self.has_phone_verification_error:
                    self._record_2fa_required(f"2FA验证HTTP错误: {response.status_code}")
                    self.has_2fa_error = True

            return False

        except Exception as e:
            logger.error(f"❌ 2FA API验证异常: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return False

    def _verify_token_before_start(self, username: str) -> bool:
        """
        在启动交易前验证token是否有效（参考Alpha交易的verify_token方法）

        Args:
            username: 用户名

        Returns:
            bool: token是否有效
        """
        try:
            import requests
            from pathlib import Path

            # 读取用户headers文件
            headers_file = Path(f"/root/new_account_headers_{username}.txt")
            if not headers_file.exists():
                logger.error(f"❌ Headers文件不存在: {headers_file}")
                return False

            with open(headers_file, 'r', encoding='utf-8') as f:
                content = f.read()

            # 解析headers（简化版本，只提取关键headers和cookies）
            headers_dict = {}
            cookies = {}
            lines = content.strip().split('\n')

            i = 0
            while i < len(lines):
                line = lines[i].strip()
                if line and ':' in line and not line.startswith(':'):
                    key = line.rstrip(':').strip()
                    i += 1
                    if i < len(lines):
                        value = lines[i].strip()
                        if key.lower() == 'cookie':
                            # 解析cookies
                            cookie_pairs = value.split(';')
                            for pair in cookie_pairs:
                                if '=' in pair:
                                    cookie_name, cookie_value = pair.split('=', 1)
                                    cookies[cookie_name.strip()] = cookie_value.strip()
                        else:
                            headers_dict[key.lower()] = value
                i += 1

            # 验证token：调用币安API
            url = "https://www.binance.com/bapi/accounts/v1/private/account/get-user-base-info"

            request_headers = {
                "accept": "*/*",
                "bnc-uuid": headers_dict.get('bnc-uuid', ''),
                "clienttype": "web",
                "content-type": "application/json",
                "csrftoken": headers_dict.get('csrftoken', ''),
                "device-info": headers_dict.get('device-info', ''),
                "lang": "zh-CN",
                "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
            }

            # 创建临时session
            session = requests.Session()
            for name, value in cookies.items():
                session.cookies.set(name, value)

            response = session.get(url, headers=request_headers, timeout=10)

            if response.status_code == 401:
                logger.error(f"❌ Token已过期 (401)")
                return False
            elif response.status_code == 200:
                data = response.json()
                if data.get("code") == "000000" and data.get("success"):
                    logger.info(f"✅ Token有效")
                    return True
                else:
                    logger.error(f"❌ Token验证失败: {data.get('message', '未知错误')}")
                    return False
            else:
                logger.error(f"⚠️ 验证请求失败 (状态码: {response.status_code})")
                return False

        except Exception as e:
            logger.error(f"❌ Token验证异常: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return False

    def setup_network_listener(self):
        """设置网络请求监听器，捕获bizNo"""
        def handle_response(response):
            try:
                # 监听下单API响应
                if '/bapi/asset/v1/private/alpha-trade/order/place' in response.url:
                    logger.info(f"🔍 捕获下单响应")

                    # 检查response headers中的bizNo
                    biz_no = response.headers.get('risk_challenge_biz_no')
                    if biz_no:
                        logger.info(f"🎯 检测到需要2FA验证 (bizNo: {biz_no})")
                        self.last_biz_no = biz_no
                    else:
                        logger.info(f"✅ 下单无需2FA验证")
                        self.last_biz_no = None

            except Exception as e:
                logger.debug(f"监听响应失败: {e}")

        # 注册监听器
        self.page.on("response", handle_response)
        logger.info("✅ 已设置网络请求监听器")

    def start_trading(self, username: str, config: dict):
        """
        启动Web交易

        Args:
            username: 用户名
            config: 交易配置
                - symbol: 代币符号（如MERL）
                - strategy: 交易策略
                - slippage: 滑点级别（如"万一"）
                - quantity: 固定交易数量（可选）
                - min_quantity: 随机最小数量（可选）
                - max_quantity: 随机最大数量（可选）
                - use_random: 是否使用随机数量
                - target_volume: 目标交易量
                - enable_reverse_order: 是否启用反向订单
        """
        try:
            self.username = username
            self.trading_config = config

            logger.info(f"========================================")
            logger.info(f"开始Web交易: {username}")
            logger.info(f"代币: {config.get('symbol')}")
            logger.info(f"策略: {config.get('strategy')}")
            logger.info(f"目标交易量: {config.get('target_volume')}")
            logger.info(f"========================================")

            # 🚨 预检查：验证token是否有效（参考Alpha交易）
            logger.info(f"🔍 预检查：验证用户 {username} 的token...")
            if not self._verify_token_before_start(username):
                logger.error(f"❌ Token验证失败或已过期")
                return {
                    'success': False,
                    'error': 'Token已过期或无效，请先访问扫码页面重新登录'
                }
            logger.info(f"✅ Token验证通过，可以开始交易")

            # 🚨 检查是否已有交易在运行（参考Alpha交易）
            status_file = f"web_trading_status_{username}.json"
            stop_file = f"stop_signal_{username}.flag"

            if os.path.exists(status_file):
                logger.info(f"发现用户 {username} 的交易状态文件，检查是否需要清理...")
                try:
                    with open(status_file, 'r', encoding='utf-8') as f:
                        old_status = json.load(f)
                    old_state = old_status.get('status', '')
                    progress = old_status.get('progress', 0)
                    logger.info(f"旧状态: {old_state}, 进度: {progress:.1f}%")

                    # 🚨 如果状态是completed或progress>=100%，清理旧文件
                    if old_state == 'completed' or progress >= 100.0:
                        logger.info(f"检测到用户 {username} 上次交易已完成，清理状态文件...")
                        os.remove(status_file)
                        logger.info("✅ 已清理完成状态文件")
                    # 🚨 如果状态是starting/trading，说明有交易正在运行，拒绝启动
                    elif old_state in ['starting', 'trading']:
                        logger.error(f"❌ 用户 {username} 已有交易正在运行(状态: {old_state}, 进度: {progress:.1f}%)")
                        return {
                            'success': False,
                            'error': f"用户已有交易正在运行(进度: {progress:.1f}%)，请先停止现有交易"
                        }
                except Exception as e:
                    logger.warning(f"检查交易状态文件异常: {e}")

            if os.path.exists(stop_file):
                try:
                    os.remove(stop_file)
                    logger.info("✅ 已清理旧的停止信号文件")
                except:
                    pass

            # 创建新的状态文件
            self._save_status({
                'status': 'starting',
                'current_volume': 0,
                'target_volume': config.get('target_volume', 0),
                'start_time': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            })

            # 启动交易线程
            self.running = True
            self.trading_thread = threading.Thread(target=self._trading_loop, daemon=True)
            self.trading_thread.start()

            return {'success': True, 'message': 'Web交易已启动'}

        except Exception as e:
            logger.error(f"启动Web交易失败: {e}")
            return {'success': False, 'error': str(e)}

    def _trading_loop(self):
        """交易循环"""
        try:
            # 🚨 立即打印日志确认线程启动
            current_date = datetime.now().strftime('%Y-%m-%d')
            expected_log_file = f"web_trading_{self.username}_{current_date}.log"
            logger.info("="*80)
            logger.info(f"🚀 交易线程已启动！用户: {self.username}")
            logger.info(f"📝 日志文件路径: {os.path.abspath(expected_log_file)}")
            logger.info(f"⏰ 启动时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
            logger.info("="*80)

            symbol = self.trading_config.get('symbol')
            strategy = self.trading_config.get('strategy')
            slippage = self.trading_config.get('slippage')
            target_volume = float(self.trading_config.get('target_volume', 0))
            enable_reverse = self.trading_config.get('enable_reverse_order', False)
            use_random = self.trading_config.get('use_random', False)

            # 调试日志
            logger.info(f"🔍 [DEBUG] 交易配置: enable_reverse_order={enable_reverse}, 来源={self.trading_config.get('enable_reverse_order', '未设置')}")

            logger.info(f"📋 交易配置: symbol={symbol}, strategy={strategy}, target_volume={target_volume}")

            # 🚨 从状态文件加载之前的交易量（而不是从0开始）
            current_volume = 0.0
            previous_status = self._load_status()
            if previous_status:
                current_volume = float(previous_status.get('current_volume', 0.0))
                logger.info(f"📊 恢复之前的交易量: {current_volume:.2f} / {target_volume:.2f}")
            else:
                logger.info(f"📊 从零开始，目标交易量: {target_volume:.2f}")

            # 0. 加载用户配置（headers和cookies from txt文件）
            logger.info(f"加载用户 {self.username} 配置...")
            if not self._load_user_config(self.username):
                logger.error("加载用户配置失败，交易终止")
                self._save_status({
                    'status': 'failed',
                    'error': '加载用户配置失败',
                    'current_volume': current_volume
                })
                return

            # 0.5. 验证登录状态和打印个人信息（使用txt文件的token）
            logger.info("🔍 验证登录状态并获取个人信息...")
            user_info = self._get_user_info()
            if user_info:
                logger.info(f"✅ 登录状态正常")
                logger.info(f"📊 用户UID: {user_info.get('uid', 'N/A')}")
                logger.info(f"📊 用户邮箱: {user_info.get('email', 'N/A')}")
                logger.info(f"📊 VIP等级: {user_info.get('vipLevel', 'N/A')}")

                # 📊 记录初始余额和开始磨损记录（参考Alpha交易）
                try:
                    initial_usdt = self._get_usdt_balance()
                    logger.info(f"💰 初始USDT余额: {initial_usdt:.2f}")

                    if initial_usdt > 0:
                        self.initial_balance = initial_usdt
                        logger.info(f"💎 记录初始余额: {initial_usdt:.2f} USDT")

                        # 开始磨损记录
                        logger.info(f"📊 开始磨损记录: username={self.username}, symbol={symbol}, balance={initial_usdt:.2f}")
                        self.wear_manager.start_trading_record(
                            username=self.username,
                            initial_balance=initial_usdt,
                            symbol=symbol
                        )
                        logger.info(f"✅ 磨损记录已开始")
                    else:
                        logger.warning(f"⚠️ 无法获取初始USDT余额，值为: {initial_usdt}")
                except Exception as e:
                    logger.warning(f"⚠️ 记录初始余额失败: {e}")
                    import traceback
                    logger.warning(f"⚠️ 异常堆栈:\n{traceback.format_exc()}")

            else:
                logger.error("❌ 获取个人信息失败，可能登录已失效")
                self._save_status({
                    'status': 'failed',
                    'error': '登录状态失效',
                    'current_volume': current_volume
                })
                return

            # 0.6. 关闭web_qr_server的浏览器（避免冲突）
            logger.info(f"请求关闭web_qr_server的浏览器...")
            try:
                # 尝试调用web_qr_server的关闭浏览器API（固定5003端口）
                response = requests.post('http://localhost:5003/api/close_browser', timeout=5)
                if response.status_code == 200:
                    logger.info("✅ web_qr_server浏览器已关闭")
                    time.sleep(2)  # 等待浏览器完全关闭
            except Exception as e:
                logger.warning(f"关闭web_qr_server浏览器失败（可能未运行）: {e}")

            # 0.7. 初始化交易agent自己的浏览器
            logger.info(f"初始化交易浏览器...")
            if not self._init_browser(self.username):
                logger.error("初始化浏览器失败，交易终止")
                self._save_status({
                    'status': 'failed',
                    'error': '初始化浏览器失败',
                    'current_volume': current_volume
                })
                return

            # 1. 查询代币信息
            logger.info(f"查询代币 {symbol} 信息...")
            token_info = self._query_token_info(symbol)
            if not token_info:
                logger.error("查询代币信息失败，交易终止")
                self._save_status({
                    'status': 'failed',
                    'error': '查询代币信息失败',
                    'current_volume': current_volume
                })
                return

            chain = token_info.get('chainName', 'bsc')
            contract_address = token_info.get('contractAddress')
            alpha_id = token_info.get('alpha_id', token_info.get('alphaId', ''))
            logger.info(f"代币信息: chain={chain}, contract={contract_address}, alpha_id={alpha_id}")

            # 导航到代币页面（只需一次）
            logger.info("导航到代币交易页面...")
            if not self._navigate_to_token_page(chain, contract_address):
                logger.error("导航到代币页面失败，交易终止")
                self._save_status({
                    'status': 'failed',
                    'error': '导航到代币页面失败',
                    'current_volume': current_volume
                })
                return
            logger.info("✅ 已导航到代币页面，准备开始交易")

            # 2. 如果启用了反向订单，预先验证checkbox是否存在
            if enable_reverse:
                logger.info("🔍 检查反向订单功能是否可用...")
                import re

                # 尝试查找反向订单checkbox（最多等待3秒）
                reverse_found = False
                for retry in range(3):
                    self.page.wait_for_timeout(1000)

                    reverse_container = self.page.locator('div.flex.items-center').filter(
                        has_text=re.compile(r"反向订单|Reverse Order")
                    ).first

                    if reverse_container.count() > 0:
                        reverse_checkbox = reverse_container.locator('div[role="checkbox"]').first
                        if reverse_checkbox.count() > 0:
                            logger.info(f"✅ 反向订单功能可用（检测到checkbox）")
                            reverse_found = True
                            break

                if not reverse_found:
                    logger.error("❌ 启用了反向订单，但页面上未找到反向订单checkbox")
                    logger.error("💡 可能原因：1) 页面加载未完成 2) 该代币不支持反向订单 3) 页面结构变化")
                    logger.error("🚫 停止交易，请检查页面或关闭反向订单功能")

                    # 截图保存
                    debug_dir = "debug_screenshots"
                    os.makedirs(debug_dir, exist_ok=True)
                    screenshot_path = f"{debug_dir}/no_reverse_checkbox_{self.username}_{int(time.time())}.png"
                    self.page.screenshot(path=screenshot_path)
                    logger.error(f"📸 调试截图已保存: {screenshot_path}")

                    self.running = False
                    return

            # 3. 开始交易循环
            symbol_pair = f"{alpha_id}USDT"

            # 🚨 持仓管理标志 - 防止多次买入
            has_position = False  # 是否有持仓
            position_quantity = 0.0  # 持仓数量
            position_buy_price = 0.0  # 持仓买入价

            # 🚨 交易开始前检查是否有剩余持仓
            logger.info("🔍 交易开始前检查账户余额...")
            initial_balance = self._get_alpha_token_balance(symbol)
            if initial_balance > 0.01:
                logger.warning(f"⚠️ 检测到账户有剩余持仓 {initial_balance:.6f}个，设置持仓标志")
                has_position = True
                position_quantity = initial_balance
                position_buy_price = 0  # 未知买入价，使用市价卖出
                logger.info(f"📌 初始持仓标志: {position_quantity:.6f}个")
            else:
                logger.info("✅ 账户无剩余持仓，正常开始交易")

            # 🚨 失败计数器
            buy_fail_count = 0  # 买单连续失败次数
            max_buy_fail_count = 6  # 买单最大连续失败次数
            sell_fail_count = 0  # 卖单连续失败次数
            max_sell_fail_count = 6  # 卖单最大连续失败次数

            # 🚨 2FA重试计数器（参考Alpha交易）
            buy_2fa_count = 0  # 买单2FA验证次数
            sell_2fa_count = 0  # 卖单2FA验证次数
            max_buy_2fa_retry = 3  # 买单最大2FA重试次数
            max_sell_2fa_retry = 5  # 卖单最大2FA重试次数（允许更多重试）

            # 📊 统计完成的买卖周期数
            cycle_count = 0

            # 🚨 记录上次买入金额（用于可能的交易量回滚）
            last_buy_volume = 0.0

            while self.running and current_volume < target_volume:
                # 检查停止信号
                if self._check_stop_signal():
                    logger.info("🛑 检测到停止信号，立即停止交易...")
                    self.running = False

                    # 删除停止信号文件
                    try:
                        stop_file = f"stop_signal_{self.username}.flag"
                        if os.path.exists(stop_file):
                            os.remove(stop_file)
                            logger.info("✅ 已删除停止信号文件")
                    except:
                        pass

                    # 🚨 紧急停止时清理挂单和持仓
                    logger.info("🧹 紧急停止 - 开始清理挂单和持仓...")

                    # 1. 取消所有挂单（使用DOM）
                    try:
                        open_orders = self._get_open_orders(symbol_pair)
                        if open_orders and len(open_orders) > 0:
                            logger.info(f"🧹 发现 {len(open_orders)} 个{symbol}挂单，正在取消...")
                            # 🚨 不使用"全部取消"，因为会取消所有代币的挂单
                            # 只删除当前代币的挂单
                            self._cancel_orders_by_symbol_dom(symbol)
                            time.sleep(3)  # 等待3秒让已成交订单的资金/代币到账
                            logger.info(f"✅ {symbol}挂单已取消")
                        else:
                            logger.info("✅ 无挂单需要取消")
                    except Exception as e:
                        logger.error(f"❌ 取消挂单失败: {e}")

                    # 2. 检查并清空剩余持仓（使用DOM）
                    try:
                        current_balance = self._get_alpha_token_balance(symbol)
                        if current_balance > 0:
                            current_price = self._get_market_price(contract_address)
                            if current_price:
                                balance_value = current_balance * current_price
                                logger.info(f"⚠️ 发现剩余持仓: {current_balance:.6f} {symbol} (价值约 {balance_value:.2f} USDT)")

                                # 如果价值大于0.1U，进行清仓
                                if balance_value >= 0.1:
                                    logger.info("🧹 开始清空剩余持仓...")
                                    # 以低于市价1%的价格快速清仓
                                    clear_price = current_price * 0.99
                                    clear_result = self._place_web_order(
                                        'SELL', clear_price, current_balance, chain, contract_address,
                                        False, None
                                    )
                                    if clear_result:
                                        logger.info("✅ 剩余持仓清仓订单已下达")
                                        time.sleep(3)
                                    else:
                                        logger.warning("⚠️ 剩余持仓清空失败，请手动处理")
                                else:
                                    logger.info(f"✅ 剩余持仓价值 {balance_value:.2f}U < 0.1U，忽略")
                            else:
                                logger.error("❌ 无法获取当前价格，无法清空剩余持仓")
                        else:
                            logger.info("✅ 无剩余持仓")
                    except Exception as e:
                        logger.error(f"❌ 清空持仓失败: {e}")

                    logger.info("🛑 紧急停止清理完成")
                    break

                try:
                    # 🚨 检查持仓标志 - 如果有持仓就跳过买入直接卖出
                    if has_position:
                        logger.warning(f"⚠️ 检测到未卖出的持仓 {position_quantity:.6f}个 (买入价: {position_buy_price:.6f})，验证账户余额...")

                        # 🚨 验证实际账户可用余额（使用DOM，不使用API）
                        # 需要先切换到卖出标签
                        try:
                            sell_tab_selectors = [
                                'button:has-text("卖出")',
                                'button:has-text("Sell")',
                                'div:has-text("卖出")',
                            ]
                            for selector in sell_tab_selectors:
                                try:
                                    sell_tab = self.page.locator(selector).first
                                    if sell_tab.count() > 0 and sell_tab.is_visible():
                                        sell_tab.click()
                                        self.page.wait_for_timeout(1000)  # 等待切换
                                        break
                                except:
                                    continue
                        except:
                            pass

                        actual_balance = self._get_alpha_available_balance_from_dom(symbol)
                        logger.info(f"🔍 账户实际可用余额: {actual_balance:.6f}个")

                        if actual_balance < 0.01:
                            # 账户余额几乎为0，持仓标志有误，清除标志并重新买入
                            logger.warning(f"⚠️ 账户余额不足0.01个，但持仓标志显示{position_quantity:.6f}个，清除错误的持仓标志")
                            has_position = False
                            position_quantity = 0.0
                            position_buy_price = 0.0
                            last_buy_volume = 0.0  # 清除买入金额（错误的持仓标志）
                        elif actual_balance < position_quantity * 0.9:
                            # 实际余额比持仓标志少很多（90%以下），更新持仓数量
                            logger.warning(f"⚠️ 账户实际余额{actual_balance:.6f}个 < 持仓标志{position_quantity:.6f}个，更新持仓数量")
                            position_quantity = actual_balance
                        else:
                            # 余额正常，使用实际余额进行卖出
                            logger.info(f"✅ 账户余额验证通过，使用实际余额{actual_balance:.6f}个进行卖出")
                            position_quantity = actual_balance

                        # 🔍 检查持仓价值是否过小（< 0.1 USDT），避免卖出极小金额
                        if has_position and position_quantity > 0:
                            market_price_check = self._get_market_price(contract_address)
                            if market_price_check:
                                balance_value = position_quantity * market_price_check
                                logger.info(f"📊 持仓价值: {balance_value:.4f}U")

                                if balance_value < 0.1:
                                    logger.info(f"💡 持仓价值 {balance_value:.4f}U < 0.1U，清除持仓标志并跳过卖出")
                                    has_position = False
                                    position_quantity = 0.0
                                    position_buy_price = 0.0
                                    last_buy_volume = 0.0  # 清除买入金额（持仓价值太小）
                                    continue
                            else:
                                logger.warning("⚠️ 无法获取市场价格，跳过持仓价值检查")

                    if not has_position:
                        # 没有持仓，正常流程：清理挂单 → 清空存量 → 买入
                        # 🧹 买入前清理挂单
                        logger.info("🧹 买入前检查并清理挂单...")
                        open_orders = self._get_open_orders(symbol_pair)
                        if open_orders and len(open_orders) > 0:
                            logger.info(f"发现{len(open_orders)}个{symbol}挂单，开始清理...")
                            # 🚨 不使用"全部取消"，因为会取消所有代币的挂单
                            # 只删除当前代币的挂单
                            self._cancel_orders_by_symbol_dom(symbol)
                            # 等待3秒让已成交订单的资金/代币到账
                            time.sleep(3)
                            # 再次检查是否还有挂单
                            remaining_orders = self._get_open_orders(symbol_pair)
                            if remaining_orders and len(remaining_orders) > 0:
                                logger.warning(f"⚠️ 仍有{len(remaining_orders)}个挂单未清除，等待2秒后重试")
                                time.sleep(2)
                                continue
                            logger.info("✅ 所有挂单已清除")
                        else:
                            logger.info("✅ 无挂单需要清理")

                        # 🧹 买入前检查并清空存量
                        logger.info("🧹 买入前检查并清空存量...")
                        current_balance = self._get_alpha_token_balance(symbol)
                        if current_balance > 0.01:
                            logger.info(f"⚠️ 发现剩余持仓{current_balance:.6f}个，先清空再买入")
                            # 使用DOM下卖单清空存量
                            market_price_for_clear = self._get_market_price(contract_address)
                            if not market_price_for_clear:
                                logger.error("获取市价失败，无法清空存量，等待2秒后重试")
                                time.sleep(2)
                                continue
                            # 以低于市价0.5%的价格快速清仓
                            clear_price = market_price_for_clear * 0.995
                            # 🚨 使用向下取整到1位小数，避免精度问题（币安只接受1位小数）
                            import math
                            clear_quantity = math.floor(current_balance * 10) / 10
                            logger.info(f"清仓价格: {clear_price:.6f} (市价: {market_price_for_clear:.6f}), 数量: {clear_quantity} (余额: {current_balance})")
                            clear_result = self._place_web_order(
                                'SELL', clear_price, clear_quantity, chain, contract_address,
                                False, None
                            )
                            if clear_result == 'sell_amount_too_small':
                                logger.info("✅ 存量价值 < 0.1 USDT，跳过清仓，继续买入")
                                # 🚨 注意：这里不能break，否则会退出主循环导致交易停止
                                # 跳过清仓，直接继续执行后续的买入逻辑
                            elif not clear_result:
                                logger.warning("清仓下单失败，等待2秒后重试")
                                time.sleep(2)
                                continue
                            else:
                                # 清仓下单成功，等待成交
                                logger.info("等待清仓成交...")
                                time.sleep(3)
                                # 验证是否清仓成功
                                verify_balance = self._get_alpha_token_balance(symbol)
                                if verify_balance > 0.01:
                                    logger.warning(f"清仓后仍有{verify_balance:.6f}个持仓，继续下一轮")
                                    continue
                                logger.info("✅ 存量清仓完成")
                                time.sleep(1)
                        elif current_balance > 0:
                            logger.info(f"💡 极小余额{current_balance:.6f}个，忽略并开始买入")
                        else:
                            logger.info("✅ 无存量需要清理")

                        # ⏰ 周期间随机延迟（0.5-1秒，Web端本身操作已经较慢）
                        import random
                        cycle_delay = random.uniform(0.5, 1.0)
                        logger.info(f"⏰ 交易周期延迟 {cycle_delay:.1f}秒...")
                        time.sleep(cycle_delay)

                        # 计算本次交易数量
                        if use_random:
                            min_qty = float(self.trading_config.get('min_quantity', 100))
                            max_qty = float(self.trading_config.get('max_quantity', 500))
                            # 🚨 修复：使用randint生成整数（对齐Alpha交易）
                            quantity = float(random.randint(int(min_qty), int(max_qty)))
                        else:
                            quantity = float(self.trading_config.get('quantity', 100))

                        logger.info(f"本次交易数量: {quantity}")

                        # 获取当前市价
                        market_price = self._get_market_price(contract_address)
                        if not market_price:
                            logger.error("获取市价失败，等待2秒后重试")
                            time.sleep(2)
                            continue

                        logger.info(f"当前市价: {market_price}")

                        # 计算买入价格
                        buy_price = self._calculate_buy_price(market_price, strategy, slippage)
                        logger.info(f"计算买入价: {buy_price}")

                        # 计算卖出价格（用于反向订单）
                        sell_price = None
                        if enable_reverse:
                            sell_price = self._calculate_sell_price(market_price, buy_price, strategy, slippage)
                            logger.info(f"反向订单卖出价: {sell_price}")

                        # 下买单（通过DOM）
                        logger.info(f"下买单: price={buy_price}, quantity={quantity}, reverse={enable_reverse}")
                        buy_result = self._place_web_order(
                            'BUY', buy_price, quantity, chain, contract_address,
                            enable_reverse, sell_price
                        )

                        # 🔬 如果是测试手机验证模式，调用检测方法
                        if self.trading_config.get('test_phone_verify'):
                            self._handle_phone_verify_test()
                            return

                        # 🚨 处理2FA验证成功（参考Alpha交易）
                        if buy_result == '2fa_verified':
                            logger.info(f"🔄 买单2FA验证成功，检查重试次数...")
                            # 检查是否超过最大重试次数（防止死循环）
                            if self.current_buy_2fa_count >= max_buy_2fa_retry:
                                logger.error(f"💥 买单连续{max_buy_2fa_retry}次需要2FA验证")
                                logger.error(f"🚨 账号可能被币安风控，强制要求每次交易都2FA认证")
                                logger.error(f"🔐 立即停止交易，请检查账号状态")
                                self.running = False
                                # 记录2FA问题
                                try:
                                    with open(f"2fa_required_{self.username}.flag", 'w') as f:
                                        f.write(f"买单连续{max_buy_2fa_retry}次需要2FA，账号可能被风控")
                                except:
                                    pass
                                break
                            # 验证成功，重新下单
                            logger.info(f"🔄 买单2FA验证成功，继续下一轮...")
                            time.sleep(2)
                            continue

                        # 🚨 处理2FA验证失败
                        if buy_result == '2fa_failed':
                            logger.error(f"❌ 买单2FA验证失败")
                            buy_fail_count += 1
                            if buy_fail_count >= max_buy_fail_count:
                                logger.error(f"💥 买单连续失败{max_buy_fail_count}次，停止交易")
                                self.running = False
                                break
                            time.sleep(2)
                            continue

                        # 处理余额不足错误
                        if buy_result == 'insufficient_balance':
                            buy_fail_count += 1
                            logger.error(f"❌ 买单失败：余额不足 (第{buy_fail_count}/{max_buy_fail_count}次)")

                            if buy_fail_count >= max_buy_fail_count:
                                logger.error(f"💥 买单连续失败{max_buy_fail_count}次，可能余额不足或账户异常，停止交易")
                                self.running = False
                                # 记录余额不足到文件
                                self._record_balance_insufficient(buy_fail_count)
                                break

                            time.sleep(2)
                            continue

                        if not buy_result or buy_result == False:
                            buy_fail_count += 1
                            logger.error(f"下买单失败，等待2秒后重试 (第{buy_fail_count}/{max_buy_fail_count}次)")

                            if buy_fail_count >= max_buy_fail_count:
                                logger.error(f"💥 买单连续失败{max_buy_fail_count}次，停止交易")
                                self.running = False
                                # 记录余额不足到文件（连续失败很可能是余额不足）
                                self._record_balance_insufficient(buy_fail_count)
                                break

                            time.sleep(2)
                            continue

                        logger.info("买单下单成功，等待成交...")

                        # 等待买单成交（2秒超时，参考Alpha交易）
                        filled_result = self._wait_for_order_filled(alpha_id, 'BUY', timeout=2)
                        if not filled_result:
                            logger.warning("⏰ 买单2秒未成交，取消订单...")
                            # 🚨 取消挂单
                            self._cancel_orders_by_symbol_dom(symbol)
                            time.sleep(1)
                            logger.info("✅ 已取消超时买单，继续下一轮")
                            buy_fail_count += 1
                            continue

                        # 🚨 解析成交详情
                        filled_qty = filled_result.get('qty', 0)
                        filled_quote_qty = filled_result.get('quote_qty', 0)

                        # 🚨 如果API没返回成交数量，查询实际余额
                        if filled_qty == 0:
                            logger.info("API未返回成交数量，等待1秒后查询实际余额...")
                            time.sleep(1)  # 等待余额更新

                            # 重试3次查询余额
                            for retry_balance in range(3):
                                actual_balance = self._get_alpha_token_balance(symbol)
                                if actual_balance > 0:
                                    filled_qty = actual_balance
                                    logger.info(f"📊 从余额查询到成交数量: {filled_qty:.6f}个")
                                    break
                                else:
                                    if retry_balance < 2:
                                        logger.warning(f"⚠️ 第{retry_balance+1}次查询余额为0，等待0.5秒重试...")
                                        time.sleep(0.5)
                                    else:
                                        logger.warning("⚠️ 3次查询余额都为0，使用下单数量")
                                        filled_qty = quantity

                        logger.info(f"买单已成交: {filled_qty}个")

                        # 🚨 买入成功，重置失败计数和2FA计数，设置持仓标志
                        buy_fail_count = 0
                        self.current_buy_2fa_count = 0  # 重置买单2FA计数
                        has_position = True
                        position_quantity = filled_qty
                        position_buy_price = buy_price
                        logger.info(f"📌 设置持仓标志: {position_quantity:.6f}个 @ {position_buy_price:.6f}")

                        # 📊 统计交易量（使用实际成交金额，参考Alpha交易逻辑）
                        if filled_quote_qty > 0:
                            actual_buy_volume = filled_quote_qty  # 使用API返回的实际成交金额
                            logger.info(f"✅ 使用实际成交金额: {actual_buy_volume:.6f} USDT")
                        else:
                            actual_buy_volume = filled_qty * buy_price  # 如果查不到，用计算值
                            logger.info(f"📊 使用计算值: {filled_qty:.6f} × {buy_price:.6f} = {actual_buy_volume:.6f} USDT")

                        current_volume += actual_buy_volume
                        progress = (current_volume / target_volume) * 100
                        logger.info(f"📈 累计交易量: {current_volume:.2f}/{target_volume:.2f}U ({progress:.1f}%)")

                        # 🚨 保存本次买入金额到更大作用域（用于可能的回滚）
                        last_buy_volume = actual_buy_volume

                        # 更新进度到状态文件
                        self.update_trading_progress(self.username, current_volume)

                        # 📊 记录买入交易到磨损管理器（参考Alpha交易）
                        try:
                            avg_price = actual_buy_volume / filled_qty if filled_qty > 0 else buy_price
                            logger.info(f"📊 准备记录买入: quantity={filled_qty:.6f}, avg_price={avg_price:.6f}")

                            wear_record = self.wear_manager.get_user_wear_record(self.username)
                            if wear_record and wear_record.status == "trading":
                                wear_record.add_buy_trade(filled_qty, avg_price)
                                logger.info(f"📊 记录买入: {filled_qty:.6f} @ {avg_price:.6f}")

                                # 保存更新
                                user_file = self.wear_manager.get_user_file_path(self.username)
                                with open(user_file, 'w', encoding='utf-8') as f:
                                    json.dump(wear_record.to_dict(), f, indent=2, ensure_ascii=False)
                                logger.info(f"📊 买入记录已保存")
                            else:
                                logger.warning(f"📊 未记录买入: wear_record={wear_record is not None}, status={wear_record.status if wear_record else 'N/A'}")
                        except Exception as e:
                            logger.warning(f"记录买入到磨损管理器失败: {e}")

                        # 🚨 买入成交后，切换到卖出标签以触发页面余额刷新（重要！）
                        logger.info("🔄 切换到卖出标签以刷新余额...")
                        try:
                            sell_tab_selectors = [
                                'button:has-text("卖出")',
                                'button:has-text("Sell")',
                                'div[role="tab"]:has-text("卖出")',
                                'div[role="tab"]:has-text("Sell")',
                            ]
                            tab_switched = False
                            for selector in sell_tab_selectors:
                                try:
                                    sell_tab = self.page.locator(selector).first
                                    if sell_tab.count() > 0 and sell_tab.is_visible():
                                        sell_tab.click()
                                        self.page.wait_for_timeout(1500)  # 等待标签切换和余额加载
                                        logger.info("✅ 已切换到卖出标签，等待余额刷新")
                                        tab_switched = True
                                        break
                                except:
                                    continue
                            if not tab_switched:
                                logger.warning("⚠️ 未找到卖出标签，跳过切换")
                        except Exception as e:
                            logger.warning(f"切换到卖出标签失败: {e}，继续卖出流程")

                    #  现在开始卖出（有持仓或刚买入）
                    # 🚨 卖出前先取消该代币的所有挂单，释放锁定的余额
                    logger.info(f"🔄 卖出前先取消{symbol}的挂单，释放锁定余额...")
                    try:
                        cancelled_count = self._cancel_orders_by_symbol_dom(symbol)
                        if cancelled_count > 0:
                            logger.info(f"✅ 已取消{cancelled_count}个{symbol}挂单")
                            time.sleep(2)  # 等待挂单取消，余额释放
                    except Exception as e:
                        logger.warning(f"⚠️ 取消挂单失败: {e}，继续卖出流程")

                    # 🚨 改进：卖出前多次验证余额，确保页面已刷新
                    logger.info(f"🔍 卖出前验证实际可用余额（多次重试）...")
                    actual_balance_before_sell = 0.0
                    balance_verified = False
                    expected_balance = position_quantity  # 当前持仓数量（可能是刚买入的，也可能是初始持仓）

                    for retry in range(3):
                        logger.info(f"📊 第{retry+1}次读取余额...")
                        balance_from_dom = self._get_alpha_available_balance_from_dom(symbol)
                        logger.info(f"   DOM返回余额: {balance_from_dom:.6f}个")

                        # 验证余额是否接近买入数量（允许1%误差，因为可能有手续费）
                        if balance_from_dom >= expected_balance * 0.99:
                            logger.info(f"✅ 余额验证通过: {balance_from_dom:.6f} >= {expected_balance * 0.99:.6f} (买入量的99%)")
                            actual_balance_before_sell = balance_from_dom
                            balance_verified = True
                            break
                        else:
                            logger.warning(f"⚠️ 余额不匹配: {balance_from_dom:.6f} < {expected_balance * 0.99:.6f}")

                            if retry < 2:
                                # 如果是前2次，强制再次切换标签刷新
                                logger.info(f"🔄 第{retry+1}次刷新：再次切换卖出标签...")
                                try:
                                    for selector in sell_tab_selectors:
                                        try:
                                            sell_tab = self.page.locator(selector).first
                                            if sell_tab.count() > 0 and sell_tab.is_visible():
                                                sell_tab.click()
                                                self.page.wait_for_timeout(1500)
                                                logger.info(f"   已切换，等待余额刷新...")
                                                break
                                        except:
                                            continue
                                except Exception as e:
                                    logger.warning(f"   切换失败: {e}")

                                time.sleep(1)  # 额外等待

                    # 如果3次都没验证通过，记录警告但继续（使用最后一次读取的值）
                    if not balance_verified:
                        logger.error(f"⚠️ 余额验证失败3次，使用最后读取的余额: {balance_from_dom:.6f}个")
                        actual_balance_before_sell = balance_from_dom

                    logger.info(f"📊 最终可用余额: {actual_balance_before_sell:.6f}个")

                    if actual_balance_before_sell < 0.01:
                        logger.error(f"❌ 实际余额{actual_balance_before_sell:.6f}个 < 0.01个，买入可能失败，清除持仓标志")
                        has_position = False
                        position_quantity = 0.0
                        position_buy_price = 0.0
                        # 🚨 交易量回滚（因为买入失败）- 只回滚本次买入的金额
                        if last_buy_volume > 0:
                            current_volume -= last_buy_volume
                            logger.warning(f"⚠️ 回滚交易量 {last_buy_volume:.2f}U: {current_volume:.2f}/{target_volume:.2f}U")
                            last_buy_volume = 0.0  # 清除已回滚的金额
                        continue

                    # 使用实际余额作为卖出数量（更准确）
                    position_quantity = actual_balance_before_sell
                    logger.info(f"✅ 使用验证后的余额更新持仓数量: {position_quantity:.6f}个")

                    # 🚨 使用向下取整到1位小数，避免精度问题导致"超出可用余额"（币安只接受1位小数）
                    import math
                    sell_quantity = math.floor(position_quantity * 10) / 10
                    logger.info(f"📌 卖出数量（向下取整1位）: {sell_quantity} (原数量: {position_quantity})")

                    # 如果启用了反向订单，等待卖单成交
                    if enable_reverse:
                        logger.info("反向订单已挂出，等待卖单成交...")
                        sell_filled_result = self._wait_for_order_filled(alpha_id, 'SELL', timeout=2)
                        if sell_filled_result:
                            sell_filled_qty = sell_filled_result.get('qty', 0)
                            sell_filled_price = sell_filled_result.get('price', 0)
                            logger.info(f"卖单已成交: {sell_filled_qty}个 @ {sell_filled_price:.6f}")

                            # 📊 记录卖出交易到磨损管理器（参考Alpha交易）
                            try:
                                logger.info(f"📊 准备记录卖出: quantity={sell_filled_qty:.6f}, avg_price={sell_filled_price:.6f}")

                                wear_record = self.wear_manager.get_user_wear_record(self.username)
                                if wear_record and wear_record.status == "trading":
                                    wear_record.add_sell_trade(sell_filled_qty, sell_filled_price)
                                    logger.info(f"📊 记录卖出: {sell_filled_qty:.6f} @ {sell_filled_price:.6f}")

                                    # 保存更新
                                    user_file = self.wear_manager.get_user_file_path(self.username)
                                    with open(user_file, 'w', encoding='utf-8') as f:
                                        json.dump(wear_record.to_dict(), f, indent=2, ensure_ascii=False)
                                    logger.info(f"📊 卖出记录已保存")
                                else:
                                    logger.warning(f"📊 未记录卖出: wear_record={wear_record is not None}, status={wear_record.status if wear_record else 'N/A'}")
                            except Exception as e:
                                logger.warning(f"记录卖出到磨损管理器失败: {e}")

                            # 🚨 卖出成功，清除持仓标志，重置2FA计数
                            has_position = False
                            position_quantity = 0.0
                            position_buy_price = 0.0
                            last_buy_volume = 0.0  # 清除本次买入金额（已完成买卖周期）
                            self.current_sell_2fa_count = 0  # 重置卖单2FA计数
                            logger.info("✅ 已清除持仓标志")
                        else:
                            logger.warning("⏰ 反向卖单2秒未成交，开始补救卖出流程...")
                            # 🚨 取消挂单（会自动处理OTO确认对话框）
                            self._cancel_orders_by_symbol_dom(symbol)
                            time.sleep(1)
                            logger.info("✅ 已取消超时的反向卖单")

                            # 🔄 补救卖出流程
                            logger.info("🔄 开始补救卖出...")
                            fallback_sell_result = self._fallback_sell(
                                alpha_id=alpha_id,
                                symbol=symbol,
                                quantity=sell_quantity,
                                buy_price=position_buy_price
                            )

                            if fallback_sell_result:
                                # 补救卖出成功，记录交易
                                sell_filled_qty = fallback_sell_result.get('qty', 0)
                                sell_filled_price = fallback_sell_result.get('price', 0)
                                logger.info(f"✅ 补救卖出成功: {sell_filled_qty}个 @ {sell_filled_price:.6f}")

                                # 📊 记录卖出交易到磨损管理器
                                try:
                                    logger.info(f"📊 准备记录补救卖出: quantity={sell_filled_qty:.6f}, avg_price={sell_filled_price:.6f}")

                                    wear_record = self.wear_manager.get_user_wear_record(self.username)
                                    if wear_record and wear_record.status == "trading":
                                        wear_record.add_sell_trade(sell_filled_qty, sell_filled_price)
                                        logger.info(f"📊 记录补救卖出: {sell_filled_qty:.6f} @ {sell_filled_price:.6f}")

                                        # 保存更新
                                        user_file = self.wear_manager.get_user_file_path(self.username)
                                        with open(user_file, 'w', encoding='utf-8') as f:
                                            json.dump(wear_record.to_dict(), f, indent=2, ensure_ascii=False)
                                        logger.info(f"📊 补救卖出记录已保存")
                                    else:
                                        logger.warning(f"📊 未记录补救卖出: wear_record={wear_record is not None}, status={wear_record.status if wear_record else 'N/A'}")
                                except Exception as e:
                                    logger.warning(f"记录补救卖出到磨损管理器失败: {e}")

                                # 清除持仓标志
                                has_position = False
                                position_quantity = 0.0
                                position_buy_price = 0.0
                                last_buy_volume = 0.0  # 清除本次买入金额（补救卖出成功）
                                self.current_sell_2fa_count = 0
                                logger.info("✅ 补救卖出完成，已清除持仓标志")
                            else:
                                # 补救卖出也失败，保留持仓标志等待下一轮
                                logger.warning("⚠️ 补救卖出也失败，保留持仓标志等待下一轮")
                                # 持仓标志保持不变，下一轮继续尝试卖出
                    else:
                        # 没有反向订单，手动下卖单
                        # 获取当前市价
                        market_price = self._get_market_price(contract_address)
                        if not market_price:
                            logger.error("获取市价失败，无法下卖单，保留持仓标志")
                            continue

                        # 🚨 如果买入价为0（初始持仓），强制使用市价卖出
                        if position_buy_price <= 0:
                            logger.warning(f"⚠️ 买入价为0（初始持仓），使用市价卖出")
                            sell_price = market_price * 0.999  # 略低于市价以快速成交
                        else:
                            sell_price = self._calculate_sell_price(market_price, position_buy_price, strategy, slippage)

                        logger.info(f"下卖单: price={sell_price}, quantity={sell_quantity}")

                        sell_result = self._place_web_order(
                            'SELL', sell_price, sell_quantity, chain, contract_address,
                            False, None
                        )

                        # 🚨 处理2FA验证成功（参考Alpha交易，卖单允许更多重试）
                        if sell_result == '2fa_verified':
                            logger.info(f"🔄 卖单2FA验证成功，检查重试次数...")
                            # 检查是否超过最大重试次数（卖单允许5次）
                            if self.current_sell_2fa_count >= max_sell_2fa_retry:
                                logger.error(f"💥 卖单连续{max_sell_2fa_retry}次需要2FA验证")
                                logger.error(f"🚨 账号可能被币安风控，强制要求每次交易都2FA认证")
                                logger.error(f"🔐 立即停止交易，请检查账号状态")
                                self.running = False
                                # 记录2FA问题
                                try:
                                    with open(f"2fa_required_{self.username}.flag", 'w') as f:
                                        f.write(f"卖单连续{max_sell_2fa_retry}次需要2FA，账号可能被风控")
                                except:
                                    pass
                                break
                            # 验证成功，继续卖出（保留持仓标志）
                            logger.info(f"🔄 卖单2FA验证成功，重新尝试卖出...")
                            time.sleep(2)
                            continue

                        # 🚨 处理2FA验证失败
                        if sell_result == '2fa_failed':
                            logger.error(f"❌ 卖单2FA验证失败")
                            sell_fail_count += 1
                            if sell_fail_count >= max_sell_fail_count:
                                logger.error(f"❌ 卖单连续失败{sell_fail_count}次，停止交易")
                                self._save_status({'status': 'error', 'error': '卖单2FA验证失败'})
                                break
                            # 保留持仓标志，继续卖出
                            time.sleep(2)
                            continue

                        # 🚨 处理卖单金额太小（< 0.1 USDT）
                        if sell_result == 'sell_amount_too_small':
                            logger.warning(f"⚠️ 卖出金额小于0.1 USDT，清除持仓标志并跳过卖出")
                            has_position = False
                            position_quantity = 0.0
                            position_buy_price = 0.0
                            last_buy_volume = 0.0  # 清除买入金额（卖出金额太小）
                            sell_fail_count = 0
                            continue

                        # 🚨 处理卖单结果
                        # 注意：卖出时 insufficient_balance 和 exceeds_available 都是代币余额问题（页面没刷新），统一处理
                        if sell_result in ['insufficient_balance', 'exceeds_available']:
                            sell_fail_count += 1
                            logger.error(f"❌ 卖出数量超出可用余额（第{sell_fail_count}次），切换标签刷新页面...")

                            if sell_fail_count >= max_sell_fail_count:
                                logger.error(f"❌ 卖单连续失败{sell_fail_count}次，停止交易")
                                self._save_status({'status': 'error', 'error': '卖单连续失败'})
                                break

                            # 🚨 先切换买入标签再切换卖出标签，强制刷新页面余额
                            try:
                                # 切换到买入标签
                                buy_tab_selectors = ['button:has-text("买入")', 'button:has-text("Buy")']
                                for selector in buy_tab_selectors:
                                    try:
                                        buy_tab = self.page.locator(selector).first
                                        if buy_tab.count() > 0 and buy_tab.is_visible():
                                            buy_tab.click()
                                            self.page.wait_for_timeout(1000)
                                            logger.info("🔄 已切换到买入标签")
                                            break
                                    except:
                                        continue

                                # 再切换回卖出标签
                                sell_tab_selectors = ['button:has-text("卖出")', 'button:has-text("Sell")']
                                for selector in sell_tab_selectors:
                                    try:
                                        sell_tab = self.page.locator(selector).first
                                        if sell_tab.count() > 0 and sell_tab.is_visible():
                                            sell_tab.click()
                                            self.page.wait_for_timeout(1500)
                                            logger.info("🔄 已切换回卖出标签，等待余额刷新...")
                                            break
                                    except:
                                        continue
                            except Exception as e:
                                logger.warning(f"切换标签失败: {e}")

                            # 🚨 查询实际可用余额（使用DOM，不使用API）
                            actual_balance = self._get_alpha_available_balance_from_dom(symbol)
                            if actual_balance > 0.01:
                                logger.info(f"🔍 刷新后实际可用余额: {actual_balance:.6f}个，更新持仓数量并重试")
                                position_quantity = actual_balance
                                continue
                            else:
                                logger.error("❌ 账户无余额，清除持仓标志")
                                has_position = False
                                position_quantity = 0.0
                                position_buy_price = 0.0
                                last_buy_volume = 0.0  # 清除买入金额（账户无余额）
                                sell_fail_count = 0  # 重置失败计数
                                continue

                        # 🚨 无论下单是否成功，都检查挂单列表并等待成交
                        # 因为即使下单函数返回False，订单可能已经挂出去了
                        logger.info("等待卖单成交...")
                        time.sleep(0.5)  # 等待订单进入挂单列表
                        sell_filled_result = self._wait_for_order_filled(alpha_id, 'SELL', timeout=2)
                        if sell_filled_result:
                            sell_filled_qty = sell_filled_result.get('qty', 0)
                            sell_filled_price = sell_filled_result.get('price', 0)
                            logger.info(f"卖单已成交: {sell_filled_qty}个 @ {sell_filled_price:.6f}")

                            # 📊 记录卖出交易到磨损管理器（参考Alpha交易）
                            try:
                                logger.info(f"📊 准备记录卖出: quantity={sell_filled_qty:.6f}, avg_price={sell_filled_price:.6f}")

                                wear_record = self.wear_manager.get_user_wear_record(self.username)
                                if wear_record and wear_record.status == "trading":
                                    wear_record.add_sell_trade(sell_filled_qty, sell_filled_price)
                                    logger.info(f"📊 记录卖出: {sell_filled_qty:.6f} @ {sell_filled_price:.6f}")

                                    # 保存更新
                                    user_file = self.wear_manager.get_user_file_path(self.username)
                                    with open(user_file, 'w', encoding='utf-8') as f:
                                        json.dump(wear_record.to_dict(), f, indent=2, ensure_ascii=False)
                                    logger.info(f"📊 卖出记录已保存")
                                else:
                                    logger.warning(f"📊 未记录卖出: wear_record={wear_record is not None}, status={wear_record.status if wear_record else 'N/A'}")
                            except Exception as e:
                                logger.warning(f"记录卖出到磨损管理器失败: {e}")

                            # 🚨 卖出成功，清除持仓标志和失败计数，重置2FA计数
                            has_position = False
                            position_quantity = 0.0
                            position_buy_price = 0.0
                            last_buy_volume = 0.0  # 清除本次买入金额（已完成买卖周期）
                            sell_fail_count = 0  # 重置失败计数
                            self.current_sell_2fa_count = 0  # 重置卖单2FA计数
                            cycle_count += 1  # 📊 完成一个买卖周期
                            logger.info("✅ 已清除持仓标志")
                        else:
                            logger.warning("⏰ 卖单2秒未成交，取消订单...")
                            # 🚨 取消挂单
                            self._cancel_orders_by_symbol_dom(symbol)
                            time.sleep(1)
                            logger.info("✅ 已取消超时卖单，保留持仓标志继续卖出")
                            sell_fail_count += 1

                            # 🚨 如果连续失败3次，启用动态降价策略（参考Alpha交易）
                            if sell_fail_count >= 3:
                                logger.warning(f"⚠️ 卖单连续超时{sell_fail_count}次，检查持仓价值...")

                                # 检查持仓价值，避免小额持仓浪费时间
                                market_price_check = self._get_market_price(contract_address)
                                if market_price_check:
                                    position_value = position_quantity * market_price_check
                                    logger.info(f"💰 当前持仓价值: {position_quantity:.6f}个 × {market_price_check:.6f} = ${position_value:.4f}")

                                    if position_value < 0.1:
                                        logger.info(f"💡 持仓价值 ${position_value:.4f} < $0.1，放弃卖出，清除持仓标志")
                                        has_position = False
                                        position_quantity = 0.0
                                        position_buy_price = 0.0
                                        last_buy_volume = 0.0  # 清除买入金额（持仓价值太小）
                                        sell_fail_count = 0
                                        logger.info("✅ 已清除持仓标志")
                                        continue

                                logger.warning("⚠️ 启用动态降价策略强制卖出...")
                                # 使用动态降价策略（Web版本）
                                sell_success = self._dynamic_sell_web(
                                    symbol, contract_address, position_quantity, alpha_id
                                )

                                if sell_success:
                                    logger.info("✅ 动态降价卖出成功")
                                    has_position = False
                                    position_quantity = 0.0
                                    position_buy_price = 0.0
                                    last_buy_volume = 0.0  # 清除本次买入金额（动态降价卖出成功）
                                    sell_fail_count = 0
                                    self.current_sell_2fa_count = 0  # 重置卖单2FA计数
                                    continue
                                else:
                                    logger.error("❌ 动态降价卖出也失败了")
                                    sell_fail_count = 0  # 重置避免无限循环
                                    time.sleep(3)
                                    continue

                            if sell_fail_count >= max_sell_fail_count:
                                logger.error(f"❌ 卖单连续超时{sell_fail_count}次，停止交易")
                                self._save_status({'status': 'error', 'error': '卖单连续超时未成交'})
                                break

                    # 更新状态
                    self._save_status({
                        'status': 'trading',
                        'current_volume': current_volume,
                        'target_volume': target_volume,
                        'progress': (current_volume / target_volume * 100) if target_volume > 0 else 0
                    })

                except Exception as e:
                    logger.error(f"交易循环异常: {e}")
                    import traceback
                    logger.error(traceback.format_exc())
                    time.sleep(2)

            # ========== 交易循环结束，检查并清空剩余持仓（参考Alpha交易）==========
            logger.info("="*70)
            logger.info("🎯 交易目标已达成或停止，开始最终清理...")
            logger.info(f"✅ 总交易量: {current_volume:.2f}/{target_volume:.2f}U")

            # 1. 取消所有挂单
            logger.info("🧹 取消所有挂单...")
            try:
                open_orders = self._get_open_orders(symbol_pair)
                if open_orders and len(open_orders) > 0:
                    logger.info(f"发现 {len(open_orders)} 个{symbol}挂单，正在取消...")
                    self._cancel_orders_by_symbol_dom(symbol)
                    time.sleep(3)  # 等待3秒让已成交订单的资金/代币到账
                    logger.info("✅ 所有挂单已取消")
                else:
                    logger.info("✅ 无挂单需要取消")
            except Exception as e:
                logger.error(f"❌ 取消挂单失败: {e}")

            # 2. 检查代币余额并清空剩余持仓
            logger.info("🔍 检查剩余持仓...")
            try:
                final_token_balance = self._get_alpha_token_balance(symbol)
                logger.info(f"📊 当前{symbol}余额: {final_token_balance:.6f}个")

                if final_token_balance > 0.01:
                    # 获取当前价格评估持仓价值
                    market_price = self._get_market_price(contract_address)
                    if market_price:
                        balance_value = final_token_balance * market_price
                        logger.warning(f"⚠️ 发现剩余持仓: {final_token_balance:.6f} {symbol} (价值约 {balance_value:.2f} USDT)")

                        # 如果价值大于0.1U，进行清仓
                        if balance_value >= 0.1:
                            logger.info("🧹 开始清空剩余持仓（使用动态降价策略）...")

                            # 使用动态降价策略清仓（Web版本）
                            clear_success = self._dynamic_sell_web(
                                symbol, contract_address, final_token_balance, alpha_id
                            )

                            if clear_success:
                                logger.info("✅ 剩余持仓已清空")
                                # 清除持仓标志，重置2FA计数
                                has_position = False
                                position_quantity = 0.0
                                position_buy_price = 0.0
                                last_buy_volume = 0.0  # 清除本次买入金额（剩余持仓清空成功）
                                self.current_sell_2fa_count = 0  # 重置卖单2FA计数
                            else:
                                logger.error("❌ 剩余持仓清空失败，请手动处理")
                        else:
                            logger.info(f"💡 剩余持仓价值 {balance_value:.2f}U < 0.1U，忽略")
                    else:
                        logger.error("❌ 无法获取当前价格，无法清空剩余持仓")
                else:
                    logger.info("✅ 无剩余持仓")
            except Exception as e:
                logger.error(f"❌ 清空持仓失败: {e}")
                import traceback
                logger.error(traceback.format_exc())

            logger.info("="*70)

            # 📊 更新磨损记录并计算最终磨损（参考Alpha交易）
            try:
                wear_record = self.wear_manager.get_user_wear_record(self.username)
                if wear_record:
                    logger.info("📊 开始计算磨损...")

                    # 获取最终持仓状态
                    try:
                        final_token_balance = self._get_alpha_token_balance(symbol)
                        current_price = 0.0
                        if final_token_balance > 0:
                            current_price = self._get_market_price(contract_address)
                            if not current_price:
                                logger.warning("⚠️ 无法获取最终价格，使用0")
                                current_price = 0.0
                    except:
                        final_token_balance = 0.0
                        current_price = 0.0

                    # 设置剩余持仓
                    wear_record.set_remaining_position(final_token_balance, current_price)

                    # 更新统计信息
                    wear_record.total_volume = current_volume
                    wear_record.trade_cycles = cycle_count
                    wear_record.end_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    wear_record.status = "completed"
                    wear_record.final_balance = self._get_usdt_balance()
                    wear_record.notes = "交易完成"

                    # 计算磨损
                    wear_record.calculate_wear()

                    # 保存磨损记录
                    user_file = self.wear_manager.get_user_file_path(self.username)
                    with open(user_file, 'w', encoding='utf-8') as f:
                        json.dump(wear_record.to_dict(), f, indent=2, ensure_ascii=False)

                    logger.info("📊 磨损统计:")
                    logger.info(f"   买入总成本: {wear_record.buy_total_cost:.2f} USDT")
                    logger.info(f"   卖出总收入: {wear_record.sell_total_income:.2f} USDT")
                    logger.info(f"   剩余持仓: {wear_record.remaining_quantity:.6f} @ {current_price:.6f} = {wear_record.remaining_value:.2f} USDT")
                    logger.info(f"   磨损: {wear_record.wear_amount:+.2f} USDT ({wear_record.wear_percentage:+.2f}%)")
                    logger.info(f"✅ 磨损记录已保存到: {user_file}")

                    # 📤 上传磨损记录到Web服务器
                    try:
                        import requests
                        upload_url = "http://127.0.0.1:5003/api/upload_wear_record"

                        logger.info(f"📤 开始上传磨损记录到Web服务器...")

                        response = requests.post(
                            upload_url,
                            json=wear_record.to_dict(),
                            timeout=30
                        )

                        if response.status_code == 200:
                            result = response.json()
                            if result.get('success'):
                                logger.info(f"✅ 磨损记录上传成功")
                                logger.info(f"   - 保存位置: {result.get('filepath')}")
                            else:
                                logger.error(f"❌ 上传失败: {result.get('error')}")
                        else:
                            logger.error(f"❌ 上传失败: HTTP {response.status_code}")

                    except requests.exceptions.ConnectionError:
                        logger.warning("⚠️ 无法连接到Web服务器，跳过上传（磨损记录已保存在本地）")
                    except requests.exceptions.Timeout:
                        logger.error("❌ 上传超时")
                    except Exception as e:
                        logger.error(f"❌ 上传磨损记录失败: {e}")
                else:
                    logger.warning("⚠️ 未找到磨损记录")
            except Exception as e:
                logger.error(f"❌ 计算磨损失败: {e}")
                import traceback
                logger.error(traceback.format_exc())

            # 🚨 保存交易记录并上传到服务器（参考Alpha交易）
            try:
                logger.info("📊 开始保存交易记录...")
                self.save_and_upload_trading_record(current_volume, cycle_count, target_volume)
                logger.info("✅ 交易记录保存和上传完成")
            except Exception as e:
                logger.error(f"❌ 保存交易记录失败: {e}")
                import traceback
                traceback.print_exc()

            # 交易完成
            if current_volume >= target_volume:
                logger.info(f"✅ 交易完成！总交易量: {current_volume:.2f}")
                self._save_status({
                    'status': 'completed',
                    'current_volume': current_volume,
                    'target_volume': target_volume,
                    'end_time': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                })
            else:
                logger.info(f"交易停止，当前交易量: {current_volume:.2f}")
                self._save_status({
                    'status': 'stopped',
                    'current_volume': current_volume,
                    'target_volume': target_volume
                })

        except Exception as e:
            logger.error(f"交易循环异常: {e}")
            import traceback
            logger.error(traceback.format_exc())
            self._save_status({
                'status': 'error',
                'error': str(e)
            })
        finally:
            # 关闭浏览器
            self._close_browser()

    def _init_browser(self, username):
        """初始化Playwright浏览器"""
        try:
            logger.info(f"初始化Playwright浏览器...")

            # 使用和web_qr_server完全相同的user_data_dir，共享登录状态
            user_data_dir = f"/root/.browser_data/{username}"
            logger.info(f"使用浏览器数据目录: {user_data_dir}")

            self.playwright = sync_playwright().start()
            self.browser = self.playwright.chromium.launch_persistent_context(
                user_data_dir=user_data_dir,
                headless=True,  # 交易agent使用无头模式
                args=[
                    '--no-sandbox',
                    '--disable-setuid-sandbox',
                    '--disable-dev-shm-usage',
                    '--disable-blink-features=AutomationControlled'
                ],
                viewport={'width': 1920, 'height': 1080},
                user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
            )

            # 获取第一个页面
            if self.browser.pages:
                self.page = self.browser.pages[0]
            else:
                self.page = self.browser.new_page()

            # 🚨 添加反检测JavaScript注入（和web_qr_server保持一致）
            logger.info("🔒 注入反检测JavaScript...")
            self.page.add_init_script("""
                // 隐藏 webdriver
                Object.defineProperty(navigator, 'webdriver', {
                    get: () => undefined
                });

                // 添加真实的插件列表
                Object.defineProperty(navigator, 'plugins', {
                    get: () => {
                        return [
                            {name: 'PDF Viewer', filename: 'internal-pdf-viewer', description: 'Portable Document Format'},
                            {name: 'Chrome PDF Viewer', filename: 'internal-pdf-viewer', description: 'Portable Document Format'},
                            {name: 'Chromium PDF Viewer', filename: 'internal-pdf-viewer', description: 'Portable Document Format'},
                            {name: 'Microsoft Edge PDF Viewer', filename: 'internal-pdf-viewer', description: 'Portable Document Format'},
                            {name: 'WebKit built-in PDF', filename: 'internal-pdf-viewer', description: 'Portable Document Format'}
                        ];
                    }
                });

                // 语言设置
                Object.defineProperty(navigator, 'languages', {
                    get: () => ['zh-CN', 'zh', 'en-US', 'en']
                });

                // 隐藏自动化特征
                delete window.playwright;
                delete window.__playwright;
                delete window.__pw_manual;
                delete window.__PW_inspect;

                // 覆盖 chrome 对象
                window.chrome = {
                    runtime: {},
                    loadTimes: function() {},
                    csi: function() {},
                    app: {}
                };

                // 覆盖 permissions
                const originalQuery = window.navigator.permissions.query;
                window.navigator.permissions.query = (parameters) => (
                    parameters.name === 'notifications' ?
                        Promise.resolve({ state: Notification.permission }) :
                        originalQuery(parameters)
                );
            """)
            logger.info("✅ 反检测JavaScript注入完成")

            # 🚨 设置网络请求监听器（捕获2FA bizNo）
            self.setup_network_listener()

            logger.info(f"✅ 浏览器初始化完成，共享登录状态: {user_data_dir}")
            return True

        except Exception as e:
            logger.error(f"❌ 浏览器初始化失败: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return False

    def _close_browser(self):
        """关闭浏览器"""
        try:
            if self.browser:
                self.browser.close()
                logger.info("浏览器已关闭")
            if self.playwright:
                self.playwright.stop()
                logger.info("Playwright已停止")
        except Exception as e:
            logger.error(f"关闭浏览器失败: {e}")

    def _sync_cookies_from_browser(self):
        """从Playwright浏览器同步cookies到requests session"""
        try:
            if not self.page:
                logger.error("浏览器未初始化，无法同步cookies")
                return False

            # 获取浏览器中的所有cookies
            browser_cookies = self.page.context.cookies()
            logger.info(f"从浏览器获取了 {len(browser_cookies)} 个cookies")

            # 将cookies添加到requests session
            for cookie in browser_cookies:
                self.session.cookies.set(
                    name=cookie['name'],
                    value=cookie['value'],
                    domain=cookie.get('domain', ''),
                    path=cookie.get('path', '/')
                )

            logger.info("✅ Cookies已从浏览器同步到API session")
            return True

        except Exception as e:
            logger.error(f"同步cookies失败: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return False

    def _load_user_config(self, username):
        """加载用户配置文件（headers）"""
        try:
            # 加载headers
            config_file = f"/root/new_account_headers_{username}.txt"
            with open(config_file, 'r', encoding='utf-8') as f:
                content = f.read()

            # 解析headers
            headers = {}
            cookies = {}
            lines = content.strip().split('\n')

            i = 0
            while i < len(lines):
                line = lines[i].strip()
                if line and ':' in line and not line.startswith(':'):
                    key = line.rstrip(':').strip()
                    i += 1
                    if i < len(lines):
                        value = lines[i].strip()
                        if key.lower() == 'cookie':
                            # 解析cookies
                            cookie_pairs = value.split(';')
                            for pair in cookie_pairs:
                                if '=' in pair:
                                    cookie_name, cookie_value = pair.split('=', 1)
                                    cookies[cookie_name.strip()] = cookie_value.strip()
                        else:
                            headers[key.lower()] = value
                i += 1

            # 创建session
            self.session = requests.Session()
            self.session.headers.update(headers)
            self.session.cookies.update(cookies)

            logger.info(f"用户 {username} 配置加载成功")
            return True

        except Exception as e:
            logger.error(f"加载用户 {username} 配置失败: {e}")
            return False

    def _query_token_info(self, symbol):
        """查询代币信息（直接调用币安API）"""
        try:
            # 检查缓存
            if symbol in self.token_cache:
                logger.info(f"从缓存获取代币 {symbol}")
                return self.token_cache[symbol]

            logger.info(f"查找代币 {symbol}...")
            url = "https://www.binance.com/bapi/defi/v1/public/wallet-direct/buw/wallet/cex/alpha/all/token/list"

            response = self.session.get(url, timeout=10)
            if response.status_code == 200:
                data = response.json()
                if data.get('success'):
                    tokens = data.get('data', [])
                    for token in tokens:
                        if token.get('symbol', '').upper() == symbol.upper():
                            # 缓存
                            self.token_cache[symbol] = token
                            logger.info(f"找到代币: {token.get('contractAddress')}")
                            return token

            logger.error(f"未找到代币: {symbol}")
            return None

        except Exception as e:
            logger.error(f"查询代币异常: {e}")
            return None

    def _handle_phone_verify_test(self):
        """处理手机验证测试"""
        try:
            logger.info("🔬 测试模式：检测安全验证弹窗...")
            self.page.wait_for_timeout(3000)

            # 检测安全验证弹窗
            security_dialog_selectors = [
                'text=安全验证',
                'text=Security Verification',
                'div:has-text("安全验证")',
                'div:has-text("请选择完成验证的账号")'
            ]

            dialog_found = False
            for selector in security_dialog_selectors:
                try:
                    elem = self.page.locator(selector)
                    if elem.count() > 0:
                        dialog_found = True
                        logger.info("✅ 检测到安全验证弹窗")
                        break
                except:
                    continue

            test_result = {}
            if dialog_found:
                # 点击"手机验证"选项
                phone_verify_selectors = [
                    'div.mfa-option-box:has-text("手机验证")',
                    'div.mfa-option-box:has-text("Phone Verification")',
                    'div:has-text("手机验证"):has(svg)',
                ]

                phone_clicked = False
                for selector in phone_verify_selectors:
                    try:
                        phone_btn = self.page.locator(selector)
                        if phone_btn.count() > 0:
                            phone_btn.first.click()
                            logger.info("✅ 已点击手机验证选项")
                            phone_clicked = True
                            self.page.wait_for_timeout(3000)
                            break
                    except:
                        continue

                if phone_clicked:
                    # 截图二维码
                    screenshot_path = f"/root/phone_verify_qr_{self.username}.png"
                    try:
                        # 截取整个弹窗
                        dialog = self.page.locator('div[role="dialog"], div.modal, div.popup').first
                        if dialog.count() > 0 and dialog.is_visible(timeout=2000):
                            dialog.screenshot(path=screenshot_path)
                            logger.info(f"✅ 二维码截图已保存: {screenshot_path}")

                            test_result = {
                                'success': True,
                                'has_verification': True,
                                'screenshot_path': screenshot_path,
                                'message': '检测到手机验证，二维码已保存'
                            }
                        else:
                            test_result = {
                                'success': True,
                                'has_verification': True,
                                'message': '点击了手机验证但未找到弹窗'
                            }
                    except Exception as e:
                        logger.error(f"截图失败: {e}")
                        test_result = {
                            'success': True,
                            'has_verification': True,
                            'message': f'点击了手机验证但截图失败: {e}'
                        }
                else:
                    test_result = {
                        'success': True,
                        'has_verification': True,
                        'message': '检测到验证弹窗但未找到手机验证按钮'
                    }
            else:
                test_result = {
                    'success': True,
                    'has_verification': False,
                    'message': '买入成功，未触发手机验证'
                }

            # 保存测试结果到文件
            test_result_file = f"/root/phone_verify_test_{self.username}.json"
            with open(test_result_file, 'w', encoding='utf-8') as f:
                json.dump(test_result, f, indent=2, ensure_ascii=False)
            logger.info(f"✅ 测试结果已保存: {test_result_file}")

            # 测试完成，停止交易
            self.running = False

        except Exception as e:
            logger.error(f"手机验证测试异常: {e}")
            import traceback
            logger.error(traceback.format_exc())
            # 保存失败结果
            test_result = {'success': False, 'error': str(e)}
            test_result_file = f"/root/phone_verify_test_{self.username}.json"
            with open(test_result_file, 'w', encoding='utf-8') as f:
                json.dump(test_result, f, indent=2, ensure_ascii=False)
            self.running = False

    def _get_market_price(self, contract_address):
        """获取市价（使用K线接口）"""
        try:
            url = "https://www.binance.com/bapi/defi/v1/public/alpha-trade/agg-klines"
            params = {
                'chainId': '56',
                'interval': '15m',
                'tokenAddress': contract_address,
                'dataType': 'aggregate'
            }

            response = self.session.get(url, params=params, timeout=10)
            if response.status_code == 200:
                data = response.json()
                if data.get('code') == '000000':
                    klines = data.get('data', {}).get('klineInfos', [])
                    if klines:
                        # 取最新K线的收盘价
                        price = float(klines[-1][4])
                        if price > 0:
                            logger.info(f"当前市价: {price}")
                            return price
                        else:
                            logger.error(f"获取到的市价为0，数据异常: {klines[-1]}")
                            return None
                else:
                    logger.error(f"价格API返回失败: {data.get('message', 'Unknown')}")
            else:
                logger.error(f"价格获取HTTP错误: {response.status_code}")

            return None

        except Exception as e:
            logger.error(f"获取市价异常: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return None

    def _navigate_to_token_page(self, chain, contract_address):
        """导航到代币交易页面（只需调用一次）"""
        try:
            # 创建调试目录
            debug_dir = "/root/web_trading_debug"
            os.makedirs(debug_dir, exist_ok=True)

            # 注意：链名称必须小写，否则会404
            chain_lower = chain.lower()
            token_url = f"https://www.binance.com/zh-CN/alpha/{chain_lower}/{contract_address}"
            logger.info(f"导航到代币页面: {token_url}")

            # 导航到页面
            self.page.goto(token_url, wait_until='load', timeout=30000)

            # 等待页面加载（3秒）
            self.page.wait_for_timeout(3000)

            # 🍪 处理Cookie弹窗（如果存在）
            logger.info("🍪 检查并处理Cookie弹窗...")
            try:
                cookie_accept_selectors = [
                    'button:has-text("接受所有 Cookie")',
                    'button:has-text("Accept all cookies")',
                    'button:has-text("Accept All Cookies")',
                    'button#onetrust-accept-btn-handler',
                    'button.cookie-banner-accept-all',
                ]

                cookie_clicked = False
                for selector in cookie_accept_selectors:
                    try:
                        cookie_btn = self.page.locator(selector)
                        if cookie_btn.count() > 0 and cookie_btn.first.is_visible():
                            cookie_btn.first.click()
                            logger.info(f"✅ 已点击Cookie接受按钮: {selector}")
                            cookie_clicked = True
                            self.page.wait_for_timeout(2000)  # 等待Cookie弹窗消失
                            break
                    except:
                        continue

                if not cookie_clicked:
                    logger.info("💡 未发现Cookie弹窗或已处理")

                # 刷新页面以确保余额正确显示
                if cookie_clicked:
                    logger.info("🔄 刷新页面以加载正确的余额...")
                    self.page.reload(wait_until='load', timeout=30000)
                    self.page.wait_for_timeout(3000)
                    logger.info("✅ 页面已刷新")

            except Exception as e:
                logger.warning(f"⚠️ 处理Cookie弹窗失败: {e}")

            # 检查当前URL
            current_url = self.page.url
            if '/login' in current_url or '/register' in current_url:
                logger.error(f"❌ 页面被重定向到登录页: {current_url}")
                screenshot_path = f"{debug_dir}/error_login_redirect_{self.username}_{int(time.time())}.png"
                self.page.screenshot(path=screenshot_path)
                logger.error(f"错误截图已保存: {screenshot_path}")
                return False

            # 等待交易区域出现
            try:
                self.page.wait_for_selector('input#limitPrice, input#limitAmount', timeout=10000)
                logger.info("✅ 页面加载完成")
            except Exception as e:
                logger.error(f"⚠️ 等待页面元素超时: {e}")
                screenshot_path = f"{debug_dir}/error_page_load_timeout_{self.username}_{int(time.time())}.png"
                self.page.screenshot(path=screenshot_path)
                logger.error(f"错误截图已保存: {screenshot_path}")
                return False

            self.page.wait_for_timeout(1000)  # 额外等待

            # 🔍 检查页面USDT余额是否已加载（防止余额显示为0）
            logger.info("🔍 检查页面USDT余额是否已正确加载...")
            max_retry = 3
            balance_loaded = False

            for retry in range(max_retry):
                try:
                    # 等待余额区域加载 - 使用更长的等待时间
                    if retry == 0:
                        logger.info("⏳ 首次加载，等待5秒以确保余额数据完全加载...")
                        self.page.wait_for_timeout(5000)  # 首次加载等待5秒
                    else:
                        logger.info(f"⏳ 重试 {retry + 1}/{max_retry}，等待3秒...")
                        self.page.wait_for_timeout(3000)

                    # 查找所有包含"USDT"的文本元素
                    usdt_balance_text = None
                    balance_value = 0.0

                    # 方法1: 使用多种选择器精确定位余额
                    try:
                        import re

                        # 尝试多个选择器定位余额元素
                        balance_selectors = [
                            # "Avbl" 或 "Available" + USDT余额
                            'div:has-text("Avbl") + div div:has-text("USDT")',
                            'div:has-text("Available") + div div:has-text("USDT")',
                            # 直接找包含USDT的text-PrimaryText元素
                            'div.text-PrimaryText:has-text("USDT")',
                            # font-[500]的元素包含USDT
                            'div[class*="font-[500]"]:has-text("USDT")',
                        ]

                        all_found_values = []  # 收集所有找到的USDT值用于调试

                        for selector in balance_selectors:
                            try:
                                elem = self.page.locator(selector)
                                if elem.count() > 0:
                                    # 遍历所有匹配的元素
                                    for i in range(elem.count()):
                                        text = elem.nth(i).text_content()
                                        if text and 'USDT' in text:
                                            # 提取数字（支持逗号分隔符，如 "1,060.81"）
                                            match = re.search(r'([\d,]+\.?\d*)\s*USDT', text)
                                            if match:
                                                # 移除逗号后转换为浮点数
                                                number_str = match.group(1).replace(',', '')
                                                candidate = float(number_str)
                                                all_found_values.append((selector, candidate, text.strip()))
                                                # 只接受大于10的值（排除小额价格等）
                                                if candidate > 10 and candidate > balance_value:
                                                    balance_value = candidate
                                                    usdt_balance_text = text.strip()
                                                    logger.info(f"📊 使用选择器 [{selector}] 提取到余额候选: {balance_value}")
                            except Exception as e:
                                continue

                        # 打印所有找到的USDT值用于调试
                        if all_found_values:
                            logger.info(f"🔍 找到 {len(all_found_values)} 个包含USDT的元素:")
                            for sel, val, txt in all_found_values:
                                logger.info(f"  - {val} USDT (选择器: {sel[:50]}..., 文本: {txt[:50]})")

                        # 如果找到多个值，选择最大的（通常是账户余额）
                        if all_found_values:
                            balance_value = max([v for _, v, _ in all_found_values if v > 10], default=0.0)
                            if balance_value > 0:
                                logger.info(f"📊 从 {len(all_found_values)} 个值中选择最大余额: {balance_value}")

                        # 如果还是没找到，尝试从整个页面内容搜索
                        if balance_value == 0.0:
                            all_text = self.page.content()
                            # 搜索 "Avbl" 或 "Available" 附近的USDT余额（支持逗号分隔符）
                            avbl_pattern = r'(?:Avbl|Available)[^>]*?>.*?([\d,]+\.?\d*)\s*USDT'
                            match = re.search(avbl_pattern, all_text, re.DOTALL | re.IGNORECASE)
                            if match:
                                number_str = match.group(1).replace(',', '')
                                balance_value = float(number_str)
                                usdt_balance_text = f"{balance_value} USDT"
                                logger.info(f"📊 从页面内容提取到USDT余额 (Avbl/Available): {balance_value}")
                            else:
                                logger.warning("⚠️ 未能从Avbl/Available附近找到余额")

                    except Exception as e:
                        logger.warning(f"⚠️ 提取余额失败: {e}")

                    # 验证余额
                    if usdt_balance_text and balance_value >= 100:
                        logger.info(f"✅ 余额充足且已正确加载: {balance_value} USDT")
                        balance_loaded = True
                        break
                    elif balance_value > 0 and balance_value < 100:
                        logger.warning(f"⚠️ 余额显示 {balance_value} USDT < 100，可能未完全加载")
                        if retry < max_retry - 1:
                            logger.info("🔄 刷新页面重新加载余额...")
                            self.page.reload(wait_until='networkidle', timeout=30000)  # 等待网络空闲
                            self.page.wait_for_timeout(2000)
                    else:
                        logger.warning(f"⚠️ 未能读取到有效USDT余额")
                        if retry < max_retry - 1:
                            logger.info("🔄 刷新页面重新加载余额...")
                            self.page.reload(wait_until='networkidle', timeout=30000)  # 等待网络空闲
                            self.page.wait_for_timeout(2000)

                except Exception as e:
                    logger.error(f"⚠️ 检查余额失败 (尝试 {retry + 1}/{max_retry}): {e}")
                    if retry < max_retry - 1:
                        self.page.reload(wait_until='load', timeout=30000)
                        self.page.wait_for_timeout(3000)

            # 如果3次都没有加载出余额，记录警告但继续（避免卡住）
            if not balance_loaded:
                logger.error("❌ 页面余额未能正确加载，可能导致交易失败！")
                screenshot_path = f"{debug_dir}/balance_not_loaded_{self.username}_{int(time.time())}.png"
                self.page.screenshot(path=screenshot_path)
                logger.error(f"错误截图已保存: {screenshot_path}")

            logger.info("✅ 成功导航到代币交易页面")
            return True

        except Exception as e:
            logger.error(f"导航到代币页面失败: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return False

    def _place_web_order(self, side, price, quantity, chain, contract_address, enable_reverse, reverse_price):
        """下单（直接使用Playwright DOM操作，在当前页面执行）"""
        try:
            # 创建调试目录
            debug_dir = "/root/web_trading_debug"
            os.makedirs(debug_dir, exist_ok=True)
            logger.info(f"\n{'='*70}")
            logger.info(f"[{self.username}] Web下单:")
            logger.info(f"  方向: {side}")
            logger.info(f"  价格: {price}")
            logger.info(f"  数量: {quantity}")
            if enable_reverse and reverse_price:
                logger.info(f"  反向订单: 启用, 价格 {reverse_price}")
            logger.info(f"{'='*70}\n")

            # 0. 清理可能残留的2FA弹窗（防止上次API验证后弹窗未关闭）
            try:
                mfa_host = self.page.locator('div#mfa-shadow-host')
                if mfa_host.count() > 0:
                    logger.warning("⚠️ 检测到残留的2FA弹窗，正在关闭...")

                    close_selectors = [
                        'svg.bn-mfa-navigator-close',
                        'button[aria-label="Close"]',
                        'div.bn-modal-close',
                        'svg[class*="close"]',
                    ]

                    for selector in close_selectors:
                        try:
                            close_btn = self.page.locator(selector)
                            if close_btn.count() > 0:
                                close_btn.first.click(timeout=1000)
                                logger.info("✅ 已关闭残留弹窗")
                                self.page.wait_for_timeout(500)
                                break
                        except:
                            continue
            except Exception as e:
                logger.debug(f"清理弹窗时出错（可忽略）: {e}")

            # 1. 切换到买入/卖出标签
            try:
                if side == 'BUY':
                    # 尝试多个选择器（中文/英文）
                    buy_selectors = [
                        'div[role="tab"].bn-tab__buySell:has-text("买入")',
                        'div[role="tab"].bn-tab__buySell:has-text("Buy")',
                        'div[role="tab"]#bn-tab-0',  # Buy tab ID
                    ]
                    clicked = False
                    for selector in buy_selectors:
                        try:
                            buy_tab = self.page.locator(selector)
                            if buy_tab.count() > 0:
                                buy_tab.first.click()
                                self.page.wait_for_timeout(500)
                                clicked = True
                                break
                        except:
                            continue
                    if not clicked:
                        logger.warning("⚠️ 未找到买入标签，可能已在买入页面")
                else:  # SELL
                    # 尝试多个选择器（中文/英文）
                    sell_selectors = [
                        'div[role="tab"].bn-tab__buySell:has-text("卖出")',
                        'div[role="tab"].bn-tab__buySell:has-text("Sell")',
                        'div[role="tab"]#bn-tab-1',  # Sell tab ID
                    ]
                    clicked = False
                    for selector in sell_selectors:
                        try:
                            sell_tab = self.page.locator(selector)
                            if sell_tab.count() > 0:
                                sell_tab.first.click()
                                self.page.wait_for_timeout(500)
                                clicked = True
                                break
                        except:
                            continue
                    if not clicked:
                        logger.warning("⚠️ 未找到卖出标签，可能已在卖出页面")
            except Exception as e:
                logger.warning(f"切换标签失败: {e}，可能已在正确标签")

            # 1.5. 卖出前验证金额是否大于0.1 USDT
            if side == 'SELL':
                sell_value_usdt = quantity * price
                logger.info(f"🔍 卖出前验证金额: {sell_value_usdt:.4f} USDT")

                if sell_value_usdt < 0.1:
                    logger.warning(f"⚠️ 卖出金额 {sell_value_usdt:.4f} USDT < 0.1 USDT，跳过卖出")
                    return 'sell_amount_too_small'
                else:
                    logger.info(f"✅ 卖出金额充足: {sell_value_usdt:.4f} USDT >= 0.1 USDT")

            # 1.6. 买入前验证USDT余额是否已加载（切换标签后执行）
            if side == 'BUY':
                logger.info(f"🔍 买入前验证USDT余额...")
                usdt_balance = self._get_usdt_available_balance_from_dom()
                logger.info(f"📊 USDT可用余额: {usdt_balance:.2f}")

                # 计算本次买入所需USDT
                required_usdt = quantity * price
                logger.info(f"📊 本次买入需要: {required_usdt:.2f} USDT")

                if usdt_balance < required_usdt:
                    logger.warning(f"⚠️ USDT余额不足 ({usdt_balance:.2f} < {required_usdt:.2f})，等待余额刷新...")

                    # 等待一段时间让DOM刷新
                    self.page.wait_for_timeout(2000)

                    # 重新检查余额
                    usdt_balance = self._get_usdt_available_balance_from_dom()
                    logger.info(f"📊 刷新后USDT余额: {usdt_balance:.2f}")

                    if usdt_balance < required_usdt:
                        logger.error(f"❌ USDT余额仍不足，本次买入可能失败")
                else:
                    logger.info(f"✅ USDT余额充足")

            # 1.5. 快速检测并关闭风险提示弹窗（如果存在）
            try:
                # 检测风险提示弹窗（"风险警示：此代币的价格波动较大。"）
                # 使用count()快速检查，不等待
                risk_warning_selectors = [
                    'button:has-text("我知道了")',
                    'button:has-text("I understand")',
                    'button:has-text("知道了")',
                    'div[role="dialog"] button:has-text("确")',
                ]
                for selector in risk_warning_selectors:
                    try:
                        risk_btn = self.page.locator(selector).first
                        # 快速检查是否存在（不等待）
                        if risk_btn.count() > 0:
                            # 存在则尝试点击
                            try:
                                risk_btn.click(timeout=2000)
                                logger.info("✅ 已关闭风险提示弹窗")
                                self.page.wait_for_timeout(300)
                                break
                            except:
                                continue
                    except:
                        continue
            except Exception as e:
                pass  # 忽略错误，不影响下单

            # 1.7. 检测并关闭残留的订单确认弹窗（只关闭订单确认类，不影响手机验证等其他弹窗）
            try:
                logger.info("🔍 检测是否有残留的订单确认弹窗...")

                # 🚨 增强检测：不仅检测确认按钮，还检测modal容器和遮罩层
                modal_detected = False
                detection_methods = []

                # 方法1: 检测订单确认按钮
                confirm_btn = self.page.locator('button.trd-orderForm-confirm')
                if confirm_btn.count() > 0:
                    modal_detected = True
                    detection_methods.append("确认按钮")

                # 方法2: 检测modal遮罩层
                modal_mask = self.page.locator('div.bn-mask.bn-modal[role="presentation"]')
                if modal_mask.count() > 0 and modal_mask.first.is_visible():
                    modal_detected = True
                    detection_methods.append("Modal遮罩层")

                # 方法3: 检测订单表单相关元素
                order_form_elements = self.page.locator('div.trd-orderForm-LIMIT, div.trd-orderForm-type')
                if order_form_elements.count() > 0:
                    modal_detected = True
                    detection_methods.append("订单表单元素")

                if modal_detected:
                    logger.warning(f"⚠️ 检测到残留的订单确认弹窗（检测方式: {', '.join(detection_methods)}），尝试清除...")

                    # 🚨 多种清除方式，按优先级尝试
                    closed = False

                    # 方式1: 🆕 优先点击确认按钮（最可靠，直接清除残留订单）
                    logger.info("🎯 方式1: 尝试点击确认按钮清除弹窗...")
                    try:
                        confirm_selectors = [
                            'button.trd-orderForm-confirm',  # 可能的class名
                            'button.bn-button__primary:has-text("确认")',  # 用户提供的button class + 文本
                            'button.bn-button__primary:has-text("Confirm")',  # 英文版
                            'button.bn-button.bn-button__primary[class*="w-full"]',  # 全宽的主按钮
                            'div.bn-modal button:has-text("确认")',  # Modal内的确认按钮
                            'div.bn-modal button:has-text("Confirm")',  # Modal内的英文确认按钮
                        ]

                        for selector in confirm_selectors:
                            try:
                                confirm_btn = self.page.locator(selector).first
                                if confirm_btn.count() > 0 and confirm_btn.is_visible(timeout=500):
                                    logger.info(f"✅ 找到确认按钮: {selector}")
                                    confirm_btn.click(timeout=2000, force=True)
                                    self.page.wait_for_timeout(1000)
                                    logger.info("✅ 已点击确认按钮清除残留弹窗")
                                    closed = True
                                    break
                            except:
                                continue
                    except Exception as e:
                        logger.warning(f"⚠️ 点击确认按钮失败: {e}")

                    # 方式2: 如果确认按钮找不到，尝试点击关闭按钮（X按钮）
                    if not closed:
                        logger.info("🎯 方式2: 尝试点击关闭按钮...")
                        close_selectors = [
                            'div.bn-modal-close',  # Modal关闭按钮
                            'button[aria-label="Close"]',  # 通用关闭按钮
                            'svg.bn-svg-icon-close',  # 关闭图标
                            'div.bn-modal-wrap button[aria-label="Close"]',  # Modal内的关闭按钮
                            'div.bn-modal button svg',  # Modal内的关闭图标
                            'svg.bn-svg.cursor-pointer',  # 用户提供的关闭按钮SVG
                            'svg.text-PrimaryText[viewBox="0 0 24 24"]',  # SVG关闭图标（通过viewBox识别）
                            # 🚨 新增：直接查找包含订单确认弹窗的关闭按钮
                            'div.bn-modal:has(button.trd-orderForm-confirm) svg.bn-svg',  # 订单确认弹窗的X按钮
                            'div.bn-modal:has(button.trd-orderForm-confirm) .cursor-pointer',  # 订单确认弹窗的可点击元素
                        ]

                        for close_sel in close_selectors:
                            try:
                                close_btn = self.page.locator(close_sel).first
                                if close_btn.count() > 0:
                                    # 检查是否可见
                                    try:
                                        if close_btn.is_visible(timeout=500):
                                            close_btn.click(timeout=2000, force=True)  # 🚨 使用force=True强制点击
                                            logger.info(f"✅ 已通过关闭按钮关闭弹窗 (选择器: {close_sel})")
                                            self.page.wait_for_timeout(800)  # 等待弹窗关闭动画
                                            closed = True
                                            break
                                    except:
                                        continue
                            except:
                                continue

                    # 方式3: 如果关闭按钮也找不到，尝试按ESC键
                    if not closed:
                        logger.warning("⚠️ 未找到可见的关闭按钮，尝试按ESC键...")
                        try:
                            self.page.keyboard.press('Escape')
                            self.page.wait_for_timeout(800)  # 等待动画完成

                            # 验证弹窗是否关闭
                            if modal_mask.count() > 0 and modal_mask.first.is_visible():
                                logger.warning("⚠️ ESC键无效，弹窗仍然存在")
                            else:
                                logger.info("✅ 已通过ESC键关闭弹窗")
                                closed = True
                        except Exception as e:
                            logger.warning(f"⚠️ 按ESC键失败: {e}")

                    # 方式3: 如果ESC也无效，尝试点击遮罩层外部区域关闭
                    if not closed:
                        logger.warning("⚠️ ESC键无效，尝试点击遮罩层外部关闭...")
                        try:
                            # 点击页面左上角（通常在modal外部）
                            self.page.mouse.click(10, 10)
                            self.page.wait_for_timeout(500)

                            # 验证是否关闭
                            if modal_mask.count() > 0 and modal_mask.first.is_visible():
                                logger.warning("⚠️ 点击外部区域无效，弹窗仍然存在")
                            else:
                                logger.info("✅ 已通过点击外部区域关闭弹窗")
                                closed = True
                        except Exception as e:
                            logger.warning(f"⚠️ 点击外部区域失败: {e}")

                    # 方式4: 🚨 最后兜底：如果是订单确认弹窗，直接点击确认按钮
                    if not closed:
                        logger.warning("⚠️ 所有关闭方式都失败，尝试点击确认按钮作为最后手段...")
                        try:
                            confirm_btn = self.page.locator('button.trd-orderForm-confirm').first
                            if confirm_btn.count() > 0 and confirm_btn.is_visible(timeout=500):
                                logger.warning("⚠️ 检测到订单确认按钮，点击确认以清除弹窗")
                                confirm_btn.click(timeout=2000, force=True)
                                self.page.wait_for_timeout(1000)
                                logger.info("✅ 已点击确认按钮清除弹窗（可能会提交残留订单）")
                                closed = True
                        except Exception as e:
                            logger.warning(f"⚠️ 点击确认按钮失败: {e}")

                    # 最终检查
                    if not closed:
                        logger.error("❌ 所有方式都无法关闭残留弹窗，将强制继续（可能导致下单失败）")
                else:
                    logger.info("✅ 未检测到残留弹窗")

            except Exception as e:
                logger.warning(f"⚠️ 检测残留订单确认弹窗时出错: {e}，继续执行...")
                import traceback
                logger.debug(traceback.format_exc())

            # 2. 输入价格
            price_input = self.page.locator('input#limitPrice')
            if price_input.count() > 0:
                price_input.first.click()
                self.page.wait_for_timeout(100)  # 从200ms减少到100ms
                price_input.first.fill('')
                self.page.wait_for_timeout(100)  # 从200ms减少到100ms
                price_input.first.type(str(price), delay=30)  # 从50ms减少到30ms
            else:
                # 🚨 找不到价格输入框，检测是否是会话过期跳转到登录页
                current_url = self.page.url

                # 检测多种登录页面特征
                is_login_page = False
                login_reason = ""

                # 检测1: URL包含登录/注册路径
                if '/login' in current_url or '/register' in current_url:
                    is_login_page = True
                    login_reason = f"URL跳转到登录页: {current_url}"

                # 检测2: 页面标题包含登录相关文字
                try:
                    page_title = self.page.title()
                    if 'Log in' in page_title or 'Login' in page_title or '登录' in page_title:
                        is_login_page = True
                        login_reason = f"页面标题显示登录: {page_title}"
                except:
                    pass

                # 检测3: 页面包含登录表单元素
                if not is_login_page:
                    login_indicators = [
                        'text=Log in',
                        'text=Continue with Google',
                        'text=Continue with Apple',
                        'text=Create a Binance Account',
                        'input[placeholder*="Email"]',
                        'input[placeholder*="Phone"]'
                    ]
                    for indicator in login_indicators:
                        try:
                            elem = self.page.locator(indicator)
                            if elem.count() > 0:
                                is_login_page = True
                                login_reason = f"页面包含登录元素: {indicator}"
                                break
                        except:
                            continue

                if is_login_page:
                    logger.error(f"❌ 会话已过期，{login_reason}")
                    screenshot_path = f"{debug_dir}/error_session_expired_{self.username}_{int(time.time())}.png"
                    self.page.screenshot(path=screenshot_path)
                    logger.error(f"会话过期截图已保存: {screenshot_path}")
                    # 🚨 记录会话过期错误
                    if not self.has_session_expiration_error:
                        self._record_session_expiration(f"会话已过期，{login_reason}")
                        self.has_session_expiration_error = True
                else:
                    logger.error("❌ 找不到价格输入框（页面异常）")
                    screenshot_path = f"{debug_dir}/error_no_price_input_{self.username}_{int(time.time())}.png"
                    self.page.screenshot(path=screenshot_path)
                    logger.error(f"错误截图已保存: {screenshot_path}")

                return False

            # 3. 输入数量
            quantity_input = self.page.locator('input#limitAmount')
            if quantity_input.count() > 0:
                quantity_input.first.click()
                self.page.wait_for_timeout(100)  # 从200ms减少到100ms
                quantity_input.first.fill('')
                self.page.wait_for_timeout(100)  # 从200ms减少到100ms
                quantity_input.first.type(str(quantity), delay=30)  # 从50ms减少到30ms
            else:
                logger.error("❌ 找不到数量输入框")
                screenshot_path = f"{debug_dir}/error_no_quantity_input_{self.username}_{int(time.time())}.png"
                self.page.screenshot(path=screenshot_path)
                logger.error(f"错误截图已保存: {screenshot_path}")
                return False

            # 4. 等待页面响应，检查是否出现错误提示
            self.page.wait_for_timeout(300)  # 从800ms减少到300ms

            # 检查买入时余额不足
            if side == 'BUY':
                insufficient_selectors = [
                    'div.text-Error:has-text("Insufficient balance")',
                    'div.text-Error:has-text("余额不足")',
                    'button:has-text("Add USDT balance")',
                    'button:has-text("添加USDT余额")',
                ]
                for selector in insufficient_selectors:
                    try:
                        elem = self.page.locator(selector)
                        if elem.count() > 0:
                            logger.error(f"❌ 检测到余额不足: {selector}")
                            screenshot_path = f"{debug_dir}/insufficient_balance_{self.username}_{int(time.time())}.png"
                            self.page.screenshot(path=screenshot_path)
                            logger.error(f"错误截图已保存: {screenshot_path}")
                            self._record_balance_insufficient(1)
                            return 'insufficient_balance'
                    except:
                        continue

            # 检查卖出时数量超出
            if side == 'SELL':
                exceeds_selectors = [
                    '.alpha-amount-err-max',  # Binance Alpha数量超出错误的class
                    'div.text-Error:has-text("Exceeds")',  # 匹配"Exceeds available"
                    'div.text-Error:has-text("超出")',
                    'div.t-caption1.text-Error',  # 通用错误文本
                ]
                for selector in exceeds_selectors:
                    try:
                        elem = self.page.locator(selector)
                        if elem.count() > 0:
                            error_text = elem.first.text_content().strip() if elem.first.text_content() else ''
                            logger.error(f"❌ 检测到数量超出可用余额 (选择器: {selector}, 文本: {error_text})")
                            screenshot_path = f"{debug_dir}/exceeds_available_{self.username}_{int(time.time())}.png"
                            self.page.screenshot(path=screenshot_path)
                            logger.error(f"错误截图已保存: {screenshot_path}")
                            return 'exceeds_available'
                    except:
                        continue

            # 5. 处理反向订单（仅买入时）
            if side == 'BUY' and enable_reverse and reverse_price:
                try:
                    logger.info("开始配置反向订单...")

                    # 等待页面加载反向订单checkbox（支持中英文）
                    import re

                    # 重试查找checkbox（因为页面可能还在加载）
                    reverse_checkbox = None
                    reverse_container = None
                    for retry in range(3):  # 从5次减少到3次
                        self.page.wait_for_timeout(400)  # 从800ms减少到400ms

                        # 先找到包含"反向订单"文本的父容器，再找里面的checkbox
                        # 因为文本和checkbox是兄弟节点，不是父子关系
                        # 使用更精确的选择器
                        reverse_container = self.page.locator('div.flex.items-center').filter(
                            has_text=re.compile(r"反向订单|Reverse Order")
                        ).first

                        if reverse_container.count() > 0:
                            reverse_checkbox = reverse_container.locator('div[role="checkbox"]').first
                            if reverse_checkbox.count() > 0:
                                logger.info(f"✅ 找到反向订单checkbox（重试{retry+1}次）")
                                break

                        # 兜底方案：尝试直接查找包含文本的checkbox
                        if reverse_checkbox is None or reverse_checkbox.count() == 0:
                            # 查找所有checkbox，看看有没有包含"反向订单"文本的父元素
                            all_checkboxes = self.page.locator('div[role="checkbox"]')
                            for i in range(all_checkboxes.count()):
                                try:
                                    cb = all_checkboxes.nth(i)
                                    # 检查父元素是否包含"反向订单"文本
                                    parent = cb.locator('..')
                                    if parent.count() > 0:
                                        text = parent.text_content()
                                        if re.search(r"反向订单|Reverse Order", text):
                                            reverse_checkbox = cb
                                            reverse_container = parent
                                            logger.info(f"✅ 找到反向订单checkbox（兜底方式，重试{retry+1}次）")
                                            break
                                except:
                                    continue

                        if reverse_checkbox and reverse_checkbox.count() > 0:
                            break

                        if retry < 4:
                            logger.warning(f"未找到反向订单checkbox，等待重试... ({retry+1}/5)")

                    if reverse_checkbox and reverse_checkbox.count() > 0:
                        is_checked = reverse_checkbox.get_attribute('aria-checked')
                        logger.info(f"找到反向订单checkbox，当前状态: aria-checked={is_checked}")

                        if is_checked != 'true':
                            reverse_checkbox.click()
                            self.page.wait_for_timeout(500)
                            logger.info("✅ 已启用反向订单")
                        else:
                            logger.info("反向订单checkbox已勾选，跳过点击")

                        # 输入反向价格（无论checkbox是否已勾选，都需要填入新价格）
                        # ⚠️ 注意：页面有两个 input#limitTotal
                        #   - 第一个：成交额输入框
                        #   - 第二个：反向订单价格输入框（我们需要这个）
                        try:
                            # 直接查找页面上所有 limitTotal，取第二个（反向订单那个）
                            all_inputs = self.page.locator('input#limitTotal')
                            input_count = all_inputs.count()
                            logger.info(f"找到{input_count}个 limitTotal 输入框")

                            if input_count >= 2:
                                # 第二个才是反向订单价格输入框
                                reverse_price_input = all_inputs.nth(1)
                                logger.info("使用第2个 limitTotal（反向订单价格）")
                            elif input_count == 1:
                                # 只有一个，可能反向订单未展开
                                logger.warning("只找到1个 limitTotal，反向订单可能未展开")
                                reverse_price_input = all_inputs.first
                            else:
                                logger.warning("未找到任何 limitTotal 输入框")
                                reverse_price_input = None

                            if reverse_price_input and reverse_price_input.count() > 0:
                                reverse_price_input.wait_for(state='visible', timeout=3000)
                                reverse_price_input.click()
                                self.page.wait_for_timeout(200)
                                reverse_price_input.fill('')
                                self.page.wait_for_timeout(200)
                                reverse_price_input.type(str(reverse_price), delay=50)
                                self.page.wait_for_timeout(300)

                                # 验证输入的值
                                input_value = reverse_price_input.input_value()
                                logger.info(f"✅ 已填入反向卖出价格: {reverse_price}（实际值: {input_value}）")
                            else:
                                logger.warning("未找到反向价格输入框")
                        except Exception as input_error:
                            logger.warning(f"填入反向价格失败: {input_error}")
                            import traceback
                            logger.warning(traceback.format_exc())
                    else:
                        # 调试：列出所有checkbox
                        all_checkboxes = self.page.locator('div[role="checkbox"]')
                        checkbox_count = all_checkboxes.count()
                        logger.warning(f"未找到反向订单checkbox（页面共有{checkbox_count}个checkbox）")

                        # 列出所有checkbox的文本
                        if checkbox_count > 0:
                            logger.warning("页面现有的checkbox列表:")
                            for i in range(min(checkbox_count, 5)):  # 最多显示5个
                                try:
                                    text = all_checkboxes.nth(i).text_content()
                                    logger.warning(f"  checkbox[{i}]: '{text}'")
                                except Exception as ex:
                                    logger.warning(f"  checkbox[{i}]: 读取失败 - {ex}")

                        # 截图保存，方便调试
                        debug_dir = "debug_screenshots"
                        os.makedirs(debug_dir, exist_ok=True)
                        screenshot_path = f"{debug_dir}/reverse_checkbox_not_found_{self.username}_{int(time.time())}.png"
                        self.page.screenshot(path=screenshot_path)
                        logger.warning(f"📸 已保存调试截图: {screenshot_path}")
                        logger.warning(f"💡 页面URL: {self.page.url}")
                except Exception as e:
                    logger.warning(f"配置反向订单失败: {e}，继续主订单")
            else:
                # 当不启用反向订单时（或者是卖出订单），确保checkbox未勾选
                # 这样可以避免浏览器持久化状态导致的checkbox残留勾选
                if side == 'BUY':
                    try:
                        logger.info("检查反向订单checkbox状态（当前未启用反向订单）...")
                        import re

                        # 尝试查找checkbox
                        reverse_container = self.page.locator('div.flex.items-center').filter(
                            has_text=re.compile(r"反向订单|Reverse Order")
                        ).first

                        if reverse_container.count() > 0:
                            reverse_checkbox = reverse_container.locator('div[role="checkbox"]').first
                            if reverse_checkbox.count() > 0:
                                is_checked = reverse_checkbox.get_attribute('aria-checked')
                                if is_checked == 'true':
                                    logger.info("发现反向订单checkbox已勾选（可能是浏览器持久化状态），正在取消勾选...")
                                    reverse_checkbox.click()
                                    self.page.wait_for_timeout(500)
                                    logger.info("✅ 已取消勾选反向订单checkbox")
                                else:
                                    logger.info("反向订单checkbox未勾选，符合预期")
                            else:
                                logger.debug("未找到反向订单checkbox（可能该代币不支持反向订单）")
                        else:
                            logger.debug("未找到反向订单容器（可能该代币不支持反向订单）")
                    except Exception as e:
                        logger.debug(f"检查/取消反向订单checkbox时出错: {e}，继续主订单")

            # 6. 点击买入/卖出按钮
            if side == 'BUY':
                # 买入按钮选择器（支持中英文）
                buy_button_selectors = [
                    'button.bn-button__buy',  # Class选择器
                    'button.bn-button.bn-button__buy',  # 完整class
                    'button:has-text("买入")',
                    'button:has-text("Buy")',  # 首字母大写
                    'button:has-text("BUY")',  # 全大写（英文页面）
                    'button.trd-orderForm-confirm',  # 订单表单确认按钮class
                ]
                order_button = None
                for selector in buy_button_selectors:
                    try:
                        btn = self.page.locator(selector)
                        if btn.count() > 0:
                            # 检查按钮是否被禁用
                            is_disabled = btn.first.get_attribute('aria-disabled')
                            if is_disabled == 'true':
                                logger.warning(f"⚠️ 买入按钮被禁用: {selector}")
                                continue
                            order_button = btn
                            logger.info(f"✅ 找到买入按钮 (选择器: {selector})")
                            break
                    except:
                        continue
            else:  # SELL
                # 卖出按钮选择器（支持中英文）
                sell_button_selectors = [
                    'button.bn-button__sell',  # Class选择器
                    'button.bn-button.bn-button__sell',  # 完整class
                    'button:has-text("卖出")',
                    'button:has-text("Sell")',  # 首字母大写
                    'button:has-text("SELL")',  # 全大写（英文页面）
                    'button.trd-orderForm-confirm',  # 订单表单确认按钮class
                ]
                order_button = None
                for selector in sell_button_selectors:
                    try:
                        btn = self.page.locator(selector)
                        if btn.count() > 0:
                            # 检查按钮是否被禁用
                            is_disabled = btn.first.get_attribute('aria-disabled')
                            if is_disabled == 'true':
                                logger.warning(f"⚠️ 卖出按钮被禁用: {selector}")
                                continue
                            order_button = btn
                            logger.info(f"✅ 找到卖出按钮 (选择器: {selector})")
                            break
                    except:
                        continue

            if order_button:
                order_button.first.click()
                logger.info(f"✅ 已点击{side}按钮")
                self.page.wait_for_timeout(500)  # 从1500ms减少到500ms
            else:
                logger.error(f"❌ 找不到{side}按钮")
                screenshot_path = f"{debug_dir}/error_no_order_button_{self.username}_{int(time.time())}.png"
                self.page.screenshot(path=screenshot_path)
                logger.error(f"错误截图已保存: {screenshot_path}")
                return False

            # 5.4. 检查并处理"继续"按钮（滑点警告弹窗）
            continue_clicked = False
            try:
                continue_selectors = [
                    'button:has-text("继续")',
                    'button:has-text("Continue")',
                ]

                for selector in continue_selectors:
                    try:
                        btn = self.page.locator(selector)
                        if btn.count() > 0 and btn.first.is_visible():
                            logger.info("⚠️ 检测到滑点警告'继续'按钮，点击确认...")

                            # 🚨 清空之前的bizNo，准备捕获新的
                            self.last_biz_no = None

                            btn.first.click(timeout=2000)
                            logger.info("✅ 已点击'继续'按钮")
                            self.page.wait_for_timeout(1000)  # 等待订单提交和bizNo捕获
                            continue_clicked = True

                            # 🚨 点击"继续"后订单已提交，检查是否需要API验证
                            if self.last_biz_no:
                                logger.info(f"🎯 检测到需要2FA验证，使用API方式处理...")
                                biz_no_to_verify = self.last_biz_no
                                self.last_biz_no = None

                                # 增加2FA计数
                                if side == 'BUY':
                                    self.current_buy_2fa_count += 1
                                    logger.warning(f"⚠️ 买单2FA验证 (第{self.current_buy_2fa_count}次)")
                                else:
                                    self.current_sell_2fa_count += 1
                                    logger.warning(f"⚠️ 卖单2FA验证 (第{self.current_sell_2fa_count}次)")

                                if self.auto_verify_2fa_api(biz_no_to_verify):
                                    logger.info(f"✅ 2FA验证成功，正在关闭弹窗...")
                                    # 关闭可能的2FA弹窗
                                    try:
                                        close_selectors = [
                                            'svg.bn-mfa-navigator-close',
                                            'button[aria-label="Close"]',
                                            'div.bn-modal-close',
                                            'svg[class*="close"]',
                                        ]
                                        closed = False
                                        for selector in close_selectors:
                                            try:
                                                close_btn = self.page.locator(selector)
                                                if close_btn.count() > 0:
                                                    close_btn.first.click(timeout=1000)

                                                    # 🚨 验证弹窗是否真的关闭了
                                                    self.page.wait_for_timeout(500)
                                                    mfa_host = self.page.locator('div#mfa-shadow-host')
                                                    if mfa_host.count() > 0:
                                                        is_visible = mfa_host.first.is_visible()
                                                        if is_visible:
                                                            logger.warning("⚠️ 点击关闭按钮后弹窗仍然可见")
                                                        else:
                                                            logger.info(f"✅ 已关闭2FA弹窗（容器存在但已隐藏）")
                                                            closed = True
                                                    else:
                                                        logger.info(f"✅ 已关闭2FA弹窗（容器已删除）")
                                                        closed = True
                                                    break
                                            except:
                                                continue

                                        if not closed:
                                            logger.warning("⚠️ 未找到关闭按钮，弹窗可能已自动关闭")
                                    except Exception as e:
                                        logger.warning(f"⚠️ 关闭弹窗失败（可忽略）: {e}")

                                    # 🚨 关闭弹窗后等待余额重新加载（重要！）
                                    logger.info("⏳ 等待页面余额重新加载...")
                                    self.page.wait_for_timeout(1500)

                                    # 🚨 验证余额是否已加载
                                    try:
                                        balance_selectors = [
                                            'div:has-text("USDT")',
                                            'div[class*="balance"]',
                                        ]
                                        for selector in balance_selectors:
                                            try:
                                                elem = self.page.locator(selector)
                                                if elem.count() > 0:
                                                    logger.info("✅ 页面余额已重新加载")
                                                    break
                                            except:
                                                continue
                                    except:
                                        pass

                                    return True  # 订单已成功提交
                                else:
                                    # 🚨 区分真正的2FA错误和手机验证需求
                                    if not self.has_phone_verification_error:
                                        logger.error(f"❌ 2FA验证失败")
                                    # 如果是手机验证错误，auto_verify_2fa_api中已经记录过了
                                    return False
                            else:
                                logger.info("✅ 订单提交无需2FA验证")
                                return True

                            break
                    except:
                        continue
            except Exception as e:
                logger.debug(f"检查'继续'按钮时出错: {e}")

            # 如果点击了"继续"按钮，不再继续后面的确认按钮查找
            if continue_clicked:
                return True

            # 5.5. 等待可能出现的弹窗（已改用API验证，不需要点击处理）
            self.page.wait_for_timeout(400)

            # 5.5 检查并处理Alpha交易免责声明弹窗
            try:
                # 检测是否出现"Alpha交易免责声明"弹窗
                disclaimer_selectors = [
                    'text=Alpha交易免责声明',
                    'text=Alpha Transaction Disclaimer',
                    'text=Disclaimer for Alpha Trading',  # 🚨 修复：正确的英文标题
                    'div:has-text("Alpha交易免责声明")',
                    'div:has-text("Disclaimer for Alpha Trading")',
                ]

                disclaimer_found = False
                for selector in disclaimer_selectors:
                    try:
                        if self.page.locator(selector).count() > 0:
                            disclaimer_found = True
                            logger.info(f"⚠️ 检测到Alpha交易免责声明弹窗")
                            break
                    except:
                        continue

                if disclaimer_found:
                    # 点击"我接受Binance Alpha使用条款"checkbox（点击文字部分）
                    logger.info(f"🖱️ {self.username} 同意Alpha使用条款...")
                    terms_clicked = False
                    terms_selectors = [
                        'text=我接受Binance Alpha使用条款',
                        'text=I accept the Binance Alpha Terms of Use',
                        '.bn-checkbox >> text=我接受',
                        '.bn-checkbox:has-text("我接受Binance Alpha")',
                    ]
                    for selector in terms_selectors:
                        try:
                            self.page.click(selector, timeout=5000, force=True)
                            logger.info(f"✅ {self.username} Alpha使用条款勾选成功（选择器: {selector}）")
                            terms_clicked = True
                            break
                        except Exception as e:
                            logger.debug(f"尝试选择器失败 {selector}: {e}")
                            continue

                    if not terms_clicked:
                        logger.warning(f"⚠️ {self.username} Alpha使用条款勾选失败，尝试继续...")

                    # 等待一下让checkbox状态生效
                    self.page.wait_for_timeout(500)

                    # 点击弹窗中的"确认"按钮
                    logger.info(f"🖱️ {self.username} 点击免责声明确认按钮...")
                    disclaimer_confirm_clicked = False
                    disclaimer_confirm_selectors = [
                        'button:has-text("确认")',
                        'button:has-text("Confirm")',
                        'button.bn-button__primary:has-text("确认")',
                        'button.bn-button__primary:has-text("Confirm")',
                    ]
                    for selector in disclaimer_confirm_selectors:
                        try:
                            btn = self.page.locator(selector)
                            if btn.count() > 0:
                                # 使用force=True强制点击
                                btn.first.click(timeout=3000, force=True)
                                logger.info(f"✅ {self.username} 免责声明确认按钮点击成功")
                                disclaimer_confirm_clicked = True
                                break
                        except Exception as e:
                            logger.debug(f"尝试点击确认按钮失败 {selector}: {e}")
                            continue

                    if not disclaimer_confirm_clicked:
                        logger.warning(f"⚠️ {self.username} 免责声明确认按钮点击失败，尝试继续...")

                    # 等待弹窗关闭
                    self.page.wait_for_timeout(1000)
                    logger.info(f"✅ {self.username} Alpha交易免责声明已处理")
                else:
                    logger.info(f"💡 {self.username} 未检测到Alpha免责声明弹窗（可能已同意过）")

            except Exception as e:
                logger.warning(f"⚠️ 处理Alpha免责声明弹窗时出错（将继续尝试下单）: {e}")
                import traceback
                logger.debug(traceback.format_exc())

            # 6. 等待并点击确认按钮
            try:
                # 尝试多种确认按钮选择器（支持中英文）
                confirm_selectors = [
                    'button.trd-orderForm-confirm',  # 可能的class
                    'button:has-text("确认")',  # 中文
                    'button:has-text("Confirm")',  # 英文
                    'button:has-text("继续")',  # 中文"继续"
                    'button:has-text("Continue")',  # 英文"Continue"
                    'button.bn-button__primary:has-text("确认")',
                    'button.bn-button__primary:has-text("Confirm")',
                    'button.bn-button__primary:has-text("继续")',
                    'button.bn-button__primary:has-text("Continue")',
                ]

                confirm_button = None
                for selector in confirm_selectors:
                    try:
                        btn = self.page.locator(selector)
                        if btn.count() > 0:
                            btn.first.wait_for(state='visible', timeout=3000)
                            confirm_button = btn
                            break
                    except:
                        continue

                if confirm_button:
                    # 清空之前的bizNo
                    self.last_biz_no = None

                    confirm_button.first.click()
                    logger.info("✅ 已点击确认按钮")

                    # 🚨 等待网络请求完成（给监听器时间捕获bizNo）
                    self.page.wait_for_timeout(1000)  # 从2000ms减少到1000ms

                    # 🚨 检查是否需要2FA验证（通过API方式）
                    if self.last_biz_no:
                        logger.info(f"🎯 检测到需要2FA验证，使用API方式处理...")
                        biz_no_to_verify = self.last_biz_no  # 保存bizNo
                        self.last_biz_no = None  # 清空，避免重复处理

                        # 🚨 增加2FA计数（参考Alpha交易）
                        if side == 'BUY':
                            self.current_buy_2fa_count += 1
                            logger.warning(f"⚠️ 买单2FA验证 (第{self.current_buy_2fa_count}次)")
                        else:  # SELL
                            self.current_sell_2fa_count += 1
                            logger.warning(f"⚠️ 卖单2FA验证 (第{self.current_sell_2fa_count}次)")

                        if self.auto_verify_2fa_api(biz_no_to_verify):
                            logger.info(f"✅ 2FA验证成功，正在关闭弹窗...")

                            # 🚨 关闭2FA弹窗（API验证后弹窗不会自动关闭）
                            try:
                                close_selectors = [
                                    'svg.bn-mfa-navigator-close',  # 关闭按钮
                                    'button[aria-label="Close"]',
                                    'div.bn-modal-close',
                                    'svg[class*="close"]',
                                ]

                                closed = False
                                for selector in close_selectors:
                                    try:
                                        close_btn = self.page.locator(selector)
                                        if close_btn.count() > 0:
                                            close_btn.first.click(timeout=1000)

                                            # 🚨 验证弹窗是否真的关闭了
                                            self.page.wait_for_timeout(500)
                                            mfa_host = self.page.locator('div#mfa-shadow-host')
                                            if mfa_host.count() > 0:
                                                is_visible = mfa_host.first.is_visible()
                                                if is_visible:
                                                    logger.warning("⚠️ 点击关闭按钮后弹窗仍然可见")
                                                else:
                                                    logger.info(f"✅ 已关闭2FA弹窗（容器存在但已隐藏）")
                                                    closed = True
                                            else:
                                                logger.info(f"✅ 已关闭2FA弹窗（容器已删除）")
                                                closed = True
                                            break
                                    except:
                                        continue

                                if not closed:
                                    logger.warning("⚠️ 未找到关闭按钮，弹窗可能已自动关闭")
                            except Exception as e:
                                logger.warning(f"⚠️ 关闭弹窗失败（可忽略）: {e}")

                            # 🚨 关闭弹窗后等待余额重新加载（重要！）
                            logger.info("⏳ 等待页面余额重新加载...")
                            self.page.wait_for_timeout(1500)  # 从3000ms减少到1500ms

                            # 🚨 验证余额是否已加载（等待USDT或代币余额元素出现）
                            try:
                                balance_selectors = [
                                    'div:has-text("USDT")',
                                    'div[class*="balance"]',
                                ]
                                for selector in balance_selectors:
                                    try:
                                        elem = self.page.locator(selector)
                                        if elem.count() > 0:
                                            logger.info("✅ 页面余额已重新加载")
                                            break
                                    except:
                                        continue
                            except:
                                pass

                            # 重新查找确认按钮（页面可能已刷新）
                            try:
                                for selector in confirm_selectors:
                                    try:
                                        btn = self.page.locator(selector)
                                        if btn.count() > 0 and btn.first.is_visible(timeout=5000):
                                            btn.first.click()
                                            logger.info(f"✅ 已重新点击确认按钮（携带2FA token）: {selector}")
                                            self.page.wait_for_timeout(1500)  # 从3000ms减少到1500ms
                                            break
                                    except:
                                        continue
                            except Exception as e:
                                logger.warning(f"⚠️ 重新点击确认按钮失败: {e}")

                            # 🚨 验证成功，返回特殊状态码表示需要重新检查
                            return '2fa_verified'
                        else:
                            # 🚨 区分真正的2FA错误和手机验证需求
                            if not self.has_phone_verification_error:
                                logger.error(f"❌ 2FA验证失败，订单可能无法提交")
                            # 如果是手机验证错误，auto_verify_2fa_api中已经记录过了
                            return '2fa_failed'
                else:
                    raise Exception("未找到任何确认按钮")

            except Exception as e:
                logger.error(f"❌ 点击确认按钮失败: {e}")
                screenshot_path = f"{debug_dir}/error_confirm_button_{self.username}_{int(time.time())}.png"
                self.page.screenshot(path=screenshot_path)
                logger.error(f"错误截图已保存: {screenshot_path}")
                return False

            # 8. 等待订单提交完成
            # 🚨 2FA验证已通过API方式处理，这里只需等待订单提交
            self.page.wait_for_timeout(1500)  # 从3000ms减少到1500ms

            # 检测余额不足或其他错误提示
            # 🚨 2FA验证已通过API方式自动处理，不再需要DOM检测
            error_detected = False
            error_selectors = [
                'text=余额不足',
                'text=Insufficient balance',
                'text=订单失败',
                'text=Order failed',
                'text=下单失败',
                'div.bn-error',
                'div.error-message',
            ]

            for selector in error_selectors:
                try:
                    error_elem = self.page.locator(selector)
                    if error_elem.count() > 0:
                        error_text = error_elem.first.text_content()
                        error_detected = True
                        logger.error(f"❌ 检测到错误提示: {error_text}")
                        # 截图保存错误
                        screenshot_path = f"{debug_dir}/order_error_{self.username}_{int(time.time())}.png"
                        self.page.screenshot(path=screenshot_path)
                        logger.error(f"错误截图已保存: {screenshot_path}")

                        # 判断是否余额不足
                        if '余额不足' in error_text or 'Insufficient' in error_text:
                            return 'insufficient_balance'
                        else:
                            return False
                except:
                    continue

            # 检测成功提示（可选，不强制）
            success_detected = False
            success_selectors = [
                'text=Order placed successfully',
                'text=订单已提交',
                'text=Order submitted',
                'text=下单成功',
                'div:has-text("Success")',
                'div:has-text("成功")',
            ]
            for selector in success_selectors:
                try:
                    if self.page.locator(selector).count() > 0:
                        success_detected = True
                        logger.info(f"✅ 检测到成功提示: {selector}")
                        break
                except:
                    continue

            if not error_detected:
                if success_detected:
                    logger.info(f"✅ 下单操作完成，检测到成功提示")
                else:
                    logger.warning(f"⚠️ 下单操作完成，未检测到错误，但也未检测到成功提示（可能是正常的）")
                return True
            else:
                logger.error(f"❌ 下单操作失败: 检测到错误")
                return False

        except Exception as e:
            logger.error(f"下单异常: {e}")
            import traceback
            logger.error(traceback.format_exc())
            # 异常时截图
            try:
                screenshot_path = f"{debug_dir}/error_exception_{self.username}_{int(time.time())}.png"
                self.page.screenshot(path=screenshot_path)
                logger.error(f"异常截图已保存: {screenshot_path}")

                # 🚨 检测是否是Session过期/安全验证弹窗
                verification_selectors = [
                    'text=需要验证',
                    'text=执行安全验证',
                    'text=登录会话已超时',
                    'text=请完成安全验证',
                ]

                for selector in verification_selectors:
                    try:
                        elem = self.page.locator(selector)
                        if elem.count() > 0:
                            logger.error(f"❌ 检测到Session过期/安全验证弹窗")
                            # 记录为会话过期错误（需要重新登录）
                            if not self.has_session_expiration_error:
                                self._record_session_expiration(f"检测到Session过期/安全验证弹窗，需要重新登录")
                                self.has_session_expiration_error = True
                            break
                    except:
                        continue
            except:
                pass
            return False

    def _wait_for_order_filled(self, alpha_id, side, timeout=30):
        """
        等待订单成交（参考Alpha交易逻辑）

        通过检查挂单列表来判断订单是否成交：
        - 如果订单不在挂单列表 → 已成交
        - 如果订单还在挂单列表 → 还在等待
        """
        start_time = time.time()
        symbol_pair = f"{alpha_id}USDT"

        while time.time() - start_time < timeout:
            try:
                # 🚨 改为查询挂单列表（而不是历史订单）
                open_orders = self._get_open_orders(symbol_pair)

                # 检查是否还有该方向的挂单
                has_pending_order = False
                if open_orders:
                    for order in open_orders:
                        order_side = order.get('side', '')
                        if order_side == side:
                            has_pending_order = True
                            break

                if not has_pending_order:
                    # 🎉 订单不在挂单列表，说明已成交
                    logger.info(f"✅ {side}订单已成交（不在挂单列表）")

                    # 🚨 查询最近的订单历史获取成交详情
                    import time as time_module
                    current_time_ms = int(time_module.time() * 1000)
                    start_time_ms = current_time_ms - 10000  # 最近10秒内

                    try:
                        url = f"https://www.binance.com/bapi/defi/v1/private/alpha-trade/order/get-order-history-web?page=1&rows=10&orderStatus=FILLED&startTime={start_time_ms}&endTime={current_time_ms}&baseAsset={alpha_id}"
                        logger.info(f"🔍 查询最近10秒订单历史...")
                        logger.info(f"  URL: {url}")

                        response = self.session.get(url, timeout=5)
                        logger.info(f"  响应状态码: {response.status_code}")

                        if response.status_code == 200:
                            data = response.json()
                            logger.info(f"  API返回: success={data.get('success')}, total={data.get('total', 0)}")

                            if data.get('success'):
                                orders = data.get('data', [])
                                logger.info(f"📋 查询到{len(orders)}条已成交订单")

                                # 找到最近的匹配订单（按time倒序，第一个就是最新的）
                                for order in orders:
                                    order_side = order.get('side', '')
                                    order_status = order.get('status', '')
                                    order_time = order.get('time', 0)

                                    if order_side == side and order_status == 'FILLED':
                                        executed_qty = float(order.get('executedQty', 0))
                                        cum_quote = float(order.get('cumQuote', 0))
                                        avg_price = float(order.get('avgPrice', 0))
                                        logger.info(f"✅ 找到最新成交订单！")
                                        logger.info(f"  时间: {order_time}")
                                        logger.info(f"  数量: {executed_qty}")
                                        logger.info(f"  均价: {avg_price}")
                                        logger.info(f"  金额: {cum_quote} USDT")
                                        return {
                                            'qty': executed_qty,
                                            'quote_qty': cum_quote,
                                            'price': avg_price  # 添加均价字段
                                        }

                                logger.warning(f"⚠️ 没有找到匹配的{side} FILLED订单")
                    except Exception as e:
                        logger.warning(f"查询订单历史失败: {e}")

                    # 如果查不到，返回默认值
                    logger.info(f"💡 返回默认值，实际数量由余额查询确定")
                    return {'qty': 0, 'quote_qty': 0}

                # 订单还在挂单列表，继续等待
                time.sleep(0.5)

            except Exception as e:
                logger.error(f"查询订单状态异常: {e}")
                time.sleep(0.5)

        logger.warning(f"⏰ {side}订单等待超时（{timeout}秒），订单可能仍在挂单列表")
        return None

    def _calculate_buy_price(self, market_price, strategy, slippage_level):
        """计算买入价格"""
        slippage = self._parse_slippage(slippage_level)

        if "基于市价策略" in strategy:
            return market_price * (1 + slippage)
        elif "基于买入价策略" in strategy:
            return market_price * (1 + slippage)
        elif "上涨趋势快速策略" in strategy:
            return market_price * (1 - 0.0005)  # 市价-万5
        elif "趋势自适应策略" in strategy:
            return market_price * (1 - 0.0003)  # 市价-万3
        elif "快速刷单策略" in strategy:
            return market_price * (1 - 0.0002)  # 市价-万2
        elif "市价差价策略" in strategy:
            return market_price * 1.01  # 市价+1%（高买，确保成交，对齐Alpha）
        elif "市价同价买卖" in strategy:
            return market_price  # 市价
        elif "固定价格买卖" in strategy:
            return market_price * (1 + slippage)
        else:
            return market_price * (1 + slippage)

    def _calculate_sell_price(self, market_price, buy_price, strategy, slippage_level):
        """计算卖出价格"""
        slippage = self._parse_slippage(slippage_level)

        if "基于市价策略" in strategy:
            return market_price * (1 + slippage)  # 修复：卖出价应高于市价（对齐Alpha）
        elif "基于买入价策略" in strategy:
            return buy_price * (1 + slippage)
        elif "上涨趋势快速策略" in strategy:
            return buy_price * (1 + 0.0015)  # 买入价+万1.5
        elif "趋势自适应策略" in strategy:
            return buy_price * (1 + 0.0010)  # 买入价+万1
        elif "快速刷单策略" in strategy:
            return buy_price * (1 + 0.0005)  # 买入价+万0.5
        elif "市价差价策略" in strategy:
            return market_price * 0.997  # 市价-0.3%（低卖，刷量用，对齐Alpha）
        elif "市价同价买卖" in strategy:
            return market_price  # 市价
        elif "固定价格买卖" in strategy:
            return buy_price * (1 + slippage)
        else:
            return buy_price * (1 + slippage)

    def _parse_slippage(self, slippage_level):
        """解析滑点级别"""
        mapping = {
            "万一": 0.0001,
            "万二": 0.0002,
            "万三": 0.0003,
            "万四": 0.0004,
            "万五": 0.0005,
            "万十": 0.0010
        }
        return mapping.get(slippage_level, 0.0001)

    def _load_status(self):
        """从文件加载状态"""
        try:
            status_file = f"web_trading_status_{self.username}.json"
            if os.path.exists(status_file):
                with open(status_file, 'r', encoding='utf-8') as f:
                    status_data = json.load(f)
                    logger.info(f"📊 加载交易状态: current_volume={status_data.get('current_volume', 0):.2f}")
                    return status_data
        except Exception as e:
            logger.warning(f"加载状态失败: {e}")
        return None

    def _save_status(self, status_data):
        """保存状态到文件"""
        try:
            status_file = f"web_trading_status_{self.username}.json"
            with open(status_file, 'w', encoding='utf-8') as f:
                json.dump(status_data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"保存状态失败: {e}")

    def update_trading_progress(self, username: str, current_volume: float) -> dict:
        """更新交易进度"""
        try:
            status_file = f"web_trading_status_{username}.json"

            if not os.path.exists(status_file):
                return {"success": False, "error": "交易状态文件不存在"}

            # 读取当前状态
            with open(status_file, 'r', encoding='utf-8') as f:
                status_data = json.load(f)

            # 更新进度
            target_volume = status_data.get('target_volume', 200.0)
            progress = min((current_volume / target_volume) * 100, 100.0) if target_volume > 0 else 0.0

            status_data['current_volume'] = current_volume
            status_data['progress'] = progress
            status_data['last_update'] = datetime.now().isoformat()

            # 保存更新后的状态
            with open(status_file, 'w', encoding='utf-8') as f:
                json.dump(status_data, f, indent=2, ensure_ascii=False)

            logger.debug(f"用户 {username} 交易进度更新: {current_volume:.2f}/{target_volume:.2f} USDT ({progress:.1f}%)")

            return {
                "success": True,
                "current_volume": current_volume,
                "target_volume": target_volume,
                "progress": progress
            }
        except Exception as e:
            logger.error(f"更新交易进度失败: {e}")
            return {"success": False, "error": str(e)}

    def _check_stop_signal(self):
        """检查停止信号"""
        stop_file = f"stop_signal_{self.username}.flag"
        return os.path.exists(stop_file)

    def save_and_upload_trading_record(self, total_volume: float, cycle_count: int, target_volume: float):
        """保存交易记录并上传到Web服务器

        Args:
            total_volume: 总交易量
            cycle_count: 完成周期数
            target_volume: 目标交易量
        """
        import requests
        from datetime import timedelta

        try:
            # 获取当前时间
            now = datetime.now()
            time_str = now.strftime('%H-%M-%S')

            # 计算交易日期（交易日定义：从早上8点到次日早上8点）
            # 如果当前时间在0:00-7:59之间，交易日是昨天
            # 如果当前时间在8:00-23:59之间，交易日是今天
            current_hour = now.hour
            if current_hour < 8:
                trading_date = (now - timedelta(days=1)).strftime('%Y-%m-%d')
            else:
                trading_date = now.strftime('%Y-%m-%d')

            logger.info(f"📅 交易日: {trading_date} (当前时间: {now.strftime('%Y-%m-%d %H:%M:%S')})")

            # 计算完成度
            completion = (total_volume / target_volume * 100) if target_volume > 0 else 0

            # 构建用户记录
            user_record = {
                'username': self.username,
                'target': target_volume,
                'current': total_volume,
                'completion': completion,
                'status': '已完成' if completion >= 100 else '未完成',
                'cycle_count': cycle_count
            }

            # 构建上传数据
            upload_data = {
                'record_time': now.strftime('%Y-%m-%d %H:%M:%S'),
                'completion_type': '自然完成' if completion >= 100 else '手动停止',
                'trading_mode': 'web_trading',  # 标记为Web交易
                'total_users': 1,
                'completed_users': 1 if completion >= 100 else 0,
                'total_volume': total_volume,
                'average_volume': total_volume,
                'users': [user_record]
            }

            logger.info(f"📊 交易记录数据:")
            logger.info(f"   - 用户名: {self.username}")
            logger.info(f"   - 目标交易量: {target_volume:.2f} USDT")
            logger.info(f"   - 实际交易量: {total_volume:.2f} USDT")
            logger.info(f"   - 完成度: {completion:.1f}%")
            logger.info(f"   - 完成周期: {cycle_count}")

            # 上传到Web服务器
            try:
                # Web服务运行在本地5003端口
                upload_url = "http://127.0.0.1:5003/api/upload_trading_record"

                logger.info(f"📤 开始上传交易记录到Web服务器...")

                response = requests.post(
                    upload_url,
                    json=upload_data,
                    timeout=30
                )

                if response.status_code == 200:
                    result = response.json()
                    if result.get('success'):
                        logger.info(f"✅ 交易记录上传成功")
                        logger.info(f"   - 日期: {result.get('date')}")
                        logger.info(f"   - 用户数: {result.get('users_count')}")
                    else:
                        logger.error(f"❌ 上传失败: {result.get('error')}")
                else:
                    logger.error(f"❌ 上传失败: HTTP {response.status_code}")

            except requests.exceptions.ConnectionError:
                logger.warning("⚠️ 无法连接到QR服务器，跳过上传")
            except requests.exceptions.Timeout:
                logger.error("❌ 上传超时")
            except Exception as e:
                logger.error(f"❌ 上传失败: {e}")

        except Exception as e:
            logger.error(f"保存交易记录失败: {e}")
            import traceback
            traceback.print_exc()

    def _get_open_orders(self, symbol_pair: str) -> list:
        """获取当前挂单列表（使用API查询）"""
        url = "https://www.binance.com/bapi/defi/v1/private/alpha-trade/order/get-open-order"
        try:
            response = self.session.get(url, timeout=5)
            if response.status_code == 200:
                result = response.json()
                if result.get('success'):
                    all_orders = result.get('data', [])
                    # 过滤出指定交易对的挂单
                    orders = [order for order in all_orders if order.get('symbol') == symbol_pair]
                    logger.info(f"查询到{len(orders)}个{symbol_pair}挂单")
                    return orders
            return []
        except Exception as e:
            logger.error(f"查询挂单异常: {e}")
            return []

    def _get_user_info(self) -> dict:
        """获取用户个人信息"""
        url = "https://www.binance.com/bapi/accounts/v1/private/account/get-user-base-info"
        try:
            # 添加必要的headers
            headers = {
                "accept": "*/*",
                "clienttype": "web",
                "content-type": "application/json",
                "lang": "zh-CN",
            }

            # 尝试从cookies中获取csrftoken
            csrf = self.session.cookies.get('csrftoken', domain='.binance.com')
            if csrf:
                headers['csrftoken'] = csrf
                logger.debug(f"添加csrftoken: {csrf[:10]}...")

            response = self.session.get(url, headers=headers, timeout=5)
            logger.info(f"获取用户信息 HTTP状态码: {response.status_code}")

            if response.status_code == 200:
                result = response.json()
                logger.debug(f"用户信息响应: {result}")
                if result.get('code') == '000000' and result.get('success'):
                    data = result.get('data', {})
                    return data
                else:
                    logger.error(f"获取用户信息失败: code={result.get('code')}, message={result.get('message', 'Unknown')}")
            else:
                logger.error(f"获取用户信息HTTP错误: {response.status_code}")
                try:
                    logger.error(f"响应内容: {response.text[:500]}")
                except:
                    pass
            return None
        except Exception as e:
            logger.error(f"获取用户信息异常: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return None

    def _get_usdt_balance(self) -> float:
        """获取USDT余额（所有账户总和）- 使用和Alpha交易相同的API和逻辑"""
        url = "https://www.binance.com/bapi/asset/v2/private/asset-service/wallet/balance"
        params = {
            'quoteAsset': 'USDT',
            'needBalanceDetail': 'true',
            'needEuFuture': 'true'
        }

        try:
            response = self.session.get(url, params=params, timeout=10)

            if response.status_code == 200:
                result = response.json()
                if result.get('success'):
                    data = result.get('data', [])
                    usdt_balances = {}

                    for account in data:
                        account_type = account.get('accountType', '')
                        balance = float(account.get('balance', '0'))

                        if balance > 0:
                            usdt_balances[account_type] = balance

                    # 返回所有账户余额总和（和Alpha交易一致）
                    total_balance = sum(usdt_balances.values())
                    logger.debug(f"USDT余额: 总计={total_balance:.2f} (账户明细: {usdt_balances})")
                    return total_balance

            logger.warning(f"获取USDT余额失败: HTTP {response.status_code}")
            return 0.0
        except Exception as e:
            logger.error(f"获取USDT余额异常: {e}")
            return 0.0

    def _get_card_usdt_balance(self) -> float:
        """获取CARD（资金账户）USDT余额 - Web交易用的是资金账户"""
        url = "https://www.binance.com/bapi/asset/v2/private/asset-service/wallet/balance"
        params = {
            'quoteAsset': 'USDT',
            'needBalanceDetail': 'true',
            'needEuFuture': 'true'
        }

        try:
            response = self.session.get(url, params=params, timeout=10)

            if response.status_code == 200:
                result = response.json()
                if result.get('success'):
                    data = result.get('data', [])

                    for account in data:
                        account_type = account.get('accountType', '')
                        if account_type == 'CARD':  # 只取资金账户
                            balance = float(account.get('balance', '0'))
                            logger.info(f"USDT余额(CARD资金账户): {balance:.2f}")
                            return balance

                    logger.warning("未找到CARD账户")
                    return 0.0

            logger.warning(f"获取CARD USDT余额失败: HTTP {response.status_code}")
            return 0.0
        except Exception as e:
            logger.error(f"获取CARD USDT余额异常: {e}")
            return 0.0

    def _get_usdt_available_balance_from_dom(self) -> float:
        """从买入界面DOM读取USDT可用余额

        DOM结构：
        <div class="text-SecondaryText md:text-TertiaryText t-caption1">可用</div>
        ...
        <div class="text-PrimaryText text-[12px] leading-[18px] font-[500]">850.76939762 USDT</div>
        """
        try:
            logger.info(f"🔍 尝试从DOM读取USDT可用余额...")

            import re

            # 方法1: 精确定位 - 查找"可用"标签附近的余额显示
            try:
                available_label = self.page.locator('div:has-text("可用")').first
                if available_label.count() > 0:
                    parent = available_label.locator('xpath=ancestor::div[contains(@class, "bn-flex")]').first
                    if parent.count() > 0:
                        balance_div = parent.locator('div.text-PrimaryText:has-text("USDT")').first
                        if balance_div.count() > 0:
                            text = balance_div.text_content().strip()
                            match = re.search(r'([\d.]+)\s*USDT', text)
                            if match:
                                balance = float(match.group(1))
                                logger.info(f"✅ 从DOM精确读取USDT可用余额: {balance:.2f}")
                                return balance
            except Exception as e:
                logger.debug(f"方法1失败: {e}")

            # 方法2: 查找所有符合class的余额div
            try:
                balance_divs = self.page.locator('div.text-PrimaryText').all()
                for div in balance_divs:
                    text = div.text_content().strip()
                    if 'USDT' in text:
                        match = re.search(r'([\d.]+)\s*USDT', text)
                        if match:
                            balance = float(match.group(1))
                            logger.info(f"✅ 从DOM读取USDT可用余额: {balance:.2f}")
                            return balance
            except Exception as e:
                logger.debug(f"方法2失败: {e}")

            # 方法3: 使用CARD资金账户API查询
            logger.info(f"ℹ️ DOM读取失败，使用CARD账户API查询")
            return self._get_card_usdt_balance()

        except Exception as e:
            logger.error(f"从DOM读取USDT可用余额异常: {e}")
            return self._get_card_usdt_balance()

    def _get_alpha_token_balance(self, symbol: str) -> float:
        """获取Alpha钱包代币余额（使用API查询）- 返回总余额"""
        url = "https://www.binance.com/bapi/defi/v1/private/wallet-direct/cloud-wallet/alpha"
        try:
            response = self.session.get(url, timeout=5)
            if response.status_code == 200:
                result = response.json()
                if result.get('success'):
                    data = result.get('data', {})
                    token_list = data.get('list', [])
                    for token in token_list:
                        if token.get('symbol', '').upper() == symbol.upper():
                            amount_str = token.get('amount', '0')
                            if amount_str == '' or amount_str is None:
                                amount_str = '0'
                            balance = float(amount_str)
                            logger.info(f"{symbol}余额(API总余额): {balance}")
                            return balance
            return 0.0
        except Exception as e:
            logger.error(f"查询{symbol}余额异常: {e}")
            return 0.0

    def _get_alpha_available_balance_from_dom(self, symbol: str) -> float:
        """从卖出界面DOM读取可用余额（扣除锁定在挂单中的部分）

        DOM结构：
        <div class="text-SecondaryText md:text-TertiaryText t-caption1">可用</div>
        ...
        <div class="text-PrimaryText text-[12px] leading-[18px] font-[500]">25.68089 MERL</div>

        注意：在调用此方法前，建议先取消该代币的所有挂单，这样API查询的总余额就等于可用余额
        """
        try:
            logger.info(f"🔍 尝试从DOM读取{symbol}可用余额...")

            import re

            # 方法1: 精确定位 - 查找"可用"标签附近的余额显示
            try:
                # 查找包含"可用"文本的元素
                available_label = self.page.locator('div:has-text("可用")').first
                if available_label.count() > 0:
                    # 在同一父容器中查找余额显示
                    # 向上找到父容器，再查找余额div
                    parent = available_label.locator('xpath=ancestor::div[contains(@class, "bn-flex")]').first
                    if parent.count() > 0:
                        # 在父容器中查找显示余额的div
                        balance_div = parent.locator(f'div.text-PrimaryText:has-text("{symbol}")').first
                        if balance_div.count() > 0:
                            text = balance_div.text_content().strip()
                            # 提取数字：25.68089 MERL -> 25.68089
                            match = re.search(r'([\d.]+)\s*' + re.escape(symbol), text)
                            if match:
                                balance = float(match.group(1))
                                logger.info(f"✅ 从DOM精确读取{symbol}可用余额: {balance}")
                                return balance
            except Exception as e:
                logger.debug(f"方法1失败: {e}")

            # 方法2: 查找所有符合class的余额div
            try:
                balance_divs = self.page.locator('div.text-PrimaryText').all()
                for div in balance_divs:
                    text = div.text_content().strip()
                    if symbol in text:
                        # 提取数字
                        match = re.search(r'([\d.]+)\s*' + re.escape(symbol), text)
                        if match:
                            balance = float(match.group(1))
                            logger.info(f"✅ 从DOM读取{symbol}可用余额: {balance}")
                            return balance
            except Exception as e:
                logger.debug(f"方法2失败: {e}")

            # 方法3: 使用API查询（如果已经取消了挂单，API余额应该等于可用余额）
            logger.info(f"ℹ️ DOM读取失败，使用API查询（如已取消挂单则应准确）")
            return self._get_alpha_token_balance(symbol)

        except Exception as e:
            logger.error(f"从DOM读取{symbol}可用余额异常: {e}")
            # 降级到API查询
            return self._get_alpha_token_balance(symbol)

    def _cancel_orders_by_symbol_dom(self, symbol: str) -> int:
        """
        使用DOM只取消指定代币的挂单

        Args:
            symbol: 代币符号（如 "MERL"）

        Returns:
            取消的挂单数量
        """
        try:
            logger.info(f"尝试取消{symbol}的挂单...")
            cancelled_count = 0

            # 查找所有包含该代币符号的订单行
            # 根据你提供的HTML: <tr class="bn-web-table-row" data-row-key="...">
            #   <td>时间</td>
            #   <td><div>MERL</div></td>  <- 代币名称
            #   <td>Limit</td>
            #   <td>Buy/Sell</td>
            #   ...
            #   <td><svg class="cursor-pointer">...</svg></td>  <- 删除按钮

            # 方法：找到包含代币名称的行，然后点击该行最后一列的删除图标
            try:
                # 查找所有订单行
                rows = self.page.locator('tr.bn-web-table-row[data-row-key]')
                row_count = rows.count()

                if row_count == 0:
                    logger.info(f"未找到任何订单行")
                    return 0

                logger.info(f"找到{row_count}个订单行，正在筛选{symbol}的订单...")

                # 遍历每一行，检查是否包含目标代币
                for i in range(row_count - 1, -1, -1):  # 从后往前，避免索引变化
                    try:
                        row = rows.nth(i)
                        row_text = row.text_content()

                        # 检查该行是否包含目标代币符号
                        if symbol in row_text:
                            logger.info(f"找到{symbol}订单行: {row_text[:100]}...")

                            # 在该行中查找删除图标
                            delete_icon = row.locator('svg.bn-svg.cursor-pointer, svg.cursor-pointer').last

                            if delete_icon.count() > 0 and delete_icon.is_visible():
                                delete_icon.click()
                                self.page.wait_for_timeout(500)  # 等待可能的对话框出现

                                # 检测并处理OTO订单确认对话框
                                try:
                                    dialog = self.page.locator('div[role="dialog"][aria-modal="true"]')
                                    if dialog.count() > 0 and dialog.first.is_visible():
                                        logger.info(f"检测到OTO订单确认对话框，正在点击确认...")
                                        # 查找确认按钮（支持中英文）
                                        confirm_btn = dialog.locator('button.bn-button__primary').first
                                        if confirm_btn.count() > 0 and confirm_btn.is_visible():
                                            confirm_btn.click()
                                            logger.info("✅ 已点击OTO确认按钮")
                                            self.page.wait_for_timeout(500)
                                except Exception as dialog_error:
                                    logger.debug(f"检查确认对话框时出错（可能不需要确认）: {dialog_error}")

                                cancelled_count += 1
                                logger.info(f"✅ 已取消{symbol}挂单 ({cancelled_count})")
                                self.page.wait_for_timeout(300)  # 等待取消完成
                            else:
                                logger.warning(f"未找到该行的删除图标")
                    except Exception as e:
                        logger.warning(f"处理订单行{i}失败: {e}")
                        continue

                if cancelled_count > 0:
                    logger.info(f"✅ 成功取消{cancelled_count}个{symbol}挂单")
                else:
                    logger.info(f"未找到{symbol}的挂单")

                return cancelled_count

            except Exception as e:
                logger.error(f"查找订单行失败: {e}")
                return 0

        except Exception as e:
            logger.error(f"取消{symbol}挂单失败: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return 0

    def _cancel_all_orders_dom(self) -> bool:
        """使用DOM点击"全部取消"按钮取消所有挂单"""
        try:
            logger.info("尝试点击'全部取消'按钮...")

            # 查找"全部取消"按钮（支持中英文）
            cancel_all_selectors = [
                'div.text-TextLink.cursor-pointer:has-text("全部取消")',
                'div.text-TextLink.cursor-pointer:has-text("Cancel All")',
                'th.bn-web-table-cell div.text-TextLink.cursor-pointer:has-text("全部取消")',
                'th.bn-web-table-cell div.text-TextLink.cursor-pointer:has-text("Cancel All")',
            ]

            cancel_all_btn = None
            for selector in cancel_all_selectors:
                try:
                    btn = self.page.locator(selector)
                    if btn.count() > 0:
                        cancel_all_btn = btn.first
                        logger.info(f"找到'全部取消'按钮: {selector}")
                        break
                except:
                    continue

            if cancel_all_btn:
                cancel_all_btn.click()
                logger.info("✅ 已点击'全部取消'按钮")
                self.page.wait_for_timeout(1000)

                # 处理确认弹窗（"Are you sure you want to cancel all?"）
                try:
                    confirm_selectors = [
                        'button.bn-button.bn-button__primary:has-text("Confirm")',
                        'button.bn-button.bn-button__primary:has-text("确认")',
                        'div.bn-modal-confirm-actions button.bn-button__primary',
                    ]

                    for selector in confirm_selectors:
                        try:
                            confirm_btn = self.page.locator(selector)
                            if confirm_btn.count() > 0 and confirm_btn.first.is_visible():
                                confirm_btn.first.click()
                                logger.info("✅ 已点击确认按钮")
                                self.page.wait_for_timeout(1000)
                                return True
                        except:
                            continue

                    # 如果没有弹窗，也视为成功
                    logger.info("未发现确认弹窗，可能已直接取消")
                    return True

                except Exception as e:
                    logger.warning(f"处理确认弹窗失败: {e}")
                    return True  # 即使弹窗处理失败，也视为取消操作已触发

            else:
                logger.info("未找到'全部取消'按钮（可能没有挂单）")
                return False

        except Exception as e:
            logger.error(f"取消所有挂单失败: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return False

    def _cancel_orders_one_by_one_dom(self) -> int:
        """使用DOM逐个点击删除图标取消挂单"""
        try:
            logger.info("尝试逐个取消挂单...")
            cancelled_count = 0

            # 查找所有删除图标（垃圾桶图标）- 更精确的选择器
            delete_icon_selectors = [
                'td.bn-web-table-cell svg.bn-svg.cursor-pointer',  # 最精确
                'tr.bn-web-table-row td:last-child svg.cursor-pointer',  # 最后一列的SVG
                'svg.bn-svg.text-IconNormal.cursor-pointer[viewBox="0 0 24 24"]',  # 带text-IconNormal
            ]

            for selector in delete_icon_selectors:
                try:
                    delete_icons = self.page.locator(selector)
                    count = delete_icons.count()

                    if count > 0:
                        logger.info(f"找到{count}个删除图标 (选择器: {selector[:50]}...)")

                        # 逐个点击删除（从后往前，避免索引变化）
                        for i in range(count - 1, -1, -1):
                            try:
                                icon = delete_icons.nth(i)
                                if icon.is_visible():
                                    icon.click()
                                    cancelled_count += 1
                                    logger.info(f"✅ 已取消第{count - i}/{count}个挂单")
                                    self.page.wait_for_timeout(800)  # 等待取消完成
                                else:
                                    logger.warning(f"删除图标{i}不可见，跳过")
                            except Exception as e:
                                logger.warning(f"点击删除图标{i}失败: {e}")

                        break
                except Exception as e:
                    logger.warning(f"选择器 {selector[:50]} 失败: {e}")
                    continue

            if cancelled_count > 0:
                logger.info(f"✅ 通过DOM逐个取消了{cancelled_count}个挂单")
            else:
                logger.info("未找到可取消的挂单")

            return cancelled_count

        except Exception as e:
            logger.error(f"逐个取消挂单失败: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return 0

    def _fallback_sell(self, alpha_id: str, symbol: str, quantity: float, buy_price: float):
        """
        补救卖出流程：反向订单卖出失败后的普通卖出

        Args:
            alpha_id: Alpha代币ID（如 ALPHA_195）
            symbol: 代币符号（如 MERL）
            quantity: 卖出数量
            buy_price: 买入价格（用于计算价格参考）

        Returns:
            成交信息字典 或 None
        """
        try:
            logger.info(f"🔄 开始补救卖出流程: {symbol}, 数量={quantity}")

            # 1. 切换到卖出标签
            logger.info("1️⃣ 切换到卖出标签...")
            sell_tab_selectors = [
                'button:has-text("卖出")',
                'button:has-text("Sell")',
                'div[role="tab"]:has-text("卖出")',
                'div[role="tab"]:has-text("Sell")',
            ]

            sell_tab_clicked = False
            for selector in sell_tab_selectors:
                try:
                    sell_tab = self.page.locator(selector).first
                    if sell_tab.count() > 0 and sell_tab.is_visible():
                        sell_tab.click()
                        self.page.wait_for_timeout(500)
                        logger.info("✅ 已切换到卖出标签")
                        sell_tab_clicked = True
                        break
                except:
                    continue

            if not sell_tab_clicked:
                logger.error("❌ 无法切换到卖出标签")
                return None

            # 2. 取消勾选反向订单checkbox（如果已勾选）
            logger.info("2️⃣ 取消勾选反向订单checkbox...")
            try:
                import re
                reverse_checkbox = self.page.locator('div[role="checkbox"]').filter(
                    has_text=re.compile(r"反向订单|Reverse Order")
                ).first

                if reverse_checkbox.count() > 0:
                    is_checked = reverse_checkbox.get_attribute('aria-checked')
                    if is_checked == 'true':
                        reverse_checkbox.click()
                        self.page.wait_for_timeout(500)
                        logger.info("✅ 已取消勾选反向订单")
                    else:
                        logger.info("反向订单checkbox未勾选，跳过")
                else:
                    logger.info("未找到反向订单checkbox，跳过")
            except Exception as e:
                logger.warning(f"取消反向订单checkbox失败: {e}，继续卖出")

            # 3. 获取当前市价并计算卖出价格
            logger.info("3️⃣ 计算卖出价格...")
            current_price = self._get_current_price_from_page()
            if current_price and current_price > 0:
                # 降低1%快速成交
                sell_price = current_price * 0.99
                logger.info(f"当前市价={current_price:.8f}, 卖出价={sell_price:.8f}（-1%）")
            else:
                # 如果无法获取市价，使用买入价-1%
                sell_price = buy_price * 0.99
                logger.warning(f"无法获取当前市价，使用买入价-1%: {sell_price:.8f}")

            # 4. 填入卖出价格
            logger.info("4️⃣ 填入卖出价格...")
            price_input_selectors = [
                'input[placeholder*="价格"], input[placeholder*="Price"]',
                'input#limitPrice',
                'div.bn-textField input[type="text"]',
            ]

            price_filled = False
            for selector in price_input_selectors:
                try:
                    price_input = self.page.locator(selector).first
                    if price_input.count() > 0 and price_input.is_visible():
                        price_input.click()
                        self.page.wait_for_timeout(200)
                        price_input.fill('')
                        self.page.wait_for_timeout(200)
                        price_input.type(str(sell_price), delay=50)
                        self.page.wait_for_timeout(300)
                        logger.info(f"✅ 已填入卖出价格: {sell_price}")
                        price_filled = True
                        break
                except:
                    continue

            if not price_filled:
                logger.error("❌ 无法填入卖出价格")
                return None

            # 5. 填入卖出数量
            logger.info("5️⃣ 填入卖出数量...")
            quantity_input_selectors = [
                'input[placeholder*="数量"], input[placeholder*="Quantity"]',
                'input#limitQuantity',
            ]

            quantity_filled = False
            for selector in quantity_input_selectors:
                try:
                    quantity_input = self.page.locator(selector).first
                    if quantity_input.count() > 0 and quantity_input.is_visible():
                        quantity_input.click()
                        self.page.wait_for_timeout(200)
                        quantity_input.fill('')
                        self.page.wait_for_timeout(200)
                        quantity_input.type(str(quantity), delay=50)
                        self.page.wait_for_timeout(300)
                        logger.info(f"✅ 已填入卖出数量: {quantity}")
                        quantity_filled = True
                        break
                except:
                    continue

            if not quantity_filled:
                logger.error("❌ 无法填入卖出数量")
                return None

            # 6. 点击卖出按钮
            logger.info("6️⃣ 点击卖出按钮...")
            sell_button_selectors = [
                'button.bn-button__sell',
                'button:has-text("卖出")',
                'button:has-text("Sell")',
            ]

            sell_clicked = False
            for selector in sell_button_selectors:
                try:
                    sell_btn = self.page.locator(selector).first
                    if sell_btn.count() > 0 and sell_btn.is_visible():
                        is_disabled = sell_btn.get_attribute('aria-disabled')
                        if is_disabled == 'true':
                            logger.warning(f"卖出按钮被禁用: {selector}")
                            continue

                        sell_btn.click()
                        self.page.wait_for_timeout(1000)
                        logger.info("✅ 已点击卖出按钮")
                        sell_clicked = True
                        break
                except:
                    continue

            if not sell_clicked:
                logger.error("❌ 无法点击卖出按钮")
                return None

            # 7. 等待卖出成交
            logger.info("7️⃣ 等待卖出成交...")
            sell_result = self._wait_for_order_filled(alpha_id, 'SELL', timeout=2)

            if sell_result:
                logger.info(f"✅ 补救卖出成功: {sell_result}")
                return sell_result
            else:
                logger.warning("⚠️ 补救卖出超时未成交")
                return None

        except Exception as e:
            logger.error(f"❌ 补救卖出流程失败: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return None

    def stop_trading(self, username):
        """停止交易"""
        try:
            self.running = False

            # 创建停止信号文件
            stop_file = f"stop_signal_{username}.flag"
            with open(stop_file, 'w') as f:
                f.write(datetime.now().strftime('%Y-%m-%d %H:%M:%S'))

            logger.info(f"停止信号已发送: {username}")
            return {'success': True, 'message': '停止信号已发送'}

        except Exception as e:
            logger.error(f"停止交易失败: {e}")
            return {'success': False, 'error': str(e)}

    def _record_2fa_required(self, error_msg: str):
        """记录需要2FA认证的用户到文件"""
        try:
            # 如果已经记录了手机验证错误，就不记录2FA错误了
            if self.has_phone_verification_error:
                logger.info(f"💡 已记录手机验证错误，跳过2FA错误记录")
                return

            from auth_record_manager import get_auth_record_manager

            # 获取认证记录管理器
            auth_manager = get_auth_record_manager()

            # 开始批次（如果尚未开始）
            if not auth_manager.batch_start_time:
                auth_manager.start_batch()

            # 添加用户到批次
            auth_manager.add_user(
                username=self.username,
                error_msg=error_msg,
                biz_no=None,
                server_ip=None
            )

            # 立即保存（Web交易模式）
            filepath = auth_manager.save_batch_record()
            if filepath:
                logger.info(f"📝 已记录2FA认证需求到: {filepath}")

                # 清空批次，为下次记录做准备
                auth_manager.clear_batch()

        except Exception as e:
            logger.error(f"记录2FA认证需求失败: {e}")

    def _record_balance_insufficient(self, fail_count: int):
        """记录余额不足的用户到文件"""
        try:
            # 🚨 错误优先级：会话过期 > 手机验证 > 2FA > 余额不足
            if self.has_session_expiration_error:
                logger.info(f"💡 已记录会话过期错误，跳过余额不足记录")
                return
            if self.has_phone_verification_error:
                logger.info(f"💡 已记录手机验证错误，跳过余额不足记录")
                return
            if self.has_2fa_error:
                logger.info(f"💡 已记录2FA错误，跳过余额不足记录")
                return

            from pathlib import Path

            # 创建记录目录
            record_date = datetime.now().strftime("%Y-%m-%d")
            record_dir = Path(f"认证记录/{record_date}")
            record_dir.mkdir(parents=True, exist_ok=True)

            # 生成文件名
            timestamp = datetime.now().strftime("%H-%M-%S")
            txt_file = record_dir / f"余额不足_{timestamp}.txt"
            json_file = record_dir / f"余额不足_{timestamp}.json"

            # 准备记录数据
            record_data = {
                "username": self.username,
                "error_type": "余额不足",
                "fail_count": fail_count,
                "error_msg": f"Web交易下单连续失败{fail_count}次，可能余额不足或账户异常",
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "server_ip": None
            }

            # 保存JSON格式
            import json
            with open(json_file, 'w', encoding='utf-8') as f:
                json.dump([record_data], f, ensure_ascii=False, indent=2)

            # 保存TXT格式
            with open(txt_file, 'w', encoding='utf-8') as f:
                f.write(f"用户名: {self.username}\n")
                f.write(f"错误类型: 余额不足\n")
                f.write(f"失败次数: {fail_count}\n")
                f.write(f"时间: {record_data['timestamp']}\n")

            logger.info(f"📝 已记录余额不足错误到: {txt_file} 和 {json_file}")

        except Exception as e:
            logger.error(f"记录余额不足错误失败: {e}")

    def _record_phone_verification(self, error_msg: str):
        """记录需要手机验证的用户到文件"""
        try:
            from auth_record_manager import get_auth_record_manager

            # 获取认证记录管理器
            auth_manager = get_auth_record_manager()

            # 开始批次（如果尚未开始）
            if not auth_manager.batch_start_time:
                auth_manager.start_batch()

            # 添加用户到手机验证批次
            auth_manager.add_phone_verification_user(
                username=self.username,
                server_ip=None,  # Web交易模式下没有server_ip
                error_msg=error_msg
            )

            # 立即保存（Web交易模式）
            filepath = auth_manager.save_phone_verification_record()
            if filepath:
                logger.info(f"📝 已记录手机验证需求到: {filepath}")

                # 清空批次，为下次记录做准备
                auth_manager.clear_batch()

        except Exception as e:
            logger.error(f"记录手机验证需求失败: {e}")

    def _record_session_expiration(self, error_msg: str):
        """记录会话过期的用户到文件"""
        try:
            from auth_record_manager import get_auth_record_manager

            # 获取认证记录管理器
            auth_manager = get_auth_record_manager()

            # 开始批次（如果尚未开始）
            if not auth_manager.batch_start_time:
                auth_manager.start_batch()

            # 添加用户到会话过期批次
            auth_manager.add_session_expiration_user(
                username=self.username,
                server_ip=None,  # Web交易模式下没有server_ip
                error_msg=error_msg
            )

            # 立即保存（Web交易模式）
            filepath = auth_manager.save_session_expiration_record()
            if filepath:
                logger.info(f"📝 已记录会话过期到: {filepath}")

                # 清空批次，为下次记录做准备
                auth_manager.clear_batch()

        except Exception as e:
            logger.error(f"记录会话过期失败: {e}")

    def query_status(self, username):
        """查询交易状态"""
        try:
            status_file = f"web_trading_status_{username}.json"
            if os.path.exists(status_file):
                with open(status_file, 'r', encoding='utf-8') as f:
                    status = json.load(f)
                return {'success': True, 'status': status}
            else:
                return {'success': False, 'error': '未找到状态文件'}
        except Exception as e:
            logger.error(f"查询状态失败: {e}")
            return {'success': False, 'error': str(e)}

    def _dynamic_sell_web(self, symbol: str, contract_address: str, quantity: float, alpha_id: str) -> bool:
        """
        Web版动态降价卖出策略（参考Alpha交易逻辑）

        Args:
            symbol: 代币符号
            contract_address: 合约地址
            quantity: 卖出数量
            alpha_id: Alpha ID

        Returns:
            是否成功卖出
        """
        try:
            logger.info(f"🎯 开始动态降价卖出 {quantity:.6f} {symbol}")

            # 🚨 动态降价前也需要确保页面余额已刷新
            logger.info(f"🔄 动态降价前，先切换到卖出标签刷新余额...")
            try:
                sell_tab_selectors = [
                    'button:has-text("卖出")',
                    'button:has-text("Sell")',
                    'div[role="tab"]:has-text("卖出")',
                    'div[role="tab"]:has-text("Sell")',
                ]
                for selector in sell_tab_selectors:
                    try:
                        sell_tab = self.page.locator(selector).first
                        if sell_tab.count() > 0 and sell_tab.is_visible():
                            sell_tab.click()
                            self.page.wait_for_timeout(1500)
                            logger.info("✅ 已切换到卖出标签")
                            break
                    except:
                        continue
            except Exception as e:
                logger.warning(f"切换失败: {e}")

            # 验证余额（最多2次重试）
            logger.info(f"🔍 验证页面余额...")
            for retry in range(2):
                balance_from_dom = self._get_alpha_available_balance_from_dom(symbol)
                logger.info(f"   第{retry+1}次读取: {balance_from_dom:.6f}个")

                if balance_from_dom >= quantity * 0.99:
                    logger.info(f"✅ 余额充足，可以开始动态降价")
                    break
                elif retry < 1:
                    logger.warning(f"⚠️ 余额不足，再次刷新...")
                    try:
                        for selector in sell_tab_selectors:
                            try:
                                sell_tab = self.page.locator(selector).first
                                if sell_tab.count() > 0:
                                    sell_tab.click()
                                    self.page.wait_for_timeout(1500)
                                    break
                            except:
                                continue
                    except:
                        pass

            # 定义价差级别（参考Alpha交易）
            price_levels = [
                {"offset": 0.0003, "name": "万三", "attempts": 2},
                {"offset": 0.0005, "name": "万五", "attempts": 2},
                {"offset": 0.001,  "name": "0.1%", "attempts": 2},
                {"offset": 0.003,  "name": "0.3%", "attempts": 3},
                {"offset": 0.005,  "name": "0.5%", "attempts": 2},
            ]

            for level in price_levels:
                if not self.running:
                    logger.info("🚨 动态降价被停止中断")
                    return False

                offset = level["offset"]
                level_name = level["name"]
                max_attempts = level["attempts"]

                logger.info(f"📉 {level_name}滑点级别 (尝试{max_attempts}次)")

                for attempt in range(max_attempts):
                    if not self.running:
                        return False

                    # 重新检查余额
                    current_balance = self._get_alpha_token_balance(symbol)
                    if current_balance <= 0.01:
                        logger.info(f"💡 余额已不足({current_balance:.6f})，停止卖出")
                        return True

                    # 使用实际余额
                    import math
                    actual_quantity = min(quantity, current_balance)
                    sell_quantity = math.floor(actual_quantity * 10) / 10  # 向下取整到1位小数

                    # 获取当前市价
                    market_price = self._get_market_price(contract_address)
                    if not market_price:
                        logger.error("❌ 无法获取市价")
                        continue

                    # 计算卖出价（降价卖出）
                    sell_price = market_price * (1 - offset)
                    logger.info(f"📉 第{attempt+1}次: 市价 {market_price:.6f} → 卖价 {sell_price:.6f} ({level_name})")

                    # 使用DOM下单
                    sell_result = self._place_web_order(
                        side='SELL',
                        price=sell_price,
                        quantity=sell_quantity,
                        chain=self.trading_config.get('chain', 'bsc'),  # 默认使用BSC链
                        contract_address=contract_address,
                        enable_reverse=False,  # 动态降价不使用反向订单
                        reverse_price=None
                    )

                    if sell_result == 'sell_amount_too_small':
                        logger.info("✅ 卖出金额 < 0.1 USDT，跳过卖出")
                        return True  # 金额太小视为成功

                    if not sell_result:
                        logger.warning("⚠️ 下单失败，继续下一次尝试")
                        time.sleep(0.5)
                        continue

                    # 等待成交（2秒）
                    logger.info("等待卖单成交...")
                    sell_filled_result = self._wait_for_order_filled(alpha_id, 'SELL', timeout=2)

                    if sell_filled_result:
                        logger.info(f"✅ {level_name}滑点第{attempt+1}次成交成交！")
                        return True
                    else:
                        logger.warning(f"⏰ {level_name}滑点第{attempt+1}次超时，取消订单")
                        self._cancel_orders_by_symbol_dom(symbol)
                        time.sleep(0.5)

                logger.warning(f"⚠️ {level_name}滑点{max_attempts}次均超时，升级到下一级别")

            logger.error("❌ 所有价差级别均失败，尝试API兜底卖出...")

            # 🚨 API兜底卖出：当Web方式全部失败时，使用API直接下单
            try:
                api_balance = self._get_alpha_token_balance(symbol)
                if api_balance <= 0.01:
                    logger.info("💡 API查询余额为0，无需兜底卖出")
                    return True

                market_price = self._get_market_price(contract_address)
                if not market_price:
                    logger.error("❌ API兜底：无法获取市价")
                    return False

                # 以市价-1%的价格卖出
                sell_price = round(market_price * 0.99, 6)
                sell_qty = int(api_balance) if api_balance >= 10 else math.floor(api_balance * 10) / 10

                balance_value = sell_qty * sell_price
                if balance_value < 0.1:
                    logger.info(f"💡 API兜底：持仓价值 ${balance_value:.2f} < $0.1，忽略")
                    return True

                logger.info(f"🔄 API兜底卖出: {sell_qty} {symbol} @ {sell_price:.6f}")

                url = "https://www.binance.com/bapi/asset/v1/private/alpha-trade/order/place"
                payload = {
                    "alphaId": alpha_id,
                    "side": "SELL",
                    "price": sell_price,
                    "paymentAmount": sell_qty,
                    "paymentWallet": "ALPHA",
                    "quoteAsset": "USDT"
                }
                headers = self.session.headers.copy()
                headers['content-type'] = 'application/json'

                response = self.session.post(url, headers=headers, json=payload, timeout=10)
                if response.status_code == 200:
                    result = response.json()
                    if result.get('success'):
                        order_id = result.get('data', {}).get('orderId')
                        logger.info(f"✅ API兜底卖出成功! orderId: {order_id}")
                        time.sleep(3)  # 等待成交
                        return True
                    else:
                        error_msg = result.get('message', '未知')
                        logger.error(f"❌ API兜底卖出失败: {error_msg}")
                else:
                    logger.error(f"❌ API兜底卖出HTTP错误: {response.status_code}")
            except Exception as api_e:
                logger.error(f"❌ API兜底卖出异常: {api_e}")

            return False

        except Exception as e:
            logger.error(f"动态降价卖出异常: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return False

    def parse_user_config(self, config_content: str):
        """解析用户配置文件内容（浏览器请求头格式）"""
        try:
            # 解析浏览器请求头格式
            headers = {}
            cookies = {}
            lines = config_content.strip().split('\n')

            i = 0
            while i < len(lines):
                line = lines[i].strip()
                if line and ':' in line and not line.startswith(':'):
                    # 找到header名称
                    key = line.rstrip(':').strip()
                    i += 1

                    # 获取header值（可能在下一行）
                    if i < len(lines):
                        value = lines[i].strip()

                        # 特殊处理Cookie头
                        if key.lower() == 'cookie':
                            # 解析cookies
                            cookie_pairs = value.split(';')
                            for pair in cookie_pairs:
                                if '=' in pair:
                                    cookie_name, cookie_value = pair.split('=', 1)
                                    cookies[cookie_name.strip()] = cookie_value.strip()
                        else:
                            headers[key.lower()] = value
                i += 1

            # 调试：显示解析到的重要头信息（使用debug级别）
            important_headers = ['bnc-uuid', 'csrftoken', 'fvideo-id', 'device-info']
            logger.debug("解析到的重要请求头:")
            for header in important_headers:
                if header in headers:
                    logger.debug(f"  {header}: {headers[header][:20]}...")
                else:
                    logger.debug(f"  缺少: {header}")

            # 调试：显示解析到的重要cookies（使用debug级别）
            if cookies:
                logger.debug(f"解析到的cookies数量: {len(cookies)}")
                important_cookies = ['bnc-uuid', 'BNC_FV_KEY', 'logined']
                for cookie in important_cookies:
                    if cookie in cookies:
                        logger.debug(f"  cookie {cookie}: {cookies[cookie][:20]}...")

            # 检查必要的请求头
            required_headers = ['bnc-uuid', 'csrftoken', 'fvideo-id']
            missing_headers = [h for h in required_headers if h not in headers]
            if missing_headers:
                logger.error(f"缺少必要的请求头: {missing_headers}")
                return None

            # 返回headers和cookies
            return {"headers": headers, "cookies": cookies}

        except Exception as e:
            logger.error(f"解析用户配置失败: {e}")
            return None

    def setup_session(self, config_data: dict) -> bool:
        """设置session（完全复制源系统逻辑）"""
        try:
            import requests

            headers = config_data.get("headers", {})
            cookies = config_data.get("cookies", {})

            # 创建Session（完全按照session_manager）
            self.session = requests.Session()

            # 设置cookies（完全按照session_manager的_setup_cookies）
            bnc_uuid = headers.get('bnc-uuid', '')
            fvideo_id = headers.get('fvideo-id', '')

            default_cookies = {
                "bnc-uuid": bnc_uuid,
                "userPreferredCurrency": "USD_USD",
                "BNC_FV_KEY": fvideo_id,
                "logined": "y",
                "BNC-Location": "CN",
            }

            # 合并cookies：账户cookies优先（完全按照session_manager第95行）
            all_cookies = {**default_cookies, **cookies}

            # 设置cookies到session
            for name, value in all_cookies.items():
                if name in ["aws-waf-token"]:
                    self.session.cookies.set(name, value, domain='.www.binance.com')
                elif name in ["p20t"]:
                    self.session.cookies.set(name, value, domain='.binance.com')
                else:
                    self.session.cookies.set(name, value, domain='www.binance.com')

            # 设置headers（完全按照session_manager的_setup_headers）
            request_headers = {
                "accept": "*/*",
                "accept-language": "zh-CN,zh;q=0.9,en;q=0.8",
                "bnc-uuid": headers.get('bnc-uuid', ''),
                "clienttype": "web",
                "csrftoken": headers.get('csrftoken', ''),
                "device-info": headers.get('device-info', ''),
                "fvideo-id": headers.get('fvideo-id', ''),
                "lang": "zh-CN",
                "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36",
            }

            self.session.headers.update(request_headers)
            logger.debug(f"Session设置完成，合并了{len(all_cookies)}个cookies")
            return True

        except Exception as e:
            logger.error(f"设置session失败: {e}")
            return False

    def verify_token(self, config_data: dict) -> bool:
        """验证token是否有效

        Args:
            config_data: 用户配置数据

        Returns:
            bool: token是否有效
        """
        try:
            import requests

            url = "https://www.binance.com/bapi/accounts/v1/private/account/get-user-base-info"

            # 获取headers
            headers = config_data.get("headers", {})

            # 构建请求头
            request_headers = {
                "accept": "*/*",
                "api-cache-time": "100",
                "bnc-level": "0",
                "bnc-location": "CN",
                "bnc-time-zone": "Asia/Shanghai",
                "bnc-uuid": headers.get('bnc-uuid', ''),
                "clienttype": "web",
                "content-type": "application/json",
                "csrftoken": headers.get('csrftoken', ''),
                "device-info": headers.get('device-info', ''),
                "fvideo-id": headers.get('fvideo-id', ''),
                "lang": "zh-CN",
                "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.6167.85 Safari/537.36"
            }

            response = self.session.get(url, headers=request_headers, timeout=10)

            if response.status_code == 401:
                logger.warning("Token已过期 (401 Unauthorized)")
                return False
            elif response.status_code == 200:
                data = response.json()
                if data.get("code") == "000000" and data.get("success"):
                    return True
                else:
                    logger.warning(f"Token验证失败: {data.get('message', '未知错误')}")
                    return False
            else:
                logger.warning(f"Token验证请求失败 (状态码: {response.status_code})")
                return False

        except Exception as e:
            logger.error(f"Token验证异常: {e}")
            return False

    def get_trading_date(self, timestamp=None):
        """获取交易日期 - 早上8点为分界线"""
        from datetime import datetime, timedelta

        if timestamp is None:
            timestamp = datetime.now()

        # 如果当前时间在早上8点之前，则属于前一天的交易日
        if timestamp.hour < 8:
            trading_date = (timestamp - timedelta(days=1)).strftime("%Y-%m-%d")
        else:
            trading_date = timestamp.strftime("%Y-%m-%d")

        return trading_date

    def get_trading_day_time_range(self, date=None):
        """获取交易日的完整时间范围 (毫秒时间戳)"""
        from datetime import datetime, timedelta

        if date is None:
            date = self.get_trading_date()

        # 当日8:00开始
        start_time = datetime.strptime(f"{date} 08:00:00", "%Y-%m-%d %H:%M:%S")
        # 次日7:59:59结束
        end_time = start_time + timedelta(hours=23, minutes=59, seconds=59)

        start_timestamp = int(start_time.timestamp() * 1000)
        end_timestamp = int(end_time.timestamp() * 1000)

        return start_timestamp, end_timestamp

    def _get_order_trades_detail(self, order_id, symbol):
        """获取单个订单的详细成交信息"""
        try:
            url = "https://www.binance.com/bapi/defi/v1/private/alpha-trade/order/get-user-trades"
            params = {
                'orderId': str(order_id),
                'symbol': symbol
            }

            response = self.session.get(url, params=params, timeout=10)

            if response.status_code == 200:
                result = response.json()
                data = result.get('data', [])

                if result.get('success') and result.get('data'):
                    trades = result['data']

                    total_volume = 0.0
                    trade_count = 0
                    trade_details = []

                    for trade in trades:
                        # 使用quoteQty字段，这是准确的USDT成交金额
                        quote_qty = float(trade.get('quoteQty', 0))

                        # 记录所有交易详情
                        trade_info = {
                            'tradeId': trade.get('tradeId'),
                            'side': trade.get('side', ''),
                            'price': float(trade.get('price', 0)),
                            'qty': float(trade.get('qty', 0)),
                            'quoteQty': quote_qty,
                            'buyer': trade.get('buyer', False),
                            'time': trade.get('time', 0)
                        }
                        trade_details.append(trade_info)

                        # 累计交易量
                        total_volume += quote_qty
                        trade_count += 1

                    return {
                        'total_volume': total_volume,
                        'trade_count': trade_count,
                        'trades': trade_details
                    }

            return {'total_volume': 0.0, 'trade_count': 0, 'trades': []}

        except Exception as e:
            logger.error(f"获取订单 {order_id} 成交详情失败: {e}")
            return {'total_volume': 0.0, 'trade_count': 0, 'trades': []}

    def _enrich_with_token_names(self, symbols_volume: dict):
        """通过token API为symbols_volume添加token名称"""
        try:
            url = "https://www.binance.com/bapi/defi/v1/public/wallet-direct/buw/wallet/cex/alpha/all/token/list"
            response = self.session.get(url, headers=self.session.headers, timeout=10)

            if response.status_code == 200:
                data = response.json()
                if data.get('success'):
                    tokens = data.get('data', [])
                    logger.debug(f"🔍 获取到 {len(tokens)} 个token，开始为 {len(symbols_volume)} 个symbol查找名称...")

                    # 建立需要查找的alpha_id列表
                    target_alpha_ids = set()
                    for symbol in symbols_volume.keys():
                        if symbol.endswith('USDT'):
                            alpha_id = symbol[:-4]  # 去掉USDT，得到 ALPHA_373 这样的格式
                            target_alpha_ids.add(alpha_id)

                    logger.debug(f"🎯 需要查找的alpha_ids: {target_alpha_ids}")

                    # 建立 alpha_id 到 token 名称的映射
                    alpha_id_to_token = {}
                    found_count = 0

                    # 遍历所有token
                    for token in tokens:
                        contract_address = token.get('contractAddress', '')
                        if not contract_address:
                            continue

                        try:
                            # 获取该 token 的详细信息（包含 alpha_id）
                            detailed_info = self.get_token_detailed_info(contract_address)
                            if detailed_info and 'alpha_id' in detailed_info:
                                token_alpha_id = detailed_info['alpha_id']

                                # 检查这个 alpha_id 是否是我们需要的
                                if token_alpha_id in target_alpha_ids:
                                    # 从 token list 接口获取 symbol 和 name
                                    token_symbol = token.get('symbol', '').strip()
                                    token_name = token.get('name', '').strip()

                                    # 优先使用 symbol（如 PEPE、BANANA），其次用 name
                                    display_name = token_symbol if token_symbol else token_name

                                    if display_name:
                                        alpha_id_to_token[token_alpha_id] = display_name
                                        found_count += 1
                                        logger.debug(f"✅ 找到token: {token_alpha_id} -> {display_name} (symbol={token_symbol}, name={token_name})")

                                    # 如果已找到所有需要的token，提前退出
                                    if found_count >= len(target_alpha_ids):
                                        break

                        except Exception as e:
                            # 单个token查询失败不影响其他，继续
                            logger.debug(f"查询token {contract_address} 失败: {e}")
                            continue

                    # 更新 symbols_volume 中的 token_name
                    for symbol in symbols_volume.keys():
                        if symbol.endswith('USDT'):
                            alpha_id = symbol[:-4]
                            if alpha_id in alpha_id_to_token:
                                symbols_volume[symbol]['token_name'] = alpha_id_to_token[alpha_id]
                            else:
                                # 如果没找到，记录日志
                                logger.debug(f"⚠️ 未找到 {alpha_id} 的token名称")

                    logger.info(f"🎯 成功找到 {found_count}/{len(target_alpha_ids)} 个token名称")

        except Exception as e:
            logger.error(f"查找token名称失败: {e}")

    def get_token_detailed_info(self, contract_address: str) -> dict:
        """获取代币详细信息 - 完全复制老系统"""
        url = "https://www.binance.com/bapi/defi/v1/public/wallet-direct/buw/wallet/cex/alpha/token/full/info"
        params = {'chainId': '56', 'contractAddress': contract_address}

        try:
            response = self.session.get(url, params=params, headers=self.session.headers, timeout=10)
            if response.status_code == 200:
                data = response.json()
                if data.get('success'):
                    token_data = data.get('data')
                    if token_data:
                        meta_info = token_data.get('metaInfo', {})
                        return {
                            'alpha_id': meta_info.get('alphaId', ''),
                            'decimals': token_data.get('decimals', 18)
                        }
            return None
        except Exception as e:
            logger.warning(f"获取代币详细信息失败: {e}")
            import traceback
            logger.warning(traceback.format_exc())
            return None

    def save_volume_query_record(self, username: str, total_volume: float):
        """保存交易量查询记录到文件

        Args:
            username: 用户名
            total_volume: 总交易量
        """
        try:
            # 获取当前日期和时间
            now = datetime.now()
            date_str = now.strftime('%Y-%m-%d')
            time_str = now.strftime('%H-%M-%S')

            # 创建目录结构：每日查询交易量记录/日期/
            base_dir = "每日查询交易量记录"
            record_dir = os.path.join(base_dir, date_str)
            os.makedirs(record_dir, exist_ok=True)

            # 文件名：查询时间（24小时制）.txt
            filename = f'{time_str}.txt'
            filepath = os.path.join(record_dir, filename)

            # 写入记录
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(f'每日交易量查询记录\n')
                f.write(f'查询时间: {now.strftime("%Y-%m-%d %H:%M:%S")}\n')
                f.write('=' * 60 + '\n\n')
                f.write(f'用户名: {username}\n')
                f.write(f'总交易量: {total_volume:.2f} USDT\n')
                f.write('\n' + '=' * 60 + '\n')

            logger.info(f"交易量查询记录已保存: {filepath}")

        except Exception as e:
            logger.error(f"保存交易量查询记录失败: {e}")

    def get_all_symbols_volume_in_timerange(self, account_id: str, start_time: int, end_time: int) -> dict:
        """查询指定时间段内所有币种的买单交易量"""
        try:
            # 使用debug级别，减少stderr输出
            logger.debug(f"🔍 查询账户 {account_id} 在时间段 {start_time}-{end_time} 的所有币种交易量")

            url = "https://www.binance.com/bapi/defi/v1/private/alpha-trade/order/get-order-history-web"
            symbols_volume = {}
            page = 1
            page_size = 50

            while True:
                params = {
                    'page': page,
                    'rows': page_size,
                    'orderStatus': 'FILLED,PARTIALLY_FILLED',
                    'startTime': start_time,
                    'endTime': end_time
                }

                logger.debug(f"📤 第{page}页请求参数: {params}")
                response = self.session.get(url, params=params, headers=self.session.headers, timeout=10)

                if response.status_code == 200:
                    result = response.json()
                    if result.get('success') and result.get('data'):
                        orders = result['data']

                        for order in orders:
                            symbol = order.get('symbol', '')
                            side = order.get('side', '')

                            if symbol not in symbols_volume:
                                symbols_volume[symbol] = {
                                    'buy_volume': 0.0,
                                    'buy_orders': 0,
                                    'sell_orders': 0,
                                    'total_trades': 0,
                                    'token_name': ''
                                }

                            if side == 'BUY':
                                trades_data = self._get_order_trades_detail(order['orderId'], symbol)
                                buy_volume_for_order = 0.0
                                for trade in trades_data['trades']:
                                    if trade.get('side') == 'BUY' and trade.get('buyer') is True:
                                        buy_volume_for_order += trade.get('quoteQty', 0)

                                symbols_volume[symbol]['buy_volume'] += buy_volume_for_order
                                symbols_volume[symbol]['buy_orders'] += 1
                                logger.debug(f"💰 {symbol} 买单: +{buy_volume_for_order:.2f}U")

                            elif side == 'SELL':
                                symbols_volume[symbol]['sell_orders'] += 1

                            symbols_volume[symbol]['total_trades'] += 1

                        if len(orders) < page_size:
                            break
                        page += 1
                    else:
                        break
                else:
                    logger.error(f"❌ API查询失败: {response.status_code}")
                    break

            # 查找token名称
            self._enrich_with_token_names(symbols_volume)

            total_buy_volume = sum(data['buy_volume'] for data in symbols_volume.values())

            result = {
                'time_range': {'start': start_time, 'end': end_time},
                'symbols_volume': symbols_volume,
                'total_buy_volume': total_buy_volume,
                'total_symbols': len(symbols_volume),
                'account_id': account_id
            }

            # 只输出最终结果，不输出过程日志
            logger.info(f"查询完成: {len(symbols_volume)} 个币种, 总买单交易量 {total_buy_volume:.2f}U")
            return result

        except Exception as e:
            logger.error(f"查询时间段交易量失败: {e}")
            return {'error': str(e)}

    def query_daily_volume(self, username: str, date: str = None):
        """查询用户每日交易量"""
        try:
            # 加载用户配置
            config_file = f"new_account_headers_{username}.txt"
            try:
                with open(config_file, 'r', encoding='utf-8') as f:
                    config_content = f.read()
            except FileNotFoundError:
                return {"success": False, "error": "用户配置文件不存在"}

            # 解析浏览器请求头和cookies
            config_data = self.parse_user_config(config_content)
            if not config_data:
                return {"success": False, "error": "无法解析请求头"}

            # 设置session
            if not self.setup_session(config_data):
                return {"success": False, "error": "Session设置失败"}

            # 验证token是否有效
            logger.info(f"验证用户 {username} 的token...")
            if not self.verify_token(config_data):
                logger.error(f"用户 {username} token已过期，无法查询交易量")
                return {"success": False, "error": "Token已过期，请重新获取"}

            # 获取交易日期
            if date is None:
                date = self.get_trading_date()

            # 获取时间范围
            start_time, end_time = self.get_trading_day_time_range(date)

            # 减少日志输出，只在关键步骤输出
            logger.debug(f"查询用户 {username} 所有币种交易量...")

            # 使用设置好的session查询所有币种交易量
            result = self.get_all_symbols_volume_in_timerange(username, start_time, end_time)

            if 'error' in result:
                logger.error(f"用户 {username} 交易量查询失败: {result['error']}")
                return {"success": False, "error": result['error']}
            else:
                total_volume = result.get('total_buy_volume', 0)
                logger.debug(f"用户 {username} 交易量查询成功")

                # 保存查询记录到文件
                self.save_volume_query_record(username, total_volume)

                return {
                    "success": True,
                    "volume": {
                        "date": date,
                        "total_buy_volume": total_volume,
                        "total_symbols": result.get('total_symbols', 0),
                        "symbols_volume": result.get('symbols_volume', {}),
                        "query_time": datetime.now().isoformat()
                    }
                }

        except Exception as e:
            logger.error(f"查询用户 {username} 交易量失败: {e}")
            return {"success": False, "error": str(e)}


def main():
    """主函数"""
    # 🚨 修复UnboundLocalError：在函数开头导入所有需要的模块
    from datetime import datetime, timedelta
    import json
    import requests
    import time
    import traceback

    if len(sys.argv) < 3:
        print("用法: python web_trading_agent.py <命令> <用户名> [参数]")
        print("命令:")
        print("  start <用户名> <配置JSON>    - 开始Web交易")
        print("  stop <用户名>                - 停止Web交易")
        print("  status <用户名>              - 查询交易状态")
        return

    command = sys.argv[1]
    username = sys.argv[2]

    agent = WebTradingAgent()

    if command == "start":
        # 重新配置日志，输出到用户专属的日志文件
        current_date = datetime.now().strftime('%Y-%m-%d')
        user_log_file = f"web_trading_{username}_{current_date}.log"

        # 如果今天的日志文件已存在，清空它
        try:
            if os.path.exists(user_log_file):
                os.remove(user_log_file)
                logger.info(f"已清空今日旧日志: {user_log_file}")
        except Exception as e:
            logger.warning(f"清空今日旧日志失败: {e}")

        # 移除旧的handlers
        for handler in logger.handlers[:]:
            logger.removeHandler(handler)

        # 添加新的handlers
        file_handler = logging.FileHandler(user_log_file, mode='w', encoding='utf-8')
        file_handler.setFormatter(logging.Formatter('%(asctime)s - %(levelname)s - %(message)s'))
        logger.addHandler(file_handler)

        console_handler = logging.StreamHandler()
        console_handler.setFormatter(logging.Formatter('%(asctime)s - %(levelname)s - %(message)s'))
        logger.addHandler(console_handler)

        logger.info(f"📝 日志文件: {user_log_file}")
        logger.info(f"📝 日志完整路径: {os.path.abspath(user_log_file)}")

        # 解析配置
        config = {}
        if len(sys.argv) > 3:
            try:
                config = json.loads(sys.argv[3])
            except Exception as e:
                logger.error(f"解析配置失败: {e}")
                print(json.dumps({'success': False, 'error': f'解析配置失败: {e}'}))
                return

        result = agent.start_trading(username, config)
        print(json.dumps(result, ensure_ascii=False))

        # 保持主进程运行，等待交易线程完成
        if result.get('success'):
            logger.info("交易进程保持运行...")
            try:
                if agent.trading_thread:
                    agent.trading_thread.join()
            except KeyboardInterrupt:
                logger.info("收到中断信号，停止交易")
                agent.running = False

    elif command == "stop":
        result = agent.stop_trading(username)
        print(json.dumps(result, ensure_ascii=False), flush=True)

    elif command == "status":
        result = agent.query_status(username)
        print(json.dumps(result, ensure_ascii=False), flush=True)

    elif command == "verify_token":
        # 验证用户Token是否有效
        try:
            logger.info(f"开始验证用户 {username} 的Token...")
            result = agent._verify_token_before_start(username)
            if result:
                output_msg = "✅ Token验证通过，可以开始交易"
                print(output_msg, flush=True)
                logger.info("✅ Token有效")
            else:
                output_msg = "❌ Token已过期或无效，请重新扫码登录"
                print(output_msg, flush=True)
                logger.error("❌ Token验证失败")
        except Exception as e:
            error_msg = f"❌ Token验证异常: {str(e)}"
            print(error_msg, flush=True)
            logger.error(f"Token验证异常: {e}")
            import traceback
            traceback.print_exc()

    elif command == "clear_token":
        # 清仓指定代币（使用API，不使用DOM）
        if len(sys.argv) < 4:
            print("用法: python web_trading_agent.py clear_token <用户名> <代币符号>", flush=True)
            return

        username = sys.argv[2]
        token_symbol = sys.argv[3].upper()

        try:
            # 导入TradingAgent来使用API方法
            from trading_agent import TradingAgent
            import time

            logger.info(f"开始清仓 {username} 的 {token_symbol}")
            print(f"🧹 开始清仓 {username} 的 {token_symbol}...", flush=True)

            # 创建TradingAgent实例
            api_agent = TradingAgent()

            # 加载用户配置
            config_file = f"/root/new_account_headers_{username}.txt"
            try:
                with open(config_file, 'r', encoding='utf-8') as f:
                    config_content = f.read()

                config_data = api_agent.parse_user_config(config_content)
                if not config_data:
                    print(f"❌ {username} 无法解析用户配置", flush=True)
                    return

                # 设置session
                if not api_agent.setup_session(config_data):
                    print(f"❌ {username} 无法设置Session", flush=True)
                    return

                # 设置用户名（用于2FA验证）
                api_agent.username = username

                # 设置running状态为True，允许清仓操作
                api_agent.running = True

                # 设置交易配置
                api_agent.trading_config = {
                    'symbol': token_symbol,
                    'slippage_level': '0.3%'  # 清仓使用0.3%滑点
                }

                # 步骤1: 获取代币信息
                logger.info(f"🔍 {username} 查找代币 {token_symbol}...")
                print(f"🔍 查找代币 {token_symbol}...", flush=True)
                token_info = api_agent.find_token_by_symbol(token_symbol)
                if not token_info:
                    print(f"❌ {username} 无法获取 {token_symbol} 的代币信息", flush=True)
                    return

                contract_address = token_info.get('contractAddress', '')
                alpha_id = token_info.get('alpha_id', '')
                symbol_pair = f"{alpha_id}USDT"

                # 步骤2: 取消所有挂单（宽松匹配，避免symbol格式不一致漏取消）
                logger.info(f"🧹 {username} 检查并取消 {token_symbol} 的所有挂单...")
                print(f"🧹 检查并取消 {token_symbol} 的所有挂单...", flush=True)
                try:
                    # 获取所有挂单，用宽松匹配
                    url = "https://www.binance.com/bapi/defi/v1/private/alpha-trade/order/get-open-order"
                    all_open_orders = []
                    try:
                        resp = api_agent.session.get(url, headers=api_agent.session.headers, timeout=5)
                        if resp.status_code == 200:
                            resp_data = resp.json()
                            if resp_data.get('success'):
                                all_open_orders = resp_data.get('data', [])
                    except:
                        pass

                    # 宽松匹配：symbol包含alpha_id或token_symbol
                    open_orders = [o for o in all_open_orders
                                   if alpha_id in o.get('symbol', '') or token_symbol in o.get('symbol', '').upper()]

                    if not open_orders and all_open_orders:
                        logger.info(f"🔍 所有挂单symbol: {[o.get('symbol') for o in all_open_orders]}，未匹配到 {symbol_pair}/{token_symbol}")

                    if open_orders and len(open_orders) > 0:
                        print(f"🧹 发现 {len(open_orders)} 个 {token_symbol} 挂单，正在取消...", flush=True)
                        for order in open_orders:
                            order_id = order.get('orderId')
                            order_symbol = order.get('symbol', symbol_pair)
                            if order_id:
                                api_agent.cancel_order(order_id, order_symbol)
                                time.sleep(0.3)

                        # 等待3秒让资金/代币到账
                        print(f"⏳ 等待3秒让资金/代币到账...", flush=True)
                        time.sleep(3)
                    else:
                        logger.info(f"✅ {username} 无 {token_symbol} 挂单")
                        print(f"✅ 无 {token_symbol} 挂单", flush=True)
                except Exception as e:
                    logger.warning(f"⚠️ {username} 检查挂单失败: {e}")
                    print(f"⚠️ 检查挂单失败: {e}", flush=True)

                # 步骤3: 查询实际可用余额
                logger.info(f"📊 {username} 查询 {token_symbol} 实际可用余额...")
                print(f"📊 查询 {token_symbol} 实际可用余额...", flush=True)
                token_balance = api_agent.get_alpha_token_balance(token_symbol)
                logger.info(f"📊 {username} {token_symbol} 余额: {token_balance}")
                print(f"📊 {token_symbol} 余额: {token_balance}", flush=True)

                if token_balance <= 0.01:
                    print(f"💡 {username} 无 {token_symbol} 持仓或余额 ≤ 0.01", flush=True)
                    return

                # 步骤4: 获取当前价格并计算价值
                current_price = api_agent.get_current_price(contract_address)
                if not current_price:
                    print(f"❌ {username} 无法获取 {token_symbol} 的当前价格", flush=True)
                    return

                balance_value = token_balance * current_price
                print(f"📊 {username} - {token_symbol} 持仓: {token_balance:.6f}个 (价值约 ${balance_value:.2f})", flush=True)

                # 步骤5: 检查持仓价值
                if balance_value < 0.1:
                    print(f"💡 {username} 持仓价值 ${balance_value:.2f} < $0.1，忽略清仓", flush=True)
                    return

                # 步骤6: 执行清仓（使用动态降价策略）
                # 🚨 去掉小数，使用整数数量避免精度问题
                import math
                token_balance = math.floor(token_balance)
                if token_balance <= 0:
                    print(f"💡 {username} 取整后数量为0，忽略清仓", flush=True)
                    return

                print(f"🧹 {username} 开始清仓 {token_symbol} (数量: {token_balance})...", flush=True)
                logger.info(f"🧹 {username} 开始清仓 {token_symbol} (数量: {token_balance})...")
                success = api_agent._dynamic_sell_with_price_adjustment(
                    token_info, token_balance, contract_address, symbol_pair, emergency=False
                )

                # 步骤7: 清仓后验证最终余额
                if success:
                    # 等待2秒让最后的交易完全结算
                    time.sleep(2)

                    # 查询最终余额
                    final_balance = api_agent.get_alpha_token_balance(token_symbol)
                    final_price = api_agent.get_current_price(contract_address)
                    final_value = final_balance * final_price if final_price else 0

                    print(f"📊 {username} 清仓后余额: {final_balance:.6f}个 (价值 ${final_value:.2f})", flush=True)

                    # 判断清仓是否真正完成
                    if final_balance <= 0.01:
                        print(f"✅ {username} 清仓成功: {token_symbol} (余额 ≤ 0.01)", flush=True)
                        logger.info(f"✅ {username} 清仓成功: {token_symbol}")
                    elif final_value < 0.1:
                        print(f"✅ {username} 清仓成功: {token_symbol} (剩余价值 ${final_value:.2f} < $0.1，忽略)", flush=True)
                        logger.info(f"✅ {username} 清仓成功: {token_symbol}")
                    else:
                        print(f"⚠️ {username} 清仓部分完成: {token_symbol} (仍有余额 {final_balance:.6f}个，价值 ${final_value:.2f})", flush=True)
                        logger.warning(f"⚠️ {username} 清仓部分完成: {token_symbol}")
                else:
                    print(f"❌ {username} 清仓失败: {token_symbol}", flush=True)
                    logger.error(f"❌ {username} 清仓失败: {token_symbol}")

            except FileNotFoundError:
                print(f"❌ 未找到用户 {username} 的配置文件", flush=True)
                logger.error(f"未找到用户 {username} 的配置文件")
            except Exception as e:
                print(f"❌ 清仓失败: {e}", flush=True)
                logger.error(f"清仓失败: {e}")
                import traceback
                traceback.print_exc()

        except ImportError as e:
            print(f"❌ 无法导入TradingAgent: {e}", flush=True)
            logger.error(f"无法导入TradingAgent: {e}")

    elif command == "query_balance":
        # 查询账户余额（使用Web API方式，不依赖trading_agent）
        try:
            logger.info(f"开始查询用户 {username} 的账户余额...")
            print(f"🔍 开始查询用户 {username} 的账户余额...", flush=True)

            # 加载用户配置
            config_file = f"/root/new_account_headers_{username}.txt"
            try:
                with open(config_file, 'r', encoding='utf-8') as f:
                    content = f.read()

                # 解析headers和cookies
                headers = {}
                cookies = {}
                lines = content.strip().split('\n')

                i = 0
                while i < len(lines):
                    line = lines[i].strip()
                    if line and ':' in line and not line.startswith(':'):
                        key = line.rstrip(':').strip()
                        i += 1
                        if i < len(lines):
                            value = lines[i].strip()
                            if key.lower() == 'cookie':
                                # 解析cookies
                                cookie_pairs = value.split(';')
                                for pair in cookie_pairs:
                                    if '=' in pair:
                                        cookie_name, cookie_value = pair.split('=', 1)
                                        cookies[cookie_name.strip()] = cookie_value.strip()
                            else:
                                headers[key.lower()] = value
                    i += 1

                # 创建session
                session = requests.Session()
                session.headers.update(headers)
                for cookie_name, cookie_value in cookies.items():
                    session.cookies.set(cookie_name, cookie_value, domain='.binance.com')

                # 调用余额查询API
                url = "https://www.binance.com/bapi/asset/v2/private/asset-service/wallet/balance"
                params = {
                    'quoteAsset': 'USDT',
                    'needBalanceDetail': 'true',
                    'needEuFuture': 'true'
                }

                logger.info(f"📤 {username} 调用余额查询API...")
                response = session.get(url, params=params, timeout=10)

                if response.status_code == 200:
                    result = response.json()
                    if result.get('success'):
                        data = result.get('data', [])
                        balances = {}

                        # 提取各账户余额
                        for account in data:
                            account_type = account.get('accountType', '')
                            balance = float(account.get('balance', '0'))
                            if balance > 0:
                                balances[account_type] = balance

                        # 查询Alpha钱包代币余额（大于5个的）
                        alpha_tokens = []
                        try:
                            alpha_url = "https://www.binance.com/bapi/defi/v1/private/wallet-direct/cloud-wallet/alpha"
                            alpha_response = session.get(alpha_url, timeout=5)
                            if alpha_response.status_code == 200:
                                alpha_result = alpha_response.json()
                                if alpha_result.get('success'):
                                    alpha_data = alpha_result.get('data', {})
                                    token_list = alpha_data.get('list', [])
                                    for token in token_list:
                                        symbol = token.get('symbol', '')
                                        amount_str = token.get('amount', '0')
                                        if amount_str == '' or amount_str is None:
                                            amount_str = '0'
                                        amount = float(amount_str)
                                        # 只显示大于5个的代币
                                        if amount > 5:
                                            alpha_tokens.append({
                                                'symbol': symbol,
                                                'amount': amount
                                            })
                                    logger.info(f"📊 {username} Alpha钱包代币: {len(alpha_tokens)}个 (>5)")
                        except Exception as e:
                            logger.warning(f"⚠️ {username} 查询Alpha钱包失败: {e}")

                        # 输出余额信息（JSON格式，便于GUI解析）
                        output = {
                            'success': True,
                            'username': username,
                            'balances': balances,
                            'alpha_tokens': alpha_tokens,
                            'timestamp': datetime.now().isoformat()
                        }
                        print(json.dumps(output, ensure_ascii=False), flush=True)
                        logger.info(f"✅ {username} 余额查询成功: 账户={balances}, Alpha代币={len(alpha_tokens)}个")
                    else:
                        error_msg = result.get('message', '未知错误')
                        output = {
                            'success': False,
                            'username': username,
                            'error': f'API返回失败: {error_msg}'
                        }
                        print(json.dumps(output, ensure_ascii=False), flush=True)
                        logger.error(f"❌ {username} 余额查询失败: {error_msg}")
                else:
                    output = {
                        'success': False,
                        'username': username,
                        'error': f'HTTP请求失败: {response.status_code}'
                    }
                    print(json.dumps(output, ensure_ascii=False), flush=True)
                    logger.error(f"❌ {username} HTTP错误: {response.status_code}")

            except FileNotFoundError:
                output = {
                    'success': False,
                    'username': username,
                    'error': '用户配置文件不存在'
                }
                print(json.dumps(output, ensure_ascii=False), flush=True)
                logger.error(f"未找到用户 {username} 的配置文件")
            except Exception as e:
                output = {
                    'success': False,
                    'username': username,
                    'error': str(e)
                }
                print(json.dumps(output, ensure_ascii=False), flush=True)
                logger.error(f"余额查询失败: {e}")
                import traceback
                traceback.print_exc()

        except Exception as e:
            print(f"❌ 余额查询异常: {e}", flush=True)
            logger.error(f"余额查询异常: {e}")

    elif command == "query_spot_holdings":
        # 查询现货持仓（MAIN账户的assetBalances）
        try:
            logger.info(f"开始查询用户 {username} 的现货持仓...")
            print(f"🔍 开始查询用户 {username} 的现货持仓...", flush=True)

            # 加载用户配置
            config_file = f"/root/new_account_headers_{username}.txt"
            try:
                with open(config_file, 'r', encoding='utf-8') as f:
                    content = f.read()

                # 解析headers和cookies
                headers = {}
                cookies = {}
                lines = content.strip().split('\n')

                i = 0
                while i < len(lines):
                    line = lines[i].strip()
                    if line and ':' in line and not line.startswith(':'):
                        key = line.rstrip(':').strip()
                        i += 1
                        if i < len(lines):
                            value = lines[i].strip()
                            if key.lower() == 'cookie':
                                # 解析cookies
                                cookie_pairs = value.split(';')
                                for pair in cookie_pairs:
                                    if '=' in pair:
                                        cookie_name, cookie_value = pair.split('=', 1)
                                        cookies[cookie_name.strip()] = cookie_value.strip()
                            else:
                                headers[key.lower()] = value
                    i += 1

                # 创建session
                session = requests.Session()
                session.headers.update(headers)
                for cookie_name, cookie_value in cookies.items():
                    session.cookies.set(cookie_name, cookie_value, domain='.binance.com')

                # 调用余额查询API（获取详细的assetBalances）
                url = "https://www.binance.com/bapi/asset/v2/private/asset-service/wallet/balance"
                params = {
                    'quoteAsset': 'USDT',
                    'needBalanceDetail': 'true',
                    'needEuFuture': 'true'
                }

                logger.info(f"📤 {username} 调用余额详细查询API...")
                response = session.get(url, params=params, timeout=10)

                if response.status_code == 200:
                    result = response.json()
                    if result.get('success'):
                        data = result.get('data', [])

                        # 找到MAIN账户（现货账户）
                        main_account = None
                        for account in data:
                            if account.get('accountType') == 'MAIN':
                                main_account = account
                                break

                        if main_account:
                            asset_balances = main_account.get('assetBalances', [])
                            holdings = []

                            for asset in asset_balances:
                                symbol = asset.get('asset', '')
                                asset_name = asset.get('assetName', '')
                                free = float(asset.get('free', '0'))
                                locked = float(asset.get('locked', '0'))
                                total = free + locked

                                if total > 0:  # 只返回有余额的资产
                                    holding_info = {
                                        'symbol': symbol,
                                        'asset_name': asset_name,
                                        'free': free,
                                        'locked': locked,
                                        'total': total,
                                        'logo_url': asset.get('logoUrl', '')
                                    }
                                    holdings.append(holding_info)

                            # 输出持仓信息（JSON格式，便于GUI解析）
                            output = {
                                'success': True,
                                'username': username,
                                'holdings': holdings,
                                'total_count': len(holdings),
                                'timestamp': datetime.now().isoformat()
                            }
                            print(json.dumps(output, ensure_ascii=False), flush=True)
                            logger.info(f"✅ {username} 现货持仓查询成功: {len(holdings)} 种资产")
                        else:
                            output = {
                                'success': False,
                                'username': username,
                                'error': '未找到MAIN账户'
                            }
                            print(json.dumps(output, ensure_ascii=False), flush=True)
                            logger.error(f"❌ {username} 未找到MAIN账户")
                    else:
                        error_msg = result.get('message', '未知错误')
                        output = {
                            'success': False,
                            'username': username,
                            'error': f'API返回失败: {error_msg}'
                        }
                        print(json.dumps(output, ensure_ascii=False), flush=True)
                        logger.error(f"❌ {username} 现货持仓查询失败: {error_msg}")
                else:
                    output = {
                        'success': False,
                        'username': username,
                        'error': f'HTTP请求失败: {response.status_code}'
                    }
                    print(json.dumps(output, ensure_ascii=False), flush=True)
                    logger.error(f"❌ {username} HTTP错误: {response.status_code}")

            except FileNotFoundError:
                output = {
                    'success': False,
                    'username': username,
                    'error': '用户配置文件不存在'
                }
                print(json.dumps(output, ensure_ascii=False), flush=True)
                logger.error(f"未找到用户 {username} 的配置文件")
            except Exception as e:
                output = {
                    'success': False,
                    'username': username,
                    'error': str(e)
                }
                print(json.dumps(output, ensure_ascii=False), flush=True)
                logger.error(f"现货持仓查询失败: {e}")
                import traceback
                traceback.print_exc()

        except Exception as e:
            print(f"❌ 现货持仓查询异常: {e}", flush=True)
            logger.error(f"现货持仓查询异常: {e}")

    elif command == "query_futures_positions":
        # 查询合约持仓（使用Web API方式）
        try:
            logger.info(f"开始查询用户 {username} 的合约持仓...")
            print(f"🔍 开始查询用户 {username} 的合约持仓...", flush=True)

            # 加载用户配置
            config_file = f"/root/new_account_headers_{username}.txt"
            try:
                with open(config_file, 'r', encoding='utf-8') as f:
                    content = f.read()

                # 解析headers和cookies
                headers = {}
                cookies = {}
                lines = content.strip().split('\n')

                i = 0
                while i < len(lines):
                    line = lines[i].strip()
                    if line and ':' in line and not line.startswith(':'):
                        key = line.rstrip(':').strip()
                        i += 1
                        if i < len(lines):
                            value = lines[i].strip()
                            if key.lower() == 'cookie':
                                # 解析cookies
                                cookie_pairs = value.split(';')
                                for pair in cookie_pairs:
                                    if '=' in pair:
                                        cookie_name, cookie_value = pair.split('=', 1)
                                        cookies[cookie_name.strip()] = cookie_value.strip()
                            else:
                                headers[key.lower()] = value
                    i += 1

                # 创建session
                session = requests.Session()
                session.headers.update(headers)
                for cookie_name, cookie_value in cookies.items():
                    session.cookies.set(cookie_name, cookie_value, domain='.binance.com')

                # 调用合约持仓查询API
                url = "https://www.binance.com/bapi/futures/v6/private/future/user-data/user-position"

                # 设置请求头
                api_headers = {
                    'accept': '*/*',
                    'accept-language': headers.get('accept-language', 'zh-CN,zh;q=0.9'),
                    'bnc-uuid': headers.get('bnc-uuid', ''),
                    'clienttype': 'web',
                    'content-type': 'application/json',
                    'csrftoken': headers.get('csrftoken', ''),
                    'device-info': headers.get('device-info', ''),
                    'fvideo-id': headers.get('fvideo-id', ''),
                    'lang': 'zh-CN',
                    'user-agent': headers.get('user-agent', 'Mozilla/5.0'),
                    'x-passthrough-token': '',
                }

                logger.info(f"📤 {username} 调用合约持仓查询API...")
                response = session.post(url, headers=api_headers, json={}, timeout=10)

                if response.status_code == 200:
                    result = response.json()
                    if result.get('success'):
                        positions = result.get('data', [])
                        # 过滤掉持仓数量为0的
                        active_positions = [p for p in positions if float(p.get('positionAmount', 0)) != 0]

                        # 输出持仓信息（JSON格式，便于GUI解析）
                        output = {
                            'success': True,
                            'username': username,
                            'positions': active_positions,
                            'total_count': len(active_positions),
                            'timestamp': datetime.now().isoformat()
                        }
                        print(json.dumps(output, ensure_ascii=False), flush=True)
                        logger.info(f"✅ {username} 合约持仓查询成功，共 {len(active_positions)} 个持仓")
                    else:
                        error_msg = result.get('message', '未知错误')
                        output = {
                            'success': False,
                            'username': username,
                            'error': f'API返回失败: {error_msg}'
                        }
                        print(json.dumps(output, ensure_ascii=False), flush=True)
                        logger.error(f"❌ {username} 合约持仓查询失败: {error_msg}")
                else:
                    output = {
                        'success': False,
                        'username': username,
                        'error': f'HTTP请求失败: {response.status_code}'
                    }
                    print(json.dumps(output, ensure_ascii=False), flush=True)
                    logger.error(f"❌ {username} HTTP错误: {response.status_code}")

            except FileNotFoundError:
                output = {
                    'success': False,
                    'username': username,
                    'error': '用户配置文件不存在'
                }
                print(json.dumps(output, ensure_ascii=False), flush=True)
                logger.error(f"未找到用户 {username} 的配置文件")
            except Exception as e:
                output = {
                    'success': False,
                    'username': username,
                    'error': str(e)
                }
                print(json.dumps(output, ensure_ascii=False), flush=True)
                logger.error(f"合约持仓查询失败: {e}")
                import traceback
                traceback.print_exc()

        except Exception as e:
            print(f"❌ 合约持仓查询异常: {e}", flush=True)
            logger.error(f"合约持仓查询异常: {e}")

    elif command == "open_futures":
        # 开通合约账户（使用DOM，带容错判断）
        import time  # 确保time模块可用
        try:
            logger.info(f"开始为用户 {username} 开通合约账户...")
            print(f"🚀 开始为用户 {username} 开通合约账户...", flush=True)

            # 初始化Playwright和浏览器
            result = agent._init_browser(username)
            if not result:
                output = {
                    'success': False,
                    'username': username,
                    'error': '浏览器初始化失败'
                }
                print(json.dumps(output, ensure_ascii=False), flush=True)
                return

            page = agent.page

            # 导航到合约页面
            logger.info(f"🌐 {username} 导航到合约页面...")
            page.goto("https://www.binance.com/zh-CN/futures/BTCUSDT", wait_until="domcontentloaded", timeout=30000)
            time.sleep(3)

            # 点击划转按钮（触发对话框）- 使用多种选择器尝试
            logger.info(f"🖱️ {username} 点击划转按钮...")
            transfer_button_clicked = False

            # 尝试多种选择器
            transfer_selectors = [
                'svg[aria-label="划转"].cursor-pointer',  # 精确匹配带cursor-pointer的svg
                'svg[aria-label="划转"]',  # 原选择器
                'div:has(> svg[aria-label="划转"])',  # 包含划转svg的父div
                'div.flex:has(svg[aria-label="划转"])',  # flex容器
                'span:has-text("可用") >> xpath=../.. >> svg[aria-label="划转"]',  # 从"可用"文本找到svg
                'button:has-text("划转")',  # 文本匹配button
                '[aria-label="划转"]',  # 通用aria-label
            ]

            for selector in transfer_selectors:
                try:
                    logger.info(f"🔍 {username} 尝试选择器: {selector}")
                    page.click(selector, timeout=5000)
                    time.sleep(2)
                    transfer_button_clicked = True
                    logger.info(f"✅ {username} 成功点击划转按钮（选择器: {selector}）")
                    break
                except Exception as e:
                    logger.debug(f"选择器 {selector} 失败: {e}")
                    continue

            if not transfer_button_clicked:
                logger.warning(f"⚠️ {username} 所有划转按钮选择器都失败，尝试截图保存...")
                try:
                    screenshot_path = f"/root/trading/web_service/screenshots/open_futures_failed_{username}.png"
                    page.screenshot(path=screenshot_path)
                    logger.info(f"📸 {username} 截图已保存: {screenshot_path}")
                except:
                    pass

                output = {
                    'success': False,
                    'username': username,
                    'error': f'无法找到划转按钮，已尝试 {len(transfer_selectors)} 种选择器'
                }
                print(json.dumps(output, ensure_ascii=False), flush=True)
                agent._close_browser()
                return

            # 等待对话框出现
            try:
                page.wait_for_selector('.bn-modal-wrap', timeout=5000)
                time.sleep(1)
            except Exception as e:
                logger.warning(f"⚠️ {username} 对话框未出现: {e}")
                output = {
                    'success': False,
                    'username': username,
                    'error': f'对话框未出现: {e}'
                }
                print(json.dumps(output, ensure_ascii=False), flush=True)
                agent._close_browser()
                return

            # 检查对话框标题
            try:
                modal_title_elem = page.locator('.bn-modal-header-main').first
                modal_title = modal_title_elem.text_content(timeout=3000)
                logger.info(f"🔍 {username} 检测到对话框标题: {modal_title}")
            except Exception as e:
                logger.warning(f"⚠️ {username} 无法获取对话框标题: {e}")
                modal_title = ""

            # 判断是否已开通
            if "划转" in modal_title or "Transfer" in modal_title or "transfer" in modal_title.lower():
                # ✅ 已开通合约账户
                logger.info(f"✅ {username} 合约账户已开通，无需重复开通")
                print(f"✅ {username} 合约账户已开通", flush=True)

                # 关闭对话框
                try:
                    page.click('.bn-modal-header-next[role="button"]', timeout=3000)
                    time.sleep(1)
                except:
                    pass

                output = {
                    'success': True,
                    'username': username,
                    'message': '合约账户已开通',
                    'already_opened': True
                }
                print(json.dumps(output, ensure_ascii=False), flush=True)
                agent._close_browser()

            elif "开通合约账户" in modal_title or "Open Futures Account" in modal_title:
                # ⚠️ 未开通，需要执行开通流程
                logger.info(f"⚠️ {username} 检测到未开通合约账户，开始开通流程...")
                print(f"⚠️ {username} 检测到未开通，开始开通流程...", flush=True)

                try:
                    # 创建截图目录
                    screenshot_dir = "/root/trading/web_service/screenshots/futures_open"
                    os.makedirs(screenshot_dir, exist_ok=True)

                    # 截图1：开通对话框初始状态
                    screenshot_1 = f"{screenshot_dir}/{username}_01_initial.png"
                    page.screenshot(path=screenshot_1)
                    logger.info(f"📸 {username} 截图1已保存: {screenshot_1}")

                    # 勾选服务协议 - 尝试多种选择器
                    logger.info(f"📝 {username} 勾选服务协议...")
                    terms_clicked = False
                    terms_selectors = [
                        # 直接点击checkbox input元素
                        '[data-testid="checkbox-open-dialog-futures-account-terms"] input[type="checkbox"]',
                        # 点击整个checkbox容器
                        '[data-testid="checkbox-open-dialog-futures-account-terms"]',
                        # 点击包含文本的div
                        'div.bn-checkbox:has-text("合约服务协议")',
                        # 点击label
                        'label:has-text("合约服务协议")',
                        # 点击包含完整文本的div
                        'div:has-text("我已阅读并同意《合约服务协议》")',
                        'div:has-text("我已阅读并同意")',
                    ]
                    for selector in terms_selectors:
                        try:
                            page.click(selector, timeout=3000)
                            terms_clicked = True
                            logger.info(f"✅ {username} 服务协议勾选成功（选择器: {selector}）")
                            time.sleep(0.5)  # 等待状态更新
                            break
                        except Exception as e:
                            logger.debug(f"选择器 {selector} 失败: {e}")
                            continue

                    if not terms_clicked:
                        logger.error(f"❌ {username} 无法勾选服务协议")

                    time.sleep(1)

                    # 截图2：勾选协议后
                    screenshot_2 = f"{screenshot_dir}/{username}_02_after_terms.png"
                    page.screenshot(path=screenshot_2)
                    logger.info(f"📸 {username} 截图2已保存: {screenshot_2}")

                    # 勾选风险提示 - 尝试多种选择器
                    logger.info(f"📝 {username} 勾选风险提示...")
                    risk_clicked = False
                    risk_selectors = [
                        '[data-testid="checkbox-open-dialog-futures-account-risk"]',
                        'div.bn-checkbox:has-text("高风险")',
                        'label:has-text("高风险")',
                        'div:has-text("我了解合约交易") >> nth=0',
                    ]
                    for selector in risk_selectors:
                        try:
                            page.click(selector, timeout=3000)
                            risk_clicked = True
                            logger.info(f"✅ {username} 风险提示勾选成功（选择器: {selector}）")
                            break
                        except Exception as e:
                            logger.debug(f"选择器 {selector} 失败: {e}")
                            continue

                    if not risk_clicked:
                        logger.error(f"❌ {username} 无法勾选风险提示")

                    time.sleep(1)

                    # 截图3：勾选风险提示后
                    screenshot_3 = f"{screenshot_dir}/{username}_03_after_risk.png"
                    page.screenshot(path=screenshot_3)
                    logger.info(f"📸 {username} 截图3已保存: {screenshot_3}")

                    # 验证两个复选框是否都已勾选
                    logger.info(f"🔍 {username} 验证复选框状态...")
                    terms_checkbox = page.locator('[data-testid="checkbox-open-dialog-futures-account-terms"]')
                    risk_checkbox = page.locator('[data-testid="checkbox-open-dialog-futures-account-risk"]')

                    # 打印两个checkbox元素的详细信息，对比差异
                    try:
                        logger.info(f"🔍 {username} 开始打印两个checkbox元素信息...")
                        both_checkboxes_info = page.evaluate("""
                            () => {
                                const termsCheckbox = document.querySelector('[data-testid="checkbox-open-dialog-futures-account-terms"]');
                                const riskCheckbox = document.querySelector('[data-testid="checkbox-open-dialog-futures-account-risk"]');

                                const getCheckboxInfo = (checkbox, name) => {
                                    if (!checkbox) return {error: name + ' not found'};
                                    const parent = checkbox.parentElement;
                                    return {
                                        name: name,
                                        tag: checkbox.tagName,
                                        class: checkbox.className,
                                        aria_checked: checkbox.getAttribute('aria-checked'),
                                        tabindex: checkbox.getAttribute('tabindex'),
                                        role: checkbox.getAttribute('role'),
                                        html: checkbox.outerHTML.substring(0, 600),
                                        parent_tag: parent ? parent.tagName : null,
                                        parent_class: parent ? parent.className : null
                                    };
                                };

                                return {
                                    terms: getCheckboxInfo(termsCheckbox, '服务协议'),
                                    risk: getCheckboxInfo(riskCheckbox, '风险提示')
                                };
                            }
                        """)

                        logger.info(f"📋 {username} ===== 服务协议Checkbox =====")
                        terms_info = both_checkboxes_info.get('terms', {})
                        for key, value in terms_info.items():
                            logger.info(f"  {key}: {value}")

                        logger.info(f"📋 {username} ===== 风险提示Checkbox =====")
                        risk_info = both_checkboxes_info.get('risk', {})
                        for key, value in risk_info.items():
                            logger.info(f"  {key}: {value}")
                    except Exception as e:
                        logger.error(f"❌ {username} 获取checkbox信息失败: {e}")

                    terms_checked = terms_checkbox.get_attribute('aria-checked') == 'true' if terms_checkbox.count() > 0 else False
                    risk_checked = risk_checkbox.get_attribute('aria-checked') == 'true' if risk_checkbox.count() > 0 else False

                    logger.info(f"🔍 {username} 服务协议已勾选: {terms_checked}")
                    logger.info(f"🔍 {username} 风险提示已勾选: {risk_checked}")

                    # 如果服务协议未勾选，尝试多种方法
                    if not terms_checked:
                        logger.warning(f"⚠️ {username} 服务协议未勾选，尝试强制勾选...")

                        # 方法1：强制点击
                        force_click_selectors = [
                            '[data-testid="checkbox-open-dialog-futures-account-terms"] input[type="checkbox"]',
                            '[data-testid="checkbox-open-dialog-futures-account-terms"]',
                            'div:has-text("我已阅读并同意币安合约服务协议")',
                            'div:has-text("我已阅读并同意《合约服务协议》")',
                            'div:has-text("我已阅读并同意")',
                        ]
                        force_clicked = False
                        for selector in force_click_selectors:
                            try:
                                page.locator(selector).first.click(force=True, timeout=3000)
                                time.sleep(0.5)
                                logger.info(f"✅ {username} 强制点击服务协议完成（选择器: {selector}）")
                                force_clicked = True
                                break
                            except Exception as e:
                                logger.debug(f"强制点击选择器 {selector} 失败: {e}")
                                continue

                        # 验证强制点击是否成功
                        time.sleep(0.5)
                        terms_checked_after_force = terms_checkbox.get_attribute('aria-checked') == 'true' if terms_checkbox.count() > 0 else False

                        # 方法2：如果还是未勾选，尝试点击文字部分或使用JavaScript模拟真实点击
                        if not terms_checked_after_force:
                            logger.warning(f"⚠️ {username} 强制点击后仍未勾选，尝试点击文字部分...")

                            # 方法2A: 点击包含"我已阅读并同意"文字的部分
                            text_click_success = False
                            text_selectors = [
                                'text=我已阅读并同意币安合约服务协议',
                                'text=我已阅读并同意',
                                '[data-testid="checkbox-open-dialog-futures-account-terms"] >> text=我已',
                            ]
                            for selector in text_selectors:
                                try:
                                    page.click(selector, timeout=3000, force=True)
                                    time.sleep(0.5)
                                    logger.info(f"✅ {username} 点击文字部分成功（选择器: {selector}）")
                                    text_click_success = True
                                    break
                                except Exception as e:
                                    logger.debug(f"点击文字选择器 {selector} 失败: {e}")
                                    continue

                            # 方法2B: 如果点击文字也失败，使用JavaScript模拟真实点击事件
                            if not text_click_success:
                                logger.warning(f"⚠️ {username} 点击文字失败，尝试JavaScript模拟点击...")
                                try:
                                    js_code = """
                                    const checkbox = document.querySelector('[data-testid="checkbox-open-dialog-futures-account-terms"]');
                                    if (checkbox) {
                                        // 模拟真实的鼠标点击事件
                                        const clickEvent = new MouseEvent('click', {
                                            view: window,
                                            bubbles: true,
                                            cancelable: true
                                        });
                                        checkbox.dispatchEvent(clickEvent);
                                        console.log('✅ 已触发checkbox的click事件');
                                    }
                                    """
                                    page.evaluate(js_code)
                                    time.sleep(1)
                                    logger.info(f"✅ {username} 使用JavaScript模拟点击完成")
                                except Exception as e:
                                    logger.error(f"❌ {username} JavaScript模拟点击失败: {e}")

                        # 再次验证
                        time.sleep(0.5)
                        terms_checked_after_force = terms_checkbox.get_attribute('aria-checked') == 'true' if terms_checkbox.count() > 0 else False
                        logger.info(f"🔍 {username} 强制勾选后服务协议状态: {terms_checked_after_force}")

                        # 截图：强制勾选后
                        screenshot_force = f"{screenshot_dir}/{username}_02b_after_force_click.png"
                        page.screenshot(path=screenshot_force)
                        logger.info(f"📸 {username} 强制勾选后截图已保存: {screenshot_force}")

                    # 检查按钮状态
                    button = page.locator('[data-testid="button-open-dialog-futures-account"]')
                    is_disabled = button.get_attribute('aria-disabled')
                    button_text = button.text_content()
                    logger.info(f"🔍 {username} 按钮状态: aria-disabled={is_disabled}, 文本='{button_text}'")

                    # 点击立即开通按钮
                    logger.info(f"🚀 {username} 点击立即开通...")
                    page.click('[data-testid="button-open-dialog-futures-account"]', timeout=5000)

                    # 截图4：点击开通按钮后
                    screenshot_4 = f"{screenshot_dir}/{username}_04_after_click.png"
                    page.screenshot(path=screenshot_4)
                    logger.info(f"📸 {username} 截图4已保存: {screenshot_4}")

                    # 等待成功对话框
                    logger.info(f"⏳ {username} 等待开通结果...")
                    try:
                        page.wait_for_selector('.t-headline5:has-text("账户开通成功")', timeout=15000)
                        logger.info(f"✅ {username} 合约账户开通成功")
                        print(f"✅ {username} 合约账户开通成功", flush=True)

                        # 关闭成功对话框
                        time.sleep(1)
                        try:
                            page.click('.bn-modal-header-next[role="button"]', timeout=3000)
                            time.sleep(1)
                        except:
                            pass

                        output = {
                            'success': True,
                            'username': username,
                            'message': '合约账户开通成功',
                            'already_opened': False
                        }
                        print(json.dumps(output, ensure_ascii=False), flush=True)

                    except Exception as e:
                        logger.error(f"❌ {username} 等待开通成功对话框超时: {e}")
                        output = {
                            'success': False,
                            'username': username,
                            'error': f'开通超时或失败: {e}'
                        }
                        print(json.dumps(output, ensure_ascii=False), flush=True)

                except Exception as e:
                    logger.error(f"❌ {username} 开通流程失败: {e}")
                    output = {
                        'success': False,
                        'username': username,
                        'error': f'开通流程失败: {e}'
                    }
                    print(json.dumps(output, ensure_ascii=False), flush=True)

                agent._close_browser()

            else:
                # ❌ 未知状态
                logger.error(f"❌ {username} 未知对话框标题: {modal_title}")
                output = {
                    'success': False,
                    'username': username,
                    'error': f'未知对话框: {modal_title}'
                }
                print(json.dumps(output, ensure_ascii=False), flush=True)
                agent._close_browser()

        except Exception as e:
            logger.error(f"❌ {username} 开通合约账户异常: {e}")
            output = {
                'success': False,
                'username': username,
                'error': str(e)
            }
            print(json.dumps(output, ensure_ascii=False), flush=True)
            import traceback
            traceback.print_exc()
            try:
                agent._close_browser()
            except:
                pass

    elif command == "transfer":
        # 资金划转（使用API）
        if len(sys.argv) < 5:
            print("用法: python web_trading_agent.py transfer <用户名> <划转类型> <金额>", flush=True)
            print("划转类型: CARD_FUTURE (资金→合约), MAIN_FUTURE (现货→合约), MAIN_CARD (现货→资金), FUTURE_CARD (合约→资金), CARD_MAIN (资金→现货), FUTURE_MAIN (合约→现货)", flush=True)
            return

        username = sys.argv[2]
        kind_type = sys.argv[3].upper()
        amount = sys.argv[4]

        try:
            logger.info(f"开始划转 {username}: {amount} USDT ({kind_type})")
            print(f"💸 开始划转 {username}: {amount} USDT ({kind_type})...", flush=True)

            # 验证划转类型
            valid_types = ["CARD_FUTURE", "MAIN_FUTURE", "MAIN_CARD", "FUTURE_CARD", "CARD_MAIN", "FUTURE_MAIN"]
            if kind_type not in valid_types:
                output = {
                    'success': False,
                    'username': username,
                    'error': f'无效的划转类型: {kind_type}，支持: {", ".join(valid_types)}'
                }
                print(json.dumps(output, ensure_ascii=False), flush=True)
                return

            # 加载用户配置
            config_file = f"/root/new_account_headers_{username}.txt"
            try:
                with open(config_file, 'r', encoding='utf-8') as f:
                    content = f.read()

                # 解析headers和cookies
                headers = {}
                cookies = {}
                lines = content.strip().split('\n')

                i = 0
                while i < len(lines):
                    line = lines[i].strip()
                    if line and ':' in line and not line.startswith(':'):
                        key = line.rstrip(':').strip()
                        i += 1
                        if i < len(lines):
                            value = lines[i].strip()
                            if key.lower() == 'cookie':
                                # 解析cookies
                                cookie_pairs = value.split(';')
                                for pair in cookie_pairs:
                                    if '=' in pair:
                                        cookie_name, cookie_value = pair.split('=', 1)
                                        cookies[cookie_name.strip()] = cookie_value.strip()
                            else:
                                headers[key.lower()] = value
                    i += 1

                # 创建session
                session = requests.Session()
                session.headers.update(headers)
                for cookie_name, cookie_value in cookies.items():
                    session.cookies.set(cookie_name, cookie_value, domain='.binance.com')

                # 调用划转API
                url = "https://www.binance.com/bapi/asset/v1/private/asset-service/wallet/transfer"
                payload = {
                    "asset": "USDT",
                    "amount": str(amount),
                    "kindType": kind_type
                }

                logger.info(f"📤 {username} 调用划转API: {payload}")
                response = session.post(url, json=payload, timeout=10)

                if response.status_code == 200:
                    result = response.json()
                    if result.get('success') or result.get('code') == '000000':
                        output = {
                            'success': True,
                            'username': username,
                            'amount': amount,
                            'kindType': kind_type,
                            'message': '划转成功',
                            'timestamp': datetime.now().isoformat()
                        }
                        print(json.dumps(output, ensure_ascii=False), flush=True)
                        logger.info(f"✅ {username} 划转成功: {amount} USDT ({kind_type})")
                    else:
                        error_msg = result.get('message') or result.get('msg', '未知错误')
                        output = {
                            'success': False,
                            'username': username,
                            'error': f'API返回失败: {error_msg}'
                        }
                        print(json.dumps(output, ensure_ascii=False), flush=True)
                        logger.error(f"❌ {username} 划转失败: {error_msg}")
                else:
                    output = {
                        'success': False,
                        'username': username,
                        'error': f'HTTP请求失败: {response.status_code}'
                    }
                    print(json.dumps(output, ensure_ascii=False), flush=True)
                    logger.error(f"❌ {username} HTTP错误: {response.status_code}")

            except FileNotFoundError:
                output = {
                    'success': False,
                    'username': username,
                    'error': '用户配置文件不存在'
                }
                print(json.dumps(output, ensure_ascii=False), flush=True)
                logger.error(f"未找到用户 {username} 的配置文件")
            except Exception as e:
                output = {
                    'success': False,
                    'username': username,
                    'error': str(e)
                }
                print(json.dumps(output, ensure_ascii=False), flush=True)
                logger.error(f"划转失败: {e}")
                import traceback
                traceback.print_exc()

        except Exception as e:
            print(f"❌ 划转异常: {e}", flush=True)
            logger.error(f"划转异常: {e}")

    elif command == "open_position":
        # 合约开仓（使用DOM操作）
        if len(sys.argv) < 5:
            print("用法: python web_trading_agent.py open_position <用户名> <交易对> <方向> <金额>", flush=True)
            print("方向: LONG (做多) 或 SHORT (做空)", flush=True)
            print("示例: python web_trading_agent.py open_position user1 BTCUSDT LONG 10", flush=True)
            return

        username = sys.argv[2]
        symbol = sys.argv[3].upper()
        direction = sys.argv[4].upper()  # LONG or SHORT
        amount = sys.argv[5]

        try:
            import time
            logger.info(f"开始开仓 {username}: {symbol} {direction} {amount} USDT")
            print(f"🔄 开始开仓 {username}: {symbol} {direction} {amount} USDT...", flush=True)

            # 验证方向
            if direction not in ["LONG", "SHORT"]:
                output = {
                    'success': False,
                    'username': username,
                    'error': f'无效的方向: {direction}，支持: LONG, SHORT'
                }
                print(json.dumps(output, ensure_ascii=False), flush=True)
                return

            # 验证金额
            try:
                amount_float = float(amount)
                if amount_float <= 0:
                    output = {'success': False, 'username': username, 'error': '金额必须大于0'}
                    print(json.dumps(output, ensure_ascii=False), flush=True)
                    return
            except ValueError:
                output = {'success': False, 'username': username, 'error': '金额格式错误'}
                print(json.dumps(output, ensure_ascii=False), flush=True)
                return

            # 初始化浏览器
            agent = WebTradingAgent()
            result = agent._init_browser(username)
            if not result:
                output = {'success': False, 'username': username, 'error': '浏览器初始化失败'}
                print(json.dumps(output, ensure_ascii=False), flush=True)
                return

            page = agent.page
            logger.info(f"🌐 浏览器初始化成功")

            # 导航到合约页面
            futures_url = f"https://www.binance.com/zh-CN/futures/{symbol}"
            logger.info(f"导航到合约页面: {futures_url}")
            page.goto(futures_url, wait_until="domcontentloaded", timeout=30000)
            time.sleep(3)  # 等待页面完全加载

            # 1. 确保选择市价单
            logger.info("步骤1: 选择市价单")
            try:
                market_tab = page.locator('[data-tab-key="MARKET"]').first
                is_selected = market_tab.get_attribute('aria-selected')
                if is_selected != 'true':
                    logger.info("市价单未选中，点击选择")
                    market_tab.click()
                    time.sleep(1)
                else:
                    logger.info("市价单已选中")
            except Exception as e:
                logger.warning(f"选择市价单失败: {e}，继续执行")

            # 2. 设置订单金额为USDT模式
            logger.info("步骤2: 设置订单金额为USDT模式")
            try:
                # 找到单位选择器（可能显示币种名或USDT）
                unit_selector = page.locator('.flex.text-PrimaryText.t-body4.items-center.cursor-pointer').filter(has_text='USDT').or_(
                    page.locator('.flex.text-PrimaryText.t-body4.items-center.cursor-pointer').filter(has=page.locator('svg'))
                ).first

                # 点击打开bubble
                unit_selector.click()
                time.sleep(1)

                # 检查USDT选项是否已选中
                usdt_checkbox = page.locator('[role="checkbox"]').filter(has_text='USDT').first
                is_checked = usdt_checkbox.get_attribute('aria-checked')

                if is_checked != 'true':
                    logger.info("USDT未选中，点击选择")
                    usdt_checkbox.click()
                    time.sleep(0.5)
                else:
                    logger.info("USDT已选中")

                # 确保选择"订单金额"而不是"初始保证金"
                order_amount_radio = page.locator('[role="radio"]').filter(has_text='订单金额').first
                is_radio_checked = order_amount_radio.get_attribute('aria-checked')

                if is_radio_checked != 'true':
                    logger.info("订单金额未选中，点击选择")
                    order_amount_radio.click()
                    time.sleep(0.5)
                else:
                    logger.info("订单金额已选中")

                # 点击页面其他地方关闭bubble
                page.click('body')
                time.sleep(0.5)

            except Exception as e:
                logger.warning(f"设置USDT模式失败: {e}，继续执行")

            # 3. 输入金额
            logger.info(f"步骤3: 输入金额 {amount}")
            try:
                # 找到金额输入框（后缀显示USDT的输入框）
                amount_input = page.locator('.bn-textField-input[inputmode="numeric"]').filter(
                    has=page.locator('xpath=following-sibling::div[contains(@class, "bn-textField-suffix")]//*[contains(text(), "USDT")]')
                ).first

                # 如果上面找不到，使用更通用的方法
                if amount_input.count() == 0:
                    amount_input = page.locator('.bn-textField-input[inputmode="numeric"]').nth(0)

                amount_input.click()
                amount_input.fill('')
                time.sleep(0.3)
                amount_input.fill(amount)
                time.sleep(0.5)
                logger.info(f"✅ 金额输入成功: {amount}")

            except Exception as e:
                output = {'success': False, 'username': username, 'error': f'输入金额失败: {e}'}
                print(json.dumps(output, ensure_ascii=False), flush=True)
                return

            # 4. 点击开多或开空按钮
            logger.info(f"步骤4: 点击{'开多' if direction == 'LONG' else '开空'}按钮")
            try:
                if direction == "LONG":
                    open_button = page.locator('.bn-button__buy').filter(has_text='开多').first
                    button_text = "开多"
                else:  # SHORT
                    open_button = page.locator('.bn-button__sell').filter(has_text='开空').first
                    button_text = "开空"

                open_button.click()
                logger.info(f"✅ 点击{button_text}按钮成功")
                time.sleep(2)  # 等待订单提交

            except Exception as e:
                output = {'success': False, 'username': username, 'error': f'点击{button_text}按钮失败: {e}'}
                print(json.dumps(output, ensure_ascii=False), flush=True)
                return

            # 5. 检查是否成功（可以通过检查是否有错误提示或持仓是否增加）
            logger.info("步骤5: 检查开仓结果")
            time.sleep(2)

            # 简单检查：如果没有明显的错误提示，认为成功
            output = {
                'success': True,
                'username': username,
                'symbol': symbol,
                'direction': direction,
                'amount': amount,
                'message': f'开仓命令已执行: {direction} {symbol} {amount} USDT',
                'timestamp': time.strftime('%Y-%m-%d %H:%M:%S')
            }
            print(json.dumps(output, ensure_ascii=False), flush=True)
            logger.info(f"✅ {username} 开仓成功: {direction} {symbol} {amount} USDT")

            # 关闭浏览器
            try:
                agent._close_browser()
            except:
                pass

        except Exception as e:
            print(f"❌ 开仓异常: {e}", flush=True)
            logger.error(f"开仓异常: {e}")
            import traceback
            logger.error(traceback.format_exc())
            output = {'success': False, 'username': username, 'error': str(e)}
            print(json.dumps(output, ensure_ascii=False), flush=True)
            try:
                agent._close_browser()
            except:
                pass

    elif command == "close_position":
        # 合约平仓（使用DOM操作）
        if len(sys.argv) < 4:
            print("用法: python web_trading_agent.py close_position <用户名> <交易对>", flush=True)
            print("示例: python web_trading_agent.py close_position user1 BTCUSDT", flush=True)
            return

        username = sys.argv[2]
        symbol = sys.argv[3].upper()

        try:
            import time
            logger.info(f"开始平仓 {username}: {symbol}")
            print(f"🔄 开始平仓 {username}: {symbol}...", flush=True)

            # 初始化浏览器
            agent = WebTradingAgent()
            result = agent._init_browser(username)
            if not result:
                output = {'success': False, 'username': username, 'error': '浏览器初始化失败'}
                print(json.dumps(output, ensure_ascii=False), flush=True)
                return

            page = agent.page
            logger.info(f"🌐 浏览器初始化成功")

            # 导航到合约页面
            futures_url = f"https://www.binance.com/zh-CN/futures/{symbol}"
            logger.info(f"导航到合约页面: {futures_url}")
            page.goto(futures_url, wait_until="domcontentloaded", timeout=30000)
            time.sleep(3)  # 等待页面完全加载

            # 在持仓列表中找到对应的交易对
            logger.info(f"查找持仓: {symbol}")
            try:
                # 等待持仓列表加载（重试最多3次）
                position_row = None
                for attempt in range(3):
                    logger.info(f"尝试查找持仓 (第{attempt+1}次)")
                    time.sleep(2)  # 等待页面刷新

                    # 找到包含交易对名称的持仓行
                    position_row = page.locator('.list-item-container').filter(has_text=symbol).first

                    if position_row.count() > 0:
                        logger.info(f"✅ 找到持仓: {symbol}")
                        break
                    else:
                        logger.info(f"⚠️ 第{attempt+1}次未找到持仓，等待中...")

                if position_row is None or position_row.count() == 0:
                    output = {'success': False, 'username': username, 'error': f'未找到 {symbol} 的持仓（已重试3次）'}
                    print(json.dumps(output, ensure_ascii=False), flush=True)
                    logger.warning(f"未找到 {symbol} 的持仓")
                    try:
                        agent._close_browser()
                    except:
                        pass
                    return

                # 在该行中找到"市价"按钮
                market_close_button = position_row.locator('.bn-button__text__yellow').filter(has_text='市价').first

                if market_close_button.count() == 0:
                    output = {'success': False, 'username': username, 'error': f'未找到市价平仓按钮'}
                    print(json.dumps(output, ensure_ascii=False), flush=True)
                    return

                # 点击市价平仓按钮
                logger.info("点击市价平仓按钮")
                market_close_button.click()
                time.sleep(2)  # 等待平仓完成

                logger.info(f"✅ {username} 平仓成功: {symbol}")
                output = {
                    'success': True,
                    'username': username,
                    'symbol': symbol,
                    'message': f'平仓命令已执行: {symbol}',
                    'timestamp': time.strftime('%Y-%m-%d %H:%M:%S')
                }
                print(json.dumps(output, ensure_ascii=False), flush=True)

                # 关闭浏览器
                try:
                    agent._close_browser()
                except:
                    pass

            except Exception as e:
                output = {'success': False, 'username': username, 'error': f'平仓操作失败: {e}'}
                print(json.dumps(output, ensure_ascii=False), flush=True)
                logger.error(f"平仓操作失败: {e}")
                try:
                    agent._close_browser()
                except:
                    pass
                return

        except Exception as e:
            print(f"❌ 平仓异常: {e}", flush=True)
            logger.error(f"平仓异常: {e}")
            import traceback
            logger.error(traceback.format_exc())
            output = {'success': False, 'username': username, 'error': str(e)}
            print(json.dumps(output, ensure_ascii=False), flush=True)
            try:
                agent._close_browser()
            except:
                pass

    elif command == "buy_spot":
        # 现货买入（使用DOM操作）
        import time
        try:
            symbol = sys.argv[3] if len(sys.argv) > 3 else ""
            amount = sys.argv[4] if len(sys.argv) > 4 else ""

            if not symbol or not amount:
                print(f"❌ 参数错误: 需要提供symbol和amount", flush=True)
                output = {'success': False, 'username': username, 'error': '缺少必要参数'}
                print(json.dumps(output, ensure_ascii=False), flush=True)
                return

            logger.info(f"开始为用户 {username} 买入现货 {symbol} {amount} USDT...")
            print(f"🚀 开始为用户 {username} 买入现货 {symbol} {amount} USDT...", flush=True)

            # 初始化浏览器
            result = agent._init_browser(username)
            if not result:
                output = {'success': False, 'username': username, 'error': '浏览器初始化失败'}
                print(json.dumps(output, ensure_ascii=False), flush=True)
                return

            try:
                page = agent.page

                # 导航到现货交易页面
                logger.info(f"🌐 {username} 导航到 {symbol} 现货页面...")
                page.goto(f"https://www.binance.com/zh-CN/trade/{symbol}?type=spot", wait_until="domcontentloaded", timeout=30000)
                time.sleep(3)

                # 强制点击"市价"tab
                logger.info(f"📋 {username} 切换到市价交易...")
                market_tab = page.locator('.trade-common-link').filter(has_text='市价').first
                if market_tab.count() > 0:
                    # 获取当前状态
                    current_class = market_tab.get_attribute('class') or ''
                    logger.info(f"当前市价tab的class: {current_class}")

                    # 强制点击，不管当前状态
                    market_tab.click()
                    time.sleep(1)

                    # 验证是否切换成功
                    new_class = market_tab.get_attribute('class') or ''
                    logger.info(f"点击后市价tab的class: {new_class}")
                    if 'active' in new_class:
                        logger.info(f"✅ {username} 成功切换到市价模式")
                    else:
                        logger.warning(f"⚠️ {username} 可能未成功切换到市价模式")
                else:
                    logger.error(f"❌ {username} 未找到市价tab")

                # 找到买入表单的成交额输入框
                buy_total_input = page.locator('#FormRow-BUY-total').first

                # 检查suffix是否为USDT
                logger.info(f"🔍 {username} 检查成交额单位...")
                buy_form = page.locator('#autoFormBUY').first
                suffix_element = buy_form.locator('.bn-textField-suffix').filter(has=page.locator('text=USDT')).or_(buy_form.locator('.bn-textField-suffix').filter(has=page.locator('text=/^(?!USDT).*/'))).first

                # 检查suffix的文本
                suffix_text = ""
                try:
                    # 找到买入表单中成交额那一行的suffix
                    total_row = buy_form.locator('.bn-formItem.orderform-formrow.total').first
                    if total_row.count() > 0:
                        suffix_div = total_row.locator('.bn-textField-suffix').first
                        if suffix_div.count() > 0:
                            suffix_text = suffix_div.inner_text().strip()
                            logger.info(f"当前suffix: {suffix_text}")
                except Exception as e:
                    logger.warning(f"检查suffix失败: {e}")

                # 如果suffix不是纯USDT，需要点击切换
                if suffix_text and "USDT" not in suffix_text.split()[0]:
                    logger.info(f"⚠️ {username} 成交额单位不是USDT，需要切换...")
                    try:
                        # 点击suffix中的下拉箭头
                        suffix_dropdown = total_row.locator('.bn-textField-suffix .bn-tooltips-wrap').first
                        if suffix_dropdown.count() > 0:
                            suffix_dropdown.click()
                            time.sleep(0.5)
                            # 选择USDT选项（在弹出的菜单中）
                            # 这里可能需要根据实际的DOM结构调整
                            logger.info(f"已点击下拉菜单")
                    except Exception as e:
                        logger.warning(f"切换单位失败: {e}")

                # 输入买入金额
                logger.info(f"💰 {username} 输入买入金额 {amount} USDT...")
                buy_total_input.fill(amount)
                time.sleep(0.5)

                # 点击买入按钮
                logger.info(f"🔘 {username} 点击买入按钮...")
                buy_button = page.locator('button.bn-button__buy[data-testid="button-spot-buy"]').first
                if buy_button.count() == 0:
                    # 备用定位器
                    buy_button = page.locator('button.bn-button__buy').filter(has_text='买入').first

                if buy_button.count() > 0:
                    buy_button.click()
                    time.sleep(2)

                    logger.info(f"✅ {username} 买入操作已执行")
                    output = {
                        'success': True,
                        'username': username,
                        'message': f'买入 {symbol} {amount} USDT 成功'
                    }
                    print(json.dumps(output, ensure_ascii=False), flush=True)
                else:
                    logger.error(f"❌ {username} 未找到买入按钮")
                    output = {'success': False, 'username': username, 'error': '未找到买入按钮'}
                    print(json.dumps(output, ensure_ascii=False), flush=True)

                agent._close_browser()

            except Exception as e:
                logger.error(f"❌ {username} 买入现货异常: {e}")
                output = {'success': False, 'username': username, 'error': f'买入异常: {e}'}
                print(json.dumps(output, ensure_ascii=False), flush=True)
                try:
                    agent._close_browser()
                except:
                    pass
                return

        except Exception as e:
            print(f"❌ 买入现货异常: {e}", flush=True)
            logger.error(f"买入现货异常: {e}")
            import traceback
            traceback.print_exc()
            try:
                agent._close_browser()
            except:
                pass

    elif command == "sell_spot":
        # 现货卖出（使用DOM操作）
        import time
        try:
            symbol = sys.argv[3] if len(sys.argv) > 3 else ""

            if not symbol:
                print(f"❌ 参数错误: 需要提供symbol", flush=True)
                output = {'success': False, 'username': username, 'error': '缺少必要参数'}
                print(json.dumps(output, ensure_ascii=False), flush=True)
                return

            logger.info(f"开始为用户 {username} 卖出现货 {symbol}...")
            print(f"🚀 开始为用户 {username} 卖出现货 {symbol}...", flush=True)

            # 初始化浏览器
            result = agent._init_browser(username)
            if not result:
                output = {'success': False, 'username': username, 'error': '浏览器初始化失败'}
                print(json.dumps(output, ensure_ascii=False), flush=True)
                return

            try:
                page = agent.page

                # 导航到现货交易页面
                logger.info(f"🌐 {username} 导航到 {symbol} 现货页面...")
                page.goto(f"https://www.binance.com/zh-CN/trade/{symbol}?type=spot", wait_until="domcontentloaded", timeout=30000)
                time.sleep(3)

                # 强制点击"市价"tab
                logger.info(f"📋 {username} 切换到市价交易...")
                market_tab = page.locator('.trade-common-link').filter(has_text='市价').first
                if market_tab.count() > 0:
                    # 获取当前状态
                    current_class = market_tab.get_attribute('class') or ''
                    logger.info(f"当前市价tab的class: {current_class}")

                    # 强制点击，不管当前状态
                    market_tab.click()
                    time.sleep(1)

                    # 验证是否切换成功
                    new_class = market_tab.get_attribute('class') or ''
                    logger.info(f"点击后市价tab的class: {new_class}")
                    if 'active' in new_class:
                        logger.info(f"✅ {username} 成功切换到市价模式")
                    else:
                        logger.warning(f"⚠️ {username} 可能未成功切换到市价模式")
                else:
                    logger.error(f"❌ {username} 未找到市价tab")

                # 找到卖出表单的滑块，拖动到100%
                logger.info(f"📊 {username} 设置卖出数量为最大...")
                sell_form = page.locator('#autoFormSELL').first
                slider = sell_form.locator('.bn-slider').first

                if slider.count() > 0:
                    # 获取滑块元素
                    slider_element = slider.element_handle()
                    if slider_element:
                        # 获取滑块的边界框
                        box = slider_element.bounding_box()
                        if box:
                            # 点击滑块的最右端（100%位置）
                            page.mouse.click(box['x'] + box['width'] - 5, box['y'] + box['height'] / 2)
                            time.sleep(0.5)
                            logger.info(f"已将滑块拖到最大")
                        else:
                            # 备用方法：直接设置滑块value属性
                            page.evaluate("(element) => { element.value = 100; element.dispatchEvent(new Event('input', { bubbles: true })); element.dispatchEvent(new Event('change', { bubbles: true })); }", slider_element)
                            time.sleep(0.5)
                    else:
                        logger.warning(f"⚠️ {username} 无法获取滑块元素")
                else:
                    logger.warning(f"⚠️ {username} 未找到滑块")

                # 点击卖出按钮
                logger.info(f"🔘 {username} 点击卖出按钮...")
                sell_button = page.locator('button.bn-button__sell[data-testid="button-spot-sell"]').first
                if sell_button.count() == 0:
                    # 备用定位器
                    sell_button = page.locator('button.bn-button__sell').filter(has_text='卖出').first

                if sell_button.count() > 0:
                    sell_button.click()
                    time.sleep(2)

                    logger.info(f"✅ {username} 卖出操作已执行")
                    output = {
                        'success': True,
                        'username': username,
                        'message': f'卖出 {symbol} 成功'
                    }
                    print(json.dumps(output, ensure_ascii=False), flush=True)
                else:
                    logger.error(f"❌ {username} 未找到卖出按钮")
                    output = {'success': False, 'username': username, 'error': '未找到卖出按钮'}
                    print(json.dumps(output, ensure_ascii=False), flush=True)

                agent._close_browser()

            except Exception as e:
                logger.error(f"❌ {username} 卖出现货异常: {e}")
                output = {'success': False, 'username': username, 'error': f'卖出异常: {e}'}
                print(json.dumps(output, ensure_ascii=False), flush=True)
                try:
                    agent._close_browser()
                except:
                    pass
                return

        except Exception as e:
            print(f"❌ 卖出现货异常: {e}", flush=True)
            logger.error(f"卖出现货异常: {e}")
            import traceback
            traceback.print_exc()
            try:
                agent._close_browser()
            except:
                pass

    elif command == "open_spot":
        # 开通现货交易（使用DOM，带容错判断）
        import time  # 确保time模块可用
        try:
            logger.info(f"开始为用户 {username} 开通现货交易...")
            print(f"🚀 开始为用户 {username} 开通现货交易...", flush=True)

            # 初始化Playwright和浏览器
            result = agent._init_browser(username)
            if not result:
                output = {
                    'success': False,
                    'username': username,
                    'error': '浏览器初始化失败'
                }
                print(json.dumps(output, ensure_ascii=False), flush=True)
                return

            page = agent.page

            # 导航到现货页面（使用一个常见的种子代币页面）
            logger.info(f"🌐 {username} 导航到现货页面...")
            page.goto("https://www.binance.com/zh-CN/trade/XPL_USDT?type=spot", wait_until="domcontentloaded", timeout=30000)
            time.sleep(3)

            # 检查是否有弹窗
            logger.info(f"🔍 {username} 检查是否需要开通...")
            try:
                # 等待弹窗或页面加载
                time.sleep(2)

                # 检查是否有"种子"弹窗
                modal = page.locator('.bn-modal-wrap[role="dialog"]')

                if modal.count() == 0:
                    # ✅ 没有弹窗，说明已开通
                    logger.info(f"✅ {username} 现货交易已开通，无需重复开通")
                    print(f"✅ {username} 现货交易已开通", flush=True)

                    output = {
                        'success': True,
                        'username': username,
                        'message': '现货交易已开通',
                        'already_opened': True,
                        'timestamp': time.strftime('%Y-%m-%d %H:%M:%S')
                    }
                    print(json.dumps(output, ensure_ascii=False), flush=True)

                    # 关闭浏览器
                    try:
                        agent._close_browser()
                    except:
                        pass
                    return

                logger.info(f"⚠️ {username} 检测到种子弹窗，开始开通流程")

                # 截图并获取所有radio选项的文字
                screenshot_dir = "/root/trading/web_service/screenshots/spot_open"
                os.makedirs(screenshot_dir, exist_ok=True)
                screenshot_seed = f"{screenshot_dir}/{username}_seed_dialog.png"
                page.screenshot(path=screenshot_seed)
                logger.info(f"📸 {username} 种子弹窗截图已保存: {screenshot_seed}")

                # 获取所有radio选项的文字
                try:
                    radio_texts = page.evaluate("""
                        () => {
                            const radios = document.querySelectorAll('.bn-radio');
                            return Array.from(radios).map((radio, index) => ({
                                index: index,
                                text: radio.textContent.trim()
                            }));
                        }
                    """)
                    logger.info(f"📋 {username} 页面上的所有Radio选项:")
                    for radio in radio_texts:
                        logger.info(f"  [{radio['index']}] {radio['text']}")
                except Exception as e:
                    logger.error(f"❌ {username} 获取radio文字失败: {e}")

                # 点击第一个问题的"是"选项（使用更宽松的匹配）
                logger.info(f"🖱️ {username} 回答第一个问题...")
                try:
                    # 尝试多个匹配模式
                    first_selectors = [
                        '.bn-radio:has-text("是的，我知道标有"种子"的项目可能比其他上市代币具有更高的波动性")',
                        'text=是的，我知道',
                        '.bn-radio >> text=是的',
                    ]
                    clicked = False
                    for selector in first_selectors:
                        try:
                            page.click(selector, timeout=5000)
                            logger.info(f"✅ {username} 第一个问题点击成功（选择器: {selector}）")
                            clicked = True
                            break
                        except:
                            continue
                    if not clicked:
                        logger.warning(f"⚠️ {username} 所有第一个问题选择器均失败")
                    time.sleep(1)
                except Exception as e:
                    logger.warning(f"⚠️ {username} 点击第一个问题失败: {e}")

                # 点击第二个问题的"是"选项（使用更宽松的匹配）
                logger.info(f"🖱️ {username} 回答第二个问题...")
                try:
                    second_selectors = [
                        '.bn-radio:has-text("是，我知道交易标有"种子"标签的代币，可能会蒙受部分或全部本金损失")',
                        'text=是，我知道交易',
                        '.bn-radio >> text=是，我知道',
                    ]
                    clicked = False
                    for selector in second_selectors:
                        try:
                            page.click(selector, timeout=5000)
                            logger.info(f"✅ {username} 第二个问题点击成功（选择器: {selector}）")
                            clicked = True
                            break
                        except:
                            continue
                    if not clicked:
                        logger.warning(f"⚠️ {username} 所有第二个问题选择器均失败")
                    time.sleep(1)
                except Exception as e:
                    logger.warning(f"⚠️ {username} 点击第二个问题失败: {e}")

                # 点击"我已阅读并同意币安使用条款"checkbox（像合约一样点击文字）
                logger.info(f"🖱️ {username} 同意使用条款...")
                terms_clicked = False
                terms_selectors = [
                    'text=我已阅读并同意币安使用条款',
                    'text=我已阅读并同意',
                    '.bn-checkbox >> text=我已阅读',
                    '.bn-checkbox:has-text("我已阅读并同意")',
                ]
                for selector in terms_selectors:
                    try:
                        page.click(selector, timeout=5000, force=True)
                        logger.info(f"✅ {username} 使用条款勾选成功（选择器: {selector}）")
                        terms_clicked = True
                        break
                    except Exception as e:
                        logger.debug(f"使用条款选择器 {selector} 失败: {e}")
                        continue

                if not terms_clicked:
                    logger.warning(f"⚠️ {username} 所有使用条款选择器均失败")

                time.sleep(1)

                # 截图验证
                screenshot_after_terms = f"{screenshot_dir}/{username}_after_terms.png"
                page.screenshot(path=screenshot_after_terms)
                logger.info(f"📸 {username} 勾选使用条款后截图已保存: {screenshot_after_terms}")

                # 点击"确认"按钮（如果按钮被遮挡，使用force点击）
                logger.info(f"🖱️ {username} 点击确认按钮...")
                try:
                    # 先尝试正常点击
                    try:
                        page.click('button:has-text("确认")', timeout=5000)
                        logger.info(f"✅ {username} 确认按钮点击成功（正常点击）")
                    except:
                        # 如果被遮挡，使用force点击
                        logger.warning(f"⚠️ {username} 正常点击被遮挡，尝试force点击...")
                        page.click('button:has-text("确认")', timeout=5000, force=True)
                        logger.info(f"✅ {username} 确认按钮点击成功（force点击）")

                    time.sleep(2)
                    logger.info(f"✅ {username} 现货交易开通成功")
                except Exception as e:
                    logger.error(f"❌ {username} 点击确认按钮失败: {e}")
                    output = {
                        'success': False,
                        'username': username,
                        'error': f'点击确认按钮失败: {e}'
                    }
                    print(json.dumps(output, ensure_ascii=False), flush=True)
                    agent._close_browser()
                    return

                # 返回成功结果
                output = {
                    'success': True,
                    'username': username,
                    'message': '现货交易开通成功',
                    'already_opened': False,
                    'timestamp': time.strftime('%Y-%m-%d %H:%M:%S')
                }
                print(json.dumps(output, ensure_ascii=False), flush=True)
                logger.info(f"✅ {username} 现货交易开通流程完成")

                # 关闭浏览器
                try:
                    agent._close_browser()
                except:
                    pass

            except Exception as e:
                logger.error(f"❌ {username} 开通现货交易异常: {e}")
                output = {
                    'success': False,
                    'username': username,
                    'error': f'开通异常: {e}'
                }
                print(json.dumps(output, ensure_ascii=False), flush=True)
                try:
                    agent._close_browser()
                except:
                    pass
                return

        except Exception as e:
            print(f"❌ 开通现货交易异常: {e}", flush=True)
            logger.error(f"开通现货交易异常: {e}")
            import traceback
            traceback.print_exc()
            try:
                agent._close_browser()
            except:
                pass

    elif command == "browse_square":
        # 刷广场功能（使用DOM操作）
        import time
        import random
        try:
            like_ratio = float(sys.argv[3]) if len(sys.argv) > 3 else 30.0
            follow_ratio = float(sys.argv[4]) if len(sys.argv) > 4 else 20.0
            view_ratio = float(sys.argv[5]) if len(sys.argv) > 5 else 50.0
            num_posts = int(sys.argv[6]) if len(sys.argv) > 6 else 20

            logger.info(f"开始为用户 {username} 刷广场...")
            logger.info(f"参数: 点赞率={like_ratio}%, 关注率={follow_ratio}%, 查看率={view_ratio}%, 帖子数={num_posts}")
            print(f"🚀 开始为用户 {username} 刷广场 (点赞率={like_ratio}%, 关注率={follow_ratio}%, 查看率={view_ratio}%, 帖子数={num_posts})...", flush=True)

            # 初始化浏览器
            result = agent._init_browser(username)
            if not result:
                output = {'success': False, 'username': username, 'error': '浏览器初始化失败'}
                print(json.dumps(output, ensure_ascii=False), flush=True)
                return

            try:
                page = agent.page

                # 导航到广场页面
                logger.info(f"🌐 {username} 导航到广场页面...")
                page.goto("https://www.binance.com/zh-CN/square", timeout=30000)
                time.sleep(3)

                # 处理教程弹窗（如果存在）
                try:
                    skip_button = page.locator('div.css-12uqp0a').filter(has_text='跳过')
                    if skip_button.count() > 0:
                        logger.info(f"👆 {username} 点击跳过教程...")
                        skip_button.first.click()
                        time.sleep(1)
                except Exception as e:
                    logger.info(f"ℹ️ {username} 没有教程弹窗或已跳过")

                # 统计数据
                likes_given = 0
                follows_made = 0
                posts_viewed = 0
                posts_scrolled = 0

                # 开始浏览帖子
                logger.info(f"📜 {username} 开始浏览帖子...")

                for i in range(num_posts):
                    try:
                        # 先滚动加载更多内容
                        if i > 0 and i % 2 == 0:
                            page.evaluate("window.scrollBy(0, 600)")
                            time.sleep(random.uniform(1, 2))

                        # 获取当前可见的帖子列表
                        feed_cards = page.locator('div.feed-card').all()

                        if len(feed_cards) == 0:
                            logger.warning(f"⚠️ {username} 未找到帖子，尝试滚动...")
                            page.evaluate("window.scrollBy(0, 500)")
                            time.sleep(random.uniform(1, 2))
                            # 重新获取
                            feed_cards = page.locator('div.feed-card').all()
                            if len(feed_cards) == 0:
                                logger.warning(f"⚠️ {username} 滚动后仍未找到帖子，跳过")
                                continue

                        # 选择一个可见的帖子（使用循环索引避免越界）
                        card_index = i % len(feed_cards)
                        post_card = feed_cards[card_index]

                        # 滚动到该帖子
                        post_card.scroll_into_view_if_needed()
                        time.sleep(random.uniform(0.5, 1.5))
                        posts_scrolled += 1

                        # 决定是否点赞
                        if random.random() * 100 < like_ratio:
                            try:
                                # 点赞按钮路径：
                                # <div class="thumb-up-button card-function-item">
                                #   <div class="feed-card-icon-wrapper thumb-up-button cursor-pointer">
                                like_button = post_card.locator('div.thumb-up-button.card-function-item').first
                                if like_button.count() > 0:
                                    like_button.click()
                                    likes_given += 1
                                    logger.info(f"👍 {username} 点赞了第 {posts_scrolled} 个帖子")
                                    time.sleep(random.uniform(0.3, 0.8))
                                else:
                                    logger.debug(f"未找到点赞按钮")
                            except Exception as e:
                                logger.debug(f"点赞失败: {e}")

                        # 决定是否关注
                        if random.random() * 100 < follow_ratio:
                            try:
                                # 关注按钮：<div class="feed-follow-button css-i9l3dq">
                                follow_container = post_card.locator('div.feed-follow-button').first
                                if follow_container.count() > 0:
                                    # 点击内部的button
                                    follow_button = follow_container.locator('button').first
                                    if follow_button.count() > 0:
                                        follow_button.click()
                                        follows_made += 1
                                        logger.info(f"➕ {username} 关注了第 {posts_scrolled} 个帖子的作者")
                                        time.sleep(random.uniform(0.5, 1.0))
                                    else:
                                        logger.debug(f"未找到关注按钮内部button")
                                else:
                                    logger.debug(f"未找到关注按钮容器（可能已关注）")
                            except Exception as e:
                                logger.debug(f"关注失败: {e}")

                        # 决定是否查看帖子详情
                        if random.random() * 100 < view_ratio:
                            try:
                                # 找到帖子内容区域（而不是点赞等按钮）
                                content_area = post_card.locator('div.card__bd').first
                                if content_area.count() > 0:
                                    # 点击帖子内容进入详情页
                                    content_area.click()
                                    posts_viewed += 1
                                    logger.info(f"👀 {username} 查看了第 {posts_scrolled} 个帖子详情")
                                    time.sleep(random.uniform(2, 4))

                                    # 返回广场
                                    page.go_back()
                                    time.sleep(random.uniform(1.5, 2.5))

                                    # 等待页面重新加载
                                    page.wait_for_selector('div.feed-card', timeout=5000)
                                else:
                                    logger.debug(f"未找到帖子内容区域")
                            except Exception as e:
                                logger.debug(f"查看帖子失败: {e}")

                        # 随机延迟，模拟真实浏览
                        time.sleep(random.uniform(0.5, 1.5))

                    except Exception as e:
                        logger.error(f"处理第 {i+1} 个帖子时出错: {e}")
                        continue

                # 保存刷广场记录到文件
                try:
                    today = datetime.now().strftime('%Y-%m-%d')
                    record_dir = f"/root/广场记录/{today}"
                    os.makedirs(record_dir, exist_ok=True)

                    record_file = f"{record_dir}/{username}_square.json"

                    # 读取已有记录（如果存在）
                    if os.path.exists(record_file):
                        with open(record_file, 'r', encoding='utf-8') as f:
                            existing_data = json.load(f)

                        # 累加数据
                        total_likes = existing_data.get('total_likes', 0) + likes_given
                        total_follows = existing_data.get('total_follows', 0) + follows_made
                        total_views = existing_data.get('total_views', 0) + posts_viewed
                        total_scrolls = existing_data.get('total_scrolls', 0) + posts_scrolled
                        session_count = existing_data.get('session_count', 0) + 1
                        sessions = existing_data.get('sessions', [])
                    else:
                        total_likes = likes_given
                        total_follows = follows_made
                        total_views = posts_viewed
                        total_scrolls = posts_scrolled
                        session_count = 1
                        sessions = []

                    # 添加本次会话记录
                    sessions.append({
                        'timestamp': time.strftime('%Y-%m-%d %H:%M:%S'),
                        'likes_given': likes_given,
                        'follows_made': follows_made,
                        'posts_viewed': posts_viewed,
                        'posts_scrolled': posts_scrolled,
                        'params': {
                            'like_ratio': like_ratio,
                            'follow_ratio': follow_ratio,
                            'view_ratio': view_ratio,
                            'num_posts': num_posts
                        }
                    })

                    # 保存完整记录
                    record_data = {
                        'username': username,
                        'date': today,
                        'total_likes': total_likes,
                        'total_follows': total_follows,
                        'total_views': total_views,
                        'total_scrolls': total_scrolls,
                        'session_count': session_count,
                        'sessions': sessions,
                        'last_updated': time.strftime('%Y-%m-%d %H:%M:%S')
                    }

                    with open(record_file, 'w', encoding='utf-8') as f:
                        json.dump(record_data, f, ensure_ascii=False, indent=2)

                    logger.info(f"📊 {username} 刷广场记录已保存: {record_file}")
                    logger.info(f"📊 今日累计: 点赞{total_likes}, 关注{total_follows}, 查看{total_views}, 会话{session_count}次")

                except Exception as save_error:
                    logger.error(f"⚠️ 保存刷广场记录失败: {save_error}")
                    # 不影响主流程，继续返回结果

                # 返回成功结果
                output = {
                    'success': True,
                    'username': username,
                    'likes_given': likes_given,
                    'follows_made': follows_made,
                    'posts_viewed': posts_viewed,
                    'posts_scrolled': posts_scrolled,
                    'message': f'刷广场完成: 点赞{likes_given}次, 关注{follows_made}次, 查看{posts_viewed}次',
                    'timestamp': time.strftime('%Y-%m-%d %H:%M:%S')
                }
                print(json.dumps(output, ensure_ascii=False), flush=True)
                logger.info(f"✅ {username} 刷广场完成: 点赞{likes_given}, 关注{follows_made}, 查看{posts_viewed}")

                # 关闭浏览器
                try:
                    agent._close_browser()
                except:
                    pass

            except Exception as e:
                logger.error(f"❌ {username} 刷广场异常: {e}")
                import traceback
                logger.error(traceback.format_exc())
                output = {
                    'success': False,
                    'username': username,
                    'error': f'刷广场失败: {e}'
                }
                print(json.dumps(output, ensure_ascii=False), flush=True)
                try:
                    agent._close_browser()
                except:
                    pass
                return

        except Exception as e:
            print(f"❌ 刷广场异常: {e}", flush=True)
            logger.error(f"刷广场异常: {e}")
            import traceback
            logger.error(traceback.format_exc())
            output = {'success': False, 'username': username, 'error': str(e)}
            print(json.dumps(output, ensure_ascii=False), flush=True)
            try:
                agent._close_browser()
            except:
                pass

    elif command == "test_phone_verify":
        # 测试手机验证 - 启动守护进程并立即返回
        try:
            if len(sys.argv) < 5:
                print("用法: python web_trading_agent.py test_phone_verify <用户名> <代币符号> <金额>", flush=True)
                print("示例: python web_trading_agent.py test_phone_verify 用户1 MERL 1", flush=True)
                return

            username = sys.argv[2]
            symbol = sys.argv[3].upper()
            amount = float(sys.argv[4])

            print(f"🔬 启动手机验证测试守护进程: {symbol} {amount} USDT", flush=True)
            logger.info(f"🔬 启动手机验证测试守护进程: {symbol} {amount} USDT")

            # 删除旧的状态文件，避免前端误判
            status_file = f"/root/phone_verify_status_{username}.json"
            if os.path.exists(status_file):
                os.remove(status_file)
                logger.info(f"已删除旧状态文件: {status_file}")

            # 启动守护进程
            import subprocess
            daemon_cmd = f"nohup python3 /root/qr_refresh_daemon.py {username} {symbol} {amount} >> /root/qr_refresh_daemon_{username}.log 2>&1 &"

            try:
                subprocess.Popen(daemon_cmd, shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                logger.info(f"✅ 守护进程已启动: {daemon_cmd}")

                # 立即返回 processing 状态
                output = {
                    'success': True,
                    'status': 'processing',
                    'message': '守护进程已启动，正在后台执行买入和截图操作'
                }
                print(json.dumps(output, ensure_ascii=False), flush=True)

            except Exception as e:
                logger.error(f"启动守护进程失败: {e}")
                output = {'success': False, 'error': f'启动守护进程失败: {str(e)}'}
                print(json.dumps(output, ensure_ascii=False), flush=True)

        except Exception as e:
            logger.error(f"test_phone_verify 失败: {e}")
            import traceback
            logger.error(traceback.format_exc())
            output = {'success': False, 'error': str(e)}
            print(json.dumps(output, ensure_ascii=False), flush=True)

    elif command == "volume":
        # 查询用户交易量（通过API查询订单历史）
        # datetime, json, requests已在main函数开头导入

        try:
            # 获取查询日期（和 trading_agent.py 一样处理8点分界线）
            if len(sys.argv) > 3:
                query_date = sys.argv[3]
            else:
                # 如果当前时间在早上8点之前，则属于前一天的交易日
                now = datetime.now()
                if now.hour < 8:
                    query_date = (now - timedelta(days=1)).strftime("%Y-%m-%d")
                else:
                    query_date = now.strftime("%Y-%m-%d")

            # 读取用户headers文件
            headers_file = f"/root/new_account_headers_{username}.txt"
            with open(headers_file, 'r', encoding='utf-8') as f:
                content = f.read()

            # 解析headers和cookies
            headers = {}
            cookies = {}
            lines = content.strip().split('\n')
            i = 0
            while i < len(lines):
                line = lines[i].strip()
                if line and ':' in line and not line.startswith(':'):
                    key = line.rstrip(':').strip()
                    i += 1
                    if i < len(lines):
                        value = lines[i].strip()
                        if key.lower() == 'cookie':
                            for pair in value.split(';'):
                                if '=' in pair:
                                    k, v = pair.split('=', 1)
                                    cookies[k.strip()] = v.strip()
                        else:
                            headers[key.lower()] = value
                i += 1

            # 创建session
            session = requests.Session()
            session.headers.update(headers)
            session.cookies.update(cookies)

            # 计算时间范围（当日8:00到次日7:59:59）
            start_time = datetime.strptime(f"{query_date} 08:00:00", "%Y-%m-%d %H:%M:%S")
            end_time = start_time + timedelta(hours=23, minutes=59, seconds=59)
            start_timestamp = int(start_time.timestamp() * 1000)
            end_timestamp = int(end_time.timestamp() * 1000)

            # 查询订单API
            url = "https://www.binance.com/bapi/defi/v1/private/alpha-trade/order/get-order-history-web"
            total_buy_volume = 0.0
            page = 1
            total_orders = 0
            buy_orders_count = 0

            while True:
                params = {
                    'page': page,
                    'rows': 50,
                    'orderStatus': 'FILLED,PARTIALLY_FILLED',
                    'startTime': start_timestamp,
                    'endTime': end_timestamp
                }

                response = session.get(url, params=params, timeout=10)
                if response.status_code == 200:
                    result = response.json()
                    if result.get('success') and result.get('data'):
                        orders = result['data']
                        total_orders += len(orders)

                        for order in orders:
                            side = order.get('side', '')
                            if side == 'BUY':
                                buy_orders_count += 1
                                # 查询订单详情获取实际成交金额
                                order_id = order.get('orderId')
                                symbol = order.get('symbol', '')
                                trade_url = "https://www.binance.com/bapi/defi/v1/private/alpha-trade/order/get-user-trades"
                                trade_response = session.get(trade_url, params={'orderId': str(order_id), 'symbol': symbol}, timeout=10)
                                if trade_response.status_code == 200:
                                    trade_data = trade_response.json()
                                    if trade_data.get('success') and trade_data.get('data'):
                                        trades = trade_data['data']
                                        for trade in trades:
                                            # 累加所有买单的成交金额（quoteQty是USDT金额）
                                            quote_qty = float(trade.get('quoteQty', 0))
                                            total_buy_volume += quote_qty

                        if len(orders) < 50:
                            break
                        page += 1
                    else:
                        break
                else:
                    break

            result = {
                "success": True,
                "volume": {
                    "total_buy_volume": total_buy_volume
                },
                "date": query_date,
                "total_orders": total_orders,
                "buy_orders": buy_orders_count,
                "query_time": datetime.now().isoformat()
            }
            print(f"交易量查询结果: {json.dumps(result, ensure_ascii=False)}")

        except Exception as e:
            result = {
                "success": False,
                "error": f"查询失败: {str(e)}"
            }
            print(f"交易量查询结果: {json.dumps(result, ensure_ascii=False)}")

    else:
        print(f"未知命令: {command}")
        print("支持的命令: start, stop, status, verify_token, clear_token, query_balance, query_spot_holdings, query_futures_positions, open_futures, open_spot, transfer, open_position, close_position, buy_spot, sell_spot, browse_square, volume")


if __name__ == "__main__":
    main()
