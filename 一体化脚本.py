#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import requests
import random
import time
import logging
from datetime import datetime
import os
import json
import hashlib
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
import base64
import urllib.parse

# 配置日志
logging.basicConfig(
    level=logging.INFO, 
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler('xiaomi_step_sync.log', encoding='utf-8')
    ]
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

# 默认步数（当不在指定时间段时使用）
DEFAULT_STEPS = 24465

class XiaomiStepSynchronizer:
    def __init__(self, username, password):
        self.username = username
        self.password = password
        self.session = requests.Session()
        self.cache_dir = self._init_cache_dir()
        
        # 设置请求头
        self.headers = {
            'User-Agent': 'MiFit/5.6.1 (iPhone; iOS 14.0; Scale/3.00)',
            'Accept': 'application/json',
            'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
            'Connection': 'keep-alive',
            'Content-Type': 'application/x-www-form-urlencoded',
        }
    
    def _init_cache_dir(self):
        """初始化缓存目录"""
        try:
            cache_dir = '/tmp/xiaomi_step_cache'
            if not os.path.exists(cache_dir):
                os.makedirs(cache_dir, exist_ok=True)
            return cache_dir
        except:
            return None
    
    def _get_cache_filename(self):
        """获取缓存文件名"""
        if not self.cache_dir:
            return None
        
        safe_username = "".join(c for c in self.username if c.isalnum() or c in ('@', '.', '-', '_'))
        if len(safe_username) > 100:
            safe_username = safe_username[:100]
        
        return os.path.join(self.cache_dir, f"{safe_username}.dat")
    
    def _load_cache(self):
        """加载缓存"""
        cache_file = self._get_cache_filename()
        if not cache_file or not os.path.exists(cache_file):
            return None
        
        try:
            with open(cache_file, 'r', encoding='utf-8') as f:
                cache_data = json.load(f)
            
            # 检查缓存是否过期（7天有效期）
            if cache_data.get('expires_at', 0) < time.time():
                self._clear_cache()
                return None
            
            return cache_data
        except Exception as e:
            logger.warning(f"加载缓存失败: {e}")
            return None
    
    def _save_cache(self, access_token, auth_method):
        """保存缓存"""
        cache_file = self._get_cache_filename()
        if not cache_file:
            return False
        
        try:
            cache_data = {
                'access_token': access_token,
                'auth_method': auth_method,
                'username': self.username,
                'created_at': time.time(),
                'expires_at': time.time() + 604800  # 7天
            }
            
            with open(cache_file, 'w', encoding='utf-8') as f:
                json.dump(cache_data, f)
            return True
        except Exception as e:
            logger.warning(f"保存缓存失败: {e}")
            return False
    
    def _clear_cache(self):
        """清除缓存"""
        cache_file = self._get_cache_filename()
        if cache_file and os.path.exists(cache_file):
            try:
                os.remove(cache_file)
                return True
            except Exception as e:
                logger.warning(f"清除缓存失败: {e}")
        return False

    def _aes_encrypt(self, plain_text):
        """AES加密（修复版）"""
        try:
            key = b'xeNtBVqzDc6tuNTh'
            iv = b'MAAAYAAAAAAAAABg'
            
            # 确保数据是bytes
            if isinstance(plain_text, str):
                plain_text = plain_text.encode('utf-8')
            
            # 使用PKCS7填充
            cipher = AES.new(key, AES.MODE_CBC, iv)
            block_size = AES.block_size
            padded_data = pad(plain_text, block_size)
            encrypted = cipher.encrypt(padded_data)
            
            return encrypted
        except Exception as e:
            logger.error(f"AES加密失败: {e}")
            raise
    
    def _execute_request(self, url, data=None, app_token=None, enable_ekv=False, method="POST"):
        """执行HTTP请求"""
        headers = self.headers.copy()
        
        if enable_ekv:
            headers['x-hm-ekv'] = '1'
        
        if app_token:
            headers['apptoken'] = app_token
        
        # 添加小米运动特定的headers
        headers.update({
            'app_name': 'com.xiaomi.hm.health',
            'appplatform': 'android'
        })
        
        try:
            if method.upper() == "POST":
                if data and isinstance(data, dict):
                    data = urllib.parse.urlencode(data)
                
                logger.debug(f"发送POST请求到: {url}")
                logger.debug(f"请求数据: {data}")
                
                response = self.session.post(url, data=data, headers=headers, timeout=30, allow_redirects=False)
            else:
                logger.debug(f"发送GET请求到: {url}")
                response = self.session.get(url, headers=headers, timeout=30, allow_redirects=False)
            
            logger.debug(f"响应状态码: {response.status_code}")
            logger.debug(f"响应头: {dict(response.headers)}")
            
            # 对于重定向响应，我们需要检查Location头
            if response.status_code in [301, 302, 303]:
                location = response.headers.get('Location', '')
                logger.debug(f"重定向到: {location}")
                return {
                    'headers': dict(response.headers),
                    'content': '',
                    'status_code': response.status_code,
                    'location': location
                }
            
            return {
                'headers': dict(response.headers),
                'content': response.text,
                'status_code': response.status_code
            }
        except Exception as e:
            logger.error(f"HTTP请求失败: {e}")
            raise
    
    def _obtain_access_token(self):
        """获取访问令牌（修复版）"""
        # 尝试从缓存获取
        cache_data = self._load_cache()
        if cache_data and cache_data.get('access_token'):
            logger.info("从缓存获取访问令牌")
            return cache_data['access_token'], cache_data.get('auth_method', 'email')
        
        # 确定认证类型
        auth_method = 'email' if '@' in self.username else 'huami_phone'
        
        # 处理手机号格式
        username = self.username
        if auth_method == 'huami_phone':
            username = '+86' + username
        
        logger.info(f"使用认证方式: {auth_method}, 用户名: {username}")
        
        # 构建请求数据 - 注意参数顺序和格式
        request_data = {
            'emailOrPhone': username,
            'password': self.password,
            'state': 'REDIRECTION',
            'client_id': 'HuaMi',
            'country_code': 'CN',
            'token': 'access',
            'redirect_uri': 'https://s3-us-west-2.amazonaws.com/hm-registration/successsignin.html',
        }
        
        # 构建查询字符串（注意参数顺序）
        query_string = '&'.join([f"{k}={urllib.parse.quote(str(v))}" for k, v in request_data.items()])
        logger.debug(f"加密前数据: {query_string}")
        
        try:
            # 加密数据
            encrypted_data = self._aes_encrypt(query_string)
            
            # 获取令牌
            token_url = 'https://api-user.zepp.com/v2/registrations/tokens'
            response = self._execute_request(token_url, encrypted_data, enable_ekv=True)
            
            # 解析响应 - 检查重定向Location
            location = response.get('location', '')
            logger.debug(f"Location头: {location}")
            
            if location:
                # 从Location中解析token
                parsed_url = urllib.parse.urlparse(location)
                query_params = urllib.parse.parse_qs(parsed_url.query)
                
                if 'access' in query_params:
                    access_token = query_params['access'][0]
                    logger.info("成功获取access token")
                    self._save_cache(access_token, auth_method)
                    return access_token, auth_method
                elif 'refresh' in query_params:
                    refresh_token = query_params['refresh'][0]
                    logger.info("成功获取refresh token")
                    self._save_cache(refresh_token, auth_method)
                    return refresh_token, auth_method
                elif 'error' in query_params:
                    error_msg = query_params['error'][0]
                    self._clear_cache()
                    raise Exception(f'账号或密码验证失败: {error_msg}')
            
            # 如果没有重定向，检查响应内容
            if response['content']:
                try:
                    content = json.loads(response['content'])
                    if 'error' in content:
                        raise Exception(f'认证失败: {content["error"]}')
                except:
                    pass
            
            raise Exception('无法从响应中获取令牌')
            
        except Exception as e:
            logger.error(f"获取访问令牌失败: {e}")
            self._clear_cache()
            raise
    
    def _perform_login(self):
        """执行登录（修复版）"""
        try:
            access_token, auth_method = self._obtain_access_token()
            
            login_url = 'https://account.zepp.com/v2/client/login'
            login_data = {
                'app_name': 'com.xiaomi.hm.health',
                'country_code': 'CN',
                'code': access_token,
                'device_id': '02:00:00:00:00:00',  # 使用更简单的设备ID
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
                raise Exception(f'登录请求失败，状态码: {response["status_code"]}')
            
            response_data = json.loads(response['content'])
            logger.debug(f"登录响应: {response_data}")
            
            if not response_data:
                raise Exception('登录接口返回空数据')
            
            if response_data.get('result') == 'ok':
                app_token = response_data['token_info']['app_token']
                user_id = response_data['token_info']['user_id']
                logger.info("登录成功")
                return app_token, user_id
            else:
                error_msg = response_data.get('message', '未知错误')
                self._clear_cache()
                raise Exception(f'登录失败: {error_msg}')
                
        except Exception as e:
            logger.error(f"登录过程失败: {e}")
            raise
    
    def _build_step_data(self, step_count, user_id):
        """构建步数数据（修复版）"""
        current_date = datetime.now().strftime('%Y-%m-%d')
        
        # 构建更完整的步数数据
        summary_data = {
            "v": 6,
            "stp": {
                "ttl": step_count,
                "dis": step_count * 0.7,  # 估算距离
                "cal": step_count * 0.04  # 估算卡路里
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
        
        sync_data = {
            'data_json': json.dumps(step_data, separators=(',', ':')),
            'userid': user_id,
            'device_type': '0',
            'last_sync_data_time': str(int(time.time())),
            'last_deviceid': 'DA932FFFFE8816E7',
        }
        
        return sync_data
    
    def sync_steps(self, step_count):
        """同步步数（修复版）"""
        logger.info(f"开始为账号 {self._mask_account_info()} 同步步数: {step_count}")
        
        try:
            # 执行登录
            app_token, user_id = self._perform_login()
            
            # 构建同步数据
            sync_data = self._build_step_data(step_count, user_id)
            logger.debug(f"同步数据: {sync_data}")
            
            # 同步步数
            sync_url = f"https://api-mifit.zepp.com/v1/data/band_data.json?t={int(time.time())}"
            response = self._execute_request(sync_url, sync_data, app_token)
            
            if response['status_code'] != 200:
                raise Exception(f'步数同步请求失败，状态码: {response["status_code"]}')
            
            response_data = json.loads(response['content'])
            logger.debug(f"同步响应: {response_data}")
            
            if not response_data:
                raise Exception('步数同步接口返回空数据')
            
            if response_data.get('code') == 1:
                logger.info(f"步数同步成功: {step_count} 步")
                return True, f"步数已成功同步至 {step_count} 步"
            else:
                error_msg = response_data.get('message', '未知错误')
                raise Exception(f'步数同步失败: {error_msg}')
                
        except Exception as e:
            logger.error(f"步数同步失败: {e}")
            return False, str(e)
    
    def _mask_account_info(self):
        """脱敏账号信息"""
        account = self.username
        if len(account) <= 8:
            mask_length = max(len(account) // 3, 1)
            return account[:mask_length] + '***' + account[-mask_length:]
        return account[:3] + '****' + account[-4:]

class StepSubmitter:
    def __init__(self):
        self.success_count = 0
        self.fail_count = 0
    
    def get_current_steps(self):
        """根据当前时间获取对应的步数范围"""
        current_hour = datetime.now().hour
        logger.info(f"当前时间: {datetime.now()}, 小时: {current_hour}")
        
        # 找到最接近的配置时间段
        closest_hour = None
        min_diff = float('inf')
        
        for hour in STEP_RANGES.keys():
            diff = abs(current_hour - hour)
            if diff < min_diff:
                min_diff = diff
                closest_hour = hour
        
        # 如果找到接近的配置且在合理范围内（2小时内），使用该配置
        if min_diff <= 2 and closest_hour in STEP_RANGES:
            step_config = STEP_RANGES[closest_hour]
            steps = random.randint(step_config['min'], step_config['max'])
            logger.info(f"使用 {closest_hour} 点配置，生成步数: {steps}")
        else:
            steps = DEFAULT_STEPS
            logger.info(f"使用默认步数: {steps}")
        
        return steps
    
    def submit_steps(self, username, password, steps):
        """提交步数到小米运动"""
        try:
            synchronizer = XiaomiStepSynchronizer(username, password)
            success, message = synchronizer.sync_steps(steps)
            
            if success:
                return True, message
            else:
                return False, message
                
        except Exception as e:
            return False, f"提交异常: {str(e)}"
    
    def run(self):
        """主执行函数"""
        logger.info("开始执行步数提交任务")
        logger.info(f"共有 {len(ACCOUNTS)} 个账号需要处理")
        
        success_count = 0
        fail_count = 0
        
        for i, account in enumerate(ACCOUNTS, 1):
            logger.info(f"处理第 {i}/{len(ACCOUNTS)} 个账号: {account['username']}")
            
            try:
                # 获取当前应提交的步数
                steps = self.get_current_steps()
                
                # 提交步数
                success, message = self.submit_steps(
                    account['username'], 
                    account['password'], 
                    steps
                )
                
                if success:
                    success_count += 1
                    logger.info(f"✓ 账号 {account['username']} - {message}")
                else:
                    fail_count += 1
                    logger.error(f"✗ 账号 {account['username']} - {message}")
                
            except Exception as e:
                fail_count += 1
                logger.error(f"✗ 账号 {account['username']} - 处理异常: {str(e)}")
            
            # 账号间间隔（最后一个账号不需要等待）
            if i < len(ACCOUNTS):
                logger.info("等待5秒后处理下一个账号...")
                time.sleep(5)
        
        # 汇总结果
        logger.info(f"任务完成! 成功: {success_count}, 失败: {fail_count}")
        
        return success_count, fail_count

def main():
    """主函数"""
    try:
        submitter = StepSubmitter()
        success_count, fail_count = submitter.run()
        
        # 返回结果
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
