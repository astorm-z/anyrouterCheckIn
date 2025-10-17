#!/usr/bin/env python3
"""
AnyRouter.top 自动签到脚本 (requests 版本)
"""

import asyncio
import re
import json
import os
import sys
import random
import argparse
from datetime import datetime

import requests
from dotenv import load_dotenv
from loguru import logger

from notify import notify

load_dotenv()

BALANCE_HASH_FILE = 'balance_hash.txt'

# 全局变量用于存储是否跳过延迟
SKIP_DELAY = False


def load_accounts():
    """从环境变量加载多账号配置"""
    accounts_str = os.getenv('ACCOUNTS')
    if not accounts_str:
        logger.error('ERROR: ACCOUNTS environment variable not found')
        return None

    try:
        accounts_data = json.loads(accounts_str)

        # 检查是否为数组格式
        if not isinstance(accounts_data, list):
            logger.error('ERROR: Account configuration must use array format [{}]')
            return None

        # 验证账号数据格式
        for i, account in enumerate(accounts_data):
            if not isinstance(account, dict):
                logger.error(f'ERROR: Account {i + 1} configuration format is incorrect')
                return None
            if 'cookies' not in account or 'api_user' not in account:
                logger.error(f'ERROR: Account {i + 1} missing required fields (cookies, api_user)')
                return None
            # 如果有 name 字段，确保它不是空字符串
            if 'name' in account and not account['name']:
                logger.error(f'ERROR: Account {i + 1} name field cannot be empty')
                return None

        return accounts_data
    except Exception as e:
        logger.error(f'ERROR: Account configuration format is incorrect: {e}')
        return None

def get_account_display_name(account_info, account_index):
    """获取账号显示名称"""
    return account_info.get('name', f'Account {account_index + 1}')


def parse_cookies(cookies_data):
    """解析 cookies 数据"""
    if isinstance(cookies_data, dict):
        return cookies_data

    if isinstance(cookies_data, str):
        cookies_dict = {}
        for cookie in cookies_data.split(';'):
            if '=' in cookie:
                key, value = cookie.strip().split('=', 1)
                cookies_dict[key] = value
        return cookies_dict
    return {}

def get_user_info_4_get_arg1(session, headers):
    """获取用户信息"""
    try:
        response = session.get('https://anyrouter.top/api/user/self', headers=headers, timeout=30)

        logger.debug(f"User info response status: {response.status_code}")

        if response.status_code == 200:
            args1 = re.findall("var arg1='(.*?)';",response.text)[0]
            return args1
        logger.error(f'Failed to get user info: HTTP {response.status_code}')
        return ''
    except Exception as e:
        logger.error(f'Failed to get user info: {str(e)[:50]}...')
        return ''

def get_user_info(session, headers):
    """获取用户信息"""
    try:
        response = session.get('https://anyrouter.top/api/user/self', headers=headers, timeout=30)

        logger.debug(f"User info response status: {response.status_code}")
        logger.debug(f"User info response headers: {dict(response.headers)}")
        logger.debug(f"User info response text (first 500 chars): {response.text[:100]}")

        if response.status_code == 200:
            try:
                data = response.json()
                if data.get('success'):
                    user_data = data.get('data', {})
                    quota = round(user_data.get('quota', 0) / 500000, 2)
                    used_quota = round(user_data.get('used_quota', 0) / 500000, 2)
                    return {
                        'success': True,
                        'quota': quota,
                        'used_quota': used_quota,
                        'display': f'💰 Current balance: ${quota}, Used: ${used_quota}'
                    }
                else:
                    return {'success': False, 'error': f'API returned success=false: {data}'}
            except json.JSONDecodeError as e:
                return {'success': False, 'error': f'Invalid JSON response: {response.text[:100]}'}
        return {'success': False, 'error': f'Failed to get user info: HTTP {response.status_code}'}
    except Exception as e:
        return {'success': False, 'error': f'Failed to get user info: {str(e)[:50]}...'}


async def check_in_account(account_info, account_index, is_retry=False):
    """为单个账号执行签到操作 (requests 版本)"""
    account_name = get_account_display_name(account_info, account_index)

    # 在签到前随机暂停 10-30 分钟（除非使用 -i 参数跳过）
    if not is_retry and not SKIP_DELAY:
        sleep_seconds = random.randint(600, 1800)  # 600秒=10分钟, 1800秒=30分钟
        sleep_minutes = sleep_seconds / 60
        logger.info(f'[DELAY] {account_name}: 随机延迟 {sleep_minutes:.1f} 分钟后开始签到...')
        await asyncio.sleep(sleep_seconds)
    elif not is_retry and SKIP_DELAY:
        logger.info(f'[INFO] {account_name}: 跳过延迟，立即开始签到')

    logger.info(f'\n[PROCESSING] Starting to process {account_name}')

    # 解析账号配置
    cookies_data = account_info.get('cookies', {})
    api_user = account_info.get('api_user', '')

    if not api_user:
        logger.error(f'[FAILED] {account_name}: API user identifier not found')
        return False, None

    # 解析用户 cookies
    user_cookies = parse_cookies(cookies_data)
    if not user_cookies:
        logger.error(f'[FAILED] {account_name}: Invalid configuration format')
        return False, None

    # 创建 requests session
    session = requests.Session()

    # 配置代理（如果有）
    proxy_url = os.getenv("HTTP_PROXY")
    if proxy_url:
        session.proxies = {
            "http": proxy_url,
            "https": proxy_url
        }

    # 设置浏览器 User-Agent
    session.headers.update({
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        'Accept-Language': 'en-US,en;q=0.9',
        'Accept-Encoding': 'gzip, deflate, br',
        'Connection': 'keep-alive',
        'Upgrade-Insecure-Requests': '1',
        'Sec-Fetch-Dest': 'document',
        'Sec-Fetch-Mode': 'navigate',
        'Sec-Fetch-Site': 'none',
        'Sec-Fetch-User': '?1',
        'Cache-Control': 'max-age=0',
    })

    try:
        # 步骤1：访问登录页
        logger.info(f'[PROCESSING] {account_name}: Accessing console page...')
        login_response = session.get('https://anyrouter.top/console', timeout=30)
        logger.info(f'[INFO] {account_name}: console page accessed, status: {login_response.status_code}')

        # 调试：查看获取到的 cookies
        waf_cookies = {k: v for k, v in session.cookies.items() if k in ['acw_tc', 'cdn_sec_tc', 'acw_sc__v2']}
        logger.info(f'[DEBUG] WAF cookies obtained: {list(waf_cookies.keys())}')
        logger.debug(f'[DEBUG] All cookies after console: {dict(session.cookies)}')

        # 步骤2：更新用户 cookies
        session.cookies.update(user_cookies)
        logger.info(f'[INFO] {account_name}: User cookies updated')

        # 步骤3：构造完整请求头
        headers = {
            'Accept': 'application/json, text/plain, */*',
            'Referer': 'https://anyrouter.top/console',
            'Origin': 'https://anyrouter.top',
            'New-Api-User': api_user,
        }

        # 步骤4-1：获取args1
        arg1 = get_user_info_4_get_arg1(session, headers)
        logger.info(f'[INFO] {account_name}: arg1: {arg1}')

        # 步骤4-2：获取args2
        _0x23a392 = unsbox(arg1)
        _0x5e8b26 = '3000176000856006061501533003690027800375'
        arg2 = hexXor(_0x23a392, _0x5e8b26)
        logger.info(f'[INFO] {account_name}: arg2: {arg2}')
        session.cookies.update({'acw_sc__v2': arg2})

        logger.debug(f'[DEBUG] Final cookies: {dict(session.cookies)}')
        logger.debug(f'[DEBUG] Final api_user: {api_user}')

        # 步骤4-3：获取用户信息
        user_info = get_user_info(session, headers)
        if user_info and user_info.get('success'):
            logger.info(user_info['display'])
        elif user_info:
            logger.warning(user_info.get('error', 'Unknown error'))
            return False, None

        # 步骤5：执行签到
        logger.info(f'[NETWORK] {account_name}: Executing check-in')

        # 更新签到请求头
        checkin_headers = headers.copy()
        checkin_headers.update({
            'Content-Type': 'application/json',
            'X-Requested-With': 'XMLHttpRequest'
        })

        response = session.post('https://anyrouter.top/api/user/sign_in',
                               headers=checkin_headers,
                               timeout=30)

        logger.info(f'[RESPONSE] {account_name}: Response status code {response.status_code}')
        logger.debug(f"Sign-in response headers: {dict(response.headers)}")
        logger.debug(f"Sign-in response text: {response.text}")

        # 步骤6：处理响应
        if response.status_code == 200:
            try:
                result = response.json()
                logger.info(f"Sign-in JSON response: {result}")

                # 检查基本成功标识：ret=1 或 code=0 或 success=true
                basic_success = result.get('ret') == 1 or result.get('code') == 0 or result.get('success')

                if basic_success:
                    # 首次签到时需要检查message字段是否包含"签到成功"
                    if not is_retry:
                        message = result.get('msg', result.get('message', ''))
                        if '签到成功' not in message:
                            logger.error(f'[FAILED] {account_name}: Check-in failed - Message does not contain "签到成功": {message}')
                            return False, user_info

                    logger.success(f'[SUCCESS] {account_name}: Check-in successful!')
                    return True, user_info
                else:
                    error_msg = result.get('msg', result.get('message', 'Unknown error'))
                    logger.error(f'[FAILED] {account_name}: Check-in failed - {error_msg}')
                    return False, user_info
            except json.JSONDecodeError:
                # 如果不是 JSON 响应，检查是否包含成功标识
                logger.warning(f"Non-JSON response received: {response.text[:200]}")
                if 'success' in response.text.lower():
                    logger.success(f'[SUCCESS] {account_name}: Check-in successful!')
                    return True, user_info
                else:
                    logger.error(f'[FAILED] {account_name}: Check-in failed - Invalid response format')
                    return False, user_info
        else:
            logger.error(f'[FAILED] {account_name}: Check-in failed - HTTP {response.status_code}')
            return False, user_info

    except Exception as e:
        logger.error(f'[FAILED] {account_name}: Error occurred during check-in process - {str(e)[:50]}...')
        return False, None


async def main():
    """主函数"""
    logger.info('[SYSTEM] AnyRouter.top multi-account auto check-in script started (using requests)')
    logger.info(f'[TIME] Execution time: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}')

    # 加载账号配置
    accounts = load_accounts()
    if not accounts:
        logger.error('[FAILED] Unable to load account configuration, program exits')
        sys.exit(1)

    logger.info(f'[INFO] Found {len(accounts)} account configurations')

    # 为每个账号执行签到
    success_count = 0
    total_count = len(accounts)
    notification_content = []
    current_balances = {}
    failed_accounts = []  # 记录失败的账号

    for i, account in enumerate(accounts):
        account_key = f'account_{i + 1}'
        try:
            success, user_info = await check_in_account(account, i)
            if success:
                success_count += 1
            else:
                # 记录失败的账号信息
                failed_accounts.append({'index': i, 'account': account})

            account_name = get_account_display_name(account, i)
            # 如果签到失败
            if not success:
                logger.info(f'[NOTIFY] {account_name} failed, will send notification')

            # 收集余额数据
            if user_info and user_info.get('success'):
                current_quota = user_info['quota']
                current_used = user_info['used_quota']
                current_balances[account_key] = {'quota': current_quota, 'used': current_used}

            # 收集内容
            status = '[SUCCESS]' if success else '[FAIL]'
            account_result = f'{status} {account_name}'
            if user_info and user_info.get('success'):
                account_result += f'\n{user_info["display"]}'
            elif user_info:
                account_result += f'\n{user_info.get("error", "Unknown error")}'
            notification_content.append(account_result)

            # 账号间延迟
            if i < len(accounts) - 1:
                await asyncio.sleep(2)

        except Exception as e:
            account_name = get_account_display_name(account, i)
            logger.error(f'[FAILED] {account_name} processing exception: {e}')
            notification_content.append(f'[FAIL] {account_name} exception: {str(e)[:50]}...')
            # 记录异常的账号也加入失败列表
            failed_accounts.append({'index': i, 'account': account})

    # 检查是否有失败的账号，如果有则等待5分钟后重试
    if failed_accounts:
        logger.warning(f'[RETRY] Found {len(failed_accounts)} failed accounts, will retry after 5 minutes...')
        await asyncio.sleep(300)  # 等待5分钟（300秒）

        logger.info('[RETRY] Starting to retry failed accounts...')
        retry_failed = []  # 记录重试后仍然失败的账号

        for failed_item in failed_accounts:
            i = failed_item['index']
            account = failed_item['account']
            account_key = f'account_{i + 1}'
            account_name = get_account_display_name(account, i)

            try:
                logger.info(f'[RETRY] Retrying {account_name}...')
                success, user_info = await check_in_account(account, i, is_retry=True)

                if success:
                    success_count += 1
                    logger.success(f'[RETRY SUCCESS] {account_name} retry successful!')

                    # 更新通知内容中的状态
                    for idx, content in enumerate(notification_content):
                        if account_name in content and '[FAIL]' in content:
                            # 更新状态为成功
                            account_result = f'[SUCCESS] (Retry) {account_name}'
                            if user_info and user_info.get('success'):
                                account_result += f'\n{user_info["display"]}'
                            notification_content[idx] = account_result
                            break

                    # 更新余额数据
                    if user_info and user_info.get('success'):
                        current_quota = user_info['quota']
                        current_used = user_info['used_quota']
                        current_balances[account_key] = {'quota': current_quota, 'used': current_used}
                else:
                    retry_failed.append(account_name)
                    logger.error(f'[RETRY FAILED] {account_name} retry still failed')

                # 重试账号间延迟
                await asyncio.sleep(2)

            except Exception as e:
                retry_failed.append(account_name)
                logger.error(f'[RETRY FAILED] {account_name} retry exception: {e}')

        if retry_failed:
            logger.warning(f'[RETRY] {len(retry_failed)} accounts still failed after retry: {", ".join(retry_failed)}')

    # 添加所有成功账号到通知内容
    for i, account in enumerate(accounts):
        account_key = f'account_{i + 1}'
        if account_key in current_balances:
            account_name = get_account_display_name(account, i)
            # 只添加成功获取余额的账号，且避免重复添加
            account_result = f'[BALANCE] {account_name}'
            account_result += f'\n💰 Current balance: ${current_balances[account_key]["quota"]}, Used: ${current_balances[account_key]["used"]}'
            # 检查是否已经在通知内容中（避免重复）
            if not any(account_name in item for item in notification_content):
                notification_content.append(account_result)

    if notification_content:
        # 构建通知内容
        summary = [
            '[STATS] Check-in result statistics:',
            f'[SUCCESS] Success: {success_count}/{total_count}',
            f'[FAIL] Failed: {total_count - success_count}/{total_count}',
        ]

        # 根据结果确定邮件标题前缀
        if success_count == total_count:
            summary.append('[SUCCESS] All accounts check-in successful!')
            email_title = '(成功) AnyRouter 自动签到'
        elif success_count > 0:
            summary.append('[WARN] Some accounts check-in successful')
            email_title = '(失败) AnyRouter 自动签到'
        else:
            summary.append('[ERROR] All accounts check-in failed')
            email_title = '(失败) AnyRouter 自动签到'

        time_info = f'[TIME] Execution time: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}'

        notify_content = '\n\n'.join([time_info, '\n'.join(notification_content), '\n'.join(summary)])

        logger.info(notify_content)
        notify.push_message(email_title, notify_content)
        logger.info('[NOTIFY] Notification sent')
    else:
        logger.info('[INFO] All accounts successful, notification skipped')

    # 设置退出码
    sys.exit(0 if success_count > 0 else 1)

def unsbox(s):
    _0x4b082b = [15, 35, 29, 24, 33, 16, 1, 38, 10, 9, 19, 31, 40, 27, 22, 23, 25, 13, 6, 11, 39, 18, 20, 8, 14, 21, 32, 26, 2, 30, 7, 4, 17, 5, 3, 28, 34, 37, 12, 36]
    _0x4da0dc = [''] * len(_0x4b082b)
    _0x12605e = ''
    for _0x20a7bf in range(len(s)):
        _0x385ee3 = s[_0x20a7bf]
        for _0x217721 in range(len(_0x4b082b)):
            if _0x4b082b[_0x217721] == _0x20a7bf + 1:
                _0x4da0dc[_0x217721] = _0x385ee3
    _0x12605e = ''.join(_0x4da0dc)
    return _0x12605e

def hexXor(s1, s2):
    _0x5a5d3b = ''
    for _0xe89588 in range(0, min(len(s1), len(s2)), 2):
        _0x401af1 = int(s1[_0xe89588:_0xe89588+2], 16)
        _0x105f59 = int(s2[_0xe89588:_0xe89588+2], 16)
        _0x189e2c = hex(_0x401af1 ^ _0x105f59)[2:]
        if len(_0x189e2c) == 1:
            _0x189e2c = '0' + _0x189e2c
        _0x5a5d3b += _0x189e2c
    return _0x5a5d3b

def run_main():
    """运行主函数的包装函数"""
    global SKIP_DELAY

    # 解析命令行参数
    parser = argparse.ArgumentParser(description='AnyRouter.top 自动签到脚本')
    parser.add_argument('-i', '--immediate', action='store_true',
                       help='跳过延迟，立即执行签到')
    args = parser.parse_args()

    # 设置全局变量
    SKIP_DELAY = args.immediate

    if SKIP_DELAY:
        logger.info('[INFO] 使用 -i 参数，将跳过所有延迟')

    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.warning('\n[WARNING] Program interrupted by user')
        sys.exit(1)
    except Exception as e:
        logger.error(f'\n[FAILED] Error occurred during program execution: {e}')
        sys.exit(1)


if __name__ == '__main__':
    run_main()