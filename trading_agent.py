# -*- coding: utf-8 -*-
"""
交易代理程序 - 服务器端运行
这是部署到服务器上的交易程序
"""
import sys
import os
import logging
import time
import json
import random
from datetime import datetime
from typing import Optional, Dict, Any
from wear_manager import get_wear_manager
from strategy_test_record import StrategyTestRecord, StrategyTestManager

# WebSocket订单簿（可选）
try:
    from websocket_orderbook import get_orderbook_manager, OrderBookManager
    HAS_WEBSOCKET_ORDERBOOK = True
except ImportError:
    HAS_WEBSOCKET_ORDERBOOK = False
    OrderBookManager = None

# WebSocket订单管理器（实时订单状态）
try:
    from order_manager import OrderManager
    HAS_ORDER_MANAGER = True
except ImportError:
    HAS_ORDER_MANAGER = False
    OrderManager = None

# 强制Python不缓冲输出，确保日志实时输出且格式正确
os.environ['PYTHONUNBUFFERED'] = '1'
sys.stdout.reconfigure(line_buffering=True) if hasattr(sys.stdout, 'reconfigure') else None
sys.stderr.reconfigure(line_buffering=True) if hasattr(sys.stderr, 'reconfigure') else None

# 设置日志 - 确保输出到stderr，便于SSH捕获
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('trading_agent.log', mode='a', encoding='utf-8'),
        logging.StreamHandler(sys.stderr)  # 明确输出到stderr
    ],
    force=True  # 强制重新配置logging
)

logger = logging.getLogger(__name__)

class TradingAgent:
    """服务器端交易代理"""

    def __init__(self):
        self.running = False
        self.is_paused = False  # 暂停状态
        self.pause_after_sell = False  # 卖出后暂停标志
        self.session = None  # 通用session对象
        self.username = None  # 当前用户名
        self.is_emergency_clearing = False  # 紧急清仓状态
        self.initial_balance = 0.0  # 初始余额
        self.trading_config = {}  # 交易配置
        self.wear_manager = get_wear_manager()  # 磨损管理器
        self.strategy_test_record = None  # 策略测试记录
        # WebSocket订单簿
        self.use_websocket_orderbook = False  # 是否使用WebSocket订单簿
        self.ws_orderbook_manager: Optional[OrderBookManager] = None
        # WebSocket订单管理器（实时订单状态）
        self.order_manager: Optional[OrderManager] = None
        self.listen_key: Optional[str] = None

        # OTO模式累计统计（API刷分版本风格）
        self.cumulative_buy_cost = 0.0      # 累计买入成本
        self.cumulative_sell_revenue = 0.0  # 累计卖出收入
        self.cycle_count = 0                # 交易周期计数

        # 🚨 错误记录标志（避免重复记录，与Web交易保持一致）
        self.has_phone_verification_error = False  # 是否已记录手机验证错误
        self.has_2fa_error = False  # 是否已记录2FA错误

        logger.debug("交易代理初始化完成")  # 改为debug级别，避免status查询时输出过多日志

    def load_user_config(self, username: str):
        """加载用户配置文件"""
        try:
            config_file = f"new_account_headers_{username}.txt"
            with open(config_file, 'r', encoding='utf-8') as f:
                content = f.read()

            logger.info(f"用户 {username} 配置加载成功，文件大小: {len(content)} 字符")
            return True

        except Exception as e:
            logger.error(f"加载用户 {username} 配置失败: {e}")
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

    def get_listen_key(self) -> Optional[str]:
        """获取WebSocket订单监听密钥"""
        url = "https://www.binance.com/bapi/defi/v1/private/alpha-trade/get-listen-key"

        try:
            response = self.session.post(url, timeout=10)
            if response.status_code == 200:
                result = response.json()
                if result.get('success'):
                    listen_key = result.get('data')
                    logger.info(f"✅ 获取订单监听密钥成功: {listen_key[:8]}...")
                    return listen_key
                else:
                    logger.error(f"获取listen_key失败: {result}")
            else:
                logger.error(f"获取listen_key HTTP错误: {response.status_code}")
        except Exception as e:
            logger.error(f"获取listen_key异常: {e}")

        return None

    def init_order_manager(self) -> bool:
        """初始化WebSocket订单管理器"""
        if not HAS_ORDER_MANAGER:
            logger.warning("OrderManager不可用，将使用REST API获取订单状态")
            return False

        try:
            # 获取listen_key
            self.listen_key = self.get_listen_key()
            if not self.listen_key:
                logger.warning("无法获取listen_key，OrderManager初始化失败")
                return False

            # 创建并启动OrderManager
            self.order_manager = OrderManager(
                user_name=self.username,
                listen_key=self.listen_key
            )

            if self.order_manager.start():
                logger.info(f"✅ OrderManager初始化成功")
                # 等待WebSocket连接建立
                time.sleep(1)
                return True
            else:
                logger.error("OrderManager启动失败")
                self.order_manager = None
                return False

        except Exception as e:
            logger.error(f"初始化OrderManager异常: {e}")
            self.order_manager = None
            return False

    def stop_order_manager(self):
        """停止WebSocket订单管理器"""
        if self.order_manager:
            try:
                self.order_manager.stop()
                logger.info("OrderManager已停止")
            except Exception as e:
                logger.error(f"停止OrderManager异常: {e}")
            finally:
                self.order_manager = None

    def get_usdt_balance(self, return_total: bool = True):
        """获取USDT余额 - 完全复制balance_manager的get_usdt_balance方法"""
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
                    spot_assets = []  # 现货持仓详情

                    for account in data:
                        account_type = account.get('accountType', '')
                        balance = float(account.get('balance', '0'))

                        if balance > 0:
                            usdt_balances[account_type] = balance

                        # 提取现货账户的资产明细（transferBtc > 3）
                        if account_type == 'MAIN':
                            asset_balances = account.get('assetBalances', [])
                            for asset in asset_balances:
                                transfer_btc = float(asset.get('transferBtc', '0'))
                                if transfer_btc > 3:
                                    spot_assets.append({
                                        'asset': asset.get('asset', ''),
                                        'assetName': asset.get('assetName', ''),
                                        'free': float(asset.get('free', '0')),
                                        'value': transfer_btc  # USDT价值
                                    })

                    logger.info(f"USDT余额查询成功: {len(usdt_balances)} 个账户有余额")

                    balance_result = {
                        "balances": usdt_balances,
                        "spot_assets": spot_assets,  # 添加现货持仓详情
                        "timestamp": datetime.now().isoformat(),
                        "total_accounts": len(usdt_balances)
                    }

                    # 如果需要返回总额(用于统计)
                    if return_total:
                        total = sum(usdt_balances.values())
                        return total

                    return {"success": True, "balance": balance_result}
                else:
                    error_msg = result.get('msg', '未知错误')
                    logger.warning(f"USDT余额查询失败: {error_msg}")
                    return {"success": False, "error": f"API返回失败: {error_msg}"}
            else:
                logger.warning(f"USDT余额查询HTTP失败: {response.status_code}")
                if return_total:
                    return 0.0
                return {"success": False, "error": f"HTTP请求失败: {response.status_code}"}

        except Exception as e:
            logger.error(f"查询USDT余额异常: {e}")
            if return_total:
                return 0.0
            return {"success": False, "error": str(e)}

    def binance_api_request(self, api_key: str, secret_key: str, endpoint: str, params: dict = None):
        """发送币安API请求"""
        try:
            import hmac
            import hashlib
            import urllib.parse
            import requests

            base_url = "https://api.binance.com"
            timestamp = int(time.time() * 1000)

            if params is None:
                params = {}

            params['timestamp'] = timestamp

            # 创建查询字符串
            query_string = urllib.parse.urlencode(params)

            # 创建签名
            signature = hmac.new(
                secret_key.encode('utf-8'),
                query_string.encode('utf-8'),
                hashlib.sha256
            ).hexdigest()

            params['signature'] = signature

            # 设置请求头
            headers = {
                'X-MBX-APIKEY': api_key,
                'Content-Type': 'application/json'
            }

            # 发送请求
            url = f"{base_url}{endpoint}"
            response = requests.get(url, params=params, headers=headers, timeout=10)

            if response.status_code == 200:
                return {"success": True, "data": response.json()}
            else:
                return {"success": False, "error": f"API请求失败: {response.status_code} - {response.text}"}

        except Exception as e:
            return {"success": False, "error": f"API请求异常: {str(e)}"}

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

    def load_2fa_secret(self) -> str:
        """加载2FA秘钥

        Returns:
            str: 2FA秘钥，如果不存在返回None
        """
        try:
            secret_file = f"/root/2fa_secret_{self.username}.txt"
            logger.info(f"🔍 正在查找2FA秘钥文件: {secret_file}")

            if os.path.exists(secret_file):
                logger.info(f"✅ 找到2FA秘钥文件: {secret_file}")
                with open(secret_file, 'r', encoding='utf-8') as f:
                    secret = f.read().strip()
                    if secret:
                        logger.info(f"✅ 已加载用户 {self.username} 的2FA秘钥 (长度: {len(secret)})")
                        return secret
                    else:
                        logger.warning(f"⚠️ 2FA秘钥文件为空: {secret_file}")
                        return None
            else:
                logger.warning(f"⚠️ 未找到2FA秘钥文件: {secret_file}")
                # 列出/root目录下的2fa相关文件
                try:
                    import glob
                    all_2fa_files = glob.glob("/root/2fa_secret_*.txt")
                    logger.info(f"📂 /root目录下的2FA文件: {all_2fa_files}")
                except:
                    pass
                return None

        except Exception as e:
            logger.error(f"加载2FA秘钥失败: {e}")
            import traceback
            logger.error(f"详细错误: {traceback.format_exc()}")
            return None

    def generate_2fa_code(self, secret: str) -> str:
        """生成2FA验证码

        Args:
            secret: 2FA秘钥

        Returns:
            str: 6位验证码
        """
        try:
            import pyotp

            totp = pyotp.TOTP(secret)
            code = totp.now()

            # 计算剩余有效时间
            current_time = time.time()
            time_step = 30  # TOTP默认30秒一个周期
            remaining = time_step - (current_time % time_step)

            logger.info(f"🔐 已生成2FA验证码: {code} (剩余有效时间: {remaining:.1f}秒)")
            return code

        except ImportError:
            logger.error("❌ 缺少pyotp库，请安装: pip install pyotp")
            return None
        except Exception as e:
            logger.error(f"生成2FA验证码失败: {e}")
            return None

    def verify_2fa(self, biz_no: str, verify_code: str) -> bool:
        """执行2FA验证

        Args:
            biz_no: 业务编号
            verify_code: 验证码

        Returns:
            bool: 验证是否成功
        """
        try:
            url = "https://www.binance.com/bapi/accounts/v1/private/risk/challenge/verifySingleFactor"

            payload = {
                "bizNo": biz_no,
                "bizType": "DEX_ALPHA_LIMIT",
                "verifyType": "GOOGLE",
                "verifyCode": verify_code
            }

            # 使用当前session的headers
            headers = self.session.headers.copy()
            headers.update({
                "content-type": "application/json",
                "mfa-flag": "1"
            })

            response = self.session.post(url, headers=headers, json=payload, timeout=10)

            if response.status_code == 200:
                result = response.json()

                if result.get('success'):
                    logger.info(f"✅ 2FA验证成功 (bizNo: {biz_no})")
                    logger.info(f"🔍 [DEBUG] 开始等待验证流程完成...")

                    # 🔧 关键步骤: 等待验证流程完成,然后获取challengeToken
                    try:
                        # 1. 先等待2秒,让币安处理验证结果
                        logger.info(f"⏳ 等待2秒让验证流程完成...")
                        time.sleep(2)
                        logger.info(f"🔍 [DEBUG] 等待完成，开始轮询...")

                        # 2. 轮询验证流程状态(最多检查10次,每次1秒)
                        max_wait = 10
                        flow_done = False
                        for i in range(max_wait):
                            steps_url = f"https://www.binance.com/bapi/accounts/v1/protect/risk/challenge/getSteps?bizNo={biz_no}"
                            logger.info(f"🔍 [DEBUG] 第{i+1}次轮询: {steps_url}")
                            steps_response = self.session.get(steps_url, headers=headers, timeout=10)

                            logger.info(f"🔍 [DEBUG] getSteps响应码: {steps_response.status_code}")
                            if steps_response.status_code == 200:
                                steps_result = steps_response.json()
                                logger.info(f"🔍 [DEBUG] getSteps完整响应: {steps_result}")

                                status = steps_result.get('data', {}).get('status', 'PROCESSING')
                                logger.info(f"🔍 [DEBUG] 当前status: {status}")

                                if status == 'DONE':
                                    logger.info(f"✅ 验证流程已完成 (status: DONE)")
                                    flow_done = True
                                    break
                                else:
                                    logger.info(f"⏳ 验证流程处理中 (第{i+1}/{max_wait}次, status: {status}), 等待1秒...")
                                    time.sleep(1)
                            else:
                                logger.warning(f"⚠️ 查询验证步骤失败: HTTP {steps_response.status_code}")
                                logger.info(f"🔍 [DEBUG] 响应内容: {steps_response.text}")
                                break

                        if not flow_done:
                            logger.warning(f"⚠️ 等待{max_wait}秒后验证流程仍未完成,尝试直接获取token...")

                        # 3. 获取challengeToken
                        token_url = f"https://www.binance.com/bapi/accounts/v1/private/risk/challenge/getChallengeToken?bizNo={biz_no}"
                        logger.info(f"🔍 [DEBUG] 准备获取challengeToken: {token_url}")
                        token_headers = self.session.headers.copy()
                        token_headers.update({
                            "content-type": "application/json",
                            "mfa-flag": "1"
                        })

                        token_response = self.session.get(token_url, headers=token_headers, timeout=10)
                        logger.info(f"🔍 [DEBUG] getChallengeToken响应码: {token_response.status_code}")

                        if token_response.status_code == 200:
                            token_result = token_response.json()
                            logger.info(f"🔍 [DEBUG] getChallengeToken完整响应: {token_result}")
                            if token_result.get('success'):
                                challenge_token = token_result.get('data', {}).get('challengeToken')
                                if challenge_token:
                                    # 🎯 关键: 将challengeToken设置到session的header中
                                    self.session.headers['x-passthrough-token'] = challenge_token
                                    logger.info(f"✅ 已获取并设置challengeToken: {challenge_token[:16]}...")
                                else:
                                    logger.warning(f"⚠️ challengeToken为空")
                            else:
                                logger.warning(f"⚠️ 获取challengeToken失败: {token_result.get('message', '未知')}")
                                logger.info(f"🔍 [DEBUG] 失败详情 - code: {token_result.get('code')}, messageDetail: {token_result.get('messageDetail')}")
                        else:
                            logger.warning(f"⚠️ 获取challengeToken请求失败: HTTP {token_response.status_code}")
                            logger.info(f"🔍 [DEBUG] 响应内容: {token_response.text}")
                    except Exception as e:
                        logger.warning(f"⚠️ 获取challengeToken异常: {e}")

                    return True
                else:
                    error_msg = result.get('message', '未知错误')
                    error_code = result.get('code', '')
                    logger.error(f"❌ 2FA验证失败: {error_msg} (code: {error_code})")
                    return False
            else:
                logger.error(f"❌ 2FA验证请求失败: HTTP {response.status_code}")
                return False

        except Exception as e:
            logger.error(f"2FA验证异常: {e}")
            return False

    def auto_verify_2fa(self, biz_no: str, retry_on_rate_limit: bool = True) -> bool:
        """自动执行2FA验证

        Args:
            biz_no: 业务编号
            retry_on_rate_limit: 遇到频率限制时是否等待重试

        Returns:
            bool: 验证是否成功
        """
        try:
            # 1. 加载2FA秘钥
            secret = self.load_2fa_secret()
            if not secret:
                logger.warning(f"⚠️ 未找到2FA秘钥，无法自动验证")
                return False

            # 2. 生成验证码
            verify_code = self.generate_2fa_code(secret)
            if not verify_code:
                logger.error(f"❌ 生成2FA验证码失败")
                return False

            # 3. 执行验证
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

            response = self.session.post(url, headers=headers, json=payload, timeout=10)

            if response.status_code == 200:
                result = response.json()

                if result.get('success'):
                    logger.info(f"✅ 2FA验证成功 (bizNo: {biz_no})")

                    # 🔧 策略: GOOGLE验证成功,等待1秒后尝试获取token
                    try:
                        logger.info(f"⏳ 等待1秒后尝试获取challengeToken...")
                        time.sleep(1)

                        # 获取challengeToken
                        token_url = f"https://www.binance.com/bapi/accounts/v1/private/risk/challenge/getChallengeToken?bizNo={biz_no}"
                        logger.info(f"🔍 [DEBUG] 准备获取challengeToken: {token_url}")
                        token_headers = self.session.headers.copy()
                        token_headers.update({
                            "content-type": "application/json",
                            "mfa-flag": "1"
                        })

                        token_response = self.session.get(token_url, headers=token_headers, timeout=10)
                        logger.info(f"🔍 [DEBUG] getChallengeToken响应码: {token_response.status_code}")

                        if token_response.status_code == 200:
                            token_result = token_response.json()
                            logger.info(f"🔍 [DEBUG] getChallengeToken完整响应: {token_result}")
                            if token_result.get('success'):
                                challenge_token = token_result.get('data', {}).get('challengeToken')
                                if challenge_token:
                                    # 🎯 关键: 将challengeToken设置到session的header中
                                    self.session.headers['x-passthrough-token'] = challenge_token
                                    logger.info(f"✅ 已获取并设置challengeToken: {challenge_token[:16]}...")
                                    return True  # 成功获取token,返回True
                                else:
                                    logger.error(f"❌ challengeToken为空,2FA验证失败")
                                    return False  # token为空,返回False
                            else:
                                error_msg = token_result.get('message', '未知')
                                error_code = token_result.get('code', '')
                                logger.warning(f"⚠️ 获取challengeToken失败: {error_msg}")
                                logger.info(f"🔍 [DEBUG] 失败详情 - code: {error_code}, messageDetail: {token_result.get('messageDetail')}")

                                # 检查是否需要手机验证/人脸识别
                                if 'step flows have not finish' in error_msg or error_code == '100001003':
                                    logger.error(f"❌ 检测到需要额外验证步骤（手机验证/人脸识别）")
                                    # 🔧 记录为手机验证错误（与Web交易一致）
                                    if not self.has_phone_verification_error:
                                        self._record_phone_verification(f"检测到需要手机验证（错误: {error_msg}）")
                                        self.has_phone_verification_error = True
                                    return False
                                else:
                                    logger.error(f"❌ 获取challengeToken失败,无法完成2FA验证")
                                    return False  # 其他错误,也返回False
                        else:
                            logger.error(f"❌ 获取challengeToken请求失败: HTTP {token_response.status_code}")
                            logger.info(f"🔍 [DEBUG] 响应内容: {token_response.text}")
                            return False  # HTTP错误,返回False
                    except Exception as e:
                        logger.error(f"❌ 获取challengeToken异常: {e}")
                        return False  # 异常,返回False
                else:
                    error_msg = result.get('message', '未知错误')
                    error_code = result.get('code', '')

                    # 🚨 记录2FA验证失败 - 只记录一次
                    if not self.has_2fa_error and not self.has_phone_verification_error:
                        self._record_2fa_required(f"2FA验证失败: {error_msg}", biz_no)
                        self.has_2fa_error = True

                    # 检查是否是频率限制错误 (200001035)
                    if error_code == '200001035' and retry_on_rate_limit:
                        logger.warning(f"⚠️ 2FA验证码使用频繁，等待新验证码...")

                        # 计算需要等待的时间（等到下个30秒周期）
                        current_time = time.time()
                        time_step = 30
                        wait_time = time_step - (current_time % time_step) + 1  # 多等1秒确保进入新周期

                        logger.info(f"⏳ 等待 {wait_time:.1f} 秒后使用新验证码重试...")
                        time.sleep(wait_time)

                        # 生成新验证码
                        new_verify_code = self.generate_2fa_code(secret)
                        if new_verify_code:
                            # 重新验证（不再重试，避免死循环）
                            response2 = self.session.post(url, headers=headers, json={
                                "bizNo": biz_no,
                                "bizType": "DEX_ALPHA_LIMIT",
                                "verifyType": "GOOGLE",
                                "verifyCode": new_verify_code
                            }, timeout=10)

                            if response2.status_code == 200:
                                result2 = response2.json()
                                if result2.get('success'):
                                    logger.info(f"✅ 2FA验证成功（重试后）")

                                    # 🔧 策略: GOOGLE验证成功,但可能还有FIDO验证要求
                                    # 等待短时间后尝试获取token
                                    try:
                                        logger.info(f"⏳ 等待1秒后尝试获取challengeToken...")
                                        time.sleep(1)

                                        # 3. 获取challengeToken
                                        token_url = f"https://www.binance.com/bapi/accounts/v1/private/risk/challenge/getChallengeToken?bizNo={biz_no}"
                                        logger.info(f"🔍 [DEBUG] 准备获取challengeToken: {token_url}")
                                        token_headers = self.session.headers.copy()
                                        token_headers.update({
                                            "content-type": "application/json",
                                            "mfa-flag": "1"
                                        })

                                        token_response = self.session.get(token_url, headers=token_headers, timeout=10)
                                        logger.info(f"🔍 [DEBUG] getChallengeToken响应码: {token_response.status_code}")

                                        if token_response.status_code == 200:
                                            token_result = token_response.json()
                                            logger.info(f"🔍 [DEBUG] getChallengeToken完整响应: {token_result}")
                                            if token_result.get('success'):
                                                challenge_token = token_result.get('data', {}).get('challengeToken')
                                                if challenge_token:
                                                    # 🎯 关键: 将challengeToken设置到session的header中
                                                    self.session.headers['x-passthrough-token'] = challenge_token
                                                    logger.info(f"✅ 已获取并设置challengeToken: {challenge_token[:16]}...")
                                                    return True  # 成功获取token,返回True
                                                else:
                                                    logger.error(f"❌ challengeToken为空,2FA验证失败")
                                                    return False  # token为空,返回False
                                            else:
                                                error_msg = token_result.get('message', '未知')
                                                error_code = token_result.get('code', '')
                                                logger.warning(f"⚠️ 获取challengeToken失败: {error_msg}")
                                                logger.info(f"🔍 [DEBUG] 失败详情 - code: {error_code}, messageDetail: {token_result.get('messageDetail')}")

                                                # 检查是否需要手机验证/人脸识别
                                                if 'step flows have not finish' in error_msg or error_code == '100001003':
                                                    logger.error(f"❌ 检测到需要额外验证步骤（手机验证/人脸识别）")
                                                    # 🔧 记录为手机验证错误（与Web交易一致）
                                                    if not self.has_phone_verification_error:
                                                        self._record_phone_verification(f"检测到需要手机验证（重试后，错误: {error_msg}）")
                                                        self.has_phone_verification_error = True
                                                    return False
                                                else:
                                                    logger.error(f"❌ 获取challengeToken失败,无法完成2FA验证")
                                                    return False  # 其他错误,也返回False
                                        else:
                                            logger.error(f"❌ 获取challengeToken请求失败: HTTP {token_response.status_code}")
                                            logger.info(f"🔍 [DEBUG] 响应内容: {token_response.text}")
                                            return False  # HTTP错误,返回False
                                    except Exception as e:
                                        logger.error(f"❌ 获取challengeToken异常: {e}")
                                        return False  # 异常,返回False
                                else:
                                    logger.error(f"❌ 2FA重试验证失败: {result2.get('message', '未知错误')}")
                                    return False

                    logger.error(f"❌ 2FA验证失败: {error_msg} (code: {error_code})")
                    return False
            else:
                logger.error(f"❌ 2FA验证请求失败: HTTP {response.status_code}")
                # 🚨 记录2FA HTTP错误 - 只记录一次
                if not self.has_2fa_error and not self.has_phone_verification_error:
                    self._record_2fa_required(f"2FA验证HTTP错误: {response.status_code}", None)
                    self.has_2fa_error = True
                return False

        except Exception as e:
            logger.error(f"自动2FA验证异常: {e}")
            return False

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

    @staticmethod
    def export_low_volume_users(user_volume_dict: dict, threshold: float = 16400.0, failed_users: dict = None) -> str:
        """导出交易量低于阈值的用户列表和Token失效的用户

        Args:
            user_volume_dict: {username: volume} 用户交易量字典（成功查询的）
            threshold: 交易量阈值，默认16400
            failed_users: {username: error_msg} 查询失败的用户字典

        Returns:
            str: 导出文件路径
        """
        try:
            if failed_users is None:
                failed_users = {}

            # 筛选低于阈值的用户
            low_volume_users = {
                username: volume
                for username, volume in user_volume_dict.items()
                if volume < threshold
            }

            # 如果没有任何需要导出的数据，返回 None
            if not low_volume_users and not failed_users:
                logger.info(f"没有需要导出的用户数据")
                return None

            # 获取当前日期和时间
            now = datetime.now()
            date_str = now.strftime('%Y-%m-%d')
            time_str = now.strftime('%H-%M-%S')

            # 创建目录结构：每日查询交易量记录/日期/
            base_dir = "每日查询交易量记录"
            record_dir = os.path.join(base_dir, date_str)
            os.makedirs(record_dir, exist_ok=True)

            # 文件名：导出时间.txt
            filename = f'导出_{time_str}.txt'
            filepath = os.path.join(record_dir, filename)

            # 按交易量排序（从低到高）
            sorted_users = sorted(low_volume_users.items(), key=lambda x: x[1])

            # 写入文件
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(f'交易量筛选导出记录\n')
                f.write(f'导出时间: {now.strftime("%Y-%m-%d %H:%M:%S")}\n')
                f.write(f'筛选条件: 交易量 < {threshold:.2f} USDT\n')
                f.write('=' * 60 + '\n\n')
                f.write(f'总查询用户数: {len(user_volume_dict) + len(failed_users)}\n')
                f.write(f'查询成功: {len(user_volume_dict)} 个\n')
                f.write(f'查询失败(Token失效): {len(failed_users)} 个\n')
                f.write(f'交易量不足(<{threshold:.0f}): {len(low_volume_users)} 个\n')

                # 第一部分：交易量不足的用户
                if low_volume_users:
                    f.write('\n' + '=' * 60 + '\n')
                    f.write('【一】交易量不足的用户（按交易量从低到高排序）:\n')
                    f.write('=' * 60 + '\n\n')

                    for idx, (username, volume) in enumerate(sorted_users, 1):
                        f.write(f'{idx}. {username}\n')
                        f.write(f'   当前交易量: {volume:.2f} USDT\n')
                        f.write(f'   距离目标: 还差 {threshold - volume:.2f} USDT\n')
                        f.write('\n')

                # 第二部分：Token失效的用户
                if failed_users:
                    f.write('\n' + '=' * 60 + '\n')
                    f.write('【二】Token失效/查询失败的用户:\n')
                    f.write('=' * 60 + '\n\n')

                    for idx, (username, error_msg) in enumerate(sorted(failed_users.items()), 1):
                        f.write(f'{idx}. {username}\n')
                        f.write(f'   失败原因: {error_msg}\n')
                        f.write(f'   建议: 需要重新扫码获取Token\n')
                        f.write('\n')

                # 说明
                f.write('=' * 60 + '\n')
                f.write('说明:\n')
                f.write('1. 【交易量不足】的用户需要补充交易达到目标\n')
                f.write('2. 【Token失效】的用户需要重新扫码获取新Token\n')
                f.write('3. 建议优先处理Token失效的用户\n')
                f.write('=' * 60 + '\n')

            logger.info(f"低交易量用户列表已导出: {filepath} ({len(low_volume_users)} 个用户)")
            return filepath

        except Exception as e:
            logger.error(f"导出低交易量用户失败: {e}")
            return None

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

    def get_actual_daily_volume(self, symbol, date=None):
        """通过API查询指定币种的实际每日交易量"""
        try:
            # 转换symbol为正确的Alpha交易对格式
            alpha_symbol = self._convert_to_alpha_symbol(symbol)

            # 获取时间范围
            start_timestamp, end_timestamp = self.get_trading_day_time_range(date)

            # API查询参数
            url = "https://www.binance.com/bapi/defi/v1/private/alpha-trade/order/get-order-history-web"

            total_volume = 0.0
            total_trades = 0
            buy_volume = 0.0
            sell_volume = 0.0
            all_orders = []

            page = 1
            page_size = 50

            logger.info(f"开始查询币种 {symbol} 的交易量 (日期: {date or '今日'})")

            while True:
                params = {
                    'page': page,
                    'rows': page_size,
                    'orderStatus': 'FILLED,PARTIALLY_FILLED',
                    'startTime': start_timestamp,
                    'endTime': end_timestamp
                }

                response = self.session.get(url, params=params, timeout=10)

                if response.status_code == 200:
                    result = response.json()

                    if not result.get('success'):
                        logger.error(f"API返回失败: {result.get('message', 'Unknown error')}")
                        break

                    if result.get('data'):
                        orders = result['data']

                        # 搜索包含目标币种的订单
                        target_orders = []
                        for order in orders:
                            order_symbol = order.get('symbol', '')
                            # 完全匹配或包含原始币种名称
                            if order_symbol == alpha_symbol or symbol.upper() in order_symbol:
                                target_orders.append(order)

                        for order in target_orders:
                            # 获取每个订单的详细成交记录
                            trades_data = self._get_order_trades_detail(order['orderId'], alpha_symbol)

                            if trades_data['total_volume'] > 0:
                                total_volume += trades_data['total_volume']
                                total_trades += trades_data['trade_count']

                                # 区分买单和卖单
                                if order.get('side') == 'BUY':
                                    buy_volume += trades_data['total_volume']
                                elif order.get('side') == 'SELL':
                                    sell_volume += trades_data['total_volume']

                                # 保存订单信息
                                order_info = {
                                    'orderId': order['orderId'],
                                    'side': order.get('side', 'UNKNOWN'),
                                    'volume_usdt': trades_data['total_volume'],
                                    'status': order.get('status', 'UNKNOWN'),
                                    'time': order.get('time', 0),
                                    'trades': trades_data['trades']
                                }
                                all_orders.append(order_info)

                        # 检查是否还有更多页
                        if len(orders) < page_size:
                            break
                        page += 1
                    else:
                        break
                else:
                    logger.error(f"API查询失败: {response.status_code}")
                    break

            result = {
                'success': True,
                'volume': {
                    'symbol': symbol,
                    'date': date or self.get_trading_date(),
                    'total_volume_usdt': total_volume,
                    'total_trades': total_trades,
                    'buy_volume': buy_volume,
                    'sell_volume': sell_volume,
                    'timestamp': datetime.now().isoformat(),
                    'orders': all_orders
                }
            }

            logger.info(f"查询完成: 总交易量 {total_volume:.2f}U, 买单 {buy_volume:.2f}U, 卖单 {sell_volume:.2f}U, 共 {total_trades} 笔")
            return result

        except Exception as e:
            logger.error(f"查询每日交易量失败: {e}")
            return {"success": False, "error": str(e)}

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

    def _convert_to_alpha_symbol(self, symbol):
        """将币种符号转换为Alpha交易对格式"""
        # 如果已经是完整格式，直接返回
        if 'USDT' in symbol:
            return symbol

        # 简单处理，实际可能需要通过API查询
        return f"{symbol}USDT"

    def query_balance(self, username: str):
        """查询用户余额（使用通用session）"""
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

            # 设置session（像源系统一样）
            if not self.setup_session(config_data):
                return {"success": False, "error": "Session设置失败"}

            logger.info(f"查询用户 {username} 余额...")

            # 1. 查询USDT余额
            usdt_result = self.get_usdt_balance(return_total=False)

            # 2. 查询Alpha代币余额
            alpha_balances = self.get_all_alpha_token_balances()

            if usdt_result.get("success"):
                # 合并USDT和Alpha余额信息
                result = {
                    "success": True,
                    "balance": {
                        "usdt": usdt_result.get("balance", {}),
                        "alpha_tokens": alpha_balances
                    }
                }
                logger.info(f"用户 {username} 余额查询成功 - USDT账户: {len(usdt_result.get('balance', {}).get('balances', {}))}个, Alpha代币: {len(alpha_balances)}种")
                return result
            else:
                logger.error(f"用户 {username} 余额查询失败: {usdt_result.get('error', 'Unknown')}")
                return usdt_result

        except Exception as e:
            logger.error(f"查询用户 {username} 余额失败: {e}")
            return {"success": False, "error": str(e)}

    def spot_trade(self, username: str, symbol: str, side: str, usdt_amount: float = None, quantity: float = None):
        """执行现货交易

        Args:
            username: 用户名
            symbol: 交易对 (如 SUIUSDT, BNBUSDT)
            side: 交易方向 BUY/SELL
            usdt_amount: USDT金额 (买入时使用)
            quantity: 币的数量 (卖出时使用)

        Returns:
            dict: 交易结果 {"success": bool, "data": {...}, "error": str}
        """
        try:
            # 加载用户配置
            config_file = f"new_account_headers_{username}.txt"
            try:
                with open(config_file, 'r', encoding='utf-8') as f:
                    config_content = f.read()
            except FileNotFoundError:
                return {"success": False, "error": "用户配置文件不存在"}

            # 解析配置并设置session
            config_data = self.parse_user_config(config_content)
            if not config_data:
                return {"success": False, "error": "无法解析用户配置"}

            if not self.setup_session(config_data):
                return {"success": False, "error": "Session设置失败"}

            # 设置用户名（用于2FA验证）
            self.username = username

            # 构建请求URL
            url = "https://www.binance.com/bapi/mbx/v1/private/mbxgateway/order/place"

            # 构建请求体
            payload = {
                "side": side.upper(),
                "symbol": symbol.upper(),
                "type": "MARKET"
            }

            # 根据交易方向设置不同的参数
            if side.upper() == "BUY":
                if usdt_amount is None:
                    return {"success": False, "error": "买入时必须指定USDT金额"}

                # 买入时使用quoteOrderQty和assetCollectArg
                payload["quoteOrderQty"] = str(usdt_amount)
                payload["assetCollectArg"] = {
                    "asset": "USDT",
                    "details": [{
                        "amount": f"{usdt_amount:.8f}",
                        "fundSourceWalletType": "CARD"
                    }]
                }
                logger.info(f"准备买入 {symbol}: 使用 {usdt_amount} USDT")

            elif side.upper() == "SELL":
                if quantity is None:
                    return {"success": False, "error": "卖出时必须指定币的数量"}

                # 卖出时使用quantity
                payload["quantity"] = str(quantity)
                logger.info(f"准备卖出 {symbol}: {quantity} 个币")
            else:
                return {"success": False, "error": f"不支持的交易方向: {side}"}

            # 构建请求headers
            headers = self.session.headers.copy()
            headers.update({
                "content-type": "application/json",
                "referer": f"https://www.binance.com/zh-CN/trade/{symbol.replace('USDT', '_USDT')}?type=spot"
            })

            # 发送请求
            logger.info(f"发送现货交易请求: {side} {symbol}")
            response = self.session.post(url, headers=headers, json=payload, timeout=10)

            # 检查2FA
            biz_no = response.headers.get('risk_challenge_biz_no')
            enable_flow = response.headers.get('risk_challenge_enable_flow')

            if biz_no:
                logger.info(f"🔑 检测到2FA要求: bizNo={biz_no}")

                # 尝试自动2FA验证
                if self.auto_verify_2fa(biz_no):
                    logger.info(f"✅ 2FA验证成功，等待3秒后重新下单...")
                    time.sleep(3)

                    # 重试下单
                    response = self.session.post(url, headers=headers, json=payload, timeout=10)
                else:
                    return {"success": False, "error": "2FA验证失败"}

            # 解析响应
            if response.status_code == 200:
                result = response.json()

                if result.get('success'):
                    order_data = result.get('data', {})
                    order_id = order_data.get('orderId')
                    executed_qty = float(order_data.get('executedQty', 0))
                    executed_quote = float(order_data.get('cummulativeQuoteQty', 0))
                    status = order_data.get('status', 'UNKNOWN')

                    logger.info(f"✅ 现货交易成功: OrderID={order_id}, Status={status}")
                    logger.info(f"   成交数量: {executed_qty}, 成交金额: {executed_quote:.2f} USDT")

                    return {
                        "success": True,
                        "data": {
                            "orderId": order_id,
                            "symbol": symbol,
                            "side": side,
                            "executedQty": executed_qty,
                            "executedQuoteQty": executed_quote,
                            "status": status,
                            "orderData": order_data
                        }
                    }
                else:
                    error_msg = result.get('message', '未知错误')
                    error_code = result.get('code', '')
                    logger.error(f"❌ 现货交易失败: {error_code} - {error_msg}")
                    return {"success": False, "error": f"{error_code}: {error_msg}"}
            else:
                logger.error(f"❌ HTTP错误: {response.status_code}")
                return {"success": False, "error": f"HTTP {response.status_code}: {response.text[:200]}"}

        except Exception as e:
            logger.error(f"现货交易异常: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return {"success": False, "error": str(e)}

    def query_futures_positions(self, username: str):
        """查询合约持仓

        Args:
            username: 用户名

        Returns:
            dict: 持仓结果 {"success": bool, "positions": [...], "error": str}
        """
        try:
            # 加载用户配置
            config_file = f"new_account_headers_{username}.txt"
            try:
                with open(config_file, 'r', encoding='utf-8') as f:
                    config_content = f.read()
            except FileNotFoundError:
                return {"success": False, "error": "用户配置文件不存在"}

            # 解析配置并设置session
            config_data = self.parse_user_config(config_content)
            if not config_data:
                return {"success": False, "error": "无法解析用户配置"}

            if not self.setup_session(config_data):
                return {"success": False, "error": "Session设置失败"}

            # 设置用户名（用于2FA验证）
            self.username = username

            # 查询合约持仓
            url = "https://www.binance.com/bapi/futures/v6/private/future/user-data/user-position"

            headers = {
                'accept': '*/*',
                'accept-language': self.session.headers.get('accept-language', 'zh-CN,zh;q=0.9'),
                'bnc-uuid': self.session.headers.get('bnc-uuid', ''),
                'clienttype': 'web',
                'content-type': 'application/json',
                'csrftoken': self.session.headers.get('csrftoken', ''),
                'device-info': self.session.headers.get('device-info', ''),
                'fvideo-id': self.session.headers.get('fvideo-id', ''),
                'lang': 'zh-CN',
                'user-agent': self.session.headers.get('user-agent', 'Mozilla/5.0'),
                'x-passthrough-token': '',
            }

            logger.info(f"查询用户 {username} 的合约持仓...")
            response = self.session.post(url, headers=headers, json={}, timeout=10)

            if response.status_code == 200:
                result = response.json()
                if result.get('success'):
                    positions = result.get('data', [])
                    # 过滤掉持仓数量为0的
                    active_positions = [p for p in positions if float(p.get('positionAmount', 0)) != 0]

                    logger.info(f"✅ 用户 {username} 持仓查询成功，共 {len(active_positions)} 个持仓")
                    return {
                        "success": True,
                        "positions": active_positions,
                        "total_count": len(active_positions)
                    }
                else:
                    error_msg = result.get('message', '未知错误')
                    logger.error(f"❌ 持仓查询失败: {error_msg}")
                    return {"success": False, "error": error_msg}
            else:
                logger.error(f"❌ HTTP错误: {response.status_code}")
                return {"success": False, "error": f"HTTP {response.status_code}"}

        except Exception as e:
            logger.error(f"查询合约持仓异常: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return {"success": False, "error": str(e)}

    def futures_trade(self, username: str, symbol: str, side: str, position_side: str, quantity: float = None, usdt_amount: float = None):
        """执行合约交易（开仓/平仓）

        Args:
            username: 用户名
            symbol: 交易对 (如 BTCUSDT, SUIUSDT)
            side: 交易方向 BUY/SELL
            position_side: 持仓方向 LONG/SHORT/BOTH
            quantity: 币的数量
            usdt_amount: USDT金额（会自动计算数量）

        Returns:
            dict: 交易结果 {"success": bool, "data": {...}, "error": str}
        """
        try:
            # 加载用户配置
            config_file = f"new_account_headers_{username}.txt"
            try:
                with open(config_file, 'r', encoding='utf-8') as f:
                    config_content = f.read()
            except FileNotFoundError:
                return {"success": False, "error": "用户配置文件不存在"}

            # 解析配置并设置session
            config_data = self.parse_user_config(config_content)
            if not config_data:
                return {"success": False, "error": "无法解析用户配置"}

            if not self.setup_session(config_data):
                return {"success": False, "error": "Session设置失败"}

            # 设置用户名（用于2FA验证）
            self.username = username

            # 如果指定了USDT金额，需要先获取当前价格计算数量
            if usdt_amount and not quantity:
                # 获取当前市场价格
                price_url = f"https://www.binance.com/api/v3/ticker/price?symbol={symbol.upper()}"
                price_resp = self.session.get(price_url, timeout=5)
                if price_resp.status_code == 200:
                    price_data = price_resp.json()
                    current_price = float(price_data.get('price', 0))
                    if current_price > 0:
                        # 计算数量（usdt_amount是仓位价值，直接除以价格）
                        quantity = usdt_amount / current_price
                        # 根据币种精度调整
                        if 'BTC' in symbol:
                            quantity = round(quantity, 3)
                        elif 'BNB' in symbol or 'ETH' in symbol:
                            quantity = round(quantity, 2)
                        else:
                            quantity = round(quantity, 1)
                        logger.info(f"根据仓位价值 {usdt_amount} USDT 计算数量: {quantity} (价格: {current_price})")
                    else:
                        return {"success": False, "error": "无法获取市场价格"}
                else:
                    return {"success": False, "error": f"获取价格失败: {price_resp.status_code}"}

            if not quantity:
                return {"success": False, "error": "必须指定数量或USDT金额"}

            # 构建请求URL
            url = "https://www.binance.com/bapi/futures/v1/private/future/order/place-order"

            # 构建请求体
            import uuid
            client_order_id = f"web_usdt_{uuid.uuid4().hex[:24]}"

            payload = {
                "symbol": symbol.upper(),
                "type": "MARKET",
                "side": side.upper(),
                "positionSide": position_side.upper(),
                "quantity": quantity,
                "newClientOrderId": client_order_id,
                "placeType": "order-form"
            }

            headers = {
                'accept': '*/*',
                'accept-language': self.session.headers.get('accept-language', 'zh-CN,zh;q=0.9'),
                'bnc-uuid': self.session.headers.get('bnc-uuid', ''),
                'clienttype': 'web',
                'content-type': 'application/json',
                'csrftoken': self.session.headers.get('csrftoken', ''),
                'device-info': self.session.headers.get('device-info', ''),
                'fvideo-id': self.session.headers.get('fvideo-id', ''),
                'lang': 'zh-CN',
                'user-agent': self.session.headers.get('user-agent', 'Mozilla/5.0'),
                'x-passthrough-token': '',
            }

            logger.info(f"执行合约交易: {side} {position_side} {symbol} 数量:{quantity}")
            response = self.session.post(url, headers=headers, json=payload, timeout=10)

            # 检查是否需要2FA验证
            biz_no = response.headers.get('risk_challenge_biz_no')
            if biz_no:
                logger.info(f"检测到2FA验证，尝试自动验证...")
                if self.auto_verify_2fa(biz_no):
                    # 等待几秒后重试
                    import time
                    time.sleep(3)
                    logger.info("2FA验证成功，重新执行交易...")
                    response = self.session.post(url, headers=headers, json=payload, timeout=10)
                else:
                    logger.error("2FA验证失败")
                    return {"success": False, "error": "2FA验证失败"}

            if response.status_code == 200:
                result = response.json()
                if result.get('success'):
                    order_data = result.get('data', {})

                    logger.info(f"✅ 合约交易成功:")
                    logger.info(f"  订单ID: {order_data.get('orderId')}")
                    logger.info(f"  成交数量: {order_data.get('executedQty')}")
                    logger.info(f"  成交金额: {order_data.get('cumQuote')}")
                    logger.info(f"  平均价格: {order_data.get('avgPrice')}")
                    logger.info(f"  订单状态: {order_data.get('status')}")

                    return {
                        "success": True,
                        "data": {
                            "orderId": order_data.get('orderId'),
                            "symbol": symbol,
                            "side": side,
                            "positionSide": position_side,
                            "executedQty": float(order_data.get('executedQty', 0)),
                            "avgPrice": float(order_data.get('avgPrice', 0)),
                            "cumQuote": float(order_data.get('cumQuote', 0)),
                            "status": order_data.get('status', 'UNKNOWN'),
                            "orderData": order_data
                        }
                    }
                else:
                    error_msg = result.get('message', '未知错误')
                    error_code = result.get('code', '')
                    logger.error(f"❌ 合约交易失败: {error_code} - {error_msg}")
                    return {"success": False, "error": f"{error_code}: {error_msg}"}
            else:
                logger.error(f"❌ HTTP错误: {response.status_code}")
                return {"success": False, "error": f"HTTP {response.status_code}: {response.text[:200]}"}

        except Exception as e:
            logger.error(f"合约交易异常: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return {"success": False, "error": str(e)}

    def close_futures_position(self, username: str, symbol: str, position_side: str = "BOTH"):
        """一键平仓 - 平掉指定交易对的持仓

        Args:
            username: 用户名
            symbol: 交易对
            position_side: 持仓方向 (默认BOTH表示单向持仓)

        Returns:
            dict: 平仓结果
        """
        try:
            # 先查询持仓
            positions_result = self.query_futures_positions(username)
            if not positions_result.get('success'):
                return positions_result

            positions = positions_result.get('positions', [])

            # 查找对应的持仓
            target_position = None
            for pos in positions:
                if pos.get('symbol') == symbol.upper() and pos.get('positionSide') == position_side:
                    target_position = pos
                    break

            if not target_position:
                return {"success": False, "error": f"未找到 {symbol} 的持仓"}

            position_amt = float(target_position.get('positionAmount', 0))

            if position_amt == 0:
                return {"success": False, "error": "持仓数量为0"}

            # 确定平仓方向
            # positionAmount 为负数表示空头，为正数表示多头
            # 平多头需要SELL，平空头需要BUY
            if position_amt > 0:
                # 多头持仓，平仓需要卖出
                side = "SELL"
                quantity = abs(position_amt)
            else:
                # 空头持仓，平仓需要买入
                side = "BUY"
                quantity = abs(position_amt)

            logger.info(f"准备平仓: {symbol} {position_side} 数量:{quantity} 方向:{side}")

            # 执行平仓交易
            return self.futures_trade(username, symbol, side, position_side, quantity=quantity)

        except Exception as e:
            logger.error(f"平仓异常: {e}")
            return {"success": False, "error": str(e)}

    def query_futures_order_history(self, username: str, start_time: int = None, end_time: int = None, page: int = 1, rows: int = 100):
        """查询合约订单历史

        Args:
            username: 用户名
            start_time: 开始时间戳(毫秒)
            end_time: 结束时间戳(毫秒)
            page: 页码
            rows: 每页行数

        Returns:
            dict: {"success": bool, "orders": [...], "total": int}
        """
        try:
            # 加载用户配置
            config_file = f"new_account_headers_{username}.txt"
            try:
                with open(config_file, 'r', encoding='utf-8') as f:
                    config_content = f.read()
            except FileNotFoundError:
                return {"success": False, "error": "用户配置文件不存在"}

            # 解析配置并设置session
            config_data = self.parse_user_config(config_content)
            if not config_data:
                return {"success": False, "error": "无法解析用户配置"}

            if not self.setup_session(config_data):
                return {"success": False, "error": "Session设置失败"}

            # 设置用户名
            self.username = username

            # 如果未指定时间范围，默认查询最近7天
            if not start_time or not end_time:
                import time
                end_time = int(time.time() * 1000)  # 当前时间
                start_time = end_time - (7 * 24 * 60 * 60 * 1000)  # 7天前

            # 构建请求
            url = "https://www.binance.com/bapi/futures/v1/private/future/order/order-history"

            payload = {
                "startTime": start_time,
                "endTime": end_time,
                "accountType": "MAIN",
                "statusList": ["CANCELED", "EXPIRED", "FILLED", "PARTIALLY_FILLED", "EXPIRED_IN_MATCH"],
                "rows": rows,
                "page": page
            }

            headers = {
                'accept': '*/*',
                'accept-language': self.session.headers.get('accept-language', 'zh-CN,zh;q=0.9'),
                'bnc-uuid': self.session.headers.get('bnc-uuid', ''),
                'clienttype': 'web',
                'content-type': 'application/json',
                'csrftoken': self.session.headers.get('csrftoken', ''),
                'device-info': self.session.headers.get('device-info', ''),
                'lang': 'zh-CN',
                'user-agent': self.session.headers.get('user-agent', 'Mozilla/5.0'),
                'x-passthrough-token': '',
            }

            logger.info(f"查询用户 {username} 的合约订单历史...")
            response = self.session.post(url, headers=headers, json=payload, timeout=10)

            if response.status_code == 200:
                result = response.json()
                if result.get('success'):
                    orders = result.get('data', [])
                    total = result.get('total', 0)

                    logger.info(f"✅ 查询到 {total} 条合约订单记录")

                    return {
                        "success": True,
                        "orders": orders,
                        "total": total
                    }
                else:
                    error_msg = result.get('message', '查询失败')
                    logger.error(f"❌ 合约订单历史查询失败: {error_msg}")
                    return {"success": False, "error": error_msg}
            else:
                logger.error(f"❌ HTTP错误: {response.status_code}")
                return {"success": False, "error": f"HTTP错误: {response.status_code}"}

        except Exception as e:
            logger.error(f"查询合约订单历史异常: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return {"success": False, "error": str(e)}

    def query_usdt_balance_web(self, headers: dict):
        """使用浏览器方式查询USDT余额（完全复制session_manager逻辑）"""
        try:
            import requests

            # 创建Session（完全按照session_manager）
            session = requests.Session()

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

            # 设置cookies到session
            for name, value in default_cookies.items():
                if name in ["aws-waf-token"]:
                    session.cookies.set(name, value, domain='.www.binance.com')
                elif name in ["p20t"]:
                    session.cookies.set(name, value, domain='.binance.com')
                else:
                    session.cookies.set(name, value, domain='www.binance.com')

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

            session.headers.update(request_headers)

            # 币安余额查询API（完全按照balance_manager的get_usdt_balance）
            url = "https://www.binance.com/bapi/asset/v2/private/asset-service/wallet/balance"
            params = {
                'quoteAsset': 'USDT',
                'needBalanceDetail': 'true',
                'needEuFuture': 'true'
            }

            response = session.get(url, params=params, timeout=10)

            if response.status_code == 200:
                result = response.json()
                if result.get('success'):
                    data = result.get('data', [])
                    balances = {}

                    for account in data:
                        account_type = account.get('accountType', '')
                        balance = float(account.get('balance', '0'))

                        if balance > 0:
                            balances[account_type] = balance

                    balance_result = {
                        "balances": balances,
                        "timestamp": datetime.now().isoformat(),
                        "total_accounts": len(balances)
                    }

                    logger.info(f"余额查询成功: {len(balances)} 个账户有余额")
                    return {"success": True, "balance": balance_result}
                else:
                    return {"success": False, "error": f"API返回失败: {result.get('msg', '未知错误')}"}
            else:
                logger.error(f"HTTP请求失败: {response.status_code}, 响应: {response.text[:200]}")
                return {"success": False, "error": f"HTTP请求失败: {response.status_code}"}

        except Exception as e:
            logger.error(f"查询余额异常: {e}")
            return {"success": False, "error": str(e)}

    def start_trading(self, username: str, config: dict):
        """开始交易"""
        try:
            # 🚨 检查是否已有交易在运行
            if self.running:
                logger.warning(f"用户 {username} 交易已在运行中，先执行停止...")
                self.stop_trading(username)
                # 等待停止完成
                time.sleep(2)
                logger.info("✅ 已停止现有交易，准备启动新交易")

            # 检查状态文件，确认之前的交易是否真的停止了
            status_file = f"trading_status_{username}.json"
            try:
                import json, os
                if os.path.exists(status_file):
                    logger.info(f"发现用户 {username} 的交易状态文件，检查是否需要清理...")
                    with open(status_file, 'r', encoding='utf-8') as f:
                        status_data = json.load(f)

                    # 检查是否已完成(进度>=100%或标记为completed)
                    progress = status_data.get('progress', 0)
                    completed = status_data.get('completed', False)
                    running = status_data.get('running', False)

                    if completed or progress >= 100.0:
                        logger.info(f"检测到用户 {username} 上次交易已完成，清理状态文件...")
                        os.remove(status_file)
                        logger.info("✅ 已清理完成状态文件")
                    elif running:
                        # 如果有交易正在运行，拒绝启动
                        logger.error(f"❌ 用户 {username} 已有交易正在运行(进度: {progress:.1f}%)")
                        return {"success": False, "error": f"用户已有交易正在运行(进度: {progress:.1f}%)"}
            except Exception as e:
                logger.warning(f"检查交易状态文件异常: {e}")

            # 加载用户配置
            config_file = f"new_account_headers_{username}.txt"
            try:
                with open(config_file, 'r', encoding='utf-8') as f:
                    config_content = f.read()
            except FileNotFoundError:
                return {"success": False, "error": "用户配置文件不存在"}

            # 解析配置
            config_data = self.parse_user_config(config_content)
            if not config_data:
                return {"success": False, "error": "无法解析请求头"}

            # 设置session（使用浏览器认证，不需要API密钥）
            if not self.setup_session(config_data):
                return {"success": False, "error": "无法设置会话认证"}

            self.running = True
            self.username = username
            self.trading_config = config  # 保存配置
            logger.info(f"用户 {username} 开始交易，配置: {config}")

            # 🚀 初始化WebSocket订单管理器（实时获取订单状态）
            if HAS_ORDER_MANAGER:
                if self.init_order_manager():
                    logger.info("✅ WebSocket订单管理器已启动，将实时获取订单状态")
                else:
                    logger.warning("⚠️ WebSocket订单管理器启动失败，将使用REST API获取订单状态")

            # 📊 记录初始余额和开始磨损记录
            logger.info("🔍 [磨损调试] ========== 开始磨损记录初始化 ==========")
            try:
                logger.info("🔍 [磨损调试] 准备获取初始USDT余额...")
                initial_usdt = self.get_usdt_balance()
                logger.info(f"🔍 [磨损调试] 获取到初始USDT余额: {initial_usdt}")

                if initial_usdt > 0:
                    self.initial_balance = initial_usdt
                    logger.info(f"💎 记录初始余额: {initial_usdt:.2f} USDT")

                    # 开始磨损记录
                    symbol = config.get('symbol', 'ZENT')
                    logger.info(f"🔍 [磨损调试] 准备调用start_trading_record: username={username}, symbol={symbol}, balance={initial_usdt}")

                    self.wear_manager.start_trading_record(
                        username=username,
                        initial_balance=initial_usdt,
                        symbol=symbol
                    )
                    logger.info(f"🔍 [磨损调试] start_trading_record调用成功！")
                else:
                    logger.warning(f"⚠️ [磨损调试] 无法获取初始USDT余额，值为: {initial_usdt}")
            except Exception as e:
                logger.warning(f"⚠️ [磨损调试] 记录初始余额失败: {e}")
                import traceback
                logger.warning(f"⚠️ [磨损调试] 异常堆栈:\n{traceback.format_exc()}")

            # 获取交易配置（支持Alpha交易的完整配置）
            symbol = config.get('symbol', 'ZENTUSDT')  # 默认Alpha代币
            quantity = config.get('quantity', 100.0)  # 交易数量
            slippage_level = config.get('slippage_level', '万一')  # 滑点级别
            pricing_strategy = config.get('pricing_strategy', 'buy_price_based')  # 定价策略
            target_volume = config.get('target_volume', 5000.0)  # 目标交易量

            # 保存交易状态到文件
            status_file = f"trading_status_{username}.json"
            status_data = {
                "username": username,
                "running": True,
                "symbol": symbol,
                "quantity": quantity,
                "slippage_level": slippage_level,
                "pricing_strategy": pricing_strategy,
                "target_volume": target_volume,
                "current_volume": 0.0,  # 当前已完成交易量
                "start_time": datetime.now().isoformat(),
                "progress": 0.0,  # 进度百分比
            }

            with open(status_file, 'w', encoding='utf-8') as f:
                import json
                json.dump(status_data, f, indent=2, ensure_ascii=False)

            logger.info(f"用户 {username} Alpha交易配置已保存: {symbol}, 数量: {quantity}, 目标量: {target_volume} USDT, 滑点: {slippage_level}, 策略: {pricing_strategy}")

            # 启动交易循环(在后台线程中运行) - daemon=False确保进程不会立即退出
            import threading

            # 检查是否使用 OTO 模式
            if pricing_strategy == 'oto_fast':
                # OTO 快速刷分模式
                logger.info("🚀 使用 OTO 快速刷分模式")
                self.trading_thread = threading.Thread(
                    target=self.run_oto_trading_cycle,
                    args=(config,),
                    daemon=False
                )
            else:
                # 传统两步交易模式
                self.trading_thread = threading.Thread(
                    target=self.run_trading_cycle,
                    args=(config,),
                    daemon=False  # 改为False，防止主进程退出时线程被杀死
                )
            self.trading_thread.start()
            logger.info("交易线程已启动")

            return {
                "success": True,
                "message": "Alpha交易已启动",
                "config": {
                    "symbol": symbol,
                    "quantity": quantity,
                    "slippage_level": slippage_level,
                    "pricing_strategy": pricing_strategy,
                    "target_volume": target_volume
                }
            }

        except Exception as e:
            logger.error(f"启动用户 {username} 交易失败: {e}")
            return {"success": False, "error": str(e)}

    def stop_trading(self, username: str):
        """紧急停止交易 - 使用信号文件实现进程间通信"""
        try:
            logger.info(f"🛑 执行紧急停止: {username}")
            logger.info("🚨 创建停止信号文件，通知交易进程停止...")

            # 🚨 关键：创建停止信号文件，交易进程会检测到这个文件并停止
            stop_signal_file = f"stop_signal_{username}.flag"
            try:
                import os
                with open(stop_signal_file, 'w', encoding='utf-8') as f:
                    f.write(datetime.now().isoformat())
                logger.info(f"✅ 已创建停止信号文件: {stop_signal_file}")
            except Exception as e:
                logger.error(f"创建停止信号文件失败: {e}")
                return {"success": False, "error": f"创建停止信号文件失败: {e}"}

            # 如果当前进程就是交易进程（self.running为True），直接停止
            if self.running:
                logger.info("检测到当前进程正在交易，立即停止...")
                self.running = False

                # 停止WebSocket订单管理器
                self.stop_order_manager()

                # 等待交易线程结束
                if hasattr(self, 'trading_thread') and self.trading_thread and self.trading_thread.is_alive():
                    logger.info("⏳ 等待交易循环停止...")
                    self.trading_thread.join(timeout=5)

            logger.info("🔴 停止信号已发送，交易进程将自动检测并停止")

            return {"success": True, "message": "停止信号已发送，交易进程将自动停止并清仓"}

        except Exception as e:
            logger.error(f"紧急停止执行失败: {e}")
            return {"success": False, "error": str(e)}

    def pause_trading(self, username: str):
        """暂停交易 - 使用信号文件实现进程间通信"""
        try:
            logger.info(f"⏸️ 暂停交易: {username}")
            logger.info("📝 创建暂停信号文件，通知交易进程暂停...")

            # 创建暂停信号文件
            pause_signal_file = f"pause_signal_{username}.flag"
            try:
                import os
                with open(pause_signal_file, 'w', encoding='utf-8') as f:
                    f.write(datetime.now().isoformat())
                logger.info(f"✅ 已创建暂停信号文件: {pause_signal_file}")
            except Exception as e:
                logger.error(f"创建暂停信号文件失败: {e}")
                return {"success": False, "error": f"创建暂停信号文件失败: {e}"}

            # 如果当前进程就是交易进程，设置暂停标志
            if self.running:
                logger.info("检测到当前进程正在交易，设置暂停标志...")
                self.pause_after_sell = True  # 卖出后暂停

            logger.info("⏸️ 暂停信号已发送，交易进程将在完成当前卖出后暂停")

            return {"success": True, "message": "暂停信号已发送，将在完成当前卖出后暂停"}

        except Exception as e:
            logger.error(f"暂停交易失败: {e}")
            return {"success": False, "error": str(e)}

    def resume_trading(self, username: str):
        """继续交易 - 删除暂停信号文件"""
        try:
            logger.info(f"▶️ 继续交易: {username}")

            # 删除暂停信号文件
            pause_signal_file = f"pause_signal_{username}.flag"
            try:
                import os
                if os.path.exists(pause_signal_file):
                    os.remove(pause_signal_file)
                    logger.info(f"✅ 已删除暂停信号文件: {pause_signal_file}")
            except Exception as e:
                logger.warning(f"删除暂停信号文件失败: {e}")

            # 如果当前进程就是交易进程，取消暂停
            if self.running:
                logger.info("检测到当前进程正在交易，取消暂停标志...")
                self.is_paused = False
                self.pause_after_sell = False

            logger.info("▶️ 继续信号已发送，交易将恢复")

            return {"success": True, "message": "交易已恢复"}

        except Exception as e:
            logger.error(f"继续交易失败: {e}")
            return {"success": False, "error": str(e)}

    def get_trading_status(self, username: str):
        """获取交易状态"""
        try:
            status_file = f"trading_status_{username}.json"

            try:
                import json
                import os

                if os.path.exists(status_file):
                    with open(status_file, 'r', encoding='utf-8') as f:
                        status_data = json.load(f)

                    return {
                        "success": True,
                        "running": True,
                        "status": status_data
                    }
                else:
                    return {
                        "success": True,
                        "running": False,
                        "status": None
                    }

            except Exception as e:
                logger.error(f"读取交易状态文件失败: {e}")
                return {"success": False, "error": f"读取状态失败: {str(e)}"}

        except Exception as e:
            logger.error(f"获取用户 {username} 交易状态失败: {e}")
            return {"success": False, "error": str(e)}

    def update_trading_progress(self, username: str, current_volume: float) -> dict:
        """更新交易进度"""
        try:
            status_file = f"trading_status_{username}.json"
            import json
            import os

            if not os.path.exists(status_file):
                return {"success": False, "error": "交易状态文件不存在"}

            # 读取当前状态
            with open(status_file, 'r', encoding='utf-8') as f:
                status_data = json.load(f)

            # 更新进度
            target_volume = status_data.get('target_volume', 5000.0)
            progress = min((current_volume / target_volume) * 100, 100.0) if target_volume > 0 else 0.0

            status_data['current_volume'] = current_volume
            status_data['progress'] = progress
            status_data['last_update'] = datetime.now().isoformat()

            # 保存更新后的状态
            with open(status_file, 'w', encoding='utf-8') as f:
                json.dump(status_data, f, indent=2, ensure_ascii=False)

            logger.info(f"用户 {username} 交易进度更新: {current_volume:.2f}/{target_volume:.2f} USDT ({progress:.1f}%)")

            return {
                "success": True,
                "current_volume": current_volume,
                "target_volume": target_volume,
                "progress": progress
            }

        except Exception as e:
            logger.error(f"更新用户 {username} 交易进度失败: {e}")
            return {"success": False, "error": str(e)}

    def get_all_symbols_volume_in_timerange(self, account_id: str, start_time: int, end_time: int) -> dict:
        """查询指定时间段内所有币种的买单交易量"""
        try:
            # 使用debug级别，减少stderr输出
            logger.debug(f"🔍 查询账户 {account_id} 在时间段 {start_time}-{end_time} 的所有币种交易量")

            # 使用 get-order-history-merge 接口，直接读取 cumQuote 字段
            # 无需逐单调用 get-user-trades，大幅提升查询速度
            url = "https://www.binance.com/bapi/defi/v1/private/alpha-trade/order/get-order-history-merge"
            symbols_volume = {}
            page = 1
            page_size = 50

            while True:
                params = {
                    'page': page,
                    'rows': page_size,
                    'orderStatus': 'FILLED,PARTIALLY_FILLED',
                    'startTime': start_time,
                    'endTime': end_time,
                    'kind': 'LIMIT'
                }

                logger.debug(f"📤 第{page}页请求参数: {params}")
                response = self.session.get(url, params=params, headers=self.session.headers, timeout=10)

                if response.status_code == 200:
                    result = response.json()
                    if result.get('code') == '000000' and result.get('data'):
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
                                # 直接使用 cumQuote 字段（实际成交USDT金额）
                                # 无需额外调用 get-user-trades 逐单查询
                                buy_volume_for_order = float(order.get('cumQuote', 0))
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

    # ========== 核心交易方法 - 从老系统迁移 ==========

    def find_token_by_symbol(self, symbol: str) -> dict:
        """查找代币信息 - 完全复制老系统"""
        # 检查缓存
        if not hasattr(self, 'token_cache'):
            self.token_cache = {}

        if symbol in self.token_cache:
            logger.info(f"从缓存获取代币 {symbol}")
            return self.token_cache[symbol]

        logger.info(f"查找代币 {symbol}...")
        url = "https://www.binance.com/bapi/defi/v1/public/wallet-direct/buw/wallet/cex/alpha/all/token/list"

        try:
            response = self.session.get(url, headers=self.session.headers, timeout=10)
            if response.status_code == 200:
                data = response.json()
                if data.get('success'):
                    tokens = data.get('data', [])
                    for token in tokens:
                        if token.get('symbol', '').upper() == symbol.upper():
                            # 特殊处理ZENT
                            if symbol.upper() == 'ZENT':
                                token['alpha_id'] = 'ALPHA_346'
                                token['contractAddress'] = '0x8c321c2e323bc26c01df0dc62311482a1256fdf5'
                            else:
                                # 获取详细信息
                                detailed_info = self.get_token_detailed_info(token.get('contractAddress', ''))
                                if detailed_info:
                                    token.update(detailed_info)
                                else:
                                    # 如果无法获取详细信息，尝试从token list API中提取alpha_id
                                    # 有些代币可能在list接口中没有alphaId，但可以从其他字段获取
                                    logger.warning(f"无法从详细信息API获取 {symbol} 的alpha_id，尝试其他方式...")

                                    # 检查token本身是否有alphaId字段
                                    if 'alphaId' in token:
                                        token['alpha_id'] = token['alphaId']
                                        logger.info(f"从token list获取到alpha_id: {token['alpha_id']}")

                            # 确保token中有quoteAsset信息
                            if 'quoteAsset' not in token and 'quoteToken' not in token:
                                # 根据chainId判断使用USDT还是USDC
                                # chainId 56 = BSC链 -> USDT
                                # chainId 8453 = Base链 -> USDC
                                chain_id = token.get('chainId', '56')
                                if str(chain_id) == '8453':
                                    token['quoteAsset'] = 'USDC'
                                else:
                                    token['quoteAsset'] = 'USDT'

                            self.token_cache[symbol] = token
                            logger.info(f"找到代币: {token.get('name', '')} ({symbol}), alpha_id: {token.get('alpha_id', 'N/A')}, chainId: {token.get('chainId', 'N/A')}, quoteAsset: {token.get('quoteAsset', token.get('quoteToken', 'N/A'))}")
                            return token
            return None
        except Exception as e:
            logger.error(f"查找代币失败: {e}")
            return None

    def find_token_by_alpha_id(self, alpha_id: str) -> str:
        """通过alpha_id反查代币symbol"""
        # 检查缓存中是否有该alpha_id
        if hasattr(self, 'token_cache'):
            for symbol, token_info in self.token_cache.items():
                if token_info.get('alpha_id') == alpha_id:
                    return symbol

        # 如果缓存中没有,查询API
        logger.info(f"通过alpha_id查找代币: {alpha_id}")
        url = "https://www.binance.com/bapi/defi/v1/public/wallet-direct/buw/wallet/cex/alpha/all/token/list"

        try:
            response = self.session.get(url, headers=self.session.headers, timeout=10)
            if response.status_code == 200:
                data = response.json()
                if data.get('success'):
                    tokens = data.get('data', [])
                    for token in tokens:
                        # 获取详细信息以获取alpha_id
                        detailed_info = self.get_token_detailed_info(token.get('contractAddress', ''))
                        if detailed_info and detailed_info.get('alpha_id') == alpha_id:
                            symbol = token.get('symbol', '').upper()
                            logger.info(f"找到代币: {symbol} (alpha_id: {alpha_id})")
                            return symbol
            return None
        except Exception as e:
            logger.error(f"通过alpha_id查找代币失败: {e}")
            return None

    def get_slippage_ratios(self, slippage_level: str) -> tuple:
        """获取滑点比例"""
        slippage_map = {
            "万一": (0.0001, -0.0001),
            "万二": (0.0002, -0.0002),
            "万三": (0.0003, -0.0003),
            "万四": (0.0004, -0.0004),
            "万五": (0.0005, -0.0005),
            "万十": (0.001, -0.001)
        }
        return slippage_map.get(slippage_level, (0.0001, -0.0001))

    def calculate_trading_prices(self, current_price: float, slippage_level: str,
                                 pricing_strategy: str = "buy_price_based",
                                 actual_buy_price: float = None) -> tuple:
        """计算交易价格 - 支持多种定价策略"""
        buy_offset, sell_offset = self.get_slippage_ratios(slippage_level)

        # 方案A：基于市价策略（原方案）
        if pricing_strategy == "market_based":
            buy_price = current_price * (1 + buy_offset)
            sell_price = current_price * (1 + sell_offset)
            return round(buy_price, 6), round(sell_price, 6)

        # 方案B：基于买入价策略
        elif pricing_strategy == "buy_price_based":
            buy_price = current_price * (1 + buy_offset)
            if actual_buy_price:
                sell_price = actual_buy_price * (1 + sell_offset)
                return round(buy_price, 6), round(sell_price, 6)
            else:
                return round(buy_price, 6), None

        # 方案C：上涨趋势快速策略
        elif pricing_strategy == "uptrend_fast":
            # 买入：市价 * 0.9995 (万5折扣，确保快速成交)
            # 卖出：买入价 * 1.0015 (万1.5利润，基于买入价)
            buy_price = current_price * 0.9995
            if actual_buy_price:
                sell_price = actual_buy_price * 1.0015
                logger.info(f"🚀 上涨趋势策略: 买价 {actual_buy_price:.6f} + 万1.5利润 → 卖价 {sell_price:.6f}")
                return round(buy_price, 6), round(sell_price, 6)
            else:
                return round(buy_price, 6), None

        # 方案D：趋势自适应策略
        elif pricing_strategy == "adaptive_trend":
            # 简化版：使用基于买入价策略
            buy_price = current_price * (1 + buy_offset)
            if actual_buy_price:
                sell_price = actual_buy_price * (1 + sell_offset)
                return round(buy_price, 6), round(sell_price, 6)
            else:
                return round(buy_price, 6), None

        # 方案E：快速刷单策略（低买高卖）
        elif pricing_strategy == "fast_scalping":
            # 买入：市价 * 0.9999 (万1折扣)
            # 卖出：买入价 * 1.0001 (万1利润)
            buy_price = current_price * 0.9999
            if actual_buy_price:
                sell_price = actual_buy_price * 1.0001
                logger.info(f"🎯 快速刷单策略: 买价 {actual_buy_price:.6f} + 万1利润 → 卖价 {sell_price:.6f}")
                return round(buy_price, 6), round(sell_price, 6)
            else:
                return round(buy_price, 6), None

        # 方案F：市价差价策略（高买低卖）
        elif pricing_strategy == "market_spread":
            # 买入：市价 * 1.01 (高1%确保成交)
            # 卖出：市价 * 0.997 (低0.3%保持竞争力)
            buy_price = current_price * 1.01
            if actual_buy_price:
                sell_price = current_price * 0.997
                logger.info(f"💰 市价差价策略: 高买 {buy_price:.6f}, 低卖 {sell_price:.6f}")
                return round(buy_price, 6), round(sell_price, 6)
            else:
                return round(buy_price, 6), None

        # 方案G：市价同价买卖策略（纯市价）
        elif pricing_strategy == "market_neutral":
            # 买入：当前市价（不加价）
            # 卖出：当前市价（不加价）
            buy_price = current_price
            sell_price = current_price
            return round(buy_price, 6), round(sell_price, 6)

        # 方案H：固定价格买卖策略（买入价=卖出价）
        elif pricing_strategy == "fixed_price":
            # 买入：当前市价
            # 卖出：实际买入价（买入价和卖出价完全相同）
            buy_price = current_price
            if actual_buy_price:
                sell_price = actual_buy_price  # 卖出价 = 买入价，不加任何利润
                return round(buy_price, 6), round(sell_price, 6)
            else:
                return round(buy_price, 6), None

        # 方案I：市价高万一买，市价卖
        elif pricing_strategy == "market_high_buy":
            # 买入：市价 + 万1（确保快速成交）
            # 卖出：当前市价（不加价）
            buy_price = current_price * (1 + buy_offset)
            sell_price = current_price
            return round(buy_price, 6), round(sell_price, 6)

        # ========== 新策略：基于订单簿的精准定价 ==========

        # 方案J：订单簿做市策略 (orderbook_maker)
        # 买入：使用订单簿中间价，确保能成交
        # 卖出：买入价 + 万1，追求最小磨损或微利
        elif pricing_strategy == "orderbook_maker":
            # 买入价：使用传入的current_price（应该是中间价）
            buy_price = current_price
            if actual_buy_price:
                # 卖出价：买入成交价 + 万1
                sell_price = actual_buy_price * 1.0001
                logger.info(f"📈 订单簿做市策略: 买入={buy_price:.6f}, 卖出={sell_price:.6f} (买入价+万1)")
                return round(buy_price, 6), round(sell_price, 6)
            else:
                return round(buy_price, 6), None

        # 方案K：胜率策略 (win_rate)
        # 买入：使用订单簿中间价
        # 卖出：买入价 + 万2 (止盈)，如果价格下跌则买入价 - 万10 (止损)
        elif pricing_strategy == "win_rate":
            # 买入价：使用传入的current_price（应该是中间价）
            buy_price = current_price
            if actual_buy_price:
                # 默认卖出价：买入成交价 + 万2 (止盈目标)
                # 止损价需要在交易循环中处理
                sell_price = actual_buy_price * 1.0002
                logger.info(f"🎯 胜率策略: 买入={buy_price:.6f}, 止盈卖出={sell_price:.6f} (买入价+万2)")
                return round(buy_price, 6), round(sell_price, 6)
            else:
                return round(buy_price, 6), None

        # 方案L：混合策略 (hybrid) - 同时测试订单簿做市和胜率策略
        # 买入：使用订单簿中间价
        # 卖出：买入价 + 万1 (保守目标)
        elif pricing_strategy == "hybrid":
            buy_price = current_price
            if actual_buy_price:
                # 卖出价：买入成交价 + 万1
                sell_price = actual_buy_price * 1.0001
                logger.info(f"🔀 混合策略: 买入={buy_price:.6f}, 卖出={sell_price:.6f} (买入价+万1)")
                return round(buy_price, 6), round(sell_price, 6)
            else:
                return round(buy_price, 6), None

        # 方案M：快速低磨损策略 (fast_low_wear) - 智能风控版本
        # 买入：订单簿中间价（超时改best_ask）
        # 卖出：买入价 + 万1（超时改买入价，再超时改best_bid）
        # 特点：快速成交 + 低磨损 + 智能风控
        elif pricing_strategy == "fast_low_wear":
            buy_price = current_price  # 中间价
            if actual_buy_price:
                # 卖出价：买入成交价 + 万1
                sell_price = actual_buy_price * 1.0001
                logger.info(f"⚡ 快速低磨损: 买入={buy_price:.6f}, 卖出={sell_price:.6f} (买入价+万1)")
                return round(buy_price, 6), round(sell_price, 6)
            else:
                return round(buy_price, 6), None

        # 默认：使用基于市价策略
        else:
            buy_price = current_price * (1 + buy_offset)
            sell_price = current_price * (1 + sell_offset)
            return round(buy_price, 6), round(sell_price, 6)

    def place_order(self, token_info: dict, side: str, price: float, quantity: float):
        """下单 - 完全复制老系统逻辑

        Returns:
            tuple: (order_id, error_type)
                   - order_id: 订单ID，成功时返回；失败时为None
                   - error_type: 错误类型 ('2fa', 'balance', 'other', None)
        """
        url = "https://www.binance.com/bapi/asset/v1/private/alpha-trade/order/place"
        alpha_id = token_info.get('alpha_id', '')

        if not alpha_id:
            logger.error("缺少alphaId")
            return None, 'other'

        price = round(price, 6)

        # 处理数量
        if side == "SELL":
            import math
            # 卖出时不再减少数量，直接使用实际余额
            # 检查最低交易金额要求
            min_quantity_for_min_order = 0.01 / price
            if quantity < min_quantity_for_min_order:
                logger.warning(f"⚠️ 代币数量{quantity:.6f}不足最低交易要求(需要至少{min_quantity_for_min_order:.6f})，跳过交易")
                return None, 'balance'

            # 对于整数数量，保持整数；对于小数数量，保留2位小数
            if quantity >= 10:
                quantity = int(quantity)  # 大额使用整数
            else:
                quantity = math.floor(quantity * 100) / 100  # 小额保留2位小数

            if quantity <= 0:
                logger.warning(f"代币数量{quantity}太小，跳过交易")
                return None, 'balance'
        else:
            import math
            quantity = math.floor(quantity * 100) / 100

        # 构建订单数据
        if side == "BUY":
            payment_amount = round(price * quantity, 6)
            payment_wallet = "CARD"
        else:
            payment_amount = quantity
            payment_wallet = "ALPHA"

        # 获取正确的quoteAsset（有些代币用USDC，有些用USDT）
        quote_asset = token_info.get('quoteAsset', token_info.get('quoteToken', 'USDT'))

        payload = {
            "baseAsset": alpha_id,
            "quoteAsset": quote_asset,
            "side": side,
            "price": price,
            "quantity": quantity,
            "paymentDetails": [{
                "amount": payment_amount,
                "paymentWalletType": payment_wallet
            }]
        }

        # 根据chainId确定链名称
        chain_id = token_info.get('chainId', '56')
        chain_name = 'base' if str(chain_id) == '8453' else 'bsc'

        headers = self.session.headers.copy()
        headers.update({
            "content-type": "application/json",
            "referer": f"https://www.binance.com/zh-CN/alpha/{chain_name}/{token_info.get('contractAddress', '')}"
        })

        try:
            response = self.session.post(url, headers=headers, json=payload, timeout=5)

            # 🔍 检查并打印bizNo
            biz_no = response.headers.get('risk_challenge_biz_no')
            enable_flow = response.headers.get('risk_challenge_enable_flow')

            if biz_no:
                logger.info(f"🔑 获取到bizNo: {biz_no}")
                logger.info(f"🔑 enable_flow: {enable_flow}")
            else:
                logger.info(f"📭 未获取到bizNo (side: {side})")

            if response.status_code == 200:
                result = response.json()
                if result.get('success'):
                    order_id = result.get('data', '')
                    volume = price * quantity
                    logger.info(f"✓ {side}单下单成功: {quantity}@{price:.6f} (ID:{order_id}) {volume:.2f}U")
                    return order_id, None
                else:
                    error_msg = result.get('message', '未知错误')
                    error_code = result.get('code', '')

                    # 检测2FA认证错误 - 尝试自动验证
                    if '补充认证失败' in error_msg or error_code == '305009' or (biz_no and enable_flow == 'true'):
                        logger.error(f"✗ {side}单失败: {error_msg}")
                        logger.error(f"🔐 需要2FA验证 - bizNo: {biz_no}")

                        # 尝试自动2FA验证
                        if biz_no:
                            logger.info(f"🤖 尝试自动2FA验证...")
                            if self.auto_verify_2fa(biz_no):
                                logger.info(f"✅ 2FA验证成功，等待3秒后重新下单...")
                                # 🔧 等待3秒让币安系统完全解除2FA限制状态
                                time.sleep(3)
                                # 返回特殊标记，告诉调用方立即重试
                                return None, '2fa_verified'
                            else:
                                logger.error(f"❌ 自动2FA验证失败")
                                # 🔧 验证失败时，需要等待到下个验证码周期再重试
                                import random
                                current_time = time.time()
                                time_step = 30
                                # 计算到下个周期的时间，并额外加2-4秒确保完全跨越
                                wait_time = time_step - (current_time % time_step) + random.uniform(2, 4)
                                # 确保至少等待32秒
                                wait_time = max(wait_time, 32)
                                logger.info(f"⏳ 2FA验证失败，等待 {wait_time:.1f} 秒后重试（等待新验证码周期）...")
                                time.sleep(wait_time)
                                # 返回2FA失败标记，但已经等待过了，可以继续重试
                                return None, '2fa'
                        else:
                            logger.error(f"❌ 未获取到bizNo，无法自动验证")
                            return None, '2fa'

                    # 检测余额不足错误
                    if '余额不足' in error_msg:
                        logger.error(f"✗ {side}单失败: {error_msg}")
                        return None, 'balance'

                    # 检测订单金额不足0.1U的错误
                    if 'Total must be greater than 0.1USDT' in error_msg or 'must be greater than 0.1' in error_msg:
                        logger.info(f"💡 {side}单金额不足0.1U: {error_msg}")
                        return None, 'insufficient_amount'

                    logger.error(f"✗ {side}单失败: {error_msg}")
                    return None, 'other'
            else:
                logger.error(f"✗ {side}单HTTP错误: {response.status_code}")
                return None, 'other'
        except Exception as e:
            logger.error(f"✗ {side}单异常: {e}")
            return None, 'other'

    def place_oto_order(self, token_info: dict, buy_price: float, sell_price: float, quantity: float, max_retries: int = 3):
        self._last_order_2fa_failed = False  # 重置2FA失败标记
        """下OTO订单 - 买入成交后自动触发卖出

        OTO (One-Triggers-Other): 一次下单同时包含买入和卖出
        买入订单成交后，卖出订单自动激活

        Args:
            token_info: 代币信息
            buy_price: 买入价格
            sell_price: 卖出价格（买入成交后触发）
            quantity: 交易数量
            max_retries: 最大重试次数

        Returns:
            tuple: (success, (working_order_id, pending_order_id))
                   - success: 是否成功
                   - working_order_id: 买入订单ID
                   - pending_order_id: 待触发的卖出订单ID
        """
        url = "https://www.binance.com/bapi/asset/v1/private/alpha-trade/oto-order/place"
        alpha_id = token_info.get('alpha_id', '')

        if not alpha_id:
            logger.error("OTO订单缺少alphaId")
            return False, (None, None)

        # 格式化价格和数量
        buy_price = round(buy_price, 8)
        sell_price = round(sell_price, 8)

        import math
        if quantity > 100:
            quantity = int(quantity) + random.randint(-50, 50)  # 添加随机偏移
        else:
            quantity = math.floor(quantity * 100) / 100

        # 计算买入金额
        payment_amount = round(buy_price * quantity, 8)

        # 获取quoteAsset
        quote_asset = token_info.get('quoteAsset', token_info.get('quoteToken', 'USDT'))

        # 构建OTO订单数据
        payload = {
            "baseAsset": alpha_id,
            "quoteAsset": quote_asset,
            "workingSide": "BUY",
            "workingPrice": f"{buy_price:.8f}",
            "workingQuantity": f"{quantity}",
            "paymentDetails": [{
                "amount": f"{payment_amount:.8f}",
                "paymentWalletType": "CARD"
            }],
            "pendingPrice": f"{sell_price:.8f}"  # 卖出价格
        }

        # 根据chainId确定链名称
        chain_id = token_info.get('chainId', '56')
        chain_name = 'base' if str(chain_id) == '8453' else 'bsc'

        headers = self.session.headers.copy()
        headers.update({
            "content-type": "application/json",
            "referer": f"https://www.binance.com/zh-CN/alpha/{chain_name}/{token_info.get('contractAddress', '')}"
        })

        for attempt in range(1, max_retries + 1):
            try:
                logger.info(f"📤 下OTO单 (第{attempt}次): 买入价={buy_price:.8f}, 卖出价={sell_price:.8f}, 数量={quantity}")

                response = self.session.post(url, headers=headers, json=payload, timeout=5)

                # 检查2FA验证要求
                biz_no = response.headers.get('risk_challenge_biz_no')
                enable_flow = response.headers.get('risk_challenge_enable_flow')

                if response.status_code == 200:
                    result = response.json()
                    if result.get('success'):
                        data = result.get('data', {})
                        working_id = data.get('workingOrderId')
                        pending_id = data.get('pendingOrderId')

                        if working_id and pending_id:
                            logger.info(f"✅ OTO单成功! 买单ID: {working_id}, 待触发卖单ID: {pending_id}")
                            return True, (working_id, pending_id)
                        else:
                            logger.warning(f"❌ OTO单返回数据格式错误: {result}")
                    else:
                        error_msg = result.get('message', '未知错误')
                        logger.error(f"❌ OTO单失败: {error_msg}")

                        # 检测2FA认证错误 - 尝试自动验证
                        if '补充认证失败' in error_msg or (biz_no and enable_flow == 'true'):
                            logger.info(f"🔐 检测到2FA要求，尝试自动验证... bizNo={biz_no}")
                            if biz_no and self.auto_verify_2fa(biz_no):
                                logger.info(f"✅ 2FA验证成功，等待3秒后重试...")
                                time.sleep(3)
                                # 重试下单
                                retry_response = self.session.post(url, headers=headers, json=payload, timeout=5)
                                if retry_response.status_code == 200:
                                    retry_result = retry_response.json()
                                    if retry_result.get('success'):
                                        data = retry_result.get('data', {})
                                        working_id = data.get('workingOrderId')
                                        pending_id = data.get('pendingOrderId')
                                        if working_id and pending_id:
                                            logger.info(f"✅ OTO单(2FA后)成功! 买单ID: {working_id}, 卖单ID: {pending_id}")
                                            return True, (working_id, pending_id)
                            else:
                                logger.error(f"❌ 2FA验证失败")
                                self._last_order_2fa_failed = True

                        # 检查是否余额不足
                        if 'insufficient balance' in error_msg.lower():
                            return False, (None, None)

                else:
                    logger.error(f"❌ OTO单HTTP错误: {response.status_code}")

            except Exception as e:
                logger.error(f"❌ OTO单异常 (第{attempt}次): {e}")

            if attempt < max_retries:
                time.sleep(1)

        logger.error("❌ OTO单最终失败")
        return False, (None, None)

    def monitor_oto_buy_fill(self, buy_order_id: str, symbol_pair: str, timeout: int = 7) -> dict:
        """监控OTO买单成交状态

        Args:
            buy_order_id: 买单订单ID
            symbol_pair: 交易对
            timeout: 超时时间(秒)

        Returns:
            dict: {'filled': bool, 'qty': float, 'cost': float, 'avg_price': float}
        """
        start_time = time.time()
        check_interval = 0.5  # 每0.5秒检查一次

        while time.time() - start_time < timeout:
            try:
                # 优先用WebSocket检查
                if self.order_manager:
                    ws_status = self.order_manager.get_order_status(str(buy_order_id))
                    if ws_status and ws_status.get('status') == 'FILLED':
                        qty = float(ws_status.get('executedQty', 0))
                        cost = float(ws_status.get('cummulativeQuoteQty', 0))
                        avg_price = float(ws_status.get('price', 0))
                        # 如果cost为0，用qty*price计算
                        if cost == 0 and qty > 0 and avg_price > 0:
                            cost = qty * avg_price
                        elif cost > 0 and qty > 0:
                            avg_price = cost / qty
                        logger.info(f"✅ [WS] OTO买单成交: {qty:.6f}个, 成本: {cost:.4f}U")
                        return {'filled': True, 'qty': qty, 'cost': cost, 'avg_price': avg_price}

                # 回退到API检查
                order_status = self.get_order_status(buy_order_id, symbol_pair)
                if order_status.get('success'):
                    total_qty = order_status.get('total_qty', 0)
                    total_cost = order_status.get('total_quote_qty', 0)
                    if total_qty > 0:
                        avg_price = total_cost / total_qty if total_qty > 0 else 0
                        logger.info(f"✅ [API] OTO买单成交: {total_qty:.6f}个, 成本: {total_cost:.4f}U")
                        return {'filled': True, 'qty': total_qty, 'cost': total_cost, 'avg_price': avg_price}

            except Exception as e:
                logger.warning(f"⚠️ 检查OTO买单状态异常: {e}")

            time.sleep(check_interval)

        logger.warning(f"⏰ OTO买单 {timeout}秒内未成交")
        return {'filled': False, 'qty': 0, 'cost': 0, 'avg_price': 0}

    def monitor_oto_sell_fill(self, sell_order_id: str, symbol_pair: str, max_wait: int = 60,
                               token_info: dict = None, symbol: str = None) -> dict:
        """监控OTO卖单成交状态 - 参考API刷分版本的monitor_sell_until_exit

        关键改进：
        1. 无限循环直到卖单成交
        2. 超过max_wait秒后强制取消挂单并市价清仓
        3. 确保代币不会残留

        Args:
            sell_order_id: 待触发卖单订单ID
            symbol_pair: 交易对
            max_wait: 最大等待时间(秒)，超时后强制清仓
            token_info: 代币信息(用于清仓)
            symbol: 代币符号

        Returns:
            dict: {'filled': bool, 'qty': float, 'revenue': float, 'avg_price': float}
        """
        start_time = time.time()
        check_interval = 0.25  # 每0.25秒检查一次（和API版本一致）
        force_sold = False

        logger.info(f"🔍 开始监控OTO卖单 {sell_order_id}（最大等待 {max_wait}秒）...")

        while self.running:  # 无限循环直到成交或强制退出
            elapsed = time.time() - start_time

            try:
                # 优先用WebSocket检查
                if self.order_manager:
                    ws_status = self.order_manager.get_order_status(str(sell_order_id))
                    if ws_status:
                        status = ws_status.get('status', '')
                        if status == 'FILLED':
                            qty = float(ws_status.get('executedQty', 0))
                            revenue = float(ws_status.get('cummulativeQuoteQty', 0))
                            avg_price = revenue / qty if qty > 0 else 0
                            logger.info(f"✅ [WS] OTO卖单成交: {qty:.6f}个, 收入: {revenue:.4f}U")
                            return {'filled': True, 'qty': qty, 'revenue': revenue, 'avg_price': avg_price}
                        elif status == 'CANCELED':
                            logger.warning(f"⚠️ OTO卖单被取消，检查是否需要清仓...")
                            break  # 跳出循环去检查余额

                # 回退到API检查
                order_status = self.get_order_status(sell_order_id, symbol_pair)
                if order_status.get('success'):
                    total_qty = order_status.get('total_qty', 0)
                    total_revenue = order_status.get('total_quote_qty', 0)
                    if total_qty > 0:
                        avg_price = total_revenue / total_qty if total_qty > 0 else 0
                        logger.info(f"✅ [API] OTO卖单成交: {total_qty:.6f}个, 收入: {total_revenue:.4f}U")
                        return {'filled': True, 'qty': total_qty, 'revenue': total_revenue, 'avg_price': avg_price}

                # 超时检查 - 参考API版本的time_limit逻辑
                if elapsed >= max_wait:
                    logger.warning(f"🛑 卖单监控超过 {max_wait}s，取消挂单并强制市价清仓")
                    break  # 跳出循环进行强制清仓

                # 每10秒输出一次状态
                if int(elapsed) % 10 == 0 and int(elapsed) > 0:
                    logger.info(f"⏳ 等待卖单成交中... ({elapsed:.0f}s/{max_wait}s)")

            except Exception as e:
                logger.warning(f"⚠️ 检查OTO卖单状态异常: {e}")

            time.sleep(check_interval)

        # ========== 强制清仓逻辑 ==========
        logger.warning("🔥 启动强制清仓流程...")

        # 1. 取消所有挂单
        try:
            self.cancel_all_open_orders(symbol_pair)
            time.sleep(0.5)
        except Exception as e:
            logger.warning(f"取消挂单异常: {e}")

        # 2. 检查并清空代币余额
        if symbol:
            remaining = self.get_alpha_token_balance(symbol)
            if remaining and remaining > 0.01:
                logger.info(f"🔴 发现残留代币: {remaining:.6f}个，强制市价卖出")

                if token_info:
                    contract_address = token_info.get('contractAddress', '')
                    # 使用动态价格调整卖出
                    sold = self._force_market_sell_until_empty(token_info, symbol, symbol_pair, max_retries=5)
                    if sold:
                        force_sold = True
                        # 获取卖出结果
                        final_balance = self.get_alpha_token_balance(symbol)
                        if final_balance and final_balance < 0.01:
                            logger.info("✅ 强制清仓成功")
                            return {'filled': True, 'qty': remaining, 'revenue': 0, 'avg_price': 0, 'force_sold': True}

        logger.error("❌ 强制清仓失败，可能有代币残留!")
        return {'filled': False, 'qty': 0, 'revenue': 0, 'avg_price': 0}

    def _force_market_sell_until_empty(self, token_info: dict, symbol: str, symbol_pair: str, max_retries: int = 5) -> bool:
        """强制市价卖出直到余额清空 - 参考API版本的cancel_and_sell_excess_tokens

        Args:
            token_info: 代币信息
            symbol: 代币符号
            symbol_pair: 交易对
            max_retries: 最大重试次数

        Returns:
            bool: 是否成功清空
        """
        contract_address = token_info.get('contractAddress', '')

        for attempt in range(1, max_retries + 1):
            try:
                logger.info(f"🔄 强制清仓尝试 {attempt}/{max_retries}")

                # 1. 取消所有挂单
                self.cancel_all_open_orders(symbol_pair)
                time.sleep(0.3)

                # 2. 获取当前余额
                balance = self.get_alpha_token_balance(symbol)
                if not balance or balance < 0.01:
                    logger.info("✅ 余额已清空")
                    return True

                # 3. 获取当前价格
                current_price = self.get_current_price(contract_address)
                if not current_price:
                    logger.warning("无法获取价格")
                    time.sleep(1)
                    continue

                # 4. 设置激进的卖出价格（当前价格 * 0.99，低于市价1%）
                sell_price = current_price * 0.99

                # 5. 下市价卖单
                logger.info(f"📤 强制卖出: {balance:.4f}个 @ {sell_price:.8f}")

                # 使用现有的place_order方法
                success = self.place_order(
                    token_info=token_info,
                    side='SELL',
                    price=sell_price,
                    quantity=balance
                )

                if success:
                    # 等待成交
                    time.sleep(2)

                    # 检查余额
                    new_balance = self.get_alpha_token_balance(symbol)
                    if not new_balance or new_balance < 0.01:
                        logger.info("✅ 强制清仓成功")
                        return True
                    else:
                        logger.info(f"⚠️ 还有余额: {new_balance:.4f}")
                else:
                    logger.warning(f"❌ 卖单提交失败")

                time.sleep(1)

            except Exception as e:
                logger.error(f"❌ 强制清仓异常: {e}")
                time.sleep(1)

        logger.error(f"❌ 强制清仓最终失败（已重试{max_retries}次）")
        return False

    def cancel_all_open_orders(self, symbol_pair: str = None) -> bool:
        """取消所有挂单 - 参考API版本的cancel_all_order

        注意：API地址是 cancel-all 而不是 cancel-all-order
        """
        try:
            # 正确的API地址（和API刷分版本一致）
            url = "https://www.binance.com/bapi/defi/v1/private/alpha-trade/order/cancel-all"

            response = self.session.post(url, headers=self.session.headers, json={}, timeout=10)

            logger.info(f"🔄 取消挂单API响应: {response.status_code}")

            if response.status_code == 200:
                result = response.json()
                logger.info(f"🔄 取消挂单结果: {result}")
                if result.get('success'):
                    logger.info("✅ 已取消所有挂单")
                    # 清理本地订单状态（如果order_manager存在且有clear方法）
                    if self.order_manager and hasattr(self.order_manager, 'clear_all_orders'):
                        try:
                            self.order_manager.clear_all_orders()
                        except Exception:
                            pass
                    return True
                else:
                    logger.warning(f"取消挂单失败: {result.get('message', '未知错误')}")
            else:
                logger.warning(f"取消挂单HTTP错误: {response.status_code}, {response.text[:200]}")
            return False

        except Exception as e:
            logger.error(f"❌ 取消所有挂单异常: {e}")
            return False

    def _oto_cancel_and_sell_all(self, token_info: dict, symbol: str, symbol_pair: str, max_retries: int = 5) -> dict:
        """取消所有挂单并卖出代币 - 完全参考API版本的cancel_and_sell_excess_tokens

        这是OTO模式的核心清仓方法，确保：
        1. 先取消所有挂单（释放锁定的代币）
        2. 再卖出所有代币余额
        3. 如果余额不足错误，再次取消挂单后重试

        Args:
            token_info: 代币信息
            symbol: 代币符号
            symbol_pair: 交易对
            max_retries: 最大重试次数

        Returns:
            dict: {'success': bool, 'total_revenue': float, 'total_qty': float}
        """
        contract_address = token_info.get('contractAddress', '')
        total_revenue = 0.0  # 追踪实际卖出收入
        total_qty_sold = 0.0  # 追踪实际卖出数量

        for attempt in range(1, max_retries + 1):
            try:
                logger.info(f"🔄 取消挂单并清仓 (第{attempt}次尝试)")

                # 1. 取消所有挂单 - 多次调用确保取消成功
                for cancel_try in range(3):
                    if self.cancel_all_open_orders(symbol_pair):
                        logger.info(f"✅ 所有挂单已取消 (第{cancel_try+1}次)")
                        break
                    time.sleep(0.3)
                time.sleep(0.5)

                # 2. 检查代币余额
                balance = self.get_alpha_token_balance(symbol)
                if not balance or balance < 0.01:
                    logger.info("✅ 余额已清空，无需卖出")
                    return {'success': True, 'total_revenue': total_revenue, 'total_qty': total_qty_sold}

                # 3. 获取当前价格
                current_price = self.get_current_price(contract_address)
                if not current_price:
                    logger.warning("无法获取价格")
                    time.sleep(1)
                    continue

                balance_value = balance * current_price
                logger.info(f"🔍 当前余额: {balance:.4f}个 (价值 {balance_value:.2f}U)")

                if balance_value < 0.1:
                    logger.info("✅ 余额价值<0.1U，无需卖出")
                    return {'success': True, 'total_revenue': total_revenue, 'total_qty': total_qty_sold}

                # 4. 设置卖出价格（当前价格 * 0.995，低于市价0.5%确保成交 - 和API版本一致）
                sell_price = current_price * 0.995

                # 5. 下卖单 - 使用99.9%的余额避免精度问题
                import math
                adjusted_balance = math.floor(balance * 0.999 * 100) / 100
                if adjusted_balance <= 0:
                    adjusted_balance = balance

                logger.info(f"📤 清仓卖出: {adjusted_balance:.4f}个 @ {sell_price:.8f}")
                order_id, error_type = self.place_order(
                    token_info=token_info,
                    side='SELL',
                    price=sell_price,
                    quantity=adjusted_balance
                )

                if order_id:
                    # 等待成交
                    time.sleep(3)

                    # 获取订单实际成交情况
                    order_status = self.get_order_status(order_id, symbol_pair)
                    if order_status.get('success'):
                        filled_qty = order_status.get('total_qty', 0)
                        filled_revenue = order_status.get('total_quote_qty', 0)
                        if filled_qty > 0:
                            total_qty_sold += filled_qty
                            total_revenue += filled_revenue
                            logger.info(f"📊 卖单成交: {filled_qty:.4f}个, 收入: {filled_revenue:.4f}U")

                    # 检查余额
                    new_balance = self.get_alpha_token_balance(symbol)
                    if not new_balance or new_balance < 0.01:
                        logger.info(f"✅ 清仓成功, 总收入: {total_revenue:.4f}U")
                        return {'success': True, 'total_revenue': total_revenue, 'total_qty': total_qty_sold}
                    else:
                        new_value = new_balance * current_price
                        if new_value < 0.1:
                            logger.info(f"✅ 余额价值<0.1U，视为清仓成功, 总收入: {total_revenue:.4f}U")
                            return {'success': True, 'total_revenue': total_revenue, 'total_qty': total_qty_sold}
                        logger.info(f"⚠️ 还有余额: {new_balance:.4f} (价值 {new_value:.2f}U)")
                else:
                    # 关键改进：余额不足时，再次取消挂单后重试（参考API版本的place_market_order）
                    if error_type == 'balance':
                        logger.warning("❌ 余额不足，再次取消所有挂单后重试...")
                        self.cancel_all_open_orders(symbol_pair)
                        time.sleep(0.5)
                    else:
                        logger.warning(f"❌ 卖单提交失败: {error_type}")

                time.sleep(0.5)

            except Exception as e:
                logger.error(f"❌ 清仓异常: {e}")
                time.sleep(1)

        logger.error(f"❌ 清仓最终失败（已重试{max_retries}次）")
        return {'success': False, 'total_revenue': total_revenue, 'total_qty': total_qty_sold}

    def _oto_monitor_sell_until_done(self, sell_order_id: str, symbol_pair: str,
                                      token_info: dict, symbol: str, time_limit: int = 8) -> dict:
        """监控卖单直到成交或强制清仓 - 完全参考API版本的monitor_sell_until_exit

        关键特性：
        1. 无限循环直到卖单成交
        2. 超过time_limit秒后强制取消并市价清仓
        3. 确保不会有代币残留

        Args:
            sell_order_id: 卖单订单ID
            symbol_pair: 交易对
            token_info: 代币信息
            symbol: 代币符号
            time_limit: 持仓时间限制(秒)

        Returns:
            dict: {'filled': bool, 'qty': float, 'revenue': float}
        """
        start_time = time.time()
        check_interval = 0.25  # 每0.25秒检查一次（和API版本一致）

        logger.info(f"🔍 监控卖单 {sell_order_id}（持仓限制 {time_limit}秒）...")

        while self.running:
            elapsed = time.time() - start_time

            try:
                # 优先用WebSocket检查
                if self.order_manager:
                    ws_status = self.order_manager.get_order_status(str(sell_order_id))
                    if ws_status:
                        status = ws_status.get('status', '')
                        if status == 'FILLED':
                            qty = float(ws_status.get('executedQty', 0))
                            revenue = float(ws_status.get('cummulativeQuoteQty', 0))
                            avg_price = float(ws_status.get('price', 0))
                            # 如果revenue为0，用qty*price计算
                            if revenue == 0 and qty > 0 and avg_price > 0:
                                revenue = qty * avg_price
                            logger.info(f"🎉 卖单 {sell_order_id} 完全成交! 收入: {revenue:.4f}U")
                            return {'filled': True, 'qty': qty, 'revenue': revenue}

                # 回退到API检查
                order_status = self.get_order_status(sell_order_id, symbol_pair)
                if order_status.get('success'):
                    total_qty = order_status.get('total_qty', 0)
                    total_revenue = order_status.get('total_quote_qty', 0)
                    if total_qty > 0:
                        logger.info(f"🎉 卖单成交! 收入: {total_revenue:.4f}U")
                        return {'filled': True, 'qty': total_qty, 'revenue': total_revenue}

                # 超时检查 - 参考API版本的time_limit
                if elapsed >= time_limit:
                    logger.warning(f"🛑 持仓超过 {time_limit}s，取消并强制清仓")
                    break

                # 每10秒输出一次状态
                if int(elapsed) % 10 == 0 and int(elapsed) > 0 and int(elapsed * 4) % 40 == 0:
                    logger.info(f"⏳ 等待卖单... ({elapsed:.0f}s/{time_limit}s)")

            except Exception as e:
                logger.warning(f"⚠️ 检查卖单状态异常: {e}")

            time.sleep(check_interval)

        # ========== 超时强制清仓 ==========
        logger.warning("🔥 启动强制清仓...")

        # 记录清仓前的余额
        pre_balance = self.get_alpha_token_balance(symbol) or 0

        # 执行清仓并获取实际成交数据
        sell_result = self._oto_cancel_and_sell_all(token_info, symbol, symbol_pair, max_retries=5)

        # 检查是否清仓成功
        final_balance = self.get_alpha_token_balance(symbol)
        if not final_balance or final_balance < 0.01:
            # 使用实际成交收入，而不是估算
            actual_revenue = sell_result.get('total_revenue', 0)
            actual_qty = sell_result.get('total_qty', pre_balance)
            logger.info(f"✅ 强制清仓成功，实际收入: {actual_revenue:.4f}U")
            return {'filled': True, 'qty': actual_qty, 'revenue': actual_revenue, 'force_sold': True}
        else:
            logger.error(f"❌ 强制清仓失败，仍有余额: {final_balance}")
            return {'filled': False, 'qty': 0, 'revenue': 0}

    def run_oto_trading_cycle(self, config: dict):
        """OTO模式交易循环 - API刷分版本风格

        使用OTO反向订单一次性下买卖单，简化交易流程
        """
        logger.info("=" * 50)
        logger.info("🚀 run_oto_trading_cycle (OTO模式) 开始执行")
        logger.info(f"📝 配置: {config}")
        logger.info("=" * 50)

        import os
        import csv
        import random
        from datetime import datetime

        try:
            # 重置累计统计
            self.cumulative_buy_cost = 0.0
            self.cumulative_sell_revenue = 0.0
            self.cycle_count = 0

            # 初始化CSV日志文件（和API版本一致）
            log_dir = "logs"
            if not os.path.exists(log_dir):
                os.makedirs(log_dir)
            self.oto_log_file = f"{log_dir}/oto_trade_log_{self.username}.csv"
            logger.info(f"📝 交易日志文件: {self.oto_log_file}")

            symbol = config.get('symbol', 'ZENT')
            target_volume = config.get('target_volume', 5000.0)
            quantity = config.get('quantity', 100.0)
            use_random_quantity = config.get('use_random_quantity', False)
            min_quantity = int(config.get('min_quantity', 100))
            max_quantity = int(config.get('max_quantity', 200))

            # OTO 价格参数
            buy_margin = config.get('buy_margin', 1.0001)   # 买入价 = 中间价 * buy_margin
            sell_margin = config.get('sell_margin', 1.0001) # 卖出价 = 买入价 * sell_margin

            logger.info(f"🎯 目标交易量: {target_volume}U")
            logger.info(f"📊 买入溢价: {buy_margin}, 卖出溢价: {sell_margin}")

            # 定义交易记录函数（和API版本一致的CSV格式）
            def oto_log_transaction(side: str, order_id: str, alpha_id: str, qty: float, price: float, amount: float):
                """记录OTO交易到CSV文件"""
                try:
                    file_exists = os.path.exists(self.oto_log_file)
                    with open(self.oto_log_file, 'a', newline='', encoding='utf-8') as f:
                        writer = csv.writer(f)
                        if not file_exists:
                            # 写入表头
                            writer.writerow([
                                'timestamp', 'cycle', 'side', 'orderId', 'symbol',
                                'quantity', 'avg_price', 'cost_or_revenue'
                            ])
                        writer.writerow([
                            datetime.now().isoformat(),
                            self.cycle_count,
                            side,
                            order_id,
                            alpha_id,
                            f"{qty:.2f}",
                            f"{price:.8f}",
                            f"{amount:.4f}"
                        ])
                    logger.info(f"📝 交易记录已保存: {side} {qty:.2f} @ {price:.8f} = {amount:.4f}U")
                except Exception as e:
                    logger.warning(f"⚠️ 写入交易日志失败: {e}")

            # 查找代币
            token_info = self.find_token_by_symbol(symbol)
            if not token_info:
                logger.error(f"❌ 无法找到代币: {symbol}")
                return False

            alpha_id = token_info.get('alpha_id', '')
            symbol_pair = f"{alpha_id}USDT"
            contract_address = token_info.get('contractAddress', '')
            self.current_chain_id = token_info.get('chainId', '56')

            logger.info(f"✅ 代币: {symbol}, alpha_id: {alpha_id}")

            # 启动WebSocket订单簿
            if HAS_WEBSOCKET_ORDERBOOK:
                ws_started = self.start_websocket_orderbook(symbol, alpha_id)
                if ws_started:
                    logger.info("🌐 WebSocket订单簿已启动")
                    time.sleep(2)

            # 清理残留挂单
            logger.info("🧹 清理残留挂单...")
            open_orders = self.get_open_orders(symbol_pair)
            if open_orders:
                for order in open_orders:
                    order_id = order.get('orderId')
                    if order_id:
                        self.cancel_order(order_id, symbol_pair)
                        time.sleep(0.2)
                logger.info(f"✅ 清理了 {len(open_orders)} 个挂单")

            # 检查并清空存量持仓
            current_balance = self.get_alpha_token_balance(symbol)
            if current_balance and current_balance > 0.01:
                current_price = self.get_current_price(contract_address)
                if current_price:
                    balance_value = current_balance * current_price
                    logger.info(f"⚠️ 发现存量持仓: {current_balance:.4f}个 (价值 {balance_value:.2f}U)")
                    if balance_value >= 0.1:
                        self._dynamic_sell_with_price_adjustment(token_info, current_balance, contract_address, symbol_pair, emergency=False)
                        time.sleep(1)

            total_volume = 0.0
            has_active_order = False  # 订单锁标志，参考API版本
            oto_2fa_count = 0  # OTO模式2FA连续失败计数
            max_oto_2fa_retry = 3  # OTO模式2FA最大重试次数

            # ========== OTO 交易主循环 (参考API刷分版本) ==========
            while self.running and total_volume < target_volume:
                # 检查停止信号
                stop_signal_file = f"stop_signal_{self.username}.flag"
                if os.path.exists(stop_signal_file):
                    logger.info("🛑 检测到停止信号，清理后退出...")
                    self.running = False
                    os.remove(stop_signal_file)
                    # 停止前清仓
                    self._oto_cancel_and_sell_all(token_info, symbol, symbol_pair)
                    break

                # 检查暂停信号
                pause_signal_file = f"pause_signal_{self.username}.flag"
                if os.path.exists(pause_signal_file) or self.pause_after_sell:
                    logger.info("⏸️ 检测到暂停信号，进入暂停状态...")
                    self._enter_pause_state(pause_signal_file, token_info, symbol_pair)
                    if not self.running:
                        break

                # ========== 周期开始前：确保没有活跃订单/残留代币 ==========
                if has_active_order:
                    logger.warning("⚠️ 上一轮订单未完成，等待...")
                    time.sleep(1)
                    continue

                # 检查是否有残留代币（参考API版本的逻辑）
                # 用价值判断，不用数量，避免小额代币导致死循环
                pre_check_balance = self.get_alpha_token_balance(symbol)
                if pre_check_balance and pre_check_balance > 0.1:
                    current_price = self.get_current_price(contract_address)
                    if current_price:
                        balance_value = pre_check_balance * current_price
                        if balance_value >= 0.5:  # 只有价值>=0.5U才需要清理
                            logger.warning(f"⚠️ 周期开始前发现残留代币: {pre_check_balance} (价值{balance_value:.2f}U)，先清理...")
                            self._oto_cancel_and_sell_all(token_info, symbol, symbol_pair)
                            time.sleep(1)
                            continue

                self.cycle_count += 1
                has_active_order = True  # 标记有活跃订单
                logger.info(f"\n{'='*50}")
                logger.info(f"=== OTO周期 {self.cycle_count} ===")

                try:
                    # 1. 获取订单簿价格
                    orderbook = self.get_orderbook_smart(symbol_pair, alpha_id)
                    if not orderbook or not orderbook.get('mid_price'):
                        current_price = self.get_current_price(contract_address)
                        if not current_price:
                            logger.warning("无法获取价格，等待2秒重试...")
                            has_active_order = False
                            time.sleep(2)
                            continue
                        mid_price = current_price
                        logger.info(f"📊 使用K线价格: {mid_price:.8f}")
                    else:
                        mid_price = orderbook['mid_price']
                        logger.info(f"📊 订单簿中间价: {mid_price:.8f}")

                    # 2. 计算买卖价格
                    buy_price = mid_price * buy_margin
                    sell_price = buy_price * sell_margin
                    logger.info(f"💰 买入={buy_price:.8f}, 卖出={sell_price:.8f}")

                    # 3. 随机数量
                    if use_random_quantity:
                        current_qty = float(random.randint(min_quantity, max_quantity))
                    else:
                        current_qty = quantity
                    logger.info(f"📦 数量: {current_qty:.0f}")

                    # 4. 下OTO单
                    success, (buy_order_id, sell_order_id) = self.place_oto_order(
                        token_info, buy_price, sell_price, current_qty
                    )

                    if not success:
                        logger.warning("❌ OTO下单失败")

                        # 检查是否是2FA失败
                        if getattr(self, '_last_order_2fa_failed', False):
                            oto_2fa_count += 1
                            logger.warning(f"⚠️ OTO检测到2FA认证要求 (第{oto_2fa_count}/{max_oto_2fa_retry}次)")

                            if oto_2fa_count >= max_oto_2fa_retry:
                                logger.error(f"💥 OTO连续{max_oto_2fa_retry}次遇到2FA认证，确认需要完成双因素认证")
                                logger.error(f"🔐 立即停止交易")
                                self.is_emergency_clearing = True
                                self.running = False
                                self._record_2fa_required("OTO交易连续2FA认证失败", None)
                                break
                        else:
                            oto_2fa_count = 0  # 不是2FA错误，重置计数

                        # 下单失败可能是余额不足（代币被锁定），尝试清理
                        self._oto_cancel_and_sell_all(token_info, symbol, symbol_pair)
                        has_active_order = False
                        time.sleep(2)
                        continue

                    # ========== 5. 监控买单成交 (参考API版本的monitor_initial_buy) ==========
                    logger.info(f"🔍 监控买单 {buy_order_id} (超时7秒)...")
                    buy_result = self.monitor_oto_buy_fill(buy_order_id, symbol_pair, timeout=7)

                    if not buy_result['filled']:
                        # 买单超时未成交 - 取消订单，但需要检查是否已部分/全部成交
                        logger.warning("⏰ 买单超时，取消并结束本轮...")
                        self.cancel_order(buy_order_id, symbol_pair)
                        time.sleep(0.5)

                        # 通过 get-order-history-merge 查询OTO买单实际成交量
                        # (get-user-trades 无法查到OTO自动触发的交易，只有这个API能查到)
                        actual_cost = self.get_oto_order_actual_cost(buy_order_id)
                        if actual_cost > 0:
                            logger.info(f"📊 买单超时但实际已成交: {actual_cost:.4f}U，计入交易量")
                            total_volume += actual_cost
                            self.cumulative_buy_cost += actual_cost
                            self.update_trading_progress(self.username, total_volume)

                        # 关键：也要取消对应的卖单（OTO卖单可能已挂出）
                        if sell_order_id:
                            self.cancel_order(sell_order_id, symbol_pair)

                        # 清理可能的残留
                        self._oto_cancel_and_sell_all(token_info, symbol, symbol_pair)
                        has_active_order = False
                        time.sleep(1)  # 等待后再继续
                        continue

                    # ========== 6. 买单成交，进入卖单监控阶段 ==========
                    logger.info(f"✅ 买单成交! 成本: {buy_result['cost']:.4f}U")

                    # 📝 记录买入交易到CSV
                    buy_avg_price = buy_result.get('avg_price', buy_price)
                    oto_log_transaction('BUY', buy_order_id, alpha_id,
                                       buy_result.get('qty', current_qty), buy_avg_price, buy_result['cost'])

                    logger.info(f"🔍 开始监控卖单 {sell_order_id} (无超时，直到成交或强制清仓)...")

                    # 参考API版本的monitor_sell_until_exit - 必须等到卖单完成
                    sell_result = self._oto_monitor_sell_until_done(
                        sell_order_id, symbol_pair, token_info, symbol, time_limit=8
                    )

                    # ========== 7. 统计本轮交易 ==========
                    cycle_buy_cost = buy_result['cost']

                    if sell_result['filled']:
                        cycle_sell_revenue = sell_result['revenue']
                        cycle_pnl = cycle_sell_revenue - cycle_buy_cost

                        self.cumulative_buy_cost += cycle_buy_cost
                        self.cumulative_sell_revenue += cycle_sell_revenue
                        total_volume += cycle_buy_cost  # OTO模式币安只计买入量

                        # 📝 记录卖出交易到CSV
                        sell_qty = sell_result.get('qty', current_qty)
                        sell_avg_price = cycle_sell_revenue / sell_qty if sell_qty > 0 else sell_price
                        sell_side = 'FORCE_SELL' if sell_result.get('force_sold') else 'SELL'
                        oto_log_transaction(sell_side, sell_order_id, alpha_id,
                                           sell_qty, sell_avg_price, cycle_sell_revenue)

                        total_pnl = self.cumulative_sell_revenue - self.cumulative_buy_cost

                        logger.info(f"📊 周期 {self.cycle_count} 完成:")
                        logger.info(f"   买入: {cycle_buy_cost:.4f}U, 卖出: {cycle_sell_revenue:.4f}U, 本轮PnL: {cycle_pnl:+.4f}U")
                        logger.info(f"   累计: 买入={self.cumulative_buy_cost:.2f}U, 卖出={self.cumulative_sell_revenue:.2f}U")
                        logger.info(f"   进度: {total_volume:.2f}/{target_volume:.2f}U ({total_volume/target_volume*100:.1f}%)")

                        # 更新进度到状态文件
                        self.update_trading_progress(self.username, total_volume)
                    else:
                        # 卖单失败（强制清仓后），买入已成交，仍需计入交易量
                        logger.warning(f"⚠️ 本轮卖单未正常成交，已强制清仓")
                        self.cumulative_buy_cost += cycle_buy_cost
                        total_volume += cycle_buy_cost  # 买入已成交，计入交易量
                        self.update_trading_progress(self.username, total_volume)
                        logger.info(f"   进度(卖单失败): {total_volume:.2f}/{target_volume:.2f}U ({total_volume/target_volume*100:.1f}%)")

                except Exception as cycle_error:
                    # 参考API版本：任何异常都要清仓
                    logger.error(f"❌ 周期异常: {cycle_error}")
                    self._oto_cancel_and_sell_all(token_info, symbol, symbol_pair)

                finally:
                    # 参考API版本：周期结束，重置订单标志
                    has_active_order = False
                    logger.info(f"周期 {self.cycle_count} 处理完毕")

                # 短暂延迟后继续下一轮
                cycle_delay = random.uniform(0.3, 0.8)
                time.sleep(cycle_delay)

            # ========== 交易结束 ==========
            logger.info("=" * 50)
            logger.info("🏁 OTO交易循环结束")
            logger.info(f"📊 最终统计:")
            logger.info(f"   总周期: {self.cycle_count}")
            logger.info(f"   累计买入: {self.cumulative_buy_cost:.2f}U")
            logger.info(f"   累计卖出: {self.cumulative_sell_revenue:.2f}U")
            logger.info(f"   总交易量: {total_volume:.2f}U")
            total_pnl = self.cumulative_sell_revenue - self.cumulative_buy_cost
            logger.info(f"   总磨损/盈利: {total_pnl:+.4f}U ({total_pnl/self.cumulative_buy_cost*100 if self.cumulative_buy_cost > 0 else 0:+.4f}%)")
            logger.info("=" * 50)

            # 清理剩余持仓
            remaining = self.get_alpha_token_balance(symbol)
            if remaining and remaining > 0.01:
                logger.info(f"🧹 清理剩余持仓: {remaining:.4f}个")
                self._force_market_sell_until_empty(token_info, symbol, symbol_pair, max_retries=10)

            # 🛑 停止WebSocket订单簿
            self.stop_websocket_orderbook()

            # 📊 更新磨损记录
            try:
                final_usdt = self.get_usdt_balance()
                if final_usdt > 0:
                    logger.info(f"💰 最终USDT余额: {final_usdt:.2f}")
                    self.wear_manager.end_trading_record(
                        username=self.username,
                        final_balance=final_usdt,
                        volume=total_volume,
                        cycles=self.cycle_count,
                        notes="OTO交易完成"
                    )
                    if self.initial_balance > 0:
                        profit = final_usdt - self.initial_balance
                        profit_rate = (profit / self.initial_balance * 100)
                        profit_emoji = "📈" if profit >= 0 else "📉"
                        logger.info(f"{profit_emoji} 总盈亏: {profit:+.2f} USDT ({profit_rate:+.2f}%)")
                    logger.info("✅ 磨损记录已更新")
            except Exception as e:
                logger.error(f"❌ 更新磨损记录失败: {e}")

            # 📊 保存交易记录并上传到服务器
            try:
                logger.info("📊 开始保存交易记录...")
                self.save_and_upload_trading_record(total_volume, self.cycle_count, target_volume)
                logger.info("✅ 交易记录保存和上传完成")
            except Exception as e:
                logger.error(f"❌ 保存交易记录失败: {e}")

            # 🚨 更新状态文件为完成状态
            status_file = f"trading_status_{self.username}.json"
            try:
                if os.path.exists(status_file):
                    with open(status_file, 'r', encoding='utf-8') as f:
                        status_data = json.load(f)
                    status_data['running'] = False
                    status_data['completed'] = True
                    status_data['end_time'] = time.strftime("%Y-%m-%d %H:%M:%S")
                    status_data['final_volume'] = total_volume
                    status_data['total_pnl'] = total_pnl
                    with open(status_file, 'w', encoding='utf-8') as f:
                        json.dump(status_data, f, ensure_ascii=False, indent=2)
                    logger.info("✅ 状态文件已更新为完成状态")
            except Exception as e:
                logger.warning(f"更新状态文件失败: {e}")

            # 🚨 重置运行状态，允许再次启动
            self.running = False
            logger.info("✅ 交易状态已重置，可以再次启动")

            return True

        except Exception as e:
            logger.error(f"❌ OTO交易循环异常: {e}")
            import traceback
            logger.error(traceback.format_exc())

            # 异常时也要尝试清仓
            try:
                logger.warning("🔥 异常发生，尝试紧急清仓...")
                self.cancel_all_open_orders(symbol_pair if 'symbol_pair' in locals() else None)
                if 'symbol' in locals() and 'token_info' in locals():
                    self._force_market_sell_until_empty(token_info, symbol, symbol_pair, max_retries=5)
            except Exception as cleanup_error:
                logger.error(f"❌ 紧急清仓也失败: {cleanup_error}")

            # 🛑 停止WebSocket订单簿
            self.stop_websocket_orderbook()

            # 更新状态文件为失败状态
            status_file = f"trading_status_{self.username}.json"
            try:
                if os.path.exists(status_file):
                    with open(status_file, 'r', encoding='utf-8') as f:
                        status_data = json.load(f)
                    status_data['running'] = False
                    status_data['error'] = str(e)
                    status_data['end_time'] = time.strftime("%Y-%m-%d %H:%M:%S")
                    with open(status_file, 'w', encoding='utf-8') as f:
                        json.dump(status_data, f, ensure_ascii=False, indent=2)
                    logger.info("✅ 状态文件已更新为失败状态")
            except Exception as status_error:
                logger.warning(f"更新状态文件失败: {status_error}")

            return False

    def check_order_status_simple(self, order_id: str) -> str:
        """检查订单状态 - 优先使用WebSocket，回退到API"""

        # 🔧 方法0: 优先从WebSocket OrderManager获取状态（最准确）
        if self.order_manager:
            ws_status = self.order_manager.get_order_status(str(order_id))
            if ws_status:
                status = ws_status.get('status', '')
                if status == 'FILLED':
                    return 'FILLED'
                elif status == 'CANCELED':
                    return 'CANCELED'
                elif status in ['NEW', 'PARTIALLY_FILLED']:
                    return 'PENDING'

        # 方法1: 检查挂单列表
        url = "https://www.binance.com/bapi/defi/v1/private/alpha-trade/order/get-open-order"

        try:
            response = self.session.get(url, headers=self.session.headers, timeout=3)

            if response.status_code == 200:
                result = response.json()
                if result.get('success'):
                    orders = result.get('data', [])

                    for order in orders:
                        if order.get('orderId') == str(order_id):
                            return 'PENDING'

                    # 方法2: 查历史订单确认
                    try:
                        from datetime import datetime, timedelta
                        now = datetime.now()
                        start_time = int((now - timedelta(minutes=2)).timestamp() * 1000)
                        end_time = int(now.timestamp() * 1000)

                        history_url = "https://www.binance.com/bapi/defi/v1/private/alpha-trade/order/get-order-history-merge"
                        params = {'page': '1', 'rows': '10', 'startTime': str(start_time), 'endTime': str(end_time)}

                        history_resp = self.session.get(history_url, params=params, headers=self.session.headers, timeout=3)
                        if history_resp.status_code == 200:
                            history_result = history_resp.json()
                            if history_result.get('success'):
                                history_orders = history_result.get('data', {}).get('list', [])
                                for hist_order in history_orders:
                                    if str(hist_order.get('orderId')) == str(order_id):
                                        status = hist_order.get('status', '')
                                        if status == 'FILLED':
                                            return 'FILLED'
                                        elif status == 'CANCELED':
                                            return 'CANCELED'
                                        else:
                                            return 'PENDING'
                    except Exception as e:
                        logger.debug(f"历史订单查询异常: {e}")

                    # 🔧 修复：API都查不到时，再给WebSocket一次机会（等待推送）
                    if self.order_manager:
                        time.sleep(0.5)  # 等待WebSocket推送
                        ws_status = self.order_manager.get_order_status(str(order_id))
                        if ws_status:
                            status = ws_status.get('status', '')
                            if status == 'FILLED':
                                return 'FILLED'
                            elif status == 'CANCELED':
                                return 'CANCELED'
                            elif status in ['NEW', 'PARTIALLY_FILLED']:
                                return 'PENDING'

                    # 最后仍然查不到，返回PENDING（保守策略，避免假成交）
                    logger.warning(f"⚠️ 订单{order_id}状态未知，保守返回PENDING")
                    return 'PENDING'
                else:
                    return 'ERROR'
            else:
                return 'ERROR'
        except Exception as e:
            logger.error(f"检查订单状态异常: {e}")
            return 'ERROR'

    def log_transaction(self, order_details: dict, side: str = None, order_id: str = None) -> bool:
        """
        统一的交易记录函数 - 类似API刷分版本
        在任何订单成交时调用此函数，自动记录到磨损管理器

        Args:
            order_details: 订单详情，包含 quantity/executedQty, price/avgPrice, volume 等
            side: 交易方向 "BUY" 或 "SELL"，如果为None则从order_details中获取
            order_id: 订单ID，用于精确去重

        Returns:
            是否记录成功
        """
        try:
            # 获取交易方向
            if side is None:
                side = order_details.get('side', '').upper()

            if side not in ['BUY', 'SELL']:
                logger.warning(f"📊 [log_transaction] 无效的交易方向: {side}")
                return False

            # 获取order_id（用于精确去重）
            if order_id is None:
                order_id = order_details.get('orderId') or order_details.get('order_id')

            # 获取成交数量
            quantity = (
                order_details.get('quantity') or
                order_details.get('executedQty') or
                order_details.get('total_qty') or
                0
            )
            quantity = float(quantity) if quantity else 0

            # 获取成交价格
            price = (
                order_details.get('price') or
                order_details.get('avgPrice') or
                order_details.get('executedPrice') or
                0
            )
            price = float(price) if price else 0

            # 获取成交金额（如果有的话）
            volume = order_details.get('volume') or order_details.get('total_quote_qty')
            if volume:
                volume = float(volume)
            elif quantity > 0 and price > 0:
                volume = quantity * price
            else:
                volume = 0

            # 验证数据有效性
            if quantity <= 0 or price <= 0:
                logger.warning(f"📊 [log_transaction] 交易数据无效: quantity={quantity}, price={price}")
                return False

            logger.info(f"📊 [log_transaction] 记录{side}交易: {quantity:.6f} @ {price:.6f} = {volume:.4f}U (order_id={order_id})")

            # 🔄 基于order_id的精确去重（如果有order_id的话）
            if not hasattr(self, '_recorded_order_ids'):
                self._recorded_order_ids = set()

            if order_id:
                order_key = f"{order_id}_{side}"
                if order_key in self._recorded_order_ids:
                    logger.warning(f"📊 ⚠️ 订单已记录过，跳过: order_id={order_id}, side={side}")
                    return True  # 返回True表示"成功"，但实际跳过
                # 记录order_id
                self._recorded_order_ids.add(order_key)
                # 限制集合大小，避免内存无限增长
                if len(self._recorded_order_ids) > 1000:
                    # 只保留最近的500个
                    self._recorded_order_ids = set(list(self._recorded_order_ids)[-500:])

            # 获取磨损记录
            wear_record = self.wear_manager.get_user_wear_record(self.username)

            if not wear_record:
                logger.warning(f"📊 [log_transaction] 未找到用户 {self.username} 的磨损记录")
                return False

            if wear_record.status != "trading":
                logger.warning(f"📊 [log_transaction] 磨损记录状态不是trading: {wear_record.status}")
                return False

            # 记录交易
            if side == "BUY":
                wear_record.add_buy_trade(quantity, price)
                logger.info(f"📊 ✅ 买入已记录: {quantity:.6f} @ {price:.6f}")
            else:  # SELL
                wear_record.add_sell_trade(quantity, price)
                logger.info(f"📊 ✅ 卖出已记录: {quantity:.6f} @ {price:.6f}")

            # 保存到文件
            user_file = self.wear_manager.get_user_file_path(self.username)
            with open(user_file, 'w', encoding='utf-8') as f:
                import json
                json.dump(wear_record.to_dict(), f, indent=2, ensure_ascii=False)

            logger.info(f"📊 ✅ 磨损记录已保存")
            return True

        except Exception as e:
            logger.error(f"📊 ❌ log_transaction失败: {e}")
            import traceback
            logger.error(f"异常堆栈: {traceback.format_exc()}")
            return False

    def _record_cycle_trades_via_api(self, buy_order_id, sell_order_id, symbol_pair: str):
        """
        交易周期完成时用API查询真实成交并记录
        这是唯一记录交易的地方，确保所有记录都来自API真实数据
        """
        try:
            logger.info(f"📊 [API记录] 开始查询交易周期成交数据...")

            cycle_buy_volume = 0.0
            cycle_sell_volume = 0.0

            # 查询买单真实成交
            if buy_order_id:
                buy_status = self.get_order_status(buy_order_id, symbol_pair)
                if buy_status and buy_status.get('success'):
                    buy_qty = float(buy_status.get('total_qty', 0))
                    buy_volume = float(buy_status.get('total_quote_qty', 0))
                    if buy_qty > 0:
                        buy_price = buy_volume / buy_qty
                        self.log_transaction({
                            'quantity': buy_qty,
                            'price': buy_price,
                            'volume': buy_volume
                        }, "BUY", order_id=buy_order_id)
                        logger.info(f"📊 ✅ API记录买单: {buy_qty:.6f}@{buy_price:.6f} = {buy_volume:.4f}U")
                        cycle_buy_volume = buy_volume
                    else:
                        logger.warning(f"📊 ⚠️ 买单无成交: order_id={buy_order_id}")
                else:
                    logger.warning(f"📊 ⚠️ 无法获取买单状态: order_id={buy_order_id}")

            # 查询卖单真实成交
            if sell_order_id:
                sell_status = self.get_order_status(sell_order_id, symbol_pair)
                if sell_status and sell_status.get('success'):
                    sell_qty = float(sell_status.get('total_qty', 0))
                    sell_volume = float(sell_status.get('total_quote_qty', 0))
                    if sell_qty > 0:
                        sell_price = sell_volume / sell_qty
                        self.log_transaction({
                            'quantity': sell_qty,
                            'price': sell_price,
                            'volume': sell_volume
                        }, "SELL", order_id=sell_order_id)
                        logger.info(f"📊 ✅ API记录卖单: {sell_qty:.6f}@{sell_price:.6f} = {sell_volume:.4f}U")
                        cycle_sell_volume = sell_volume
                    else:
                        logger.warning(f"📊 ⚠️ 卖单无成交: order_id={sell_order_id}")
                else:
                    logger.warning(f"📊 ⚠️ 无法获取卖单状态: order_id={sell_order_id}")

            # 🎯 胜率统计：如果有买有卖，计算盈亏并记录（仅在风控启用时）
            if cycle_buy_volume > 0 and cycle_sell_volume > 0 and hasattr(self, 'risk_control'):
                pnl = cycle_sell_volume - cycle_buy_volume
                is_win = pnl >= 0
                self.record_trade_result(is_win)

                # 打印本轮盈亏和胜率
                win_rate_7 = self.get_win_rate(7)
                win_rate_total = self.get_win_rate(0)
                pnl_emoji = "✅" if is_win else "❌"
                logger.info(f"📊 本轮盈亏: {pnl:+.4f}U {pnl_emoji} | 胜率(7笔): {win_rate_7:.1f}% | 总胜率: {win_rate_total:.1f}% ({self.risk_control['total_wins']}胜/{self.risk_control['total_losses']}负)")

            logger.info(f"📊 [API记录] 交易周期记录完成")

        except Exception as e:
            logger.error(f"📊 ❌ _record_cycle_trades_via_api失败: {e}")
            import traceback
            logger.error(f"异常堆栈: {traceback.format_exc()}")

    def wait_for_order_completion(self, order_id: str, side: str, timeout: int = 3, symbol_pair: str = "", order_qty: float = 0, order_price: float = 0) -> dict:
        """等待订单完成 - 返回成交详情"""
        start_time = time.time()
        check_count = 0

        # 🚨 紧急清仓时允许继续等待订单
        while time.time() - start_time < timeout and (self.running or self.is_emergency_clearing):
            status = self.check_order_status_simple(order_id)
            check_count += 1

            if status == 'FILLED':
                # 获取订单详情
                order_detail = self.get_order_detail(order_id)
                logger.info(f"✅ {side}单成交")

                if order_detail:
                    # 使用统一的log_transaction记录交易（传入order_id用于精确去重）
                    self.log_transaction(order_detail, side, order_id=order_id)
                else:
                    # order_detail为None时，尝试通过get_order_status获取成交信息
                    logger.warning(f"⚠️ get_order_detail返回None，尝试通过get_order_status获取成交信息 (symbol_pair={symbol_pair})")
                    order_status = self.get_order_status(order_id, symbol_pair)
                    logger.info(f"🔍 get_order_status返回: success={order_status.get('success')}, total_qty={order_status.get('total_qty')}, total_quote_qty={order_status.get('total_quote_qty')}")
                    if order_status.get('success') and order_status.get('total_qty', 0) > 0:
                        qty = order_status.get('total_qty', 0)
                        quote_qty = order_status.get('total_quote_qty', 0)
                        avg_price = quote_qty / qty if qty > 0 else 0
                        self.log_transaction({
                            'quantity': qty,
                            'price': avg_price,
                            'volume': quote_qty
                        }, side, order_id=order_id)
                        order_detail = {'quantity': qty, 'price': avg_price, 'volume': quote_qty}
                    elif order_qty > 0 and order_price > 0:
                        # 最后的fallback：使用下单时的数量和价格
                        logger.warning(f"⚠️ API无法获取成交详情，使用下单参数: {order_qty}@{order_price}")
                        volume = order_qty * order_price
                        self.log_transaction({
                            'quantity': order_qty,
                            'price': order_price,
                            'volume': volume
                        }, side, order_id=order_id)
                        order_detail = {'quantity': order_qty, 'price': order_price, 'volume': volume}
                    else:
                        logger.warning(f"⚠️ 无法获取{side}单成交详情")

                return {"success": True, "detail": order_detail}
            elif status == 'ERROR':
                logger.error(f"❌ {side}单状态检查失败")
                return {"success": False, "error": "状态查询失败"}

            # 智能延迟
            delay = 0.8 if check_count == 1 else 1.2
            logger.info(f"🔄 {side}单未成交，{delay:.1f}秒后重试 (第{check_count}次检查)")
            time.sleep(delay)

        if not self.running and not self.is_emergency_clearing:
            logger.warning(f"🚨 {side}单等待被停止中断")
            return {"success": False, "error": "交易已停止"}

        logger.warning(f"⏰ {side}单等待超时")
        return {"success": False, "error": "超时"}

    def get_order_detail(self, order_id: str) -> dict:
        """获取订单详情 - 优先从WebSocket获取，回退到REST API"""
        # 方法0: 优先从WebSocket OrderManager获取（最快最准确）
        if self.order_manager:
            for attempt in range(3):  # 最多等待3秒
                ws_detail = self.order_manager.get_order_detail(order_id)
                if ws_detail:
                    logger.info(f"📊 从WebSocket获取订单详情: {ws_detail['quantity']}@{ws_detail['price']}")
                    return ws_detail
                time.sleep(1)  # 等待WebSocket推送

        # 方法1: 使用 get-order-history-merge (API刷分版本使用的方法)
        try:
            from datetime import datetime, timedelta
            now = datetime.now()
            start_time = int((now - timedelta(minutes=5)).timestamp() * 1000)
            end_time = int(now.timestamp() * 1000)

            url = "https://www.binance.com/bapi/defi/v1/private/alpha-trade/order/get-order-history-merge"
            params = {
                'page': '1',
                'rows': '20',
                'startTime': str(start_time),
                'endTime': str(end_time)
            }

            response = self.session.get(url, params=params, headers=self.session.headers, timeout=5)
            if response.status_code == 200:
                result = response.json()
                if result.get('success') and result.get('data'):
                    for order in result['data']:
                        if str(order.get('orderId')) == str(order_id):
                            # 找到订单，提取成交信息
                            filled_qty = float(order.get('executedQty', 0) or order.get('origQty', 0) or 0)
                            avg_price = float(order.get('avgPrice', 0) or order.get('price', 0) or 0)

                            if filled_qty > 0 and avg_price > 0:
                                logger.info(f"📊 从order-history获取到订单详情: {filled_qty}@{avg_price}")
                                return {
                                    'price': avg_price,
                                    'quantity': filled_qty,
                                    'volume': avg_price * filled_qty,
                                    'side': order.get('side', '')
                                }
        except Exception as e:
            logger.warning(f"get-order-history-merge查询失败: {e}")

        # 方法2: 回退到原来的 get-order-detail
        url = "https://www.binance.com/bapi/asset/v1/private/alpha-trade/order/get-order-detail"
        params = {'orderId': str(order_id)}

        try:
            response = self.session.get(url, params=params, headers=self.session.headers, timeout=5)
            if response.status_code == 200:
                result = response.json()
                if result.get('success'):
                    order_data = result.get('data', {})
                    filled_price = float(order_data.get('executedPrice', 0))
                    filled_quantity = float(order_data.get('executedQty', 0))

                    if filled_price > 0 and filled_quantity > 0:
                        return {
                            'price': filled_price,
                            'quantity': filled_quantity,
                            'volume': filled_price * filled_quantity
                        }

            return None
        except Exception as e:
            logger.error(f"获取订单详情失败: {e}")
            return None

    def get_order_status(self, order_id: str, symbol: str) -> dict:
        """查询订单状态 - 完全复制老系统逻辑"""
        url = "https://www.binance.com/bapi/defi/v1/private/alpha-trade/order/get-user-trades"
        params = {
            'orderId': order_id,
            'symbol': symbol
        }

        try:
            response = self.session.get(url, headers=self.session.headers, params=params, timeout=5)
            if response.status_code == 200:
                result = response.json()

                if result.get('success'):
                    trades = result.get('data', [])
                    if trades:
                        # 计算总成交量和金额
                        total_qty = sum(float(trade.get('qty', 0)) for trade in trades)
                        total_quote_qty = sum(float(trade.get('quoteQty', 0)) for trade in trades)
                        side = trades[0].get('side', '')

                        return {
                            'success': True,
                            'order_id': order_id,
                            'side': side,
                            'total_qty': total_qty,
                            'total_quote_qty': total_quote_qty,
                            'trades_count': len(trades),
                            'status': 'FILLED'
                        }
                    else:
                        # 成功调用但无交易数据
                        return {
                            'success': True,
                            'order_id': order_id,
                            'total_qty': 0,
                            'total_quote_qty': 0,
                            'trades_count': 0,
                            'status': 'NO_TRADES'
                        }
                else:
                    # API调用成功但业务失败
                    error_msg = result.get('message', '未知错误')
                    return {
                        'success': False,
                        'order_id': order_id,
                        'error': f"API业务错误: {error_msg}",
                        'raw_response': result
                    }

            return {
                'success': False,
                'order_id': order_id,
                'error': f"HTTP错误: {response.status_code}"
            }

        except Exception as e:
            logger.warning(f"查询订单{order_id}状态异常: {e}")
            return {
                'success': False,
                'order_id': order_id,
                'error': str(e)
            }

    def get_oto_order_actual_cost(self, order_id: str) -> float:
        """通过 get-order-history-merge 查询OTO订单的实际成交金额(cumQuote)

        get-user-trades 无法查到OTO自动触发的交易，只有 get-order-history-merge 能查到。
        返回该订单的 cumQuote（实际成交USDT金额），未找到或未成交返回 0.0
        """
        url = "https://www.binance.com/bapi/defi/v1/private/alpha-trade/order/get-order-history-merge"

        now_ms = int(time.time() * 1000)
        start_time = now_ms - 120000  # 最近2分钟窗口，足够覆盖刚下的订单

        params = {
            'page': 1,
            'rows': 50,
            'orderStatus': 'FILLED,PARTIALLY_FILLED,CANCELED',
            'startTime': start_time,
            'endTime': now_ms,
            'kind': 'LIMIT'
        }

        try:
            response = self.session.get(url, headers=self.session.headers, params=params, timeout=5)
            if response.status_code == 200:
                result = response.json()
                if result.get('code') == '000000' and result.get('data'):
                    for order in result['data']:
                        if str(order.get('orderId')) == str(order_id):
                            cum_quote = float(order.get('cumQuote', 0))
                            status = order.get('status', '')
                            executed_qty = order.get('executedQty', 0)
                            side = order.get('side', '')
                            logger.info(f"📋 OTO订单历史查询: orderId={order_id}, status={status}, side={side}, cumQuote={cum_quote:.4f}U, executedQty={executed_qty}")
                            return cum_quote
                    logger.info(f"📋 get-order-history-merge 未找到订单 {order_id}（可能未成交）")
            return 0.0
        except Exception as e:
            logger.warning(f"⚠️ 查询OTO订单{order_id}历史失败: {e}")
            return 0.0

    def get_open_orders(self, symbol_pair: str) -> list:
        """获取当前挂单列表 - 完全复制老系统逻辑"""
        url = "https://www.binance.com/bapi/defi/v1/private/alpha-trade/order/get-open-order"

        try:
            response = self.session.get(url, headers=self.session.headers, timeout=5)
            logger.info(f"🔍 查询挂单API响应: {response.status_code}")

            if response.status_code == 200:
                result = response.json()
                success = result.get('success')
                logger.info(f"🔍 API调用成功: {success}")

                if success:
                    all_orders = result.get('data', [])

                    # 打印所有挂单的symbol，方便排查匹配问题
                    if all_orders:
                        all_symbols = [order.get('symbol', '?') for order in all_orders]
                        logger.info(f"🔍 所有挂单symbol: {all_symbols}，筛选目标: {symbol_pair}")

                    # 过滤出指定交易对的挂单
                    orders = [order for order in all_orders if order.get('symbol') == symbol_pair]
                    logger.info(f"🔍 查询到{len(orders)}个{symbol_pair}挂单 (总计{len(all_orders)}个)")

                    # 详细输出每个挂单信息
                    for i, order in enumerate(orders):
                        order_id = order.get('orderId')
                        side = order.get('side')
                        price = order.get('price')
                        quantity = order.get('quantity')
                        symbol = order.get('symbol')
                        logger.info(f"🔍 挂单{i+1}: ID={order_id} {symbol} {side} 价格={price} 数量={quantity}")

                    return orders
                else:
                    error_msg = result.get('message', '未知错误')
                    logger.warning(f"🔍 查询挂单失败: {error_msg}")
            else:
                logger.warning(f"🔍 查询挂单HTTP错误: {response.status_code}")

            return []

        except Exception as e:
            logger.error(f"查询挂单异常: {e}")
            return []

    def get_alpha_token_balance(self, symbol: str) -> float:
        """获取Alpha钱包单个代币余额 - 完全复制老系统逻辑"""
        url = "https://www.binance.com/bapi/defi/v1/private/wallet-direct/cloud-wallet/alpha"

        try:
            response = self.session.get(url, headers=self.session.headers, timeout=5)
            if response.status_code == 200:
                result = response.json()
                if result.get('success'):
                    data = result.get('data', {})
                    token_list = data.get('list', [])

                    for token in token_list:
                        if token.get('symbol', '').upper() == symbol.upper():
                            amount_str = token.get('amount', '0')
                            # 防止空字符串导致的转换错误
                            if amount_str == '' or amount_str is None:
                                amount_str = '0'
                            balance = float(amount_str)
                            return balance
            return 0.0
        except Exception as e:
            logger.error(f"查询{symbol}余额异常: {e}")
            return 0.0

    def get_all_alpha_token_balances(self) -> list:
        """获取Alpha钱包所有代币余额 - 参考bianance-flask的balance_manager"""
        url = "https://www.binance.com/bapi/defi/v1/private/wallet-direct/cloud-wallet/alpha"

        try:
            response = self.session.get(url, headers=self.session.headers, timeout=10)
            if response.status_code == 200:
                result = response.json()
                if result.get('success'):
                    data = result.get('data', {})
                    token_list = data.get('list', [])

                    balances = []
                    for token in token_list:
                        symbol = token.get('symbol', '').upper()
                        amount_str = token.get('amount', '0')

                        # 防止空字符串导致的转换错误
                        if amount_str == '' or amount_str is None:
                            amount_str = '0'
                        amount = float(amount_str)

                        if amount > 0:  # 只返回有余额的代币
                            balance_info = {
                                'symbol': symbol,
                                'amount': amount,
                                'contract_address': token.get('contractAddress', ''),
                                'decimals': token.get('decimals', 18),
                                'price': token.get('price', '0'),
                                'value_usd': amount * float(token.get('price', '0')) if token.get('price') else 0.0
                            }
                            balances.append(balance_info)

                    logger.info(f"Alpha钱包查询成功: {len(balances)} 种代币有余额")
                    return balances

            logger.warning("Alpha钱包余额查询失败")
            return []

        except Exception as e:
            logger.error(f"查询Alpha钱包余额异常: {e}")
            return []

    def cancel_order(self, order_id: str, symbol_pair: str) -> bool:
        """取消订单"""
        try:
            url = "https://www.binance.com/bapi/asset/v1/private/alpha-trade/order/cancel"
            payload = {
                "orderId": str(order_id),
                "symbol": symbol_pair
            }

            headers = self.session.headers.copy()
            headers['content-type'] = 'application/json'

            response = self.session.post(url, headers=headers, json=payload, timeout=5)
            if response.status_code == 200:
                result = response.json()
                if result.get('success'):
                    logger.info(f"✓ 订单 {order_id} 已取消")
                    return True

            logger.warning(f"✗ 取消订单 {order_id} 失败")
            return False
        except Exception as e:
            logger.error(f"取消订单异常: {e}")
            return False

    def get_current_price(self, contract_address: str, chain_id: str = None) -> float:
        """获取当前价格 - K线接口

        Args:
            contract_address: 代币合约地址
            chain_id: 链ID (56=BSC, 42161=Arbitrum, 1=Ethereum 等)，默认从当前交易配置获取
        """
        # 如果没有传入chain_id，尝试从当前交易配置获取
        if not chain_id:
            chain_id = getattr(self, 'current_chain_id', '56')

        url = "https://www.binance.com/bapi/defi/v1/public/alpha-trade/agg-klines"
        params = {
            'chainId': str(chain_id),
            'interval': '15m',
            'tokenAddress': contract_address,
            'dataType': 'aggregate'
        }

        try:
            response = self.session.get(url, params=params, headers=self.session.headers, timeout=3)
            if response.status_code == 200:
                data = response.json()
                if data.get('code') == '000000':
                    klines = data.get('data', {}).get('klineInfos', [])
                    if klines:
                        price = float(klines[-1][4])
                        return price
                else:
                    logger.warning(f"价格API返回失败: {data.get('message', 'Unknown')}")
            else:
                logger.warning(f"价格获取HTTP错误: {response.status_code}")
            return None
        except Exception as e:
            logger.error(f"获取价格异常: {e}")
            return None

    def get_token_price(self, symbol: str) -> float:
        """根据代币符号获取价格"""
        try:
            # 先查找代币信息获取合约地址
            token_info = self.find_token_by_symbol(symbol)
            if not token_info:
                logger.error(f"未找到代币 {symbol}")
                return 0.0

            contract_address = token_info.get('contractAddress')
            if not contract_address:
                logger.error(f"代币 {symbol} 无合约地址")
                return 0.0

            # 获取价格
            price = self.get_current_price(contract_address)
            return price if price else 0.0
        except Exception as e:
            logger.error(f"获取{symbol}价格异常: {e}")
            return 0.0

    def get_orderbook(self, symbol_pair: str, limit: int = 20) -> dict:
        """获取订单簿数据 - 用于精准定价

        Args:
            symbol_pair: 交易对符号，如 "ALPHA_486USDT"
            limit: 返回的订单数量

        Returns:
            dict: {
                'best_bid': float,      # 买一价（最高买价）
                'best_ask': float,      # 卖一价（最低卖价）
                'mid_price': float,     # 中间价
                'spread': float,        # 价差比例
                'bids': list,           # 买单列表 [(price, qty), ...]
                'asks': list,           # 卖单列表 [(price, qty), ...]
            }
        """
        url = "https://www.binance.com/bapi/defi/v1/public/alpha-trade/fullDepth"
        params = {
            'symbol': symbol_pair,
            'limit': limit
        }

        try:
            response = self.session.get(url, params=params, headers=self.session.headers, timeout=5)
            if response.status_code == 200:
                result = response.json()
                if result.get('code') == '000000':
                    data = result.get('data', {})

                    # 解析买单和卖单
                    raw_bids = data.get('bids', [])
                    raw_asks = data.get('asks', [])

                    # 转换为 (price, qty) 格式
                    bids = [(float(b[0]), float(b[1])) for b in raw_bids if len(b) >= 2]
                    asks = [(float(a[0]), float(a[1])) for a in raw_asks if len(a) >= 2]

                    # 买单按价格降序（最高在前）
                    bids = sorted(bids, key=lambda x: -x[0])
                    # 卖单按价格升序（最低在前）
                    asks = sorted(asks, key=lambda x: x[0])

                    # 过滤异常卖单（卖价应该高于买价）
                    if bids and asks:
                        max_bid = bids[0][0]
                        # 只保留价格合理的卖单（高于最高买价的80%，放宽检查避免误判）
                        valid_asks = [(p, q) for p, q in asks if p > max_bid * 0.80]
                        if valid_asks:
                            asks = valid_asks
                        else:
                            # 所有卖单都异常，订单簿数据无效
                            logger.warning(f"⚠️ 订单簿异常: 所有卖单价格低于买一价80%，最低卖价={asks[0][0]:.6f}, 买一价={max_bid:.6f}")
                            return None

                    if not bids or not asks:
                        logger.warning(f"订单簿数据不完整: bids={len(bids)}, asks={len(asks)}")
                        return None

                    best_bid = bids[0][0]
                    best_ask = asks[0][0]
                    mid_price = (best_bid + best_ask) / 2
                    spread = (best_ask - best_bid) / mid_price if mid_price > 0 else 0

                    logger.info(f"📊 订单簿: 买一={best_bid:.6f}, 卖一={best_ask:.6f}, 中间价={mid_price:.6f}, 价差={spread*100:.4f}%")

                    return {
                        'best_bid': best_bid,
                        'best_ask': best_ask,
                        'mid_price': mid_price,
                        'spread': spread,
                        'bids': bids,
                        'asks': asks
                    }
                else:
                    logger.warning(f"订单簿API返回失败: {result.get('message', 'Unknown')}")
            else:
                logger.warning(f"订单簿获取HTTP错误: {response.status_code}")
            return None
        except Exception as e:
            logger.error(f"获取订单簿异常: {e}")
            return None

    # ========== WebSocket实时订单簿 ==========

    def start_websocket_orderbook(self, symbol: str, alpha_id: str = None):
        """启动WebSocket实时订单簿

        Args:
            symbol: 交易对符号
            alpha_id: Alpha代币ID
        """
        if not HAS_WEBSOCKET_ORDERBOOK:
            logger.warning("WebSocket订单簿模块未安装，使用REST模式")
            return False

        try:
            self.ws_orderbook_manager = get_orderbook_manager(use_websocket=True)
            self.ws_orderbook_manager.get_or_create_ws(symbol, alpha_id)
            self.use_websocket_orderbook = True
            logger.info(f"✅ WebSocket订单簿已启动: {symbol}")
            return True
        except Exception as e:
            logger.error(f"启动WebSocket订单簿失败: {e}")
            return False

    def stop_websocket_orderbook(self):
        """停止WebSocket订单簿"""
        if self.ws_orderbook_manager:
            self.ws_orderbook_manager.stop_all()
            self.ws_orderbook_manager = None
            self.use_websocket_orderbook = False
            logger.info("WebSocket订单簿已停止")

    def get_orderbook_smart(self, symbol_pair: str, alpha_id: str = None) -> Optional[Dict]:
        """智能获取订单簿 - 优先使用WebSocket，失败时回退到REST

        Args:
            symbol_pair: 交易对符号
            alpha_id: Alpha代币ID

        Returns:
            订单簿数据字典
        """
        # 尝试使用WebSocket
        if self.use_websocket_orderbook and self.ws_orderbook_manager:
            try:
                symbol = symbol_pair.replace('USDT', '').replace('ALPHA_', '')
                ob = self.ws_orderbook_manager.get_orderbook(symbol, alpha_id, self.session)
                if ob and ob.get('is_synced'):
                    ob['source'] = 'WebSocket'
                    return ob
                else:
                    logger.debug("WebSocket订单簿未就绪，使用REST")
            except Exception as e:
                logger.warning(f"WebSocket获取订单簿失败: {e}")

        # 回退到REST
        ob = self.get_orderbook(symbol_pair)
        if ob:
            ob['source'] = 'REST'
        return ob

    # ========== 快速低磨损策略 - 风控和稳定性检查 ==========

    def init_risk_control(self):
        """初始化风控参数"""
        from collections import deque
        self.risk_control = {
            'enabled': False,                    # 是否启用风控
            'initial_balance': 0.0,              # 初始余额
            'current_balance': 0.0,              # 当前余额
            'fund_diff_limit': 3.0,              # 资金减少阈值: 3U
            'last_fund_check': 0,                # 上次资金检查时间
            'fund_check_interval': 300,          # 资金检查间隔: 5分钟
            'max_spread': 0.001,                 # 最大可接受spread: 万10
            'is_paused': False,                  # 是否暂停中
            'pause_reason': '',                  # 暂停原因
            'price_history': [],                 # 价格历史（用于稳定性检查）
            'last_prices_update': 0,             # 上次价格更新时间
            # 交易统计
            'cumulative_buy_cost': 0.0,          # 累计买入成本
            'cumulative_sell_revenue': 0.0,      # 累计卖出收入
            'cycle_count': 0,                    # 交易周期数
            # 胜率统计
            'recent_7_results': deque(maxlen=7),   # 最近7笔结果 (1=赢, 0=输)
            'recent_25_results': deque(maxlen=25), # 最近25笔结果
            'total_wins': 0,                     # 总赢次数
            'total_losses': 0,                   # 总输次数
        }

    def update_price_history(self, price: float):
        """更新价格历史"""
        import time
        current_time = time.time()
        self.risk_control['price_history'].append({
            'price': price,
            'time': current_time
        })
        # 只保留最近2分钟的数据
        cutoff_time = current_time - 120
        self.risk_control['price_history'] = [
            p for p in self.risk_control['price_history']
            if p['time'] > cutoff_time
        ]

    def check_market_stability(self, symbol_pair: str) -> dict:
        """检查市场稳定性

        Returns:
            dict: {
                'stable': bool,           # 是否稳定
                'reason': str,            # 不稳定原因
                'volatility': float,      # 波动率
                'spread': float,          # 当前spread
                'trend': float,           # 趋势（正=涨，负=跌）
            }
        """
        import time

        result = {
            'stable': True,
            'reason': '',
            'volatility': 0.0,
            'spread': 0.0,
            'trend': 0.0
        }

        try:
            # 1. 获取当前订单簿（优先使用WebSocket）
            orderbook = self.get_orderbook_smart(symbol_pair)
            if not orderbook:
                result['stable'] = False
                result['reason'] = '无法获取订单簿'
                return result

            spread = orderbook['spread']
            result['spread'] = spread

            # 2. 检查spread是否过大
            if spread > self.risk_control['max_spread']:
                result['stable'] = False
                result['reason'] = f'spread过大: {spread*10000:.1f}万分之 > {self.risk_control["max_spread"]*10000:.0f}万分之'
                return result

            # 3. 更新价格历史
            current_price = orderbook['mid_price']
            self.update_price_history(current_price)

            # 4. 计算最近30秒的波动率
            current_time = time.time()
            recent_prices = [
                p['price'] for p in self.risk_control['price_history']
                if p['time'] > current_time - 30
            ]

            if len(recent_prices) >= 2:
                max_price = max(recent_prices)
                min_price = min(recent_prices)
                avg_price = sum(recent_prices) / len(recent_prices)
                volatility = (max_price - min_price) / avg_price if avg_price > 0 else 0
                result['volatility'] = volatility

                # 波动超过0.3%认为不稳定
                if volatility > 0.003:
                    result['stable'] = False
                    result['reason'] = f'波动过大: {volatility*100:.2f}% > 0.3%'
                    return result

                # 5. 检查趋势（是否持续下跌）
                trend = recent_prices[-1] - recent_prices[0]
                result['trend'] = trend / avg_price if avg_price > 0 else 0

                # 如果30秒内跌超过万5，认为不稳定
                if result['trend'] < -0.0005:
                    result['stable'] = False
                    result['reason'] = f'持续下跌: {result["trend"]*10000:.1f}万分之'
                    return result

            # 6. 检查1分钟内是否大跌
            one_min_prices = [
                p['price'] for p in self.risk_control['price_history']
                if p['time'] > current_time - 60
            ]
            if len(one_min_prices) >= 2:
                drop = (one_min_prices[-1] - one_min_prices[0]) / one_min_prices[0]
                if drop < -self.risk_control['price_drop_threshold']:
                    result['stable'] = False
                    result['reason'] = f'1分钟内大跌: {drop*100:.2f}%'
                    return result

            return result

        except Exception as e:
            logger.error(f"检查市场稳定性异常: {e}")
            result['stable'] = False
            result['reason'] = f'检查异常: {e}'
            return result

    def should_pause_trading(self, trade_result: dict = None) -> tuple:
        """检查是否应该暂停交易 - 每5分钟检查资金变化

        Args:
            trade_result: 最近一笔交易结果 {'profit': float, 'buy_cost': float, 'sell_revenue': float}

        Returns:
            tuple: (should_pause: bool, reason: str)
        """
        import time

        if not self.risk_control.get('enabled'):
            return False, ''

        # 更新交易统计
        if trade_result:
            buy_cost = trade_result.get('buy_cost', 0)
            sell_revenue = trade_result.get('sell_revenue', 0)
            if buy_cost > 0:
                self.risk_control['cumulative_buy_cost'] += buy_cost
            if sell_revenue > 0:
                self.risk_control['cumulative_sell_revenue'] += sell_revenue
            self.risk_control['cycle_count'] += 1

        # 每5分钟检查一次资金变化
        current_time = time.time()
        if current_time - self.risk_control['last_fund_check'] >= self.risk_control['fund_check_interval']:
            self.risk_control['last_fund_check'] = current_time

            # 计算累计盈亏
            total_pnl = self.risk_control['cumulative_sell_revenue'] - self.risk_control['cumulative_buy_cost']

            logger.info(f"📊 资金检查: 初始={self.risk_control['initial_balance']:.2f}U, "
                       f"累计买入={self.risk_control['cumulative_buy_cost']:.2f}U, "
                       f"累计卖出={self.risk_control['cumulative_sell_revenue']:.2f}U, "
                       f"净盈亏={total_pnl:.4f}U")

            # 检查是否亏损超过阈值
            if total_pnl < -self.risk_control['fund_diff_limit']:
                return True, f'资金减少超过阈值: {total_pnl:.2f}U (阈值: -{self.risk_control["fund_diff_limit"]}U)'

        return False, ''

    def record_trade(self, side: str, cost_or_revenue: float):
        """记录交易到统计

        Args:
            side: 'BUY' 或 'SELL'
            cost_or_revenue: 买入成本或卖出收入
        """
        if side == 'BUY':
            self.risk_control['cumulative_buy_cost'] += cost_or_revenue
        elif side == 'SELL':
            self.risk_control['cumulative_sell_revenue'] += cost_or_revenue

    def get_trade_summary(self) -> dict:
        """获取交易统计摘要"""
        total_pnl = self.risk_control['cumulative_sell_revenue'] - self.risk_control['cumulative_buy_cost']
        return {
            'initial_balance': self.risk_control['initial_balance'],
            'cumulative_buy_cost': self.risk_control['cumulative_buy_cost'],
            'cumulative_sell_revenue': self.risk_control['cumulative_sell_revenue'],
            'total_pnl': total_pnl,
            'cycle_count': self.risk_control['cycle_count'],
        }

    def record_trade_result(self, is_win: bool):
        """记录交易结果用于胜率统计

        Args:
            is_win: 是否盈利
        """
        value = 1 if is_win else 0
        self.risk_control['recent_7_results'].append(value)
        self.risk_control['recent_25_results'].append(value)

        if is_win:
            self.risk_control['total_wins'] += 1
        else:
            self.risk_control['total_losses'] += 1

    def get_win_rate(self, window: int = 0) -> float:
        """计算胜率

        Args:
            window: 0=总胜率, 7=最近7笔, 25=最近25笔

        Returns:
            float: 胜率百分比
        """
        if window == 7:
            results = self.risk_control['recent_7_results']
        elif window == 25:
            results = self.risk_control['recent_25_results']
        else:
            total = self.risk_control['total_wins'] + self.risk_control['total_losses']
            if total == 0:
                return 0.0
            return self.risk_control['total_wins'] / total * 100

        if not results:
            return 0.0
        return sum(results) / len(results) * 100

    def print_cycle_summary(self, cycle_num: int, buy_cost: float, sell_revenue: float):
        """打印周期交易总结

        Args:
            cycle_num: 周期编号
            buy_cost: 本轮买入成本
            sell_revenue: 本轮卖出收入
        """
        pnl = sell_revenue - buy_cost
        is_win = pnl >= 0

        # 记录胜率
        self.record_trade_result(is_win)

        # 计算累计盈亏
        total_pnl = self.risk_control['cumulative_sell_revenue'] - self.risk_control['cumulative_buy_cost']

        # 胜率统计
        win_rate_7 = self.get_win_rate(7)
        win_rate_25 = self.get_win_rate(25)
        win_rate_total = self.get_win_rate(0)

        # 打印总结
        logger.info(f"\n{'='*50}")
        logger.info(f"📊 周期 {cycle_num} 交易总结")
        logger.info(f"{'='*50}")
        logger.info(f"  本轮买入: {buy_cost:.4f} U")
        logger.info(f"  本轮卖出: {sell_revenue:.4f} U")
        logger.info(f"  本轮盈亏: {pnl:+.4f} U {'✅' if is_win else '❌'}")
        logger.info(f"{'─'*50}")
        logger.info(f"  累计买入: {self.risk_control['cumulative_buy_cost']:.4f} U")
        logger.info(f"  累计卖出: {self.risk_control['cumulative_sell_revenue']:.4f} U")
        logger.info(f"  累计盈亏: {total_pnl:+.4f} U")
        logger.info(f"{'─'*50}")
        logger.info(f"  胜率(7笔):  {win_rate_7:.1f}%")
        logger.info(f"  胜率(25笔): {win_rate_25:.1f}%")
        logger.info(f"  总胜率:     {win_rate_total:.1f}% ({self.risk_control['total_wins']}胜/{self.risk_control['total_losses']}负)")
        logger.info(f"{'='*50}\n")

    def wait_for_stability(self, symbol_pair: str, max_wait: int = 600) -> bool:
        """等待市场稳定

        Args:
            symbol_pair: 交易对
            max_wait: 最大等待时间（秒），默认10分钟

        Returns:
            bool: 是否恢复稳定
        """
        import time

        logger.info(f"⏸️ 进入观察模式，等待市场稳定...")
        self.risk_control['is_paused'] = True

        start_time = time.time()
        check_interval = 10  # 每10秒检查一次

        while time.time() - start_time < max_wait:
            if not self.running:
                return False

            stability = self.check_market_stability(symbol_pair)

            if stability['stable']:
                logger.info(f"✅ 市场已稳定，恢复交易")
                logger.info(f"   波动率: {stability['volatility']*100:.3f}%")
                logger.info(f"   spread: {stability['spread']*10000:.1f}万分之")
                self.risk_control['is_paused'] = False
                return True
            else:
                elapsed = int(time.time() - start_time)
                logger.info(f"⏳ 等待稳定中... ({elapsed}s) - {stability['reason']}")

            time.sleep(check_interval)

        logger.warning(f"⚠️ 等待超时({max_wait}s)，市场仍不稳定")
        return False

    # ========== 紧急停止和清仓逻辑 ==========

    def emergency_stop(self, username: str):
        """紧急停止交易 - 立即停止并清仓（独立进程版本）"""
        try:
            logger.info(f"🚨 执行紧急清仓: {username}")
            self.username = username
            self.running = False
            self.is_emergency_clearing = True

            # 🚨 关键：从状态文件加载交易配置
            status_file = f"trading_status_{username}.json"
            import json, os
            if os.path.exists(status_file):
                try:
                    with open(status_file, 'r', encoding='utf-8') as f:
                        status_data = json.load(f)
                    self.trading_config = status_data
                    logger.info(f"✅ 从状态文件加载交易配置: {status_data.get('symbol', 'N/A')}")
                except Exception as e:
                    logger.error(f"加载状态文件失败: {e}")

            # 如果状态文件不存在，尝试从用户配置推断
            if not self.trading_config:
                logger.warning("⚠️ 未找到交易状态文件，尝试从用户配置推断...")
                # 尝试加载用户配置（但不强制要求，因为可能交易已经停止）
                self.trading_config = {"symbol": "ZENT"}  # 默认值

            # 🚨 加载用户配置文件以获取session认证
            config_file = f"new_account_headers_{username}.txt"
            if os.path.exists(config_file):
                try:
                    with open(config_file, 'r', encoding='utf-8') as f:
                        config_content = f.read()
                    config_data = self.parse_user_config(config_content)
                    if config_data:
                        self.setup_session(config_data)
                        logger.info("✅ Session认证设置成功")
                    else:
                        logger.error("❌ 无法解析用户配置")
                        return {"success": False, "error": "无法解析用户配置"}
                except Exception as e:
                    logger.error(f"加载用户配置失败: {e}")
                    return {"success": False, "error": f"加载用户配置失败: {e}"}
            else:
                logger.error(f"❌ 用户配置文件不存在: {config_file}")
                return {"success": False, "error": "用户配置文件不存在"}

            # 🚨 重要：在主线程中同步执行清仓，确保完成后才返回
            logger.info("⚡ 开始紧急清仓...")
            result = self._emergency_sell_all_tokens()

            if result:
                logger.info("✅ 紧急清仓完成")
                return {"success": True, "message": "紧急清仓已完成"}
            else:
                logger.warning("⚠️ 紧急清仓失败或无持仓需要清空")
                return {"success": True, "message": "紧急清仓已执行（无持仓或清仓失败）"}

        except Exception as e:
            logger.error(f"紧急停止失败: {e}")
            return {"success": False, "error": str(e)}
        finally:
            self.is_emergency_clearing = False

    def _emergency_sell_all_tokens(self):
        """紧急清空所有代币持仓 - 完全复制老系统逻辑"""
        try:
            logger.info("🔍 开始检查代币持仓...")

            # 如果没有交易配置，尝试从缓存的token信息获取
            if not self.trading_config:
                logger.warning("⚠️ 无法清空持仓：交易配置不存在")
                self._record_emergency_stop_wear()
                return False

            symbol = self.trading_config.get('symbol', 'ZENT')
            logger.info(f"🔍 检查 {symbol} 持仓...")

            # 🚨 重要修复：先查找代币信息，获取交易对
            token_info = self.find_token_by_symbol(symbol)
            if token_info:
                alpha_id = token_info.get('alpha_id', '')
                symbol_pair = f"{alpha_id}USDT"

                # 🚨 先检查并取消所有挂单
                logger.info("🧹 紧急清仓前先检查挂单...")
                try:
                    open_orders = self.get_open_orders(symbol_pair)
                    if open_orders and len(open_orders) > 0:
                        logger.warning(f"⚠️ 发现 {len(open_orders)} 个挂单，可能包含未成交的买单/卖单")
                        for order in open_orders:
                            order_id = order.get('orderId')
                            order_side = order.get('side', 'UNKNOWN')
                            order_qty = order.get('origQty', 0)
                            if order_id:
                                logger.info(f"🔍 取消挂单: {order_side} {order_qty}个 (ID:{order_id})")
                                self.cancel_order(order_id, symbol_pair)
                                time.sleep(0.2)

                        # 取消挂单后等待3秒，让资金/代币到账
                        logger.info("⏳ 等待3秒让已成交订单的资金/代币到账...")
                        time.sleep(3)
                    else:
                        logger.info("✅ 无挂单需要取消")
                except Exception as e:
                    logger.error(f"❌ 检查挂单失败: {e}")

            # 获取当前代币持仓
            current_balance = self.get_alpha_token_balance(symbol)
            if current_balance <= 0.01:
                logger.info("💡 无代币持仓需要清空")
                self.is_emergency_clearing = False
                self._record_emergency_stop_wear()
                return True

            # 再次查找代币信息（如果前面没找到）
            if not token_info:
                token_info = self.find_token_by_symbol(symbol)
            if not token_info:
                logger.error(f"❌ 无法获取代币信息: {symbol}")
                self.is_emergency_clearing = False
                self._record_emergency_stop_wear()
                return False

            contract_address = token_info.get('contractAddress', '')

            # 计算持仓价值
            balance_value = 0
            try:
                current_price = self.get_current_price(contract_address)
                if current_price:
                    balance_value = current_balance * current_price
            except:
                balance_value = current_balance * 0.01  # 估算价值

            logger.info(f"🔄 发现{symbol}持仓: {current_balance:.6f}个 (估算价值: {balance_value:.3f}U)")

            # 智能判断是否需要清空持仓（紧急清仓模式）
            if balance_value < 0.1:
                logger.info(f"💡 持仓价值{balance_value:.3f}U < 0.1U，忽略清空")
                self.is_emergency_clearing = False
                self._record_emergency_stop_wear()
                return True

            # 获取交易对
            alpha_id = token_info.get('alpha_id', '')
            symbol_pair = f"{alpha_id}USDT"

            # 使用紧急清仓动态降价策略
            logger.info("🎯 使用紧急清仓动态降价策略强制清空持仓...")
            success = self._dynamic_sell_with_price_adjustment(
                token_info, current_balance, contract_address, symbol_pair, emergency=True
            )

            if success:
                # 等待一段时间让订单彻底完成
                logger.info("⏰ 等待清仓订单完全成交...")
                time.sleep(3)

                # 再次检查余额价值
                final_balance = self.get_alpha_token_balance(symbol)
                current_price = self.get_current_price(contract_address)
                final_value = final_balance * current_price if current_price else 0

                if final_value <= 0.1:
                    logger.info(f"✅ 紧急清空持仓成功: 余额{final_balance:.6f}个，价值{final_value:.3f}U ≤ 0.1U")
                    self.is_emergency_clearing = False
                    self._record_emergency_stop_wear()
                    return True
                else:
                    logger.warning(f"⚠️ 紧急清空后仍有余额: {final_balance:.6f}个(价值{final_value:.3f}U)，尝试二次清理...")

                    # 二次清空：使用更激进的价格策略
                    logger.info("🔥 执行二次清空：使用最低价策略强制卖出...")
                    second_success = self._dynamic_sell_with_price_adjustment(
                        token_info, final_balance, contract_address, symbol_pair, emergency=True
                    )

                    if second_success:
                        time.sleep(3)
                        third_balance = self.get_alpha_token_balance(symbol)
                        third_price = self.get_current_price(contract_address)
                        third_value = third_balance * third_price if third_price else 0

                        if third_value <= 0.1:
                            logger.info(f"✅ 二次清空成功: 余额{third_balance:.6f}个，价值{third_value:.3f}U ≤ 0.1U")
                            self.is_emergency_clearing = False
                            self._record_emergency_stop_wear()
                            return True
                        else:
                            logger.warning(f"⚠️ 二次清空后仍有余额: {third_balance:.6f}个(价值{third_value:.3f}U > 0.1U)，需要手动处理")

                    self.is_emergency_clearing = False
                    self._record_emergency_stop_wear()
                    return False
            else:
                logger.error("❌ 紧急清空持仓失败，可能需要手动处理")
                self.is_emergency_clearing = False
                self._record_emergency_stop_wear()
                return False

        except Exception as e:
            logger.error(f"❌ 紧急清空持仓异常: {e}")
            self.is_emergency_clearing = False
            self._record_emergency_stop_wear()
            return False

    def _dynamic_sell_with_price_adjustment(self, token_info: dict, quantity: float,
                                           contract_address: str, symbol_pair: str,
                                           emergency: bool = False) -> bool:
        """动态降价卖出策略 - 完全复制老系统逻辑"""
        # 🚨 输入验证：防止空值或无效数据导致的转换错误（复制老系统）
        try:
            # 处理空字符串或None值
            if quantity is None or quantity == '' or str(quantity).strip() == '':
                quantity = 0.0
            else:
                quantity = float(quantity)

            if quantity <= 0:
                logger.error(f"❌ 无效的卖出数量: {quantity}")
                return False
        except (ValueError, TypeError) as e:
            logger.error(f"❌ 数量参数转换错误: quantity={quantity} 错误={e}")
            return False

        logger.info(f"🎯 开始动态降价卖出 {quantity:.6f} 代币")

        # ✨ 关键修复：强制检查并取消所有挂单，释放被锁定的代币（完全复制老系统）
        logger.info("🧹 强制检查并取消现有挂单，释放锁定的代币...")

        # 多次尝试获取挂单，确保API调用成功
        open_orders = []
        for attempt in range(3):
            open_orders = self.get_open_orders(symbol_pair)
            if open_orders is not None:  # API调用成功
                break
            logger.warning(f"⚠️ 获取挂单失败，重试第{attempt+1}次...")
            time.sleep(0.5)

        if open_orders:
            logger.info(f"🧹 发现{len(open_orders)}个挂单，正在强制取消...")
            cancelled_count = 0
            failed_count = 0

            for order in open_orders:
                order_id = order.get('orderId')
                side = order.get('side', '')
                price = order.get('price', '')
                order_quantity = order.get('quantity', '')

                if order_id:
                    logger.info(f"🧹 正在取消{side}单 ID:{order_id} 价格:{price} 数量:{order_quantity}")

                    # 多次尝试取消订单
                    success = False
                    for retry in range(3):
                        success = self.cancel_order(order_id, symbol_pair)
                        if success:
                            break
                        logger.warning(f"⚠️ 取消订单失败，重试第{retry+1}次...")
                        time.sleep(0.3)

                    if success:
                        cancelled_count += 1
                        logger.info(f"✅ 已取消{side}单{order_id}")
                    else:
                        failed_count += 1
                        logger.error(f"❌ 取消{side}单{order_id}失败")

                    time.sleep(0.3)  # 等待订单取消

            logger.info(f"🧹 取消挂单完成: 成功{cancelled_count}个, 失败{failed_count}个")

            # 🚨 关键修复：如果有挂单取消失败，不能继续执行（复制老系统）
            if failed_count > 0:
                logger.error(f"❌ 有{failed_count}个挂单取消失败，停止动态降价，避免重复下单")
                return False

            # 等待更长时间确保资金释放
            if cancelled_count > 0:
                logger.info("⏳ 等待资金释放...")
                time.sleep(2)

                # 再次检查是否还有挂单（复制老系统）
                remaining_orders = self.get_open_orders(symbol_pair)
                if remaining_orders:
                    logger.warning(f"⚠️ 仍有{len(remaining_orders)}个挂单未取消！")
                    logger.error("❌ 检测到未清除的挂单，停止动态降价")
                    return False
                else:
                    logger.info("✅ 所有挂单已清除，资金已释放")
        else:
            logger.info("✅ 无挂单需要取消")

        try:
            logger.info(f"🎯 开始精细化降价卖出 {quantity:.6f} 代币")

            # 获取用户当前配置的滑点级别（复制老系统逻辑）
            try:
                slippage_level = self.trading_config.get('slippage_level', '万一')
                # 根据滑点级别获取偏移量
                slippage_map = {
                    "万一": 0.0001,
                    "万二": 0.0002,
                    "万三": 0.0003,
                    "万四": 0.0004,
                    "万五": 0.0005,
                    "万十": 0.001,
                    "0.3%": 0.003   # 清仓专用：0.3%滑点
                }
                current_slippage_offset = slippage_map.get(slippage_level, 0.0001)
                logger.info(f"🔧 用户配置滑点: {slippage_level} ({current_slippage_offset:.4f})")
            except Exception as e:
                logger.warning(f"❌ 获取滑点配置异常: {e}")
                current_slippage_offset = 0.0001
                slippage_level = "万一"

            # 完整的价差级别定义（完全复制老系统）
            all_price_levels = [
                {"offset": 0.0001, "name": "万一", "attempts": 5},
                {"offset": 0.0002, "name": "万二", "attempts": 3},
                {"offset": 0.0003, "name": "万三", "attempts": 2},
                {"offset": 0.0004, "name": "万四", "attempts": 2},
                {"offset": 0.0005, "name": "万五", "attempts": 1},
                {"offset": 0.0010, "name": "1%", "attempts": 1},
                {"offset": 0.003,  "name": "0.3%", "attempts": 3},  # 清仓专用：0.3%滑点，尝试3次
                {"offset": 0.005,  "name": "0.5%", "attempts": 2},  # 备用：0.5%滑点
                {"offset": 0.01,   "name": "1%", "attempts": 1},    # 最后备用：1%滑点
            ]

            # 找到用户当前级别的索引（复制老系统）
            start_index = 0
            for i, level in enumerate(all_price_levels):
                try:
                    level_offset = float(level["offset"])
                    current_offset = float(current_slippage_offset)
                    if level_offset >= current_offset:
                        start_index = i
                        break
                except (ValueError, TypeError) as e:
                    logger.error(f"❌ 类型转换错误: level_offset={level['offset']} current_offset={current_slippage_offset} 错误={e}")
                    continue

            # 从用户配置的级别开始动态降价（复制老系统）
            price_levels = all_price_levels[start_index:]
            logger.info(f"🎯 动态降价将从 {price_levels[0]['name']} 开始，共{len(price_levels)}个级别")

            total_attempts = 0
            dynamic_2fa_count = 0  # 动态降价过程中的2FA计数
            max_dynamic_2fa = 3  # 最多允许3次2FA错误(修复challengeToken后不应该出现多次)

            for level in price_levels:
                # 🚨 检查点：区分正常交易和紧急清仓（复制老系统）
                if not self.running and not emergency:
                    logger.info("🚨 动态降价被停止中断")
                    return False
                if not self.is_emergency_clearing and emergency:
                    logger.info("🚨 紧急清仓状态已取消")
                    return False

                offset = level["offset"]
                level_name = level["name"]
                max_attempts = level["attempts"]

                logger.info(f"📉 {level_name}滑点级别 (尝试{max_attempts}次)")

                for attempt in range(max_attempts):
                    # 🚨 检查点：区分正常交易和紧急清仓（复制老系统）
                    if not self.running and not emergency:
                        logger.info("🚨 动态降价被停止中断")
                        return False
                    if not self.is_emergency_clearing and emergency:
                        return False
                    total_attempts += 1

                    # 先重新检查余额以确保数据同步（复制老系统）
                    try:
                        current_balance = self.get_alpha_token_balance(self.trading_config.get('symbol', 'ZENT'))
                        current_balance = float(current_balance)
                    except (ValueError, TypeError):
                        logger.error(f"❌ 余额类型错误: {current_balance}")
                        current_balance = 0.0

                    if current_balance <= 0.01:
                        logger.info(f"💡 余额检查: 当前持仓已不足 ({current_balance:.6f})，停止清仓")
                        return True

                    # 使用实际余额进行卖出（复制老系统）
                    try:
                        quantity_float = float(quantity)
                        balance_float = float(current_balance)
                        actual_quantity = min(quantity_float, balance_float)
                    except (ValueError, TypeError) as e:
                        logger.error(f"❌ 数量类型转换错误: quantity={quantity} balance={current_balance} 错误={e}")
                        continue

                    # 获取当前价格
                    current_price = self.get_current_price(contract_address)
                    if not current_price:
                        logger.warning("价格获取失败")
                        time.sleep(1)
                        continue

                    # 计算卖出价（注意：老系统使用负offset，即降价卖出）
                    sell_price = round(current_price * (1 - offset), 6)
                    logger.info(f"📉 第{attempt+1}次: 市价 {current_price:.6f} → 卖价 {sell_price:.6f} ({level_name})")

                    # ✅ 在下单前检查是否满足最低交易要求
                    min_quantity_for_min_order = 0.1 / sell_price
                    balance_value = actual_quantity * sell_price
                    if actual_quantity < min_quantity_for_min_order or balance_value < 0.1:
                        logger.info(f"💡 剩余持仓 {actual_quantity:.6f}个 (${balance_value:.4f}) 不满足最低交易要求(需要至少{min_quantity_for_min_order:.6f}个或0.1U)，停止清仓")
                        return True  # 认为清仓完成

                    # 下卖单
                    sell_order_id, error_type = self.place_order(token_info, "SELL", sell_price, actual_quantity)

                    # 处理订单金额不足0.1U的错误 - 直接停止清仓
                    if error_type == 'insufficient_amount':
                        logger.info(f"💡 订单金额不足0.1U，剩余持仓 {actual_quantity:.6f}个 (${balance_value:.4f})，停止清仓")
                        return True  # 认为清仓完成

                    # 处理2FA验证成功，立即重试下单
                    if error_type == '2fa_verified':
                        logger.info(f"🔄 2FA验证成功，立即重新下卖单...")
                        continue

                    # 处理2FA错误 - 累计次数，超过限制则停止
                    if error_type == '2fa':
                        dynamic_2fa_count += 1
                        logger.warning(f"⚠️ 动态降价卖单遇到2FA (第{dynamic_2fa_count}/{max_dynamic_2fa}次)")

                        if dynamic_2fa_count >= max_dynamic_2fa:
                            logger.error(f"💥 动态降价连续{max_dynamic_2fa}次遇到2FA认证，确认需要完成双因素认证")
                            logger.error(f"🔐 立即停止交易")
                            self.is_emergency_clearing = True
                            self.running = False
                            self._record_2fa_required("补充认证失败，您必须完成此认证才能进入下一步", None)
                            return False

                        # 等待3-4秒后重试
                        import random
                        wait_time = random.uniform(3, 4)
                        logger.info(f"⏳ 等待{wait_time:.1f}秒后继续...")
                        time.sleep(wait_time)
                        continue  # 继续下一次降价尝试

                    if not sell_order_id:
                        logger.warning("下单失败，跳过")
                        time.sleep(1)
                        continue

                    # 等待成交 (使用2秒超时)
                    result = self.wait_for_order_completion(sell_order_id, "SELL", timeout=2, symbol_pair=symbol_pair, order_qty=actual_quantity, order_price=sell_price)

                    if result.get('success'):
                        logger.info(f"✅ {level_name}滑点第{attempt+1}次成交成功！")
                        # 注意：log_transaction已在wait_for_order_completion中调用，无需重复

                        # 🧹 成交后检查挂单和余额，确保真正清仓完成
                        logger.info("🔍 成交后检查挂单状态...")
                        time.sleep(1.5)  # 等待订单状态更新

                        open_orders = self.get_open_orders(symbol_pair)
                        if open_orders and len(open_orders) > 0:
                            logger.warning(f"⚠️ 发现 {len(open_orders)} 个挂单，取消中...")
                            for order in open_orders:
                                order_id = order.get('orderId')
                                if order_id:
                                    self.cancel_order(order_id, symbol_pair)
                            time.sleep(1.5)  # 等待取消生效和资金到账

                        # 最终余额检查 - 从token_info获取symbol
                        token_symbol = token_info.get('symbol', self.trading_config.get('symbol', 'ZENT') if self.trading_config else 'UNKNOWN')
                        final_balance = self.get_alpha_token_balance(token_symbol)
                        logger.info(f"💡 清仓后剩余持仓: {final_balance:.6f} {token_symbol}")

                        if final_balance <= 0.01:
                            logger.info("✅ 持仓已完全清空")
                            return True
                        else:
                            # 检查剩余持仓是否满足最低交易要求
                            min_quantity_for_min_order = 0.1 / current_price if current_price > 0 else 1.0
                            balance_value = final_balance * current_price if current_price > 0 else 0

                            if final_balance < min_quantity_for_min_order or balance_value < 0.1:
                                logger.info(f"💡 剩余持仓 {final_balance:.6f}个 (${balance_value:.4f}) 不满足最低交易要求，停止清仓")
                                return True  # 认为清仓完成

                            logger.warning(f"⚠️ 仍有持仓 {final_balance:.6f}，继续清仓")
                            # 继续下一轮尝试
                            time.sleep(0.5)
                            continue
                    else:
                        logger.warning(f"⏰ {level_name}滑点第{attempt+1}次超时，取消订单")

                        # 🔧 修复：取消前检查余额，可能订单已成交但API延迟
                        token_symbol = token_info.get('symbol', self.trading_config.get('symbol', 'ZENT') if self.trading_config else 'UNKNOWN')
                        check_balance = self.get_alpha_token_balance(token_symbol)

                        if check_balance < actual_quantity * 0.1:
                            # 余额大幅减少，说明实际已成交
                            sold_qty_estimated = actual_quantity - check_balance
                            logger.warning(f"⚠️ API延迟但余额已减少: {actual_quantity:.2f} -> {check_balance:.2f}，判定为已成交")

                            # 🔧 调用get_order_detail获取真实成交信息（WebSocket + REST API）
                            order_detail = self.get_order_detail(str(sell_order_id)) if sell_order_id else None
                            if order_detail and order_detail.get('price') and order_detail.get('quantity'):
                                actual_sell_price = order_detail['price']
                                actual_sell_qty = order_detail['quantity']
                                logger.info(f"✅ 获取真实成交: {actual_sell_qty:.2f}@{actual_sell_price:.6f}")
                            else:
                                # 所有API都失败，最后回退到估算值
                                actual_sell_price = sell_price
                                actual_sell_qty = sold_qty_estimated
                                logger.warning(f"⚠️ 无法获取真实成交，使用估算值: {sold_qty_estimated:.6f}@{sell_price:.6f}")

                            sold_volume_estimated = actual_sell_qty * actual_sell_price
                            self.log_transaction({
                                'quantity': actual_sell_qty,
                                'price': actual_sell_price,
                                'volume': sold_volume_estimated
                            }, "SELL", order_id=sell_order_id)

                            # 检查是否清仓完成
                            if check_balance <= 0.01:
                                logger.info("✅ 持仓已完全清空")
                                return True

                            balance_value = check_balance * current_price if current_price > 0 else 0
                            if balance_value < 0.1:
                                logger.info(f"💡 剩余持仓 {check_balance:.6f}个 (${balance_value:.4f}) 不满足最低交易要求，停止清仓")
                                return True

                            # 更新actual_quantity为剩余数量，继续清仓
                            actual_quantity = check_balance
                            continue

                        self.cancel_order(sell_order_id, symbol_pair)
                        time.sleep(0.3)

                        # 🔧 修复：取消订单后，检查是否有部分成交
                        order_status = self.get_order_status(sell_order_id, symbol_pair)
                        if order_status and order_status.get('success'):
                            filled_qty = float(order_status.get('total_qty', 0))
                            filled_volume = float(order_status.get('total_quote_qty', 0))

                            if filled_qty > 0:
                                logger.info(f"✅ 订单部分成交: {filled_qty:.6f}个, 金额: {filled_volume:.6f}U")
                                avg_price = filled_volume / filled_qty if filled_qty > 0 else sell_price

                                # 记录部分成交
                                self.log_transaction({
                                    'quantity': filled_qty,
                                    'price': avg_price,
                                    'volume': filled_volume
                                }, "SELL", order_id=sell_order_id)

                                # 更新actual_quantity为剩余数量
                                actual_quantity = actual_quantity - filled_qty
                                if actual_quantity <= 0.01:
                                    logger.info("✅ 持仓已完全清空（含部分成交）")
                                    return True

                        time.sleep(0.2)

                logger.warning(f"⚠️ {level_name}滑点{max_attempts}次均超时，升级到下一级别")

            logger.error("❌ 所有价差级别均失败")
            return False

        except Exception as e:
            logger.error(f"动态降价卖出异常: {e}")
            return False

    def _record_final_stats(self):
        """记录最终统计数据和磨损"""
        try:
            if not self.username:
                return

            # 获取最终余额
            final_balance = self.get_usdt_balance()
            if final_balance <= 0:
                logger.warning("无法获取最终余额")
                return

            # 读取当前交易统计
            status_file = f"trading_status_{self.username}.json"
            current_volume = 0.0
            cycle_count = 0
            try:
                import json, os
                if os.path.exists(status_file):
                    with open(status_file, 'r', encoding='utf-8') as f:
                        status_data = json.load(f)
                        current_volume = status_data.get('current_volume', 0.0)
                        # 根据交易量估算周期数(假设每100U一个周期)
                        cycle_count = int(current_volume / 100) if current_volume > 0 else 0
            except:
                pass

            # 📊 结束磨损记录 - 记录剩余持仓
            try:
                # 获取剩余代币持仓
                symbol = self.trading_config.get('symbol', '') if self.trading_config else ''
                remaining_quantity = 0.0
                current_price = 0.0

                if symbol:
                    remaining_quantity = self.get_alpha_token_balance(symbol)
                    if remaining_quantity > 0:
                        # 获取当前价格
                        token_info = self.find_token_by_symbol(symbol)
                        if token_info:
                            contract_address = token_info.get('contractAddress', '')
                            current_price = self.get_current_price(contract_address)

                        logger.info(f"📊 剩余持仓: {remaining_quantity:.6f} {symbol} @ {current_price:.6f}")

                # 更新磨损记录
                wear_record = self.wear_manager.get_user_wear_record(self.username)
                if wear_record:
                    wear_record.set_remaining_position(remaining_quantity, current_price)
                    wear_record.total_volume = current_volume
                    wear_record.trade_cycles = cycle_count
                    wear_record.end_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    wear_record.status = "completed"
                    wear_record.notes = "交易完成"
                    wear_record.final_balance = final_balance

                    # 重新计算磨损
                    wear_record.calculate_wear()

                    # 保存
                    user_file = self.wear_manager.get_user_file_path(self.username)
                    with open(user_file, 'w', encoding='utf-8') as f:
                        import json
                        json.dump(wear_record.to_dict(), f, indent=2, ensure_ascii=False)

                    logger.info(f"📊 磨损统计:")
                    logger.info(f"   买入总成本: {wear_record.buy_total_cost:.2f} USDT ({len(wear_record.buy_trades)}笔)")
                    logger.info(f"   卖出总收入: {wear_record.sell_total_income:.2f} USDT ({len(wear_record.sell_trades)}笔)")
                    logger.info(f"   剩余持仓: {wear_record.remaining_quantity:.6f} ({wear_record.remaining_value:.2f} USDT)")
                    logger.info(f"   磨损: {wear_record.wear_amount:+.2f} USDT ({wear_record.wear_percentage:+.2f}%)")

            except Exception as e:
                logger.warning(f"⚠️ 更新磨损记录失败: {e}")
                import traceback
                logger.warning(traceback.format_exc())

            # 获取磨损记录
            wear_record = self.wear_manager.get_user_wear_record(self.username)

            # 计算盈亏
            profit = final_balance - self.initial_balance if self.initial_balance > 0 else 0
            profit_rate = (profit / self.initial_balance * 100) if self.initial_balance > 0 else 0

            # 输出最终统计
            logger.info("=" * 50)
            logger.info("📊 交易完成 - 最终统计")
            logger.info(f"💰 最终余额: {final_balance:.2f} USDT")
            logger.info(f"💎 初始余额: {self.initial_balance:.2f} USDT")

            profit_emoji = "📈" if profit >= 0 else "📉"
            logger.info(f"{profit_emoji} 总盈亏: {profit:+.2f} USDT ({profit_rate:+.1f}%)")
            logger.info(f"📈 总交易量: {current_volume:.2f} USDT")

            if wear_record:
                wear_emoji = "📉" if wear_record.wear_amount < 0 else "📈"
                logger.info(f"{wear_emoji} 磨损统计: {wear_record.wear_amount:+.2f} USDT ({wear_record.wear_percentage:+.2f}%)")

            logger.info("=" * 50)

        except Exception as e:
            logger.error(f"记录最终统计失败: {e}")

    def _record_emergency_stop_wear(self):
        """记录紧急停止时的磨损数据 - 完全复制老系统逻辑"""
        try:
            if not self.username:
                logger.warning("⚠️ 无法记录紧急停止磨损：用户名不存在")
                return

            logger.info("📊 记录紧急停止磨损数据...")

            # 获取当前USDT余额
            try:
                current_usdt = self.get_usdt_balance()
                if current_usdt <= 0:
                    logger.warning("⚠️ 无法获取USDT余额")
                    current_usdt = 0.0
            except Exception as e:
                logger.warning(f"⚠️ 获取USDT余额失败: {e}")
                current_usdt = 0.0

            # 读取当前交易统计
            status_file = f"trading_status_{self.username}.json"
            current_volume = 0.0
            cycle_count = 0
            try:
                import json, os
                if os.path.exists(status_file):
                    with open(status_file, 'r', encoding='utf-8') as f:
                        status_data = json.load(f)
                        current_volume = status_data.get('current_volume', 0.0)
                        # 根据交易量估算周期数
                        cycle_count = int(current_volume / 100) if current_volume > 0 else 0
            except:
                pass

            # 结束磨损记录 - 包含剩余持仓
            try:
                # 获取剩余代币持仓
                symbol = self.trading_config.get('symbol', '') if self.trading_config else ''
                remaining_quantity = 0.0
                current_price = 0.0

                if symbol:
                    try:
                        remaining_quantity = self.get_alpha_token_balance(symbol)
                        if remaining_quantity > 0:
                            # 获取当前价格
                            token_info = self.find_token_by_symbol(symbol)
                            if token_info:
                                contract_address = token_info.get('contractAddress', '')
                                current_price = self.get_current_price(contract_address)

                            logger.info(f"📊 紧急停止时剩余持仓: {remaining_quantity:.6f} {symbol} @ {current_price:.6f}")
                    except Exception as e:
                        logger.warning(f"⚠️ 获取剩余持仓失败: {e}")

                # 更新磨损记录
                wear_record = self.wear_manager.get_user_wear_record(self.username)
                if wear_record:
                    wear_record.set_remaining_position(remaining_quantity, current_price)
                    wear_record.total_volume = current_volume
                    wear_record.trade_cycles = cycle_count
                    wear_record.end_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    wear_record.status = "completed"
                    wear_record.notes = "紧急停止"
                    wear_record.final_balance = current_usdt

                    # 重新计算磨损
                    wear_record.calculate_wear()

                    # 保存
                    user_file = self.wear_manager.get_user_file_path(self.username)
                    with open(user_file, 'w', encoding='utf-8') as f:
                        import json
                        json.dump(wear_record.to_dict(), f, indent=2, ensure_ascii=False)

                    logger.info(f"📊 紧急停止磨损统计:")
                    logger.info(f"   买入总成本: {wear_record.buy_total_cost:.2f} USDT ({len(wear_record.buy_trades)}笔)")
                    logger.info(f"   卖出总收入: {wear_record.sell_total_income:.2f} USDT ({len(wear_record.sell_trades)}笔)")
                    logger.info(f"   剩余持仓: {wear_record.remaining_quantity:.6f} ({wear_record.remaining_value:.2f} USDT)")
                    logger.info(f"   磨损: {wear_record.wear_amount:+.2f} USDT ({wear_record.wear_percentage:+.2f}%)")
                else:
                    logger.warning("⚠️ 未找到磨损记录，无法更新")

            except Exception as e:
                logger.warning(f"⚠️ 更新磨损记录失败: {e}")
                import traceback
                logger.warning(traceback.format_exc())

        except Exception as e:
            logger.error(f"❌ 记录紧急停止磨损失败: {e}")

    # ========== 交易循环和状态机逻辑 ==========

    def _check_and_sell_remaining_balance(self, token_info: dict, symbol_pair: str,
                                         total_volume: float, balance_check_interval: float):
        """按交易量分段检查余额，卖出遗漏的代币 - 完全复制老系统逻辑"""
        try:
            symbol = token_info.get('symbol', '')
            # 获取代币余额
            current_balance = self.get_alpha_token_balance(symbol)
            current_balance = float(current_balance) if current_balance else 0

            if current_balance > 0:
                # 计算余额价值
                contract_address = token_info.get('contractAddress', '')
                current_price = self.get_current_price(contract_address)
                if current_price:
                    balance_value = current_balance * current_price

                    # 如果价值大于0.2U，则卖出
                    if balance_value >= 0.2:
                        checkpoint = int(total_volume // balance_check_interval) + 1
                        logger.info(f"📊 第{checkpoint}次余额检查: 发现{current_balance:.6f}个代币(价值{balance_value:.3f}U)")
                        logger.info(f"💡 价值≥0.2U，开始清仓...")

                        # 使用动态降价策略卖出
                        success = self._dynamic_sell_with_price_adjustment(
                            token_info, current_balance, contract_address, symbol_pair, emergency=False
                        )

                        if success:
                            logger.info(f"✅ 第{checkpoint}次余额检查：清仓成功")
                        else:
                            logger.info(f"❌ 第{checkpoint}次余额检查：清仓失败")
                    else:
                        checkpoint = int(total_volume // balance_check_interval) + 1
                        logger.info(f"📊 第{checkpoint}次余额检查: {current_balance:.6f}个代币(价值{balance_value:.3f}U < 0.2U)，忽略")
                else:
                    logger.error("❌ 无法获取当前价格，跳过余额检查")
            else:
                checkpoint = int(total_volume // balance_check_interval) + 1
                logger.info(f"📊 第{checkpoint}次余额检查: 无代币余额 ✅")

        except Exception as e:
            logger.error(f"❌ 余额检查异常: {e}")

    def _enter_pause_state(self, pause_signal_file: str, token_info: dict = None, symbol_pair: str = None):
        """进入暂停状态并等待继续信号"""
        import os

        logger.info("⏸️ 准备进入暂停状态，先进行清理...")

        # 1. 取消所有挂单
        if symbol_pair:
            logger.info("🧹 取消所有挂单...")
            try:
                open_orders = self.get_open_orders(symbol_pair)
                if open_orders:
                    logger.info(f"发现 {len(open_orders)} 个挂单，正在取消...")
                    for order in open_orders:
                        order_id = order.get('orderId')
                        if order_id:
                            self.cancel_order(order_id, symbol_pair)
                            time.sleep(0.2)
                    logger.info("✅ 所有挂单已取消")
                else:
                    logger.info("✅ 无挂单需要取消")
            except Exception as e:
                logger.error(f"取消挂单失败: {e}")

        # 2. 检查并清空剩余持仓
        if token_info:
            symbol = token_info.get('symbol', '')
            contract_address = token_info.get('contractAddress', '')

            logger.info("🔍 检查剩余持仓...")
            try:
                current_balance = self.get_alpha_token_balance(symbol)
                current_balance = float(current_balance) if current_balance else 0

                if current_balance > 0:
                    current_price = self.get_current_price(contract_address)
                    if current_price:
                        balance_value = current_balance * current_price
                        logger.info(f"⚠️ 发现剩余持仓: {current_balance:.6f} {symbol} (价值约 {balance_value:.2f} USDT)")

                        # 如果价值大于0.1U，进行清仓
                        if balance_value >= 0.1:
                            logger.info("🧹 开始清空剩余持仓...")
                            clear_success = self._dynamic_sell_with_price_adjustment(
                                token_info, current_balance, contract_address, symbol_pair, emergency=False
                            )

                            if clear_success:
                                logger.info("✅ 剩余持仓已清空")
                            else:
                                logger.warning("⚠️ 剩余持仓清空失败，暂停时可能有持仓风险")
                        else:
                            logger.info(f"💡 持仓价值小于0.1U，忽略")
                    else:
                        logger.warning("⚠️ 无法获取当前价格，跳过清仓")
                else:
                    logger.info("✅ 无剩余持仓")
            except Exception as e:
                logger.error(f"检查持仓失败: {e}")

        self.is_paused = True
        self.pause_after_sell = False

        # ⚠️ 不要删除暂停信号文件，保持文件存在表示暂停状态
        # resume命令会删除这个文件来触发继续
        logger.info("⏸️ 交易已暂停，等待继续信号...")
        logger.info(f"💡 提示: 使用 'python3 trading_agent.py resume {self.username}' 继续交易")

        # 进入暂停循环，等待继续信号
        while self.is_paused and self.running:
            # 检查继续信号（resume命令会删除pause文件）
            if not os.path.exists(pause_signal_file):
                # 暂停文件被删除，说明要继续
                logger.info("▶️ 检测到继续信号(文件已删除)，恢复交易...")
                self.is_paused = False
                break

            # 检查停止信号
            stop_signal_file = f"stop_signal_{self.username}.flag"
            if os.path.exists(stop_signal_file):
                logger.info("🛑 暂停期间检测到停止信号，退出交易...")
                self.running = False
                break

            time.sleep(2)  # 暂停时每2秒检查一次

    def run_trading_cycle(self, config: dict):
        """运行交易循环 - 完整的买卖周期"""
        logger.info("="*50)
        logger.info("🚀 run_trading_cycle 函数开始执行")
        logger.info(f"📝 接收到的配置: {config}")
        logger.info("="*50)

        import os
        import json

        try:
            import random

            # 🧹 启动前清空当天磨损记录（确保统计干净）
            try:
                user_wear_file = self.wear_manager.get_user_file_path(self.username)
                if os.path.exists(user_wear_file):
                    os.remove(user_wear_file)
                    logger.info(f"🧹 已清空当天磨损记录: {user_wear_file}")

                # 🔄 重新初始化磨损记录（删除后必须重新初始化！）
                symbol = config.get('symbol', 'ZENT')
                initial_balance = getattr(self, 'initial_balance', 0) or config.get('test_amount', 50.0)
                self.wear_manager.start_trading_record(
                    username=self.username,
                    initial_balance=initial_balance,
                    symbol=symbol
                )
                logger.info(f"🔄 已重新初始化磨损记录: username={self.username}, balance={initial_balance}, symbol={symbol}")
            except Exception as e:
                logger.warning(f"清空/初始化磨损记录失败: {e}")

            symbol = config.get('symbol', 'ZENT')

            # 🎲 随机数量配置（不在这里生成，而是在每次买入前生成）
            use_random_quantity = config.get('use_random_quantity', False)
            if use_random_quantity:
                min_quantity = int(config.get('min_quantity', 100.0))
                max_quantity = int(config.get('max_quantity', 200.0))
                logger.info(f"🎲 使用随机数量模式: {min_quantity}-{max_quantity}，每笔交易都将随机生成数量")
            else:
                quantity = config.get('quantity', 100.0)
                logger.info(f"📊 使用固定数量模式: {quantity}")

            slippage_level = config.get('slippage_level', '万一')
            pricing_strategy = config.get('pricing_strategy', 'buy_price_based')
            target_volume = config.get('target_volume', 5000.0)

            # 初始化策略测试记录（仅对新策略启用）
            if pricing_strategy in ["orderbook_maker", "win_rate", "hybrid", "fast_low_wear"]:
                test_amount = config.get('test_amount', 50.0)  # 测试金额，默认50U
                self.strategy_test_record = StrategyTestRecord(
                    username=self.username,
                    strategy=pricing_strategy,
                    test_amount=test_amount,
                    target_volume=target_volume
                )
                logger.info(f"📊 已启用策略测试记录: {pricing_strategy}, 测试金额={test_amount}U, 目标={target_volume}U")

                # 快速低磨损策略：初始化风控
                if pricing_strategy == "fast_low_wear":
                    self.init_risk_control()
                    self.risk_control['enabled'] = True
                    self.risk_control['initial_balance'] = test_amount
                    self.risk_control['last_fund_check'] = time.time()  # 初始化检查时间
                    logger.info(f"⚡ 快速低磨损策略风控已启用:")
                    logger.info(f"   - 初始余额: {test_amount}U")
                    logger.info(f"   - 资金检查间隔: {self.risk_control['fund_check_interval']}秒 (5分钟)")
                    logger.info(f"   - 亏损暂停阈值: {self.risk_control['fund_diff_limit']}U")
            else:
                self.strategy_test_record = None

            logger.info(f"🔍 开始查找代币: {symbol}")

            # 查找代币
            token_info = self.find_token_by_symbol(symbol)
            if not token_info:
                logger.error(f"❌❌❌ 无法找到代币: {symbol} ❌❌❌")
                logger.error("这是最可能的失败原因！请检查代币符号是否正确")
                return False

            logger.info(f"✅ 成功找到代币: {symbol}")
            logger.info(f"代币信息: {token_info}")

            contract_address = token_info.get('contractAddress', '')
            alpha_id = token_info.get('alpha_id', '')
            symbol_pair = f"{alpha_id}USDT"

            # 保存链ID用于价格API调用 (56=BSC, 42161=Arbitrum, 1=Ethereum等)
            self.current_chain_id = token_info.get('chainId', '56')
            logger.info(f"🔗 链ID: {self.current_chain_id}")

            logger.info(f"🎯 开始交易循环: {symbol} (alpha_id: {alpha_id})")

            # 🚀 启动WebSocket实时订单簿（类似API刷分版本）
            if HAS_WEBSOCKET_ORDERBOOK:
                ws_started = self.start_websocket_orderbook(symbol, alpha_id)
                if ws_started:
                    logger.info(f"🌐 WebSocket订单簿已启动，等待2秒同步...")
                    time.sleep(2)  # 等待WebSocket同步
                else:
                    logger.warning("⚠️ WebSocket启动失败，将使用REST模式获取订单簿")
            else:
                logger.info("📡 使用REST模式获取订单簿")

            # 🚨 清理残留的暂停信号文件
            pause_signal_file = f"pause_signal_{self.username}.flag"
            if os.path.exists(pause_signal_file):
                try:
                    os.remove(pause_signal_file)
                    logger.info("🧹 已清理残留的暂停信号文件")
                except Exception as e:
                    logger.warning(f"清理暂停信号文件失败: {e}")

            # 清理任何残留的挂单(复制老系统逻辑)
            logger.info("🧹 交易开始前清理残留挂单...")
            open_orders = self.get_open_orders(symbol_pair)
            if open_orders:
                logger.info(f"🧹 发现{len(open_orders)}个残留挂单，开始清理...")
                for order in open_orders:
                    order_id = order.get('orderId')
                    if order_id:
                        self.cancel_order(order_id, symbol_pair)
                        time.sleep(0.2)
                time.sleep(1)  # 等待所有订单取消完成
                logger.info("✅ 残留挂单清理完成")
            else:
                logger.info("✅ 无残留挂单")

            # 交易统计
            total_volume = 0.0
            cycle_count = 0

            # 🚨 持仓管理标志 - 防止多次买入
            has_position = False  # 是否有持仓
            position_quantity = 0.0  # 持仓数量
            position_buy_price = 0.0  # 持仓买入价
            sell_fail_count = 0  # 卖单连续失败次数
            buy_fail_count = 0  # 买单连续失败次数
            max_buy_fail_count = 6  # 买单最大连续失败次数
            buy_2fa_count = 0  # 买单2FA认证失败次数
            sell_2fa_count = 0  # 卖单2FA认证失败次数
            max_2fa_retry = 3  # 2FA最大重试次数

            # 🚨 初始化余额检查机制 (复制老系统)
            balance_check_count = 5  # 分5次检查
            balance_check_interval = target_volume / balance_check_count
            next_balance_check_volume = balance_check_interval
            logger.info(f"📊 余额检查机制：每{balance_check_interval:.0f}U检查一次，共{balance_check_count}次 (目标: {target_volume:.0f}U)")

            # 快速低磨损策略：交易前先检查市场稳定性
            if pricing_strategy == "fast_low_wear":
                logger.info("⚡ 快速低磨损策略：正在检查市场稳定性...")
                stability = self.check_market_stability(symbol_pair)
                if not stability['stable']:
                    logger.warning(f"⚠️ 市场不稳定: {stability['reason']}")
                    logger.info("⏳ 等待市场稳定后开始交易...")
                    if not self.wait_for_stability(symbol_pair, max_wait=300):
                        logger.error("❌ 市场持续不稳定，取消交易")
                        return False
                else:
                    logger.info(f"✅ 市场稳定，开始交易 (spread={stability['spread']*10000:.1f}万分之)")

            while self.running and total_volume < target_volume:
                # 🚨 检查停止信号文件（进程间通信）
                stop_signal_file = f"stop_signal_{self.username}.flag"
                try:
                    import os
                    if os.path.exists(stop_signal_file):
                        logger.info("🛑 检测到停止信号文件，立即停止交易...")
                        self.running = False
                        self.is_emergency_clearing = True

                        # 删除信号文件
                        try:
                            os.remove(stop_signal_file)
                            logger.info("✅ 已删除停止信号文件")
                        except:
                            pass

                        # 🚨 紧急停止时也要清理挂单和持仓
                        logger.info("🧹 紧急停止 - 开始清理挂单和持仓...")

                        # 1. 取消所有挂单
                        try:
                            open_orders = self.get_open_orders(symbol_pair)
                            if open_orders:
                                logger.info(f"🧹 发现 {len(open_orders)} 个挂单，正在取消...")
                                for order in open_orders:
                                    order_id = order.get('orderId')
                                    if order_id:
                                        self.cancel_order(order_id, symbol_pair)
                                        time.sleep(0.2)
                                logger.info("✅ 所有挂单已取消")
                            else:
                                logger.info("✅ 无挂单需要取消")
                        except Exception as e:
                            logger.error(f"❌ 取消挂单失败: {e}")

                        # 2. 检查并清空剩余持仓
                        try:
                            current_balance = self.get_alpha_token_balance(symbol)
                            current_balance = float(current_balance) if current_balance else 0

                            if current_balance > 0:
                                current_price = self.get_current_price(contract_address)
                                if current_price:
                                    balance_value = current_balance * current_price
                                    logger.info(f"⚠️ 发现剩余持仓: {current_balance:.6f} {symbol} (价值约 {balance_value:.2f} USDT)")

                                    # 如果价值大于0.1U，进行清仓
                                    if balance_value >= 0.1:
                                        logger.info("🧹 开始清空剩余持仓...")
                                        clear_success = self._dynamic_sell_with_price_adjustment(
                                            token_info, current_balance, contract_address, symbol_pair, emergency=True
                                        )

                                        if clear_success:
                                            logger.info("✅ 剩余持仓已清空")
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
                except:
                    pass

                cycle_count += 1
                logger.info(f"=== 第{cycle_count}轮交易周期开始 ===")

                # 重置本轮的暂停/停止检测标志
                pause_detected = False
                stop_detected = False

                # 🚨 按交易量分段检查余额 (复制老系统)
                if total_volume >= next_balance_check_volume:
                    self._check_and_sell_remaining_balance(token_info, symbol_pair, total_volume, balance_check_interval)
                    next_balance_check_volume += balance_check_interval

                # 1. 获取当前价格 (优先API，失败则用订单簿)
                current_price = self.get_current_price(contract_address)
                if not current_price:
                    # API失败，尝试用订单簿价格
                    orderbook = self.get_orderbook_smart(symbol_pair, alpha_id)
                    if orderbook and orderbook.get('mid_price'):
                        current_price = orderbook['mid_price']
                        logger.info(f"📊 使用订单簿中间价: {current_price:.6f} (API不可用)")
                    else:
                        logger.warning("价格获取失败(API和订单簿都不可用)，等待2秒后重试")
                        time.sleep(2)
                        continue

                logger.info(f"当前价格: {current_price:.6f} USDT")

                # 🚨 买入前检查暂停信号
                pause_signal_file = f"pause_signal_{self.username}.flag"
                if os.path.exists(pause_signal_file) or self.pause_after_sell:
                    logger.info("⏸️ 检测到暂停信号(买入前)，等待2秒后进入暂停状态...")
                    time.sleep(2)  # 等待资金到账
                    self._enter_pause_state(pause_signal_file, token_info, symbol_pair)
                    if not self.running:
                        break
                    logger.info("▶️ 交易已恢复，继续执行...")

                # 2. 🚨 检查持仓标志 - 如果有持仓就跳过买入直接卖出
                if has_position:
                    logger.warning(f"⚠️ 检测到未卖出的持仓 {position_quantity:.6f}个 (买入价: {position_buy_price:.6f})，验证账户余额...")

                    # 验证实际账户余额
                    actual_balance = self.get_alpha_token_balance(symbol)
                    logger.info(f"🔍 账户实际余额: {actual_balance:.6f}个")

                    if actual_balance < 0.01:
                        # 账户余额几乎为0，持仓标志有误，清除标志并重新买入
                        logger.warning(f"⚠️ 账户余额不足0.01个，但持仓标志显示{position_quantity:.6f}个，清除错误的持仓标志")
                        has_position = False
                        position_quantity = 0.0
                        position_buy_price = 0.0
                    elif actual_balance < position_quantity * 0.9:
                        # 实际余额比持仓标志少很多（90%以下），更新持仓数量
                        logger.warning(f"⚠️ 账户实际余额{actual_balance:.6f}个 < 持仓标志{position_quantity:.6f}个，更新持仓数量")
                        position_quantity = actual_balance
                        actual_buy_qty = actual_balance
                        actual_buy_price = position_buy_price
                    else:
                        # 余额正常，使用实际余额进行卖出
                        logger.info(f"✅ 账户余额验证通过，使用实际余额{actual_balance:.6f}个进行卖出")
                        actual_buy_qty = actual_balance
                        actual_buy_price = position_buy_price
                else:
                    # 3. 🧹 买入前检查并清理挂单 (复制老系统start_buying逻辑)
                    logger.info("🧹 买入前检查并清理挂单...")
                    open_orders = self.get_open_orders(symbol_pair)
                    if open_orders:
                        logger.info(f"🧹 发现{len(open_orders)}个挂单，清理中...")
                        for order in open_orders:
                            order_id = order.get('orderId')
                            if order_id:
                                self.cancel_order(order_id, symbol_pair)
                                time.sleep(0.1)
                        time.sleep(0.5)

                    # 检查是否有存量需要清仓 - 无论价值多少都先清空，确保买多少卖多少
                    current_balance = self.get_alpha_token_balance(symbol)
                    if current_balance > 0.01:  # 只要超过0.01个就清仓
                        balance_value = current_balance * current_price
                        logger.info(f"⚠️ 发现剩余持仓{current_balance:.6f}个(价值{balance_value:.3f}U)，先清空再买入")

                        # 使用动态降价策略清仓
                        clear_success = self._dynamic_sell_with_price_adjustment(
                            token_info, current_balance, contract_address, symbol_pair, emergency=False
                        )

                        if not clear_success:
                            logger.warning("清仓失败，等待2秒后重试")
                            time.sleep(2)
                            continue

                        logger.info("✅ 存量清仓完成，开始新周期")
                        time.sleep(1)  # 等待资金到账
                    elif current_balance > 0:
                        logger.info(f"💡 极小余额{current_balance:.6f}个，忽略并开始买入")

                    # ⏰ 在新的买卖周期开始前，添加2-3秒随机延迟
                    cycle_delay = random.uniform(2, 3)
                    logger.info(f"⏰ 交易周期延迟 {cycle_delay:.1f}秒...")
                    time.sleep(cycle_delay)

                    # 🎲 每次买入前生成随机数量（如果启用了随机模式）
                    if use_random_quantity:
                        quantity = float(random.randint(min_quantity, max_quantity))
                        logger.info(f"🎲 本次交易随机数量: {quantity:.0f} (范围: {min_quantity}-{max_quantity})")

                    # 计算买入价 - 根据策略选择价格来源
                    self.current_trade = None  # 重置当前交易记录
                    if pricing_strategy in ["orderbook_maker", "win_rate", "hybrid", "fast_low_wear"]:
                        # 新策略：使用订单簿中间价（优先WebSocket）
                        orderbook = self.get_orderbook_smart(symbol_pair, alpha_id)
                        if orderbook:
                            price_for_calc = orderbook['mid_price']
                            logger.info(f"📊 使用订单簿中间价: {price_for_calc:.6f} (买一={orderbook['best_bid']:.6f}, 卖一={orderbook['best_ask']:.6f})")

                            # 记录订单簿信息到策略测试（如果启用）
                            if self.strategy_test_record:
                                self.current_trade = self.strategy_test_record.new_trade()
                                self.current_trade.set_orderbook_info(orderbook['best_bid'], orderbook['best_ask'])
                        else:
                            # 订单簿获取失败，回退到市价
                            logger.warning("⚠️ 订单簿获取失败，使用K线价格")
                            price_for_calc = current_price
                    else:
                        # 原有策略：使用K线价格
                        price_for_calc = current_price

                    buy_price, _ = self.calculate_trading_prices(
                        price_for_calc, slippage_level, pricing_strategy
                    )

                    # 下买单
                    logger.info(f"📥 准备买入: {quantity}@{buy_price:.6f}")
                    buy_order_id, error_type = self.place_order(token_info, "BUY", buy_price, quantity)

                    # 处理2FA验证成功，立即重试下单
                    if error_type == '2fa_verified':
                        buy_2fa_count += 1  # ⚠️ 验证成功也计数,防止无限循环
                        logger.info(f"🔄 2FA验证成功，重新下买单... (第{buy_2fa_count}次)")

                        # 🔧 检测2FA死循环: 如果验证成功3次仍需要2FA,说明账号被风控
                        if buy_2fa_count >= 3:
                            logger.error(f"💥 检测到2FA死循环: 连续{buy_2fa_count}次验证成功后仍要求2FA")
                            logger.error(f"🚨 账号可能被币安风控，强制要求每次交易都手动2FA")
                            logger.error(f"🔐 立即停止交易，请手动登录网页完成验证")
                            self.is_emergency_clearing = True
                            self.running = False
                            self._record_2fa_required("账号被风控，每次交易都需要2FA认证", None)
                            break

                        continue

                    # 处理2FA认证错误 - 重试3次
                    if error_type == '2fa':
                        buy_2fa_count += 1
                        logger.warning(f"⚠️ 检测到2FA认证要求 (第{buy_2fa_count}/{max_2fa_retry}次)")

                        if buy_2fa_count >= max_2fa_retry:
                            logger.error(f"💥 连续{max_2fa_retry}次遇到2FA认证，确认需要完成双因素认证")
                            logger.error(f"🔐 立即停止交易")

                            # 设置紧急停止标志
                            self.is_emergency_clearing = True
                            self.running = False

                            # 记录需要2FA认证的用户
                            self._record_2fa_required("补充认证失败，您必须完成此认证才能进入下一步", None)
                            break  # 退出交易循环

                        # 等待3-4秒后重试
                        import random
                        wait_time = random.uniform(3, 4)
                        logger.info(f"⏳ 等待{wait_time:.1f}秒后重试...")
                        time.sleep(wait_time)
                        continue

                    # 处理其他类型的买单失败
                    if not buy_order_id:
                        # 重置2FA计数（不是2FA错误）
                        buy_2fa_count = 0

                        buy_fail_count += 1
                        logger.error(f"❌ 买单下单失败 (连续失败 {buy_fail_count}/{max_buy_fail_count} 次)")

                        # 检查是否达到最大失败次数
                        if buy_fail_count >= max_buy_fail_count:
                            logger.error(f"💥 买单连续失败{max_buy_fail_count}次，可能余额不足或账户异常，停止交易")

                            # 记录余额不足到文件
                            self._record_balance_insufficient(buy_fail_count)

                            break  # 退出交易循环

                        time.sleep(2)
                        continue

                    # 买单成功，重置计数器
                    buy_2fa_count = 0

                    # 4. 等待买单成交 (优化: 2秒内查询2次)
                    logger.info("⏳ 等待买单成交，2秒内查询2次...")
                    buy_success = False
                    bought_qty = 0
                    total_cost = 0

                    for attempt in range(2):
                        time.sleep(1)  # 每次等待1秒
                        logger.info(f"🔍 第{attempt + 1}次查询买单状态...")

                        order_status = self.get_order_status(buy_order_id, symbol_pair)
                        if order_status.get('success'):
                            bought_qty = order_status.get('total_qty', 0)
                            total_cost = order_status.get('total_quote_qty', 0)

                            if bought_qty > 0:
                                avg_price = total_cost / bought_qty if bought_qty > 0 else 0
                                logger.info(f"✅ 买单成交: {bought_qty:.6f} {symbol}, 成本: {total_cost:.6f} USDT")
                                buy_success = True
                                # 不在这里记录，交易周期完成时用API统一查询记录
                                break
                            else:
                                logger.info(f"⏳ 第{attempt + 1}次查询：买单暂未成交，继续等待...")
                        else:
                            logger.error(f"❌ 第{attempt + 1}次查询失败: {order_status.get('error', 'Unknown')}")

                    # 2次查询都没成交，取消订单重新买入
                    if not buy_success:
                        logger.warning("⏰ 买单2秒内未成交，取消订单重新买入...")
                        self.cancel_order(buy_order_id, symbol_pair)

                        # 🔧 无论取消成功失败，都检查订单是否有成交
                        logger.info("🔍 检查订单是否有成交...")
                        time.sleep(0.3)
                        order_status = self.get_order_status(buy_order_id, symbol_pair)
                        if order_status and order_status.get('success'):
                            filled_qty = float(order_status.get('total_qty', 0))
                            filled_volume = float(order_status.get('total_quote_qty', 0))

                            if filled_qty > 0:
                                logger.info(f"✅ 订单有成交: {filled_qty:.6f}个, 金额: {filled_volume:.6f}U")
                                avg_price = filled_volume / filled_qty if filled_qty > 0 else 0
                                # 不在这里记录，交易周期完成时用API统一查询记录

                                # 设置买入成功标志和数据
                                buy_success = True
                                bought_qty = filled_qty
                                total_cost = filled_volume
                                logger.info(f"✅ 买单成交: {bought_qty:.6f}@{avg_price:.6f} = {total_cost:.6f}U")

                        if not buy_success:
                            time.sleep(1)
                            continue

                    # 买单成交成功
                    actual_buy_price = total_cost / bought_qty if bought_qty > 0 else 0
                    actual_buy_qty = bought_qty
                    actual_buy_volume = total_cost

                    # 重置买单失败计数（买单成功了）
                    buy_fail_count = 0

                    # 统计交易量
                    total_volume += actual_buy_volume
                    progress = (total_volume / target_volume) * 100
                    logger.info(f"📈 累计交易量: {total_volume:.2f}/{target_volume:.2f}U ({progress:.1f}%)")

                    # 更新进度到状态文件
                    self.update_trading_progress(self.username, total_volume)

                    # 🚨 买入成功后设置持仓标志
                    has_position = True
                    position_quantity = actual_buy_qty
                    position_buy_price = actual_buy_price

                    # 📊 记录买入到策略测试记录
                    if self.strategy_test_record and hasattr(self, 'current_trade') and self.current_trade:
                        self.current_trade.set_buy_info(actual_buy_price, actual_buy_qty, buy_order_id)
                        logger.info(f"📊 策略测试记录买入: {actual_buy_qty}@{actual_buy_price:.6f} = {actual_buy_volume:.4f}U")
                    logger.info(f"📌 设置持仓标志: {position_quantity:.6f}个 @ {position_buy_price:.6f}")

                # 🚨 买入完成后检查暂停/停止信号 - 但必须先完成卖出！
                pause_detected = os.path.exists(pause_signal_file) or self.pause_after_sell
                stop_detected = os.path.exists(stop_signal_file)

                if pause_detected or stop_detected:
                    if stop_detected:
                        logger.warning("🛑 买入后检测到紧急停止信号 - 将在卖出后执行停止")
                    else:
                        logger.info("⏸️ 买入后检测到暂停信号 - 将在卖出后暂停")

                # 5. 等待资金到账
                logger.info("⏳ 等待资金到账...")
                time.sleep(1.5)

                # 6. 🧹 卖出前检查并清理挂单 (防止余额被冻结)
                logger.info("🧹 卖出前检查并清理挂单...")
                open_orders = self.get_open_orders(symbol_pair)
                if open_orders:
                    logger.info(f"🧹 发现{len(open_orders)}个挂单，清理中...")
                    for order in open_orders:
                        order_id = order.get('orderId')
                        if order_id:
                            self.cancel_order(order_id, symbol_pair)
                            time.sleep(0.1)
                    time.sleep(0.5)

                # 7. 卖出前获取实际余额（用于确定卖出数量）
                actual_balance_after_clear = self.get_alpha_token_balance(symbol)
                if actual_balance_after_clear != actual_buy_qty:
                    logger.info(f"🔍 余额核对: {actual_buy_qty:.6f} -> {actual_balance_after_clear:.6f}")
                    actual_buy_qty = actual_balance_after_clear
                    if has_position:
                        position_quantity = actual_balance_after_clear

                # 7. 卖出前的关键检查 (复制老系统 start_selling 逻辑)
                # 检查卖出数量是否有效
                if actual_buy_qty <= 0.01:
                    logger.warning(f"⚠️ 卖出数量过小 ({actual_buy_qty:.6f})，跳过卖出并清除持仓标志")

                    # 🚨 清除持仓标志，避免死循环
                    has_position = False
                    position_quantity = 0.0
                    position_buy_price = 0.0
                    logger.info("✅ 已清除持仓标志，余额过小将被忽略")

                    # 用API查询并记录交易（只有买单，没有卖单）
                    self._record_cycle_trades_via_api(buy_order_id, None, symbol_pair)

                    # 直接完成这轮交易
                    logger.info(f"🎉 第{cycle_count}轮交易周期完成！")
                    time.sleep(0.5)
                    continue

                # 8. 计算卖出价 - 根据策略计算
                # 新策略使用订单簿价格（优先WebSocket），其他策略使用K线价格
                if pricing_strategy in ["orderbook_maker", "win_rate", "hybrid", "fast_low_wear"]:
                    orderbook_for_sell = self.get_orderbook_smart(symbol_pair, alpha_id)
                    if orderbook_for_sell:
                        price_for_sell_calc = orderbook_for_sell['mid_price']
                    else:
                        price_for_sell_calc = current_price
                else:
                    price_for_sell_calc = current_price

                _, sell_price = self.calculate_trading_prices(
                    price_for_sell_calc, slippage_level, pricing_strategy, actual_buy_price
                )

                # 根据策略显示不同的日志
                strategy_desc = {
                    "market_based": f"基于市价: {current_price:.6f}",
                    "buy_price_based": f"基于买入价: {actual_buy_price:.6f}",
                    "uptrend_fast": f"上涨快速策略",
                    "adaptive_trend": f"自适应策略",
                    "fast_scalping": f"快速刷单策略",
                    "market_spread": f"市价差价策略 (市价: {current_price:.6f})",
                    "market_neutral": f"市价同价买卖 (市价: {current_price:.6f})",
                    "fixed_price": f"固定价格买卖 (买入价: {actual_buy_price:.6f})",
                    "market_high_buy": f"市价高万一买市价卖 (市价: {current_price:.6f})",
                    "orderbook_maker": f"订单簿做市 (买入价+万1: {actual_buy_price:.6f})",
                    "win_rate": f"胜率策略 (买入价+万2: {actual_buy_price:.6f})",
                    "hybrid": f"混合策略 (买入价+万1: {actual_buy_price:.6f})"
                }.get(pricing_strategy, f"基于买入价: {actual_buy_price:.6f}")

                logger.info(f"💰 计算卖价: {sell_price:.6f} ({strategy_desc})")

                # 🚨 卖出前检查暂停信号
                if os.path.exists(pause_signal_file) or self.pause_after_sell:
                    logger.info("⏸️ 检测到暂停信号(卖出前)，等待2秒后进入暂停状态...")
                    time.sleep(2)  # 等待资金到账
                    self._enter_pause_state(pause_signal_file, token_info, symbol_pair)
                    if not self.running:
                        break
                    logger.info("▶️ 交易已恢复，继续执行...")

                # 9. 检查最小交易金额（留出安全边际，使用0.12U作为阈值）
                order_value = actual_buy_qty * sell_price
                if order_value < 0.12:
                    logger.warning(f"⚠️ 订单价值过小 ({order_value:.4f}U < 0.12U)，跳过卖出并清除持仓标志")

                    # 🚨 清除持仓标志，避免死循环
                    has_position = False
                    position_quantity = 0.0
                    position_buy_price = 0.0
                    logger.info("✅ 已清除持仓标志，余额过小将被忽略")

                    # 用API查询并记录交易（只有买单，没有卖单）
                    self._record_cycle_trades_via_api(buy_order_id, None, symbol_pair)

                    # 直接完成这轮交易
                    logger.info(f"🎉 第{cycle_count}轮交易周期完成！")
                    time.sleep(0.5)
                    continue

                # 10. 下卖单
                logger.info(f"📤 准备卖出: {actual_buy_qty:.6f}@{sell_price:.6f}")
                sell_order_id, sell_error_type = self.place_order(token_info, "SELL", sell_price, actual_buy_qty)

                # 处理2FA验证成功，立即重试下单
                if sell_error_type == '2fa_verified':
                    sell_2fa_count += 1  # ⚠️ 验证成功也计数,防止无限循环
                    logger.info(f"🔄 2FA验证成功，重新下卖单... (第{sell_2fa_count}次)")

                    # 🔧 检测2FA死循环: 如果验证成功5次仍需要2FA,说明账号被风控
                    if sell_2fa_count >= 5:
                        logger.error(f"💥 检测到2FA死循环: 连续{sell_2fa_count}次验证成功后仍要求2FA")
                        logger.error(f"🚨 账号可能被币安风控，强制要求每次交易都手动2FA")
                        logger.error(f"🔐 立即停止交易，请手动登录网页完成验证")
                        self.is_emergency_clearing = True
                        self.running = False
                        self._record_2fa_required("账号被风控，每次交易都需要2FA认证", None)
                        break

                    continue

                # 处理卖单2FA错误 - 重试3次
                if sell_error_type == '2fa':
                    sell_2fa_count += 1
                    logger.warning(f"⚠️ 卖单遇到2FA认证要求 (第{sell_2fa_count}/{max_2fa_retry}次)")

                    if sell_2fa_count >= max_2fa_retry:
                        logger.error(f"💥 卖单连续{max_2fa_retry}次遇到2FA认证，确认需要完成双因素认证")
                        logger.error(f"🔐 立即停止交易")
                        self.is_emergency_clearing = True
                        self.running = False
                        self._record_2fa_required("补充认证失败，您必须完成此认证才能进入下一步", None)
                        break  # 退出交易循环

                    # 等待3-4秒后重试（保持持仓标志，重新卖出）
                    import random
                    wait_time = random.uniform(3, 4)
                    logger.info(f"⏳ 等待{wait_time:.1f}秒后重试卖单...")
                    time.sleep(wait_time)
                    continue  # 继续循环，重新尝试卖出

                if not sell_order_id:
                    logger.error("❌ 卖单下单失败")

                    # 🚨 如果是持仓标志的卖出失败，需要检查是否余额不足或订单价值过小
                    if has_position:
                        # 再次检查实际余额
                        actual_balance = self.get_alpha_token_balance(symbol)
                        logger.warning(f"🔍 卖单失败，重新检查余额: {actual_balance:.6f}个")

                        # 重新计算订单价值，检查是否低于最小限制
                        current_order_value = actual_balance * sell_price
                        if current_order_value < 0.12:
                            # 订单价值过小，清除持仓标志
                            logger.warning(f"⚠️ 订单价值{current_order_value:.4f}U < 0.12U，清除持仓标志")
                            has_position = False
                            position_quantity = 0.0
                            position_buy_price = 0.0
                            logger.info("✅ 已清除持仓标志，余额过小将被忽略")
                            time.sleep(1)
                            continue

                        if actual_balance < 0.01:
                            # 余额不足，清除持仓标志
                            logger.error(f"❌ 账户余额{actual_balance:.6f}个不足，清除持仓标志并重新买入")
                            has_position = False
                            position_quantity = 0.0
                            position_buy_price = 0.0
                            time.sleep(1)
                            continue
                        else:
                            # 余额充足但卖单失败，更新卖出数量为实际余额
                            logger.warning(f"⚠️ 卖单失败但余额充足({actual_balance:.6f}个)，等待3秒后用实际余额重试...")
                            position_quantity = actual_balance
                            time.sleep(3)
                            continue
                    else:
                        # 正常买入后的卖单失败，可能是资金未到账
                        logger.warning("⏳ 可能资金未完全到账，等待3秒后将重试...")
                        time.sleep(3)
                        continue

                # 8. 等待卖单成交 (优化: 使用2秒超时)
                sell_result = self.wait_for_order_completion(sell_order_id, "SELL", timeout=2, symbol_pair=symbol_pair, order_qty=actual_buy_qty, order_price=sell_price)

                if not sell_result.get('success'):
                    logger.warning(f"卖单未成交: {sell_result.get('error', 'Unknown')}")

                    # 🚨 关键修复：卖单超时后检查是否已成交(复制老系统逻辑)
                    logger.info("🔍 卖单超时，检查是否已有成交...")
                    timeout_order_status = self.get_order_status(sell_order_id, symbol_pair)

                    if timeout_order_status.get('success') and timeout_order_status.get('total_qty', 0) > 0:
                        sold_qty = timeout_order_status.get('total_qty', 0)
                        sold_volume = timeout_order_status.get('total_quote_qty', 0)
                        timeout_sell_price = sold_volume / sold_qty if sold_qty > 0 else 0
                        logger.info(f"💡 卖单虽然超时，但已成交 {sold_qty:.6f}个 = {sold_volume:.2f}U")
                        # 不在这里记录，交易周期完成时用API统一查询记录

                        # 🔧 修复：检查是否完全成交，部分成交需要继续卖剩余
                        remaining_qty = actual_buy_qty - sold_qty
                        if remaining_qty < actual_buy_qty * 0.02:  # 剩余不足2%视为完全成交
                            # 完全成交，清除持仓标志
                            has_position = False
                            position_quantity = 0.0
                            position_buy_price = 0.0
                            sell_fail_count = 0
                            sell_2fa_count = 0
                            logger.info("✅ 清除持仓标志")

                            # 用API查询并记录交易
                            self._record_cycle_trades_via_api(buy_order_id, sell_order_id, symbol_pair)

                            logger.info(f"🎉 第{cycle_count}轮交易周期完成！")
                            time.sleep(0.5)
                            continue
                        else:
                            # 部分成交，更新剩余持仓，立即重试卖出
                            logger.warning(f"⚠️ 部分成交: 已卖{sold_qty:.2f}，剩余{remaining_qty:.2f}，立即重试卖出")
                            actual_buy_qty = remaining_qty
                            position_quantity = remaining_qty
                            # 取消当前订单，下一轮会检测到剩余持仓并卖出
                            self.cancel_order(sell_order_id, symbol_pair)
                            time.sleep(0.3)
                            continue  # 跳回循环开头，下一轮会处理剩余持仓
                    else:
                        # 🔧 修复：API可能延迟，再检查一次余额来确认是否成交
                        check_balance = self.get_alpha_token_balance(symbol)
                        expected_balance = actual_buy_qty  # 如果没成交，余额应该接近这个值

                        if check_balance < expected_balance * 0.1:
                            # 余额大幅减少（少了90%以上），说明实际已经成交了
                            sold_qty_estimated = expected_balance - check_balance
                            logger.warning(f"⚠️ API延迟但余额已减少: {expected_balance:.2f} -> {check_balance:.2f}，判定为已成交")

                            # 🔧 调用get_order_detail获取真实成交信息（WebSocket + REST API）
                            order_detail = self.get_order_detail(str(sell_order_id)) if sell_order_id else None
                            if order_detail and order_detail.get('price') and order_detail.get('quantity'):
                                actual_sell_price = order_detail['price']
                                actual_sell_qty = order_detail['quantity']
                                logger.info(f"✅ 获取真实成交: {actual_sell_qty:.2f}@{actual_sell_price:.6f}")
                            else:
                                # 所有API都失败，最后回退到估算值
                                actual_sell_price = sell_price
                                actual_sell_qty = sold_qty_estimated
                                logger.warning(f"⚠️ 无法获取真实成交，使用估算值: {sold_qty_estimated:.6f}@{sell_price:.6f}")

                            sold_volume_estimated = actual_sell_qty * actual_sell_price
                            # 不在这里记录，交易周期完成时用API统一查询记录

                            # 清除持仓标志
                            has_position = False
                            position_quantity = 0.0
                            position_buy_price = 0.0
                            sell_fail_count = 0
                            logger.info("✅ 清除持仓标志")

                            # 用API查询并记录交易
                            self._record_cycle_trades_via_api(buy_order_id, sell_order_id, symbol_pair)

                            logger.info(f"🎉 第{cycle_count}轮交易周期完成！")
                            time.sleep(0.5)
                            continue

                        # 确实未成交，取消订单
                        logger.info("🔄 卖单确实未成交，取消订单")
                        self.cancel_order(sell_order_id, symbol_pair)

                        # 🔧 无论取消成功失败，都检查订单是否有成交
                        logger.info("🔍 检查订单是否有成交...")
                        time.sleep(0.3)
                        order_status = self.get_order_status(sell_order_id, symbol_pair)
                        if order_status and order_status.get('success'):
                            filled_qty = float(order_status.get('total_qty', 0))
                            filled_volume = float(order_status.get('total_quote_qty', 0))

                            if filled_qty > 0:
                                logger.info(f"✅ 订单有成交: {filled_qty:.6f}个, 金额: {filled_volume:.6f}U")
                                avg_price = filled_volume / filled_qty if filled_qty > 0 else sell_price
                                # 不在这里记录，交易周期完成时用API统一查询记录

                                # 更新持仓数量
                                actual_buy_qty = actual_buy_qty - filled_qty
                                position_quantity = actual_buy_qty

                                # 如果全部卖出，清除持仓标志
                                if actual_buy_qty <= 0.01:
                                    has_position = False
                                    position_quantity = 0.0
                                    position_buy_price = 0.0
                                    sell_fail_count = 0
                                    logger.info("✅ 清除持仓标志")

                                    # 用API查询并记录交易
                                    self._record_cycle_trades_via_api(buy_order_id, sell_order_id, symbol_pair)

                                    logger.info(f"🎉 第{cycle_count}轮交易周期完成！")
                                    time.sleep(0.5)
                                    continue
                                else:
                                    logger.info(f"📌 部分成交，剩余持仓: {actual_buy_qty:.6f}个")

                        # 累计卖单失败次数
                        sell_fail_count += 1
                        logger.warning(f"⚠️ 卖单连续失败 {sell_fail_count} 次")

                        # 如果连续失败3次，使用动态降价策略强制卖出
                        if sell_fail_count >= 3:
                            logger.warning("⚠️ 卖单连续失败3次，检查持仓价值...")

                            # 检查持仓价值，避免小额持仓浪费时间
                            current_price = self.get_current_price(contract_address)
                            if current_price:
                                position_value = actual_buy_qty * current_price
                                logger.info(f"💰 当前持仓价值: {actual_buy_qty:.6f}个 × {current_price:.6f} = ${position_value:.4f}")

                                if position_value < 0.1:
                                    logger.info(f"💡 持仓价值 ${position_value:.4f} < $0.1，放弃清仓，清除持仓标志")
                                    # 清除持仓标志，避免死循环
                                    has_position = False
                                    position_quantity = 0.0
                                    position_buy_price = 0.0
                                    sell_fail_count = 0
                                    logger.info("✅ 已清除持仓标志")
                                    time.sleep(0.5)
                                    continue

                            logger.warning("⚠️ 启用动态降价策略强制卖出...")

                            # 使用动态降价策略
                            success = self._dynamic_sell_with_price_adjustment(
                                token_info, actual_buy_qty, contract_address, symbol_pair, emergency=False
                            )

                            if success:
                                logger.info("✅ 动态降价卖出成功")
                                # 清除持仓标志
                                has_position = False
                                position_quantity = 0.0
                                position_buy_price = 0.0
                                sell_fail_count = 0  # 重置失败计数
                                logger.info("✅ 清除持仓标志")

                                # 用API查询并记录交易
                                self._record_cycle_trades_via_api(buy_order_id, sell_order_id, symbol_pair)

                                logger.info(f"🎉 第{cycle_count}轮交易周期完成！")
                                time.sleep(0.5)
                                continue
                            else:
                                logger.error("❌ 动态降价卖出也失败了，等待3秒后重试...")
                                sell_fail_count = 0  # 重置失败计数，避免无限循环
                                time.sleep(3)
                                continue

                        time.sleep(1)
                        continue

                # 获取卖单成交信息
                sell_detail = sell_result.get('detail')
                if sell_detail:
                    logger.info(f"✅ 卖单成交: {sell_detail['quantity']:.6f}@{sell_detail['price']:.6f} = {sell_detail['volume']:.2f}U")
                    # 注意：log_transaction已在wait_for_order_completion中调用，无需重复

                # 🚨 卖出成功后清除持仓标志
                has_position = False
                position_quantity = 0.0
                position_buy_price = 0.0
                sell_fail_count = 0  # 重置卖单失败计数
                logger.info("✅ 清除持仓标志")

                # 📊 记录卖出到策略测试记录并完成交易
                if self.strategy_test_record and self.current_trade and sell_detail:
                    sell_qty = sell_detail['quantity']
                    sell_price_actual = sell_detail['price']
                    self.current_trade.set_sell_info(sell_price_actual, sell_qty, sell_order_id)
                    self.strategy_test_record.complete_trade(self.current_trade)

                    # ⚡ 快速低磨损策略：风控检查 (已禁用 - 统计不准确会误停)
                    # if pricing_strategy == "fast_low_wear" and self.risk_control.get('enabled'):
                    #     trade_result = {
                    #         'buy_cost': self.current_trade.buy_price * self.current_trade.buy_quantity if self.current_trade.buy_price else 0,
                    #         'sell_revenue': self.current_trade.sell_price * self.current_trade.sell_quantity if self.current_trade.sell_price else 0,
                    #     }
                    #     should_pause, pause_reason = self.should_pause_trading(trade_result)
                    #
                    #     if should_pause:
                    #         logger.warning(f"⚠️ 风控触发暂停: {pause_reason}")
                    #         self.risk_control['pause_reason'] = pause_reason
                    #
                    #         # 资金减少超过阈值，终止交易
                    #         logger.error(f"❌ {pause_reason}，终止交易")
                    #         self.running = False
                    #         break

                    self.current_trade = None  # 清除当前交易记录

                # 用API查询并记录交易
                self._record_cycle_trades_via_api(buy_order_id, sell_order_id, symbol_pair)

                logger.info(f"🎉 第{cycle_count}轮交易周期完成！")

                # 🚨 卖出完成后处理暂停/停止信号
                # 优先处理买入后检测到的信号
                if stop_detected:
                    logger.warning("🛑 买入后检测到紧急停止信号 - 已完成卖出，现在执行停止")
                    break  # 直接退出交易循环
                elif pause_detected:
                    logger.info("⏸️ 买入后检测到暂停信号 - 已完成卖出，现在进入暂停状态")
                    time.sleep(2)
                    self._enter_pause_state(pause_signal_file, token_info, symbol_pair)
                    if not self.running:
                        break
                    logger.info("▶️ 交易已恢复，继续下一轮...")
                # 检查当前是否有新的暂停信号
                elif os.path.exists(pause_signal_file) or self.pause_after_sell:
                    logger.info("⏸️ 检测到暂停信号(卖出后)，等待2秒后进入暂停状态...")
                    time.sleep(2)
                    self._enter_pause_state(pause_signal_file, token_info, symbol_pair)
                    if not self.running:
                        break
                    logger.info("▶️ 交易已恢复，继续下一轮...")

                # 周期间隔
                time.sleep(0.5)

            # ========== 交易循环结束，检查并清空剩余持仓 ==========
            # 🔧 如果有未完成的买入（持仓标志为True），先记录买入
            if has_position and buy_order_id:
                logger.info("📊 检测到未完成周期的买入，记录买单...")
                self._record_cycle_trades_via_api(buy_order_id, None, symbol_pair)

            logger.info("="*50)
            logger.info("🎯 交易目标已达成，开始最终清理...")
            logger.info(f"✅ 总交易量: {total_volume:.2f}U, 完成周期: {cycle_count}")

            # 1. 取消所有挂单
            logger.info("🧹 取消所有挂单...")
            open_orders = self.get_open_orders(symbol_pair)
            if open_orders:
                logger.info(f"发现 {len(open_orders)} 个挂单，正在取消...")
                for order in open_orders:
                    order_id = order.get('orderId')
                    if order_id:
                        self.cancel_order(order_id, symbol_pair)
                        time.sleep(0.2)
                logger.info("✅ 所有挂单已取消")
            else:
                logger.info("✅ 无挂单需要取消")

            # 2. 检查代币余额
            logger.info("🔍 检查剩余持仓...")
            final_token_balance = self.get_alpha_token_balance(symbol)
            final_token_balance = float(final_token_balance) if final_token_balance else 0

            if final_token_balance > 0:
                current_price = self.get_current_price(contract_address)
                if current_price:
                    balance_value = final_token_balance * current_price
                    logger.warning(f"⚠️ 发现剩余持仓: {final_token_balance:.6f} {symbol} (价值约 {balance_value:.2f} USDT)")

                    # 使用动态降价策略清仓
                    logger.info("🧹 开始清空剩余持仓...")
                    clear_success = self._dynamic_sell_with_price_adjustment(
                        token_info, final_token_balance, contract_address, symbol_pair, emergency=False
                    )

                    if clear_success:
                        logger.info("✅ 剩余持仓已清空")
                    else:
                        logger.error("❌ 剩余持仓清空失败，请手动处理")
                else:
                    logger.error("❌ 无法获取当前价格，无法清空剩余持仓")
            else:
                logger.info("✅ 无剩余持仓")

            # 3. 更新最终余额和磨损记录
            logger.info("📊 更新最终余额和磨损记录...")
            try:
                final_usdt = self.get_usdt_balance()
                if final_usdt > 0:
                    logger.info(f"💰 最终USDT余额: {final_usdt:.2f}")

                    # 结束磨损记录
                    self.wear_manager.end_trading_record(
                        username=self.username,
                        final_balance=final_usdt,
                        volume=total_volume,
                        cycles=cycle_count,
                        notes="交易完成"
                    )

                    # 计算并显示盈亏
                    if self.initial_balance > 0:
                        profit = final_usdt - self.initial_balance
                        profit_rate = (profit / self.initial_balance * 100)
                        profit_emoji = "📈" if profit >= 0 else "📉"
                        logger.info(f"{profit_emoji} 总盈亏: {profit:+.2f} USDT ({profit_rate:+.2f}%)")
                        logger.info(f"💎 初始余额: {self.initial_balance:.2f} USDT")
                        logger.info(f"💰 最终余额: {final_usdt:.2f} USDT")

                    logger.info("✅ 磨损记录已更新")
                else:
                    logger.warning("⚠️ 无法获取最终USDT余额")
            except Exception as e:
                logger.error(f"❌ 更新磨损记录失败: {e}")

            logger.info("="*50)
            logger.info("🎉 交易完成！")

            # 📊 完成策略测试记录并打印汇总
            if self.strategy_test_record:
                self.strategy_test_record.complete()
                logger.info(f"📊 策略测试记录已保存到: {self.strategy_test_record.record_file}")

            # 🚨 保存交易记录并上传到服务器
            try:
                logger.info("📊 开始保存交易记录...")
                self.save_and_upload_trading_record(total_volume, cycle_count, target_volume)
                logger.info("✅ 交易记录保存和上传完成")
            except Exception as e:
                logger.error(f"❌ 保存交易记录失败: {e}")
                import traceback
                traceback.print_exc()

            # 🚨 重置运行状态，允许再次启动
            self.running = False
            logger.info("✅ 交易状态已重置，可以再次启动")

            # 🛑 停止WebSocket订单簿
            self.stop_websocket_orderbook()

            # 🚨 更新状态文件为完成状态
            status_file = f"trading_status_{self.username}.json"
            try:
                if os.path.exists(status_file):
                    with open(status_file, 'r', encoding='utf-8') as f:
                        status_data = json.load(f)
                    status_data['running'] = False
                    status_data['completed'] = True
                    status_data['end_time'] = time.strftime("%Y-%m-%d %H:%M:%S")
                    with open(status_file, 'w', encoding='utf-8') as f:
                        json.dump(status_data, f, ensure_ascii=False, indent=2)
                    logger.info("✅ 状态文件已更新为完成状态")
            except Exception as e:
                logger.warning(f"更新状态文件失败: {e}")

            return True

        except Exception as e:
            logger.error(f"交易循环异常: {e}")
            # 异常情况也要重置状态
            self.running = False

            # 🛑 停止WebSocket订单簿
            self.stop_websocket_orderbook()

            # 更新状态文件为失败状态
            status_file = f"trading_status_{self.username}.json"
            try:
                if os.path.exists(status_file):
                    with open(status_file, 'r', encoding='utf-8') as f:
                        status_data = json.load(f)
                    status_data['running'] = False
                    status_data['error'] = str(e)
                    status_data['end_time'] = time.strftime("%Y-%m-%d %H:%M:%S")
                    with open(status_file, 'w', encoding='utf-8') as f:
                        json.dump(status_data, f, ensure_ascii=False, indent=2)
            except:
                pass

            return False

    def _record_2fa_required(self, error_msg: str, biz_no: str = None):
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
                biz_no=biz_no,
                server_ip=None  # 单用户交易时没有服务器IP
            )

            # 立即保存（单用户模式）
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
            # 🚨 错误优先级：手机验证 > 2FA > 余额不足
            if self.has_phone_verification_error:
                logger.info(f"💡 已记录手机验证错误，跳过余额不足记录")
                return
            if self.has_2fa_error:
                logger.info(f"💡 已记录2FA错误，跳过余额不足记录")
                return

            from datetime import datetime
            import os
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
                "error_msg": f"买单连续失败{fail_count}次，可能余额不足或账户异常",
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "server_ip": None
            }

            # 保存JSON格式
            import json
            with open(json_file, 'w', encoding='utf-8') as f:
                json.dump({
                    "record_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "users": [record_data]
                }, f, indent=2, ensure_ascii=False)

            # 保存文本格式
            with open(txt_file, 'w', encoding='utf-8') as f:
                f.write(f"余额不足记录 - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
                f.write("=" * 60 + "\n\n")
                f.write(f"用户名: {self.username}\n")
                f.write(f"错误类型: 余额不足\n")
                f.write(f"连续失败次数: {fail_count}\n")
                f.write(f"错误信息: 买单连续失败{fail_count}次，可能余额不足或账户异常\n")
                f.write(f"记录时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")

            logger.info(f"📝 已记录余额不足到: {txt_file}")

        except Exception as e:
            logger.error(f"记录余额不足失败: {e}")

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
                server_ip=None,
                error_msg=error_msg
            )

            # 立即保存
            filepath = auth_manager.save_phone_verification_record()
            if filepath:
                logger.info(f"📝 已记录手机验证需求到: {filepath}")

                # 清空批次，为下次记录做准备
                auth_manager.clear_batch()

        except Exception as e:
            logger.error(f"记录手机验证需求失败: {e}")

    def save_and_upload_trading_record(self, total_volume: float, cycle_count: int, target_volume: float):
        """保存交易记录并上传到QR服务器

        Args:
            total_volume: 总交易量
            cycle_count: 完成周期数
            target_volume: 目标交易量
        """
        import json
        import requests
        from datetime import datetime
        from pathlib import Path

        try:
            # 获取当前时间
            now = datetime.now()
            time_str = now.strftime('%H-%M-%S')

            # 计算交易日期（交易日定义：从早上8点到次日早上8点）
            # 如果当前时间在0:00-7:59之间，交易日是昨天
            # 如果当前时间在8:00-23:59之间，交易日是今天
            from datetime import timedelta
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
                'trading_mode': 'unified',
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

            # 上传到QR服务器
            try:
                # QR服务运行在本地5001端口
                upload_url = "http://127.0.0.1:5001/api/upload_trading_record"

                logger.info(f"📤 开始上传交易记录到QR服务器...")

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

def main():
    """主函数"""
    if len(sys.argv) < 3:
        print("用法: python trading_agent.py <命令> <用户名> [参数]")
        print("命令:")
        print("  balance <用户名>                  - 查询余额")
        print("  volume <用户名> [日期]            - 查询所有币种每日交易量")
        print("  start <用户名> [配置]             - 开始交易")
        print("  stop <用户名>                     - 停止交易(先清仓)")
        print("  pause <用户名>                    - 暂停交易(完成当前卖出后暂停)")
        print("  resume <用户名>                   - 继续交易")
        print("  emergency <用户名>                - 紧急停止交易")
        print("  status <用户名>                   - 查询交易状态")
        print("  progress <用户名> <交易量>        - 更新交易进度")
        print("  wear <用户名> [日期]              - 查询磨损记录")
        print("  summary [日期]                    - 查询每日汇总")
        print("  clear_token <用户名> <代币符号>   - 清仓指定代币")
        print("  spot_trade <用户名> <交易对> <方向> --usdt <金额> | --quantity <数量> - 现货交易")
        print("  futures_positions <用户名>        - 查询合约持仓")
        print("  futures_trade <用户名> <交易对> <方向> <持仓方向> --usdt <金额> | --quantity <数量> - 合约交易")
        print("  close_futures <用户名> <交易对> [持仓方向] - 一键平仓")
        print("  futures_order_history <用户名> [--days <天数>] - 查询合约订单历史")
        return

    command = sys.argv[1]
    username = sys.argv[2]

    agent = TradingAgent()

    if command == "balance":
        result = agent.query_balance(username)
        print(f"余额查询结果: {result}")

    elif command == "volume":
        date = sys.argv[3] if len(sys.argv) > 3 else None
        result = agent.query_daily_volume(username, date)
        print(f"交易量查询结果: {result}")

    elif command == "start":
        # 🚨 重新配置日志，输出到用户专属的日志文件（按日期）
        from datetime import datetime
        current_date = datetime.now().strftime('%Y-%m-%d')
        user_log_file = f"trading_{username}_{current_date}.log"

        # 🔧 如果今天的日志文件已存在，清空它（避免同一天多次启动叠加）
        try:
            if os.path.exists(user_log_file):
                os.remove(user_log_file)
                logger.info(f"🗑️ 已清空今日旧日志: {user_log_file}")
        except Exception as e:
            logger.warning(f"⚠️ 清空今日旧日志失败: {e}")

        # 移除旧的handlers
        for handler in logger.handlers[:]:
            logger.removeHandler(handler)

        # 添加新的handlers（用户专属日志文件 + 控制台）- 使用'w'模式（覆盖写入）
        file_handler = logging.FileHandler(user_log_file, mode='w', encoding='utf-8')
        file_handler.setFormatter(logging.Formatter('%(asctime)s - %(levelname)s - %(message)s'))
        logger.addHandler(file_handler)

        console_handler = logging.StreamHandler()
        console_handler.setFormatter(logging.Formatter('%(asctime)s - %(levelname)s - %(message)s'))
        logger.addHandler(console_handler)

        logger.info(f"📝 日志已切换到: {user_log_file}")

        config = {}
        if len(sys.argv) > 3:
            try:
                config = json.loads(sys.argv[3])
            except:
                # 如果不是JSON格式，尝试解析为简单参数（Alpha交易格式）
                if len(sys.argv) > 3:
                    config["symbol"] = sys.argv[3]
                if len(sys.argv) > 4:
                    try:
                        config["quantity"] = float(sys.argv[4])
                    except:
                        pass
                if len(sys.argv) > 5:
                    config["slippage_level"] = sys.argv[5]
                if len(sys.argv) > 6:
                    config["pricing_strategy"] = sys.argv[6]
                if len(sys.argv) > 7:
                    try:
                        config["target_volume"] = float(sys.argv[7])
                    except:
                        pass

        result = agent.start_trading(username, config)
        print(f"交易启动结果: {result}")

        # 保持主进程运行，等待交易线程完成
        # 注意：使用nohup后台运行时，主进程需要一直运行
        if result.get('success'):
            logger.info(f"交易进程保持运行，等待交易线程完成...")
            try:
                # 等待交易线程完成
                if hasattr(agent, 'trading_thread') and agent.trading_thread:
                    agent.trading_thread.join()
                    logger.info("交易线程已完成")
            except KeyboardInterrupt:
                logger.info("收到中断信号，正在停止交易...")
                agent.running = False
            except Exception as e:
                logger.error(f"等待交易线程时发生异常: {e}")

    elif command == "stop":
        result = agent.stop_trading(username)
        print(f"交易停止结果: {result}")

    elif command == "pause":
        result = agent.pause_trading(username)
        print(f"暂停结果: {result}")

    elif command == "resume":
        result = agent.resume_trading(username)
        print(f"继续结果: {result}")

    elif command == "emergency":
        result = agent.emergency_stop(username)
        print(f"紧急停止结果: {result}")

    elif command == "status":
        result = agent.get_trading_status(username)
        print(f"交易状态查询结果: {result}")

    elif command == "progress":
        if len(sys.argv) < 4:
            print("错误: progress命令需要交易量参数")
            print("用法: python trading_agent.py progress <用户名> <当前交易量>")
            return

        try:
            current_volume = float(sys.argv[3])
            result = agent.update_trading_progress(username, current_volume)
            print(f"进度更新结果: {result}")
        except ValueError:
            print("错误: 交易量必须是数字")

    elif command == "wear":
        date = sys.argv[3] if len(sys.argv) > 3 else None
        wear_manager = get_wear_manager()
        record = wear_manager.get_user_wear_record(username, date)
        if record:
            print(f"磨损记录查询结果:")
            print(f"  用户: {record.username}")
            print(f"  日期: {record.trading_date}")
            print(f"  初始余额: {record.initial_balance:.2f} USDT")
            print(f"  最终余额: {record.final_balance:.2f} USDT")
            print(f"  磨损: {record.wear_amount:+.2f} USDT ({record.wear_percentage:+.2f}%)")
            print(f"  交易量: {record.total_volume:.2f} USDT")
            print(f"  周期数: {record.trade_cycles}")
            print(f"  状态: {record.status}")
        else:
            print(f"未找到用户 {username} 的磨损记录")

    elif command == "summary":
        date = sys.argv[2] if len(sys.argv) > 2 else None
        wear_manager = get_wear_manager()
        summary = wear_manager.get_daily_summary(date)
        if summary:
            print(f"每日汇总 ({summary['date']}):")
            print(f"  总用户数: {summary['total_users']}")
            print(f"  总初始余额: {summary['total_initial_balance']:.2f} USDT")
            print(f"  总最终余额: {summary['total_final_balance']:.2f} USDT")
            print(f"  总磨损: {summary['total_wear_amount']:+.2f} USDT")
            print(f"  平均磨损率: {summary['average_wear_percentage']:+.2f}%")
            print(f"  总交易量: {summary['total_volume']:.2f} USDT")
            if summary.get('users_detail'):
                print(f"\n用户详情:")
                for user in summary['users_detail']:
                    print(f"    {user['username']}: {user['wear_amount']:+.2f}U ({user['wear_percentage']:+.2f}%) 交易量{user['volume']:.2f}U")
        else:
            print("未找到汇总数据")

    elif command == "clear_token":
        # 清仓指定代币
        if len(sys.argv) < 4:
            print("用法: python trading_agent.py clear_token <用户名> <代币符号>")
            return

        username = sys.argv[2]
        token_symbol = sys.argv[3].upper()

        # 加载用户配置
        config_file = f"new_account_headers_{username}.txt"
        try:
            with open(config_file, 'r', encoding='utf-8') as f:
                config_content = f.read()

            config_data = agent.parse_user_config(config_content)
            if not config_data:
                print(f"❌ 无法解析用户 {username} 的配置")
                return

            # 设置session
            if not agent.setup_session(config_data):
                print(f"❌ 无法设置用户 {username} 的Session")
                return

            # 设置用户名（用于2FA验证）
            agent.username = username

            # 设置running状态为True，允许清仓操作
            agent.running = True

            # 设置交易配置（用于清仓过程中的余额查询）
            agent.trading_config = {
                'symbol': token_symbol,
                'slippage_level': '0.3%'  # 清仓使用0.3%滑点（市价的99.7%）
            }

            # 步骤1: 获取代币信息
            logger.info(f"🔍 {username} 查找代币 {token_symbol}...")
            token_info = agent.find_token_by_symbol(token_symbol)
            if not token_info:
                print(f"❌ {username} 无法获取 {token_symbol} 的代币信息")
                return

            contract_address = token_info.get('contractAddress', '')
            alpha_id = token_info.get('alpha_id', '')
            symbol_pair = f"{alpha_id}USDT"

            # 步骤2: 取消所有挂单（释放锁定的代币）
            logger.info(f"🧹 {username} 检查并取消 {token_symbol} 的所有挂单...")
            try:
                open_orders = agent.get_open_orders(symbol_pair)
                if open_orders and len(open_orders) > 0:
                    print(f"🧹 {username} 发现 {len(open_orders)} 个 {token_symbol} 挂单，正在取消...")
                    for order in open_orders:
                        order_id = order.get('orderId')
                        order_side = order.get('side', 'UNKNOWN')
                        order_qty = order.get('origQty', 0)
                        if order_id:
                            logger.info(f"   取消{order_side}单: {order_qty}个 (ID:{order_id})")
                            agent.cancel_order(order_id, symbol_pair)
                            time.sleep(0.3)

                    # 等待3秒让资金/代币到账
                    print(f"⏳ {username} 等待3秒让资金/代币到账...")
                    time.sleep(3)
                else:
                    logger.info(f"✅ {username} 无 {token_symbol} 挂单")
            except Exception as e:
                logger.warning(f"⚠️ {username} 检查挂单失败: {e}")

            # 步骤3: 查询实际可用余额
            logger.info(f"📊 {username} 查询 {token_symbol} 实际可用余额...")
            token_balance = agent.get_alpha_token_balance(token_symbol)

            if token_balance <= 0.01:
                print(f"💡 {username} 无 {token_symbol} 持仓或余额 ≤ 0.01")
                return

            # 步骤4: 获取当前价格并计算价值
            current_price = agent.get_current_price(contract_address)
            if not current_price:
                print(f"❌ {username} 无法获取 {token_symbol} 的当前价格")
                return

            balance_value = token_balance * current_price
            print(f"📊 {username} - {token_symbol} 持仓: {token_balance:.6f}个 (价值约 ${balance_value:.2f})")

            # 步骤5: 检查持仓价值
            if balance_value < 0.1:
                print(f"💡 {username} 持仓价值 ${balance_value:.2f} < $0.1，忽略清仓")
                return

            # 步骤6: 执行清仓（使用动态降价策略）
            print(f"🧹 {username} 开始清仓 {token_symbol}...")
            success = agent._dynamic_sell_with_price_adjustment(
                token_info, token_balance, contract_address, symbol_pair, emergency=False
            )

            # 步骤7: 清仓后验证最终余额
            if success:
                # 等待2秒让最后的交易完全结算
                time.sleep(2)

                # 查询最终余额
                final_balance = agent.get_alpha_token_balance(token_symbol)
                final_price = agent.get_current_price(contract_address)
                final_value = final_balance * final_price if final_price else 0

                print(f"📊 {username} 清仓后余额: {final_balance:.6f}个 (价值 ${final_value:.2f})")

                # 判断清仓是否真正完成
                if final_balance <= 0.01:
                    print(f"✅ {username} 清仓成功: {token_symbol} (余额 ≤ 0.01)")
                elif final_value < 0.1:
                    print(f"✅ {username} 清仓成功: {token_symbol} (剩余价值 ${final_value:.2f} < $0.1，忽略)")
                else:
                    print(f"⚠️ {username} 清仓部分完成: {token_symbol} (仍有余额 {final_balance:.6f}个，价值 ${final_value:.2f})")
            else:
                print(f"❌ {username} 清仓失败: {token_symbol}")

        except FileNotFoundError:
            print(f"❌ 未找到用户 {username} 的配置文件")
        except Exception as e:
            print(f"❌ 清仓失败: {e}")
            import traceback
            traceback.print_exc()

    elif command == "spot_trade":
        # 现货交易
        if len(sys.argv) < 5:
            print("用法: python trading_agent.py spot_trade <用户名> <交易对> <方向> --usdt <金额> | --quantity <数量>")
            print("示例:")
            print("  买入: python trading_agent.py spot_trade user1 SUIUSDT BUY --usdt 10")
            print("  卖出: python trading_agent.py spot_trade user1 SUIUSDT SELL --quantity 3.8")
            return

        username = sys.argv[2]
        symbol = sys.argv[3].upper()
        side = sys.argv[4].upper()

        # 解析参数：--usdt 或 --quantity
        usdt_amount = None
        quantity = None

        i = 5
        while i < len(sys.argv):
            if sys.argv[i] == "--usdt" and i + 1 < len(sys.argv):
                try:
                    usdt_amount = float(sys.argv[i + 1])
                    i += 2
                except ValueError:
                    print(f"错误: --usdt 参数必须是数字")
                    return
            elif sys.argv[i] == "--quantity" and i + 1 < len(sys.argv):
                try:
                    quantity = float(sys.argv[i + 1])
                    i += 2
                except ValueError:
                    print(f"错误: --quantity 参数必须是数字")
                    return
            else:
                i += 1

        # 执行交易
        result = agent.spot_trade(username, symbol, side, usdt_amount=usdt_amount, quantity=quantity)

        # 输出JSON格式结果
        print(json.dumps(result, ensure_ascii=False))

    elif command == "futures_positions":
        # 查询合约持仓
        if len(sys.argv) < 3:
            print("用法: python trading_agent.py futures_positions <用户名>")
            return

        username = sys.argv[2]
        result = agent.query_futures_positions(username)
        print(json.dumps(result, ensure_ascii=False))

    elif command == "futures_trade":
        # 合约交易（开仓）
        if len(sys.argv) < 6:
            print("用法: python trading_agent.py futures_trade <用户名> <交易对> <方向BUY/SELL> <持仓方向LONG/SHORT/BOTH> --usdt <金额> | --quantity <数量>")
            print("示例:")
            print("  开多: python trading_agent.py futures_trade user1 BTCUSDT BUY BOTH --usdt 10")
            print("  开空: python trading_agent.py futures_trade user1 BTCUSDT SELL BOTH --usdt 10")
            print("  指定数量开多: python trading_agent.py futures_trade user1 SUIUSDT BUY BOTH --quantity 3.8")
            return

        username = sys.argv[2]
        symbol = sys.argv[3].upper()
        side = sys.argv[4].upper()
        position_side = sys.argv[5].upper()

        # 解析参数：--usdt 或 --quantity
        usdt_amount = None
        quantity = None

        i = 6
        while i < len(sys.argv):
            if sys.argv[i] == "--usdt" and i + 1 < len(sys.argv):
                try:
                    usdt_amount = float(sys.argv[i + 1])
                    i += 2
                except ValueError:
                    print(f"错误: --usdt 参数必须是数字")
                    return
            elif sys.argv[i] == "--quantity" and i + 1 < len(sys.argv):
                try:
                    quantity = float(sys.argv[i + 1])
                    i += 2
                except ValueError:
                    print(f"错误: --quantity 参数必须是数字")
                    return
            else:
                i += 1

        # 执行交易
        result = agent.futures_trade(username, symbol, side, position_side,
                                     quantity=quantity, usdt_amount=usdt_amount)
        print(json.dumps(result, ensure_ascii=False))

    elif command == "close_futures":
        # 一键平仓
        if len(sys.argv) < 4:
            print("用法: python trading_agent.py close_futures <用户名> <交易对> [持仓方向]")
            print("示例:")
            print("  平仓: python trading_agent.py close_futures user1 BTCUSDT BOTH")
            print("  平仓(默认BOTH): python trading_agent.py close_futures user1 BTCUSDT")
            return

        username = sys.argv[2]
        symbol = sys.argv[3].upper()
        position_side = sys.argv[4].upper() if len(sys.argv) > 4 else "BOTH"

        result = agent.close_futures_position(username, symbol, position_side)
        print(json.dumps(result, ensure_ascii=False))

    elif command == "futures_order_history":
        # 查询合约订单历史
        if len(sys.argv) < 3:
            print("用法: python trading_agent.py futures_order_history <用户名> [--days <天数>] [--page <页码>] [--rows <每页行数>]")
            print("示例:")
            print("  查询最近7天: python trading_agent.py futures_order_history user1")
            print("  查询最近30天: python trading_agent.py futures_order_history user1 --days 30")
            print("  查询第2页: python trading_agent.py futures_order_history user1 --page 2")
            return

        username = sys.argv[2]

        # 解析可选参数
        days = 7
        page = 1
        rows = 100

        i = 3
        while i < len(sys.argv):
            if sys.argv[i] == '--days' and i + 1 < len(sys.argv):
                days = int(sys.argv[i + 1])
                i += 2
            elif sys.argv[i] == '--page' and i + 1 < len(sys.argv):
                page = int(sys.argv[i + 1])
                i += 2
            elif sys.argv[i] == '--rows' and i + 1 < len(sys.argv):
                rows = int(sys.argv[i + 1])
                i += 2
            else:
                i += 1

        # 计算时间范围
        import time
        end_time = int(time.time() * 1000)
        start_time = end_time - (days * 24 * 60 * 60 * 1000)

        result = agent.query_futures_order_history(username, start_time, end_time, page, rows)
        print(json.dumps(result, ensure_ascii=False))

    elif command == "verify_token":
        # 验证用户Token是否有效
        if len(sys.argv) < 3:
            print("用法: python trading_agent.py verify_token <用户名>")
            return

        username = sys.argv[2]

        # 🚨 先检查是否有交易进程在运行
        # 如果有进程在运行，说明token有效（能正常交易）
        status_file = f"trading_status_{username}.json"
        if os.path.exists(status_file):
            try:
                with open(status_file, 'r', encoding='utf-8') as f:
                    status_data = json.load(f)

                if status_data.get('running'):
                    # 交易进程正在运行，token肯定有效
                    print(f"✅ Token有效 (交易进行中)")
                    print(f"   进度: {status_data.get('progress', 0):.1f}%")
                    print(f"   当前交易量: {status_data.get('current_volume', 0):.2f}/{status_data.get('target_volume', 0):.2f} USDT")
                    return
            except:
                pass

        # 没有运行中的交易，调用API验证token
        agent = TradingAgent()
        config_file = f"new_account_headers_{username}.txt"

        if not os.path.exists(config_file):
            print(f"❌ 错误: 用户配置文件不存在: {config_file}")
            return

        try:
            with open(config_file, 'r', encoding='utf-8') as f:
                config_content = f.read()
        except Exception as e:
            print(f"❌ 错误: 无法读取配置文件: {e}")
            return

        # 解析配置
        config_data = agent.parse_user_config(config_content)
        if not config_data:
            print("❌ 错误: 无法解析请求头")
            return

        # 设置session
        if not agent.setup_session(config_data):
            print("❌ 错误: 无法设置会话认证")
            return

        # 调用API查询用户信息验证token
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

            response = agent.session.get(url, headers=request_headers, timeout=10)

            if response.status_code == 401:
                print(f"❌ Token已过期 (401 Unauthorized)")
                return
            elif response.status_code == 200:
                data = response.json()
                if data.get("code") == "000000" and data.get("success"):
                    user_data = data.get("data", {})
                    print(f"✅ Token有效")
                    print(f"   用户ID: {user_data.get('userId', 'N/A')}")
                    print(f"   邮箱: {user_data.get('email', 'N/A')}")
                    print(f"   手机: {user_data.get('mobileCode', '')} {user_data.get('mobileNo', 'N/A')}")
                    print(f"   等级: {user_data.get('level', 0)}")
                    return
                else:
                    print(f"❌ Token验证失败: {data.get('message', '未知错误')}")
                    return
            else:
                print(f"❌ 请求失败 (状态码: {response.status_code})")
                return

        except requests.Timeout:
            print("❌ 请求超时")
            return
        except Exception as e:
            print(f"❌ 验证异常: {e}")
            return

    elif command == "limit_sell":
        # 限价卖出: python trading_agent.py limit_sell "用户名" SYMBOL QUANTITY PRICE
        if len(sys.argv) < 6:
            print("用法: python trading_agent.py limit_sell <用户名> <币种> <数量> <价格>")
            print("示例: python trading_agent.py limit_sell '用户名' ZENT 100 0.01234")
            return

        symbol = sys.argv[3].upper()
        try:
            quantity = float(sys.argv[4])
            price = float(sys.argv[5])
        except ValueError:
            print("❌ 数量和价格必须是有效数字")
            return

        print(f"💰 开始限价卖出...")
        print(f"用户: {username}")
        print(f"币种: {symbol}")
        print(f"数量: {quantity}")
        print(f"价格: {price}")

        try:
            # 设置用户名（用于2FA验证）
            agent.username = username

            # 加载用户配置
            config_file = f"new_account_headers_{username}.txt"
            try:
                with open(config_file, 'r', encoding='utf-8') as f:
                    config_content = f.read()
            except FileNotFoundError:
                print(f"❌ 未找到用户 {username} 的headers文件")
                return

            # 解析浏览器请求头和cookies
            config_data = agent.parse_user_config(config_content)
            if not config_data:
                print(f"❌ 无法解析请求头")
                return

            # 设置session
            if not agent.setup_session(config_data):
                print(f"❌ Session设置失败")
                return

            # 获取币种信息
            token_info = agent.find_token_by_symbol(symbol)
            if not token_info:
                print(f"❌ 未找到币种 {symbol} 的信息")
                return

            # 检查余额
            current_balance = agent.get_alpha_token_balance(symbol)
            print(f"📊 当前 {symbol} 余额: {current_balance}")

            if current_balance < quantity:
                print(f"❌ 余额不足: 需要 {quantity}，当前只有 {current_balance}")
                return

            # 下限价卖单
            order_id, error_type = agent.place_order(
                token_info=token_info,
                side="SELL",
                price=price,
                quantity=quantity
            )

            # 如果2FA验证成功，重新下单
            if error_type == '2fa_verified':
                print(f"✅ 2FA验证成功，重新下单...")
                order_id, error_type = agent.place_order(
                    token_info=token_info,
                    side="SELL",
                    price=price,
                    quantity=quantity
                )

            if order_id:
                print(f"✅ 限价卖单挂出成功")
                print(f"订单ID: {order_id}")
            else:
                if error_type == '2fa':
                    print(f"❌ 挂单失败: 需要2FA验证")
                elif error_type == '2fa_verified':
                    print(f"❌ 挂单失败: 2FA验证成功但重新下单失败")
                elif error_type == 'balance':
                    print(f"❌ 挂单失败: 余额不足或数量太小")
                else:
                    print(f"❌ 挂单失败: {error_type}")

        except Exception as e:
            print(f"❌ 限价卖出异常: {e}")
            import traceback
            traceback.print_exc()
            return

    elif command == "cancel_orders":
        # 取消订单: python trading_agent.py cancel_orders "用户名" SYMBOL TYPE
        # TYPE: all/buy/sell
        if len(sys.argv) < 5:
            print("用法: python trading_agent.py cancel_orders <用户名> <币种> <类型>")
            print("币种: 币种符号或'all'表示所有币种")
            print("类型: all(所有)/buy(买单)/sell(卖单)")
            print("示例: python trading_agent.py cancel_orders '用户名' ZENT all")
            print("示例: python trading_agent.py cancel_orders '用户名' all sell")
            return

        symbol_filter = sys.argv[3].upper()
        order_type = sys.argv[4].lower()

        if order_type not in ['all', 'buy', 'sell']:
            print("❌ 类型必须是: all, buy 或 sell")
            return

        print(f"🚫 开始取消订单...")
        print(f"用户: {username}")
        print(f"币种: {symbol_filter if symbol_filter != 'ALL' else '所有币种'}")
        print(f"类型: {order_type}")

        try:
            # 加载用户配置
            config_file = f"new_account_headers_{username}.txt"
            try:
                with open(config_file, 'r', encoding='utf-8') as f:
                    config_content = f.read()
            except FileNotFoundError:
                print(f"❌ 未找到用户 {username} 的headers文件")
                return

            # 解析浏览器请求头和cookies
            config_data = agent.parse_user_config(config_content)
            if not config_data:
                print(f"❌ 无法解析请求头")
                return

            # 设置session
            if not agent.setup_session(config_data):
                print(f"❌ Session设置失败")
                return

            cancelled_count = 0

            # 获取所有未成交订单（get_open_orders会返回所有订单然后根据symbol_pair过滤）
            # 但我们需要所有订单，所以直接调用API
            url = "https://www.binance.com/bapi/defi/v1/private/alpha-trade/order/get-open-order"
            response = agent.session.get(url, headers=agent.session.headers, timeout=5)

            if response.status_code != 200:
                print(f"❌ 获取订单失败: HTTP {response.status_code}")
                return

            result = response.json()
            if not result.get('success'):
                print(f"❌ 获取订单失败: {result.get('message', '未知错误')}")
                return

            all_orders = result.get('data', [])

            if not all_orders:
                print(f"✅ 没有未成交订单")
                return

            # 根据币种和类型筛选订单
            orders_to_cancel = []

            # 如果指定了币种，先获取该币种的信息（获取正确的交易对）
            target_symbols = []
            if symbol_filter != 'ALL':
                token_info = agent.find_token_by_symbol(symbol_filter)
                if token_info:
                    alpha_id = token_info.get('alpha_id', '')
                    quote_asset = token_info.get('quoteAsset', token_info.get('quoteToken', 'USDT'))
                    if alpha_id:
                        target_symbols.append(f"{alpha_id}{quote_asset}")
                        print(f"🔍 查找交易对: {target_symbols[0]}")
                else:
                    print(f"❌ 未找到币种 {symbol_filter} 的信息")
                    return

            for order in all_orders:
                # 币种筛选
                if symbol_filter != 'ALL':
                    if order.get('symbol') not in target_symbols:
                        continue

                # 类型筛选
                if order_type == 'all':
                    orders_to_cancel.append(order)
                elif order_type == 'buy' and order.get('side') == 'BUY':
                    orders_to_cancel.append(order)
                elif order_type == 'sell' and order.get('side') == 'SELL':
                    orders_to_cancel.append(order)

            if not orders_to_cancel:
                filter_desc = f"{symbol_filter if symbol_filter != 'ALL' else '所有币种'} {order_type}单"
                print(f"✅ 没有符合条件的订单 ({filter_desc})")
                return

            print(f"找到 {len(orders_to_cancel)} 个待取消订单")

            # 取消订单
            for order in orders_to_cancel:
                try:
                    order_id = order['orderId']
                    symbol = order['symbol']
                    result = agent.cancel_order(order_id, symbol)
                    if result:
                        cancelled_count += 1
                        print(f"  ✅ 已取消 {symbol}: {order.get('side')} {order.get('quantity', order.get('origQty'))} @ {order.get('price')}")
                    else:
                        print(f"  ❌ 取消失败 {symbol} 订单{order_id}")
                except Exception as e:
                    print(f"  ❌ 取消失败 {order.get('symbol')} 订单{order.get('orderId')}: {e}")

            print(f"\n✅ 完成！共取消 {cancelled_count} 个订单")

        except Exception as e:
            print(f"❌ 取消订单异常: {e}")
            import traceback
            traceback.print_exc()
            return

    elif command == "query_alpha_limit_orders":
        # 查询Alpha限价订单: python trading_agent.py query_alpha_limit_orders "用户名" "SYMBOL" start_timestamp end_timestamp
        if len(sys.argv) < 6:
            print("用法: python trading_agent.py query_alpha_limit_orders <用户名> <币种> <开始时间戳> <结束时间戳>")
            return

        symbol = sys.argv[3].upper() if sys.argv[3] else ""
        start_time = int(sys.argv[4])
        end_time = int(sys.argv[5])

        try:
            # 加载用户配置
            config_file = f"new_account_headers_{username}.txt"
            with open(config_file, 'r', encoding='utf-8') as f:
                config_content = f.read()

            config_data = agent.parse_user_config(config_content)
            if not config_data or not agent.setup_session(config_data):
                print(json.dumps({"success": False, "error": "配置加载失败"}))
                return

            # 如果有币种，先查找baseAsset（alpha_id）
            base_asset = None
            if symbol:
                token_info = agent.find_token_by_symbol(symbol)
                if token_info and token_info.get('alpha_id'):
                    base_asset = token_info['alpha_id']
                else:
                    # 如果找不到，可能用户直接输入的就是baseAsset（如ALPHA_411）
                    base_asset = symbol

            # 构建URL (参考API文档)
            base_url = "https://www.binance.com/bapi/defi/v1/private/alpha-trade/order/get-order-history-web"
            params = {
                "page": 1,
                "rows": 100,
                "side": "SELL",
                "orderStatus": "FILLED,PARTIALLY_FILLED,EXPIRED,CANCELED,REJECTED",
                "startTime": start_time,
                "endTime": end_time
            }
            if base_asset:
                params["baseAsset"] = base_asset

            response = agent.session.get(base_url, params=params, timeout=10)
            if response.status_code == 200:
                data = response.json()
                if data.get('success'):
                    orders = data.get('data', [])
                    # 为每个订单添加真实的代币名称(从baseAsset查找)
                    for order in orders:
                        base_asset = order.get('baseAsset', '')
                        if base_asset and base_asset.startswith('ALPHA_'):
                            # 从baseAsset反查代币symbol
                            token_symbol = agent.find_token_by_alpha_id(base_asset)
                            if token_symbol:
                                order['fromToken'] = token_symbol  # 添加fromToken字段,存储真实代币名称
                    print(json.dumps({"success": True, "data": orders}))
                else:
                    print(json.dumps({"success": False, "error": data.get('message', '查询失败')}))
            else:
                print(json.dumps({"success": False, "error": f"HTTP {response.status_code}"}))

        except Exception as e:
            print(json.dumps({"success": False, "error": str(e)}))

    elif command == "query_alpha_instant_orders":
        # 查询Alpha即时订单: python trading_agent.py query_alpha_instant_orders "用户名" "SYMBOL" start_timestamp end_timestamp
        if len(sys.argv) < 6:
            print("用法: python trading_agent.py query_alpha_instant_orders <用户名> <币种> <开始时间戳> <结束时间戳>")
            return

        symbol = sys.argv[3].upper() if sys.argv[3] else ""
        start_time = int(sys.argv[4])
        end_time = int(sys.argv[5])

        try:
            # 加载用户配置
            config_file = f"new_account_headers_{username}.txt"
            with open(config_file, 'r', encoding='utf-8') as f:
                config_content = f.read()

            config_data = agent.parse_user_config(config_content)
            if not config_data or not agent.setup_session(config_data):
                print(json.dumps({"success": False, "error": "配置加载失败"}))
                return

            # 构建请求体 (参考API文档)
            url = "https://www.binance.com/bapi/defi/v1/private/wallet-direct/swap/cex/batch/order/history"
            payload = {
                "page": 1,
                "pageSize": 100,
                "startTime": start_time,
                "endTime": end_time,
                "status": ["success", "failure"],
                "direction": "sell"
            }

            # 如果有币种，需要找到对应的合约地址
            if symbol:
                # 先查找代币信息获取合约地址
                token_info = agent.find_token_by_symbol(symbol)
                if token_info and token_info.get('contractAddress'):
                    payload["tokenContractAddress"] = token_info['contractAddress']

            response = agent.session.post(url, json=payload, timeout=10)
            if response.status_code == 200:
                data = response.json()
                if data.get('success'):
                    print(json.dumps({"success": True, "data": data.get('data', [])}))
                else:
                    print(json.dumps({"success": False, "error": data.get('message', '查询失败')}))
            else:
                print(json.dumps({"success": False, "error": f"HTTP {response.status_code}"}))

        except Exception as e:
            print(json.dumps({"success": False, "error": str(e)}))

    elif command == "query_spot_orders":
        # 查询现货订单: python trading_agent.py query_spot_orders "用户名" "SYMBOL" start_timestamp end_timestamp
        if len(sys.argv) < 6:
            print("用法: python trading_agent.py query_spot_orders <用户名> <币种> <开始时间戳> <结束时间戳>")
            return

        symbol = sys.argv[3].upper() if sys.argv[3] else ""
        start_time = int(sys.argv[4])
        end_time = int(sys.argv[5])

        try:
            # 加载用户配置
            config_file = f"new_account_headers_{username}.txt"
            with open(config_file, 'r', encoding='utf-8') as f:
                config_content = f.read()

            config_data = agent.parse_user_config(config_content)
            if not config_data or not agent.setup_session(config_data):
                print(json.dumps({"success": False, "error": "配置加载失败"}))
                return

            # 构建请求体 (参考API文档)
            url = "https://www.binance.com/bapi/capital/v1/private/streamer/trade/get-user-trades"
            payload = {
                "accountType": "MAIN",
                "startTime": start_time,
                "endTime": end_time,
                "page": 1,
                "rows": 200
            }

            response = agent.session.post(url, json=payload, timeout=10)
            if response.status_code == 200:
                data = response.json()
                if data.get('success'):
                    trades = data.get('data', [])
                    # 如果指定了币种，进行筛选
                    if symbol:
                        trades = [t for t in trades if symbol in t.get('symbol', '').upper()]
                    print(json.dumps({"success": True, "data": trades}))
                else:
                    print(json.dumps({"success": False, "error": data.get('message', '查询失败')}))
            else:
                print(json.dumps({"success": False, "error": f"HTTP {response.status_code}"}))

        except Exception as e:
            print(json.dumps({"success": False, "error": str(e)}))

    elif command == "query_token_balance":
        # 查询代币余额: python trading_agent.py query_token_balance "用户名" "SYMBOL"
        if len(sys.argv) < 4:
            print("用法: python trading_agent.py query_token_balance <用户名> <币种>")
            return

        symbol = sys.argv[3].upper()

        try:
            # 加载用户配置
            config_file = f"new_account_headers_{username}.txt"
            with open(config_file, 'r', encoding='utf-8') as f:
                config_content = f.read()

            config_data = agent.parse_user_config(config_content)
            if not config_data or not agent.setup_session(config_data):
                print(json.dumps({"success": False, "error": "配置加载失败"}))
                return

            # 查找代币信息
            token_info = agent.find_token_by_symbol(symbol)
            if not token_info:
                print(json.dumps({"success": False, "error": f"未找到代币 {symbol}"}))
                return

            # 获取余额
            balance = agent.get_alpha_token_balance(symbol)

            # 获取当前价格
            price = agent.get_token_price(symbol)

            # 计算价值
            value_usd = balance * price if price else 0

            result = {
                "success": True,
                "data": {
                    "symbol": symbol,
                    "balance": balance,
                    "price": price,
                    "value_usd": value_usd
                }
            }
            print(json.dumps(result))

        except Exception as e:
            print(json.dumps({"success": False, "error": str(e)}))

    else:
        print(f"未知命令: {command}")
        print("支持的命令: balance, volume, start, stop, emergency, status, progress, wear, summary, verify_token, limit_sell, cancel_orders, query_alpha_limit_orders, query_alpha_instant_orders, query_spot_orders, query_token_balance")

if __name__ == "__main__":
    main()