# -*- coding: utf-8 -*-
"""
二维码刷新守护进程
独立运行，复用主脚本的 WebTradingAgent 类
"""
import sys
import os
import json
import time
import logging
from datetime import datetime

# 导入主脚本的 WebTradingAgent 类
sys.path.insert(0, '/root')
from web_trading_agent import WebTradingAgent

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('qr_refresh_daemon.log', mode='a', encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


def write_status(username, status_data):
    """写入状态文件"""
    status_file = f"/root/phone_verify_status_{username}.json"
    with open(status_file, 'w', encoding='utf-8') as f:
        json.dump(status_data, f, ensure_ascii=False, indent=2)
    logger.info(f"状态已更新: {status_data}")


def main():
    if len(sys.argv) < 4:
        print("用法: python3 qr_refresh_daemon.py <用户名> <代币符号> <金额>")
        sys.exit(1)

    username = sys.argv[1]
    symbol = sys.argv[2].upper()
    amount = float(sys.argv[3])

    logger.info(f"🚀 守护进程启动: {username}, {symbol}, {amount} USDT")

    # 状态文件初始化
    write_status(username, {
        'status': 'processing',
        'message': '正在执行买入操作...',
        'timestamp': datetime.now().isoformat()
    })

    # 创建 agent 实例
    agent = WebTradingAgent()
    agent.username = username

    try:
        # 1. 初始化浏览器
        logger.info("初始化浏览器...")
        if not agent._init_browser(username):
            write_status(username, {
                'status': 'error',
                'error': '浏览器初始化失败'
            })
            return

        # 2. 加载用户配置
        logger.info("加载用户配置...")
        if not agent._load_user_config(username):
            write_status(username, {
                'status': 'error',
                'error': '加载用户配置失败'
            })
            agent._close_browser()
            return

        # 3. 查询代币信息
        logger.info(f"查询代币 {symbol} 信息...")
        token_info = agent._query_token_info(symbol)
        if not token_info:
            write_status(username, {
                'status': 'error',
                'error': f'未找到代币 {symbol}'
            })
            agent._close_browser()
            return

        chain = token_info.get('chainName', 'bsc')
        contract_address = token_info.get('contractAddress')
        logger.info(f"找到代币: chain={chain}, contract={contract_address}")

        # 4. 导航到代币页面
        logger.info("导航到代币交易页面...")
        if not agent._navigate_to_token_page(chain, contract_address):
            write_status(username, {
                'status': 'error',
                'error': '导航到代币页面失败'
            })
            agent._close_browser()
            return

        # 5. 获取市价
        logger.info("获取市价...")
        market_price = agent._get_market_price(contract_address)
        if not market_price:
            write_status(username, {
                'status': 'error',
                'error': '获取市价失败'
            })
            agent._close_browser()
            return

        logger.info(f"当前市价: {market_price}")

        # 6. 计算买入参数
        buy_price = market_price
        quantity = amount / market_price
        logger.info(f"下买单: price={buy_price}, quantity={quantity}")

        # 7. 执行买入（使用 agent 的方法，包含所有验证逻辑）
        # 🚨 添加 2fa_verified 重试逻辑：2FA验证成功后需要重新提交订单
        max_2fa_retry = 3
        retry_count = 0
        buy_result = None

        while retry_count < max_2fa_retry:
            logger.info(f"执行买入操作... (尝试 {retry_count + 1}/{max_2fa_retry})")
            buy_result = agent._place_web_order(
                'BUY', buy_price, quantity, chain, contract_address,
                False, None
            )

            logger.info(f"买入操作执行完毕，结果: {buy_result}")

            # 🚨 处理 2fa_verified：2FA验证成功但订单未提交，需要重新下单
            if buy_result == '2fa_verified':
                retry_count += 1
                logger.info(f"🔄 2FA验证成功，但订单未提交，等待2秒后重试...")
                agent.page.wait_for_timeout(2000)
                continue
            # 🚨 处理 2fa_failed + 需要手机验证：重新点击买入按钮触发弹窗
            elif buy_result == '2fa_failed' and getattr(agent, 'has_phone_verification_error', False):
                logger.warning(f"⚠️ 检测到需要手机验证，尝试重新点击买入按钮触发弹窗...")

                # 等待页面稳定
                agent.page.wait_for_timeout(1000)

                # 重新点击买入按钮
                buy_button_selectors = [
                    'button.bn-button__buy',
                    'button.bn-button.bn-button__buy',
                    'button:has-text("买入")',
                    'button:has-text("Buy")',
                    'button:has-text("BUY")',
                    'button[class*="trd-orderForm"]',
                ]

                buy_clicked = False
                for selector in buy_button_selectors:
                    try:
                        btn = agent.page.locator(selector)
                        if btn.count() > 0:
                            is_disabled = btn.first.get_attribute('aria-disabled')
                            if is_disabled != 'true':
                                btn.first.click()
                                logger.info(f"✅ 已重新点击买入按钮: {selector}")
                                buy_clicked = True
                                agent.page.wait_for_timeout(1000)
                                break
                    except:
                        continue

                if buy_clicked:
                    # 点击确认按钮
                    confirm_selectors = [
                        'button:has-text("确认")',
                        'button:has-text("Confirm")',
                        'button.bn-button__confirm',
                    ]
                    for selector in confirm_selectors:
                        try:
                            btn = agent.page.locator(selector)
                            if btn.count() > 0 and btn.first.is_visible(timeout=3000):
                                btn.first.click()
                                logger.info(f"✅ 已重新点击确认按钮: {selector}")
                                agent.page.wait_for_timeout(2000)
                                break
                        except:
                            continue

                    # 🚨 检查是否有新的2FA验证请求，如果有则处理
                    if hasattr(agent, 'last_biz_no') and agent.last_biz_no:
                        new_biz_no = agent.last_biz_no
                        logger.info(f"🔍 检测到新的2FA验证请求 (bizNo: {new_biz_no})，尝试处理...")

                        # 处理新的2FA验证
                        if agent.auto_verify_2fa_api(new_biz_no):
                            logger.info(f"✅ 新的2FA验证成功")
                            agent.page.wait_for_timeout(2000)
                        else:
                            logger.warning(f"⚠️ 新的2FA验证后仍需要额外验证步骤")
                            # 此时应该会弹出手机验证弹窗
                            agent.page.wait_for_timeout(2000)

                # 不重试，退出循环，让后续代码检测弹窗
                break
            else:
                # 其他结果（True/False等）直接退出循环
                break

        if retry_count >= max_2fa_retry:
            logger.warning(f"⚠️ 达到最大2FA重试次数 ({max_2fa_retry})，订单可能未成功提交")

        # 8. 等待并检测手机验证弹窗（不管买入是否成功都检测）
        logger.info("等待3秒检测手机验证弹窗...")
        agent.page.wait_for_timeout(3000)

        # 🚨 检查MFA容器，但要区分2FA弹窗和手机验证弹窗
        logger.info("🔍 检查MFA容器状态...")
        try:
            mfa_host = agent.page.locator('div#mfa-shadow-host')
            if mfa_host.count() > 0:
                is_visible = mfa_host.first.is_visible()
                logger.info(f"检测到MFA容器，可见性: {is_visible}")

                # 🚨 先检查是否有手机验证/安全验证选项，如果有则不要关闭！
                phone_verify_indicators = [
                    'text=安全验证',
                    'text=Security Verification',
                    'text=手机验证',
                    'text=Phone Verification',
                    'div.mfa-option-box',
                ]

                has_phone_verify = False
                for selector in phone_verify_indicators:
                    try:
                        elem = agent.page.locator(selector)
                        if elem.count() > 0 and elem.first.is_visible(timeout=1000):
                            has_phone_verify = True
                            logger.info(f"✅ 检测到手机验证弹窗! (选择器: {selector})")
                            break
                    except:
                        continue

                if has_phone_verify:
                    logger.info("🎯 发现手机验证弹窗，不关闭容器，直接进入验证流程...")
                else:
                    # 没有手机验证选项，可以安全关闭
                    logger.warning("⚠️ 未检测到手机验证选项，尝试关闭残留弹窗...")

                    close_selectors = [
                        'svg.bn-mfa-navigator-close',
                        'button[aria-label="Close"]',
                        'div.bn-modal-close',
                        'svg[class*="close"]',
                    ]

                    closed = False
                    for selector in close_selectors:
                        try:
                            close_btn = agent.page.locator(selector)
                            if close_btn.count() > 0:
                                close_btn.first.click(timeout=2000)
                                logger.info(f"✅ 已点击关闭按钮: {selector}")
                                agent.page.wait_for_timeout(1000)
                                closed = True
                                break
                        except Exception as e:
                            logger.debug(f"尝试关闭按钮 {selector} 失败: {e}")
                            continue

                    if closed:
                        agent.page.wait_for_timeout(2000)
                        mfa_host_after = agent.page.locator('div#mfa-shadow-host')
                        if mfa_host_after.count() > 0:
                            logger.warning("⚠️ MFA容器仍然存在")
                        else:
                            logger.info("✅ MFA容器已完全删除")
                    else:
                        logger.warning("⚠️ 未找到关闭按钮")
            else:
                logger.info("✅ 没有检测到MFA容器")
        except Exception as e:
            logger.warning(f"检查MFA容器时出错: {e}")

        # 🔍 检查当前页面URL
        current_url = agent.page.url
        logger.info(f"📍 当前页面URL: {current_url}")

        # 检查是否被重定向到登录页
        if '/login' in current_url or '/register' in current_url:
            logger.warning(f"⚠️ 页面已被重定向到登录页！可能是Session失效或被风控")
            write_status(username, {
                'status': 'error',
                'error': '买入成功，但页面被重定向到登录页，可能是Session失效',
                'url': current_url
            })
            agent._close_browser()
            return

        # 先截图看看当前页面状态
        import time
        debug_screenshot = f"/root/phone_verify_check_{username}_{int(time.time())}.png"
        agent.page.screenshot(path=debug_screenshot)
        logger.info(f"📸 页面状态截图: {debug_screenshot}")

        # 检测安全验证弹窗
        logger.info("检测安全验证弹窗...")
        security_dialog_selectors = [
            'text=安全验证',
            'text=Security Verification',
            'div:has-text("安全验证")',
        ]

        dialog_found = False
        for selector in security_dialog_selectors:
            try:
                elem = agent.page.locator(selector)
                if elem.count() > 0:
                    dialog_found = True
                    logger.info("✅ 检测到安全验证弹窗")
                    break
            except:
                continue

        if not dialog_found:
            write_status(username, {
                'status': 'success',
                'has_verification': False,
                'message': '买入成功，未触发手机验证'
            })
            agent._close_browser()
            return

        # 9. 点击手机验证选项
        logger.info("点击手机验证选项...")
        phone_verify_selectors = [
            'div.mfa-option-box:has-text("手机验证")',
            'div.mfa-option-box:has-text("Phone Verification")',
            'div:has-text("手机验证"):has(svg)',
            'div[class*="option"]:has-text("手机验证")',
        ]

        phone_clicked = False
        for selector in phone_verify_selectors:
            try:
                phone_btn = agent.page.locator(selector)
                if phone_btn.count() > 0:
                    phone_btn.first.click()
                    phone_clicked = True
                    logger.info(f"✅ 已点击手机验证按钮")
                    agent.page.wait_for_timeout(3000)
                    break
            except Exception as e:
                logger.warning(f"选择器 {selector} 失败: {e}")
                continue

        if not phone_clicked:
            write_status(username, {
                'status': 'error',
                'error': '未找到手机验证按钮'
            })
            agent._close_browser()
            return

        # 10. 截图二维码
        logger.info("截图二维码...")
        screenshot_path = f"/root/phone_verify_qr_{username}.png"

        dialog = agent.page.locator('div[role="dialog"], div.modal, div.popup').first
        if dialog.count() > 0 and dialog.is_visible():
            dialog.screenshot(path=screenshot_path)
        else:
            agent.page.screenshot(path=screenshot_path)

        logger.info(f"✅ 二维码已保存: {screenshot_path}")

        # 11. 更新状态：验证已触发
        write_status(username, {
            'status': 'success',
            'has_verification': True,
            'screenshot_path': screenshot_path,
            'message': '检测到手机验证，二维码已保存',
            'timestamp': datetime.now().isoformat()
        })

        # 12. 开始定时刷新二维码（60秒过期，等62秒后刷新，持续5分钟）
        logger.info("🔄 开始定时刷新二维码（每 62 秒，持续 5 分钟）")
        refresh_count = 0
        max_refreshes = int(300 / 62)  # 约 4 次

        while refresh_count < max_refreshes:
            time.sleep(62)
            refresh_count += 1

            try:
                # 查找刷新按钮（二维码过期后出现）
                # 选择器：包含"刷新二维码"文本的元素或其父元素
                refresh_selectors = [
                    'text=刷新二维码',
                    'div:has-text("刷新二维码")',
                    'div.t-subtitle2:has-text("刷新二维码")',
                ]

                refresh_clicked = False
                for selector in refresh_selectors:
                    try:
                        refresh_elem = agent.page.locator(selector)
                        if refresh_elem.count() > 0:
                            # 点击包含刷新文本的父容器（整个刷新区域可点击）
                            parent = agent.page.locator('div.flex.flex-col:has-text("刷新二维码")')
                            if parent.count() > 0:
                                parent.first.click()
                            else:
                                refresh_elem.first.click()

                            refresh_clicked = True
                            logger.info(f"🔄 第 {refresh_count} 次刷新：已点击刷新按钮")
                            agent.page.wait_for_timeout(3000)  # 等待新二维码加载
                            break
                    except:
                        continue

                if not refresh_clicked:
                    logger.warning(f"⚠️ 第 {refresh_count} 次刷新：未找到刷新按钮，可能弹窗已关闭")
                    break

                # 重新截图
                if dialog.count() > 0 and dialog.is_visible():
                    dialog.screenshot(path=screenshot_path)
                else:
                    agent.page.screenshot(path=screenshot_path)

                logger.info(f"📸 第 {refresh_count} 次刷新：已更新截图")

                # 更新状态文件的时间戳
                write_status(username, {
                    'status': 'success',
                    'has_verification': True,
                    'screenshot_path': screenshot_path,
                    'message': f'二维码已刷新 ({refresh_count} 次)',
                    'timestamp': datetime.now().isoformat(),
                    'refresh_count': refresh_count
                })
            except Exception as e:
                logger.error(f"❌ 第 {refresh_count} 次刷新失败: {e}")
                break

        # 13. 5 分钟后
        logger.info("⏰ 5 分钟已到，关闭浏览器")
        write_status(username, {
            'status': 'expired',
            'message': '二维码已过期（5分钟）',
            'timestamp': datetime.now().isoformat()
        })

    except Exception as e:
        logger.error(f"守护进程执行失败: {e}")
        import traceback
        logger.error(traceback.format_exc())
        write_status(username, {
            'status': 'error',
            'error': str(e)
        })

    finally:
        try:
            agent._close_browser()
            logger.info("浏览器已关闭")
        except:
            pass
        logger.info("✅ 守护进程结束")


if __name__ == "__main__":
    main()
