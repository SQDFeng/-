#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import requests
import random
import time
import logging
from datetime import datetime
import os
import json
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
import base64
import urllib.parse

# 配置日志
logging.basicConfig(
    level=logging.INFO, 
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# 多账号配置
ACCOUNTS = [
    {"username": "49476614@qq.com", "password": "lh13971338733"},
    {"username": "18672397297", "password": "199375ying"},
]

# 步数范围配置
STEP_RANGES = {
    8: {"min": 6000, "max": 10000},
    12: {"min": 10000, "max": 14000},
    16: {"min": 14000, "max": 18000},
    20: {"min": 17000, "max": 22000},
    22: {"min": 19000, "max": 24000}
}

DEFAULT_STEPS = 24465

class XiaomiStepSynchronizer:
    def __init__(self, username, password):
        self.username = username
        self.password = password
        self.session = requests.Session()
        
        self.headers = {
            'User-Agent': 'MiFit/5.6.1 (iPhone; iOS 14.0; Scale/3.00)',
            'Accept': 'application/json',
            'Content-Type': 'application/x-www-form-urlencoded',
        }

    def _aes_encrypt(self, plain_text):
        """AES加密"""
        key = b'xeNtBVqzDc6tuNTh'
        iv = b'MAAAYAAAAAAAAABg'
        
        if isinstance(plain_text, str):
            plain_text = plain_text.encode('utf-8')
        
        cipher = AES.new(key, AES.MODE_CBC, iv)
        padded_data = pad(plain_text, AES.block_size)
        return cipher.encrypt(padded_data)

    def _execute_request(self, url, data=None, app_token=None, enable_ekv=False):
        """执行HTTP请求"""
        headers = self.headers.copy()
        
        if enable_ekv:
            headers['x-hm-ekv'] = '1'
        if app_token:
            headers['apptoken'] = app_token
        
        headers.update({
            'app_name': 'com.xiaomi.hm.health',
            'appplatform': 'android'
        })
        
        try:
            if data and isinstance(data, dict):
                data = urllib.parse.urlencode(data)
            
            response = self.session.post(url, data=data, headers=headers, timeout=30, allow_redirects=False)
            
            result = {
                'headers': dict(response.headers),
                'content': response.text,
                'status_code': response.status_code
            }
            
            if response.status_code in [301, 302, 303]:
                result['location'] = response.headers.get('Location', '')
            
            return result
        except Exception as e:
            logger.error(f"HTTP请求失败: {e}")
            raise

    def _obtain_access_token(self):
        """获取访问令牌"""
        auth_method = 'email' if '@' in self.username else 'huami_phone'
        username = self.username if '@' in self.username else '+86' + self.username
        
        request_data = {
            'emailOrPhone': username,
            'password': self.password,
            'state': 'REDIRECTION',
            'client_id': 'HuaMi',
            'country_code': 'CN',
            'token': 'access',
            'redirect_uri': 'https://s3-us-west-2.amazonaws.com/hm-registration/successsignin.html',
        }
        
        query_string = '&'.join([f"{k}={urllib.parse.quote(str(v))}" for k, v in request_data.items()])
        encrypted_data = self._aes_encrypt(query_string)
        
        token_url = 'https://api-user.zepp.com/v2/registrations/tokens'
        response = self._execute_request(token_url, encrypted_data, enable_ekv=True)
        
        location = response.get('location', '')
        if location:
            parsed_url = urllib.parse.urlparse(location)
            query_params = urllib.parse.parse_qs(parsed_url.query)
            
            if 'access' in query_params:
                return query_params['access'][0], auth_method
            elif 'refresh' in query_params:
                return query_params['refresh'][0], auth_method
            elif 'error' in query_params:
                raise Exception(f'认证失败: {query_params["error"][0]}')
        
        raise Exception('无法获取访问令牌')

    def _perform_login(self):
        """执行登录"""
        access_token, auth_method = self._obtain_access_token()
        
        login_url = 'https://account.zepp.com/v2/client/login'
        login_data = {
            'app_name': 'com.xiaomi.hm.health',
            'country_code': 'CN',
            'code': access_token,
            'device_id': '02:00:00:00:00:00',
            'device_model': 'android',
            'app_version': '5.6.1',
            'grant_type': 'access_token',
            'allow_registration': 'false',
            'dn': 'account.zepp.com,api-user.zepp.com,api-mifit.zepp.com',
            'third_name': auth_method,
            'source': 'com.xiaomi.hm.health',
            'lang': 'zh',
        }
        
        response = self._execute_request(login_url, login_data)
        
        if response['status_code'] != 200:
            raise Exception(f'登录失败，状态码: {response["status_code"]}')
        
        response_data = json.loads(response['content'])
        
        if response_data.get('result') == 'ok':
            return response_data['token_info']['app_token'], response_data['token_info']['user_id']
        else:
            raise Exception(f'登录失败: {response_data.get("message", "未知错误")}')

    def _build_step_data(self, step_count, user_id):
        """构建步数数据"""
        current_date = datetime.now().strftime('%Y-%m-%d')
        
        summary_data = {
            "v": 6,
            "stp": {
                "ttl": step_count,
                "dis": step_count * 0.7,
                "cal": step_count * 0.04
            },
            "goal": 8000,
            "tz": "28800"
        }
        
        step_data = [{
            "data_hr": "",
            "date": current_date,
            "data": [{
                "start": 0,
                "stop": 1439,
                "value": "",
                "tz": 32,
                "did": "DA932FFFFE8816E7",
                "src": 24
            }],
            "summary": json.dumps(summary_data, separators=(',', ':')),
            "source": 24,
            "type": 0
        }]
        
        return {
            'data_json': json.dumps(step_data, separators=(',', ':')),
            'userid': user_id,
            'device_type': '0',
            'last_sync_data_time': str(int(time.time())),
            'last_deviceid': 'DA932FFFFE8816E7',
        }

    def sync_steps(self, step_count):
        """同步步数"""
        masked_account = self.username[:3] + '****' + self.username[-4:] if len(self.username) > 8 else self.username[:2] + '***' + self.username[-2:]
        logger.info(f"开始同步步数: {masked_account} -> {step_count}步")
        
        try:
            app_token, user_id = self._perform_login()
            sync_data = self._build_step_data(step_count, user_id)
            
            sync_url = f"https://api-mifit.zepp.com/v1/data/band_data.json?t={int(time.time())}"
            response = self._execute_request(sync_url, sync_data, app_token)
            
            if response['status_code'] != 200:
                raise Exception(f'同步失败，状态码: {response["status_code"]}')
            
            response_data = json.loads(response['content'])
            
            if response_data.get('code') == 1:
                return True, f"成功同步 {step_count} 步"
            else:
                raise Exception(f'同步失败: {response_data.get("message", "未知错误")}')
                
        except Exception as e:
            return False, str(e)

class StepSubmitter:
    def get_current_steps(self):
        """根据当前时间获取对应的步数"""
        current_hour = datetime.now().hour
        
        closest_hour = min(STEP_RANGES.keys(), key=lambda h: abs(h - current_hour))
        
        if abs(closest_hour - current_hour) <= 2:
            step_config = STEP_RANGES[closest_hour]
            steps = random.randint(step_config['min'], step_config['max'])
            logger.info(f"使用 {closest_hour} 点配置: {steps}步")
        else:
            steps = DEFAULT_STEPS
            logger.info(f"使用默认步数: {steps}步")
        
        return steps
    
    def submit_steps(self, username, password, steps):
        """提交步数到小米运动"""
        try:
            synchronizer = XiaomiStepSynchronizer(username, password)
            return synchronizer.sync_steps(steps)
        except Exception as e:
            return False, f"提交异常: {str(e)}"
    
    def run(self):
        """主执行函数"""
        logger.info(f"开始执行步数提交任务，共 {len(ACCOUNTS)} 个账号")
        
        success_count = 0
        for i, account in enumerate(ACCOUNTS, 1):
            logger.info(f"处理第 {i} 个账号: {account['username']}")
            
            try:
                steps = self.get_current_steps()
                success, message = self.submit_steps(account['username'], account['password'], steps)
                
                if success:
                    success_count += 1
                    logger.info(f"✓ 成功: {message}")
                else:
                    logger.error(f"✗ 失败: {message}")
                
            except Exception as e:
                logger.error(f"✗ 异常: {str(e)}")
            
            if i < len(ACCOUNTS):
                time.sleep(3)
        
        logger.info(f"任务完成! 成功: {success_count}/{len(ACCOUNTS)}")
        return success_count, len(ACCOUNTS) - success_count

def main():
    """主函数"""
    try:
        submitter = StepSubmitter()
        success_count, fail_count = submitter.run()
        
        if fail_count == 0:
            print("所有账号提交成功!")
            exit(0)
        else:
            print(f"部分账号提交失败，成功: {success_count}, 失败: {fail_count}")
            exit(1)
            
    except Exception as e:
        logger.error(f"脚本执行异常: {str(e)}")
        exit(1)

if __name__ == "__main__":
    main()
