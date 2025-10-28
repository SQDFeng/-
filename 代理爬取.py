import requests
import re
import time
import concurrent.futures
import logging
import urllib3
import random

# ================================
# 用户可配置参数
# ================================
# 代理获取数量 (建议不超过500，避免触发反爬)
PROXY_COUNT = 500
# 并发测试线程数 (根据网络环境和机器性能调整)
CONCURRENT_WORKERS = 80
# 每个IP测试次数 (提高测试准确性)
TEST_RETRY_COUNT = 5
# 单个请求超时时间(秒)
REQUEST_TIMEOUT = 6

# ================================
# 初始化设置
# ================================
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s', datefmt='%Y-%m-%d %H:%M:%S')
logger = logging.getLogger(__name__)

class ProxyChecker:
    def __init__(self):
        self.timeout = REQUEST_TIMEOUT
        self.test_urls = ["http://ip.3322.net/", "http://httpbin.org/ip", "http://icanhazip.com/", "http://ifconfig.me/ip"]

    def fetch_proxies_from_api(self) -> list:
        try:
            logger.info(f"🔄 开始从API获取 {PROXY_COUNT} 个代理列表...")
            api_url = f"http://api.89ip.cn/tqdl.html?api=1&num={PROXY_COUNT}&port=&address=&isp="
            response = requests.get(api_url, timeout=10)
            response.raise_for_status()
            
            proxies = re.findall(r'\b(?:\d{1,3}\.){3}\d{1,3}:\d+\b', response.text)
            logger.info(f"✅ 成功获取到 {len(proxies)} 个代理")
            return proxies
        except Exception as e:
            logger.error(f"❌ 获取代理列表失败: {e}")
            return []

    def check_single_proxy(self, proxy: str) -> tuple:
        for attempt in range(TEST_RETRY_COUNT):
            try:
                test_url = random.choice(self.test_urls)
                proxies = {'http': f'http://{proxy}', 'https': f'http://{proxy}'}
                
                session = requests.Session()
                session.headers.update({
                    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36',
                    'Accept': 'text/plain,text/html', 'Connection': 'close'
                })
                
                start_time = time.time()
                response = session.get(test_url, proxies=proxies, timeout=self.timeout, verify=False, allow_redirects=True)
                latency = round((time.time() - start_time) * 1000, 2)
                
                if response.status_code == 200:
                    returned_content = response.text.strip()
                    ip_match = re.search(r'\b(?:\d{1,3}\.){3}\d{1,3}\b', returned_content)
                    if ip_match or len(returned_content) < 100:
                        return proxy, latency, ip_match.group() if ip_match else "有效响应"
                elif attempt == TEST_RETRY_COUNT - 1:
                    return proxy, -1, f"HTTP {response.status_code}"
                    
            except requests.exceptions.Timeout:
                if attempt == TEST_RETRY_COUNT - 1: return proxy, -1, "超时"
            except requests.exceptions.ProxyError as e:
                if attempt == TEST_RETRY_COUNT - 1:
                    error_str = str(e)
                    if "407" in error_str: return proxy, -1, "需要认证(407)"
                    elif "403" in error_str: return proxy, -1, "禁止访问(403)"
                    else: return proxy, -1, "代理错误"
            except (requests.exceptions.SSLError, requests.exceptions.ConnectTimeout, requests.exceptions.ConnectionError):
                if attempt == TEST_RETRY_COUNT - 1: return proxy, -1, "连接错误"
            except Exception as e:
                if attempt == TEST_RETRY_COUNT - 1: return proxy, -1, f"错误: {str(e)[:50]}..."
            
            if attempt < TEST_RETRY_COUNT - 1: time.sleep(0.1)
        
        return proxy, -1, "所有尝试失败"

    def check_proxies_batch(self, proxies: list) -> list:
        logger.info(f"🔍 开始批量验证代理有效性...")
        logger.info(f"📊 使用 {CONCURRENT_WORKERS} 个并发线程，每个代理尝试 {TEST_RETRY_COUNT} 次")
        
        valid_proxies, completed, valid_count = [], 0, 0
        
        with concurrent.futures.ThreadPoolExecutor(max_workers=CONCURRENT_WORKERS) as executor:
            future_to_proxy = {executor.submit(self.check_single_proxy, proxy): proxy for proxy in proxies}
            
            for future in concurrent.futures.as_completed(future_to_proxy):
                proxy = future_to_proxy[future]
                try:
                    proxy_addr, latency, info = future.result()
                    completed += 1
                    
                    if latency > 0:
                        valid_proxies.append({'proxy': proxy_addr, 'latency': latency, 'info': info})
                        valid_count += 1
                        logger.info(f"✅ [{completed:3d}/{len(proxies)}] {proxy_addr:20} - 有效 (延迟: {latency:>6}ms)")
                    else:
                        error_type = info.split('(')[0] if '(' in info else info.split(':')[0]
                        logger.info(f"❌ [{completed:3d}/{len(proxies)}] {proxy_addr:20} - 无效 ({error_type})")
                        
                    if completed % 10 == 0:
                        logger.info(f"📈 进度: {completed}/{len(proxies)} (有效: {valid_count})")
                except Exception as e:
                    completed += 1
                    logger.error(f"⚠️ [{completed:3d}/{len(proxies)}] {proxy} - 检查异常: {e}")
        
        logger.info(f"🎯 验证完成: {valid_count}/{len(proxies)} 个代理有效")
        return valid_proxies

    def display_results(self, all_proxies: list, valid_proxies: list):
        """显示结果 - 精简版本，不显示所有代理列表"""
        logger.info("=" * 80)
        logger.info(f"🏆 有效的代理 (按延迟排序) - 共{len(valid_proxies)}个")
        logger.info("=" * 80)
        
        if not valid_proxies:
            logger.warning("⚠️  没有找到有效的代理！")
            return
            
        for i, proxy_info in enumerate(valid_proxies, 1):
            logger.info(f"{i:3d}. {proxy_info['proxy']:20} - 延迟: {proxy_info['latency']:>6}ms - 返回: {proxy_info['info']}")
        
        # 统计信息
        logger.info("=" * 80)
        logger.info(f"📊 统计信息:")
        logger.info(f"   总代理数: {len(all_proxies)}")
        logger.info(f"   有效代理: {len(valid_proxies)}")
        
        if all_proxies:
            success_rate = (len(valid_proxies) / len(all_proxies)) * 100
            logger.info(f"   有效率: {success_rate:.1f}%")
        
        if valid_proxies:
            avg_latency = sum(p['latency'] for p in valid_proxies) / len(valid_proxies)
            min_latency = valid_proxies[0]['latency']
            max_latency = valid_proxies[-1]['latency']
            
            logger.info(f"   平均延迟: {avg_latency:.2f}ms")
            logger.info(f"   最低延迟: {min_latency}ms")
            logger.info(f"   最高延迟: {max_latency}ms")
            
            logger.info("⭐ 推荐使用的前10个代理:")
            for i in range(min(10, len(valid_proxies))):
                logger.info(f"   {i+1:2d}. {valid_proxies[i]['proxy']} (延迟: {valid_proxies[i]['latency']}ms)")

def main():
    try:
        logger.info("🚀 开始代理检查流程...")
        logger.info(f"⚙️  当前配置: 获取{PROXY_COUNT}个代理, {CONCURRENT_WORKERS}并发, 每个代理测试{TEST_RETRY_COUNT}次")
        
        checker = ProxyChecker()
        all_proxies = checker.fetch_proxies_from_api()
        
        if not all_proxies:
            logger.error("❌ 无法获取代理列表，程序退出")
            return
        
        valid_proxies = checker.check_proxies_batch(all_proxies)
        sorted_proxies = sorted(valid_proxies, key=lambda x: x['latency'])
        checker.display_results(all_proxies, sorted_proxies)
        
        logger.info("🎉 代理检查完成！")
    except Exception as e:
        logger.error(f"💥 程序执行出错: {e}")

if __name__ == "__main__":
    main()
