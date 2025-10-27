<?php
/**
 * 小米运动步数同步服务
 * 
 * 通过API接口实现小米运动账号步数同步功能
 * 支持GET/POST两种请求方式，参数说明如下：
 * user  - 小米账号（支持手机号或邮箱格式）
 * pwd   - 对应账号的登录密码
 * step  - 需要同步的目标步数（必需参数）
 * token - 接口访问令牌，用于身份验证
 * 
 * 调用示例：
 * http://你的服务器/index.php?user=13800138000&pwd=123456&step=20000&token=147369
 */

// 接口访问令牌配置
define('API_TOKEN', '147369');

// 在输出任何内容之前设置header
header('Content-Type: application/json; charset=utf-8');

// 验证访问令牌
if (empty($_GET['token']) || $_GET['token'] !== API_TOKEN) {
    exit(json_encode([
        'status' => 'error',
        'message' => '访问令牌无效或未提供'
    ], JSON_UNESCAPED_UNICODE));
}

// 设置默认时区
date_default_timezone_set('Asia/Shanghai');

/**
 * 安全获取请求参数
 * 
 * @param string $paramName 参数名称
 * @param mixed $defaultValue 默认返回值
 * @return string 处理后的参数值
 */
function getRequestParam($paramName, $defaultValue = '') {
    if (isset($_POST[$paramName])) {
        return trim($_POST[$paramName]);
    }
    return isset($_GET[$paramName]) ? trim($_GET[$paramName]) : $defaultValue;
}

/**
 * 用户账号信息脱敏处理
 * 
 * @param string $account 原始账号信息
 * @return string 脱敏后的账号显示
 */
function maskAccountInfo($account) {
    $accountLength = strlen($account);
    
    if ($accountLength <= 8) {
        $maskLength = max(intval($accountLength / 3), 1);
        return substr($account, 0, $maskLength) . '***' . substr($account, -$maskLength);
    }
    
    return substr($account, 0, 3) . '****' . substr($account, -4);
}

/**
 * 生成安全的缓存文件名
 * 
 * @param string $username 用户名
 * @return string 安全文件名
 */
function generateSafeFilename($username) {
    // 过滤非法字符，防止路径遍历
    $cleanName = preg_replace('/[^\w@.-]/', '_', $username);
    
    // 限制文件名长度，避免系统限制
    if (strlen($cleanName) > 100) {
        $cleanName = substr($cleanName, 0, 100);
    }
    
    return $cleanName;
}

/**
 * 小米运动步数同步服务类
 */
class XiaomiStepSynchronizer {
    private $account;
    private $credential;
    private $isValid = true;
    public $operationLog = '';
    private $cacheStoragePath;
    private $cacheFilename;
    private $cacheEnabled = true;

    public function __construct($username, $password) {
        if (empty($username) || empty($password)) {
            $this->isValid = false;
            $this->operationLog = "账号或密码信息不完整\n";
            return;
        }

        $this->account = $username;
        $this->credential = $password;
        
        // 初始化缓存目录 - 使用系统临时目录避免权限问题
        $this->initializeCacheDirectory();
        
        $this->cacheFilename = $this->cacheStoragePath . generateSafeFilename($username) . '.dat';
    }

    /**
     * 初始化缓存目录
     */
    private function initializeCacheDirectory() {
        // 尝试多个可能的缓存目录位置
        $possibleDirs = [
            sys_get_temp_dir() . '/xiaomi_step_cache/',
            __DIR__ . '/step_cache/',
            '/tmp/xiaomi_step_cache/'
        ];
        
        foreach ($possibleDirs as $dir) {
            if ($this->createCacheDirectory($dir)) {
                $this->cacheStoragePath = $dir;
                return;
            }
        }
        
        // 所有目录都失败，禁用缓存
        $this->cacheEnabled = false;
        $this->operationLog .= "警告: 无法创建缓存目录，缓存功能已禁用\n";
    }

    /**
     * 创建缓存目录
     * 
     * @param string $dir 目录路径
     * @return bool 是否成功
     */
    private function createCacheDirectory($dir) {
        if (!is_dir($dir)) {
            // 抑制mkdir的警告，我们会自己处理错误
            if (!@mkdir($dir, 0755, true)) {
                return false;
            }
        }
        
        // 测试目录是否可写
        $testFile = $dir . 'test_write.tmp';
        if (@file_put_contents($testFile, 'test') === false) {
            return false;
        }
        
        @unlink($testFile);
        return true;
    }

    /**
     * 读取缓存的身份验证信息
     * 
     * @return array|null 缓存数据或null
     */
    private function fetchCachedAuth() {
        if (!$this->cacheEnabled || !file_exists($this->cacheFilename)) {
            return null;
        }

        $fileHandle = @fopen($this->cacheFilename, 'r');
        if (!$fileHandle) {
            return null;
        }
        
        if (flock($fileHandle, LOCK_SH)) {
            $cachedContent = file_get_contents($this->cacheFilename);
            flock($fileHandle, LOCK_UN);
            fclose($fileHandle);
            
            $parsedCache = json_decode($cachedContent, true);

            // 验证缓存有效期
            if (!$parsedCache || !isset($parsedCache['expires_at']) || 
                $parsedCache['expires_at'] < time()) {
                $this->removeExpiredCache();
                return null;
            }
            
            return $parsedCache;
        }
        
        fclose($fileHandle);
        return null;
    }

    /**
     * 保存身份验证信息到缓存
     * 
     * @param string $accessToken 访问令牌
     * @param string $authType 认证类型
     * @return bool 保存结果
     */
    private function storeAuthCache($accessToken, $authType) {
        if (!$this->cacheEnabled) {
            return false;
        }
        
        $cacheData = [
            'access_token' => $accessToken,
            'auth_method' => $authType,
            'account' => $this->account,
            'created_at' => time(),
            'expires_at' => time() + 604800 // 7天有效期
        ];
        
        $jsonContent = json_encode($cacheData);
        
        // 使用临时文件确保写入原子性
        $tempFile = $this->cacheFilename . '.tmp.' . uniqid();
        
        $fileHandle = @fopen($tempFile, 'w');
        if (!$fileHandle) {
            return false;
        }
        
        if (flock($fileHandle, LOCK_EX)) {
            fwrite($fileHandle, $jsonContent);
            fflush($fileHandle);
            flock($fileHandle, LOCK_UN);
            fclose($fileHandle);
            
            // 原子性重命名操作
            if (rename($tempFile, $this->cacheFilename)) {
                return true;
            } else {
                @unlink($tempFile);
                return false;
            }
        }
        
        fclose($fileHandle);
        @unlink($tempFile);
        return false;
    }

    /**
     * 清理过期缓存文件
     */
    private function removeExpiredCache() {
        if (file_exists($this->cacheFilename)) {
            @unlink($this->cacheFilename);
        }
    }

    /**
     * AES加密数据
     * 
     * @param string $plainText 明文数据
     * @return string 加密结果
     */
    private function aesEncrypt($plainText) {
        $encryptionKey = 'xeNtBVqzDc6tuNTh';
        $initializationVector = 'MAAAYAAAAAAAAABg';
        return openssl_encrypt($plainText, 'AES-128-CBC', $encryptionKey, 
                              OPENSSL_RAW_DATA, $initializationVector);
    }

    /**
     * 执行HTTP请求
     * 
     * @param string $requestUrl 请求地址
     * @param mixed $payload 请求数据
     * @param string $appAuthToken 应用令牌
     * @param bool $enableEkv 是否启用EKV
     * @return array 响应结果
     */
    private function executeHttpRequest($requestUrl, $payload = null, $appAuthToken = null, $enableEkv = false) {
        $curlHandle = curl_init();
        curl_setopt($curlHandle, CURLOPT_URL, $requestUrl);
        
        $headers = [
            "Accept: application/json",
            "Accept-Language: zh-CN,zh;q=0.8",
            "Connection: keep-alive",
            "app_name: com.xiaomi.hm.health",
            "appname: com.xiaomi.hm.health",
            "appplatform: android_phone"
        ];
        
        if ($enableEkv) {
            $headers[] = "x-hm-ekv: 1";
        }
        
        if ($appAuthToken) {
            $headers[] = "apptoken: " . $appAuthToken;
        }
        
        curl_setopt($curlHandle, CURLOPT_HTTPHEADER, $headers);
        
        if ($payload) {
            if (is_array($payload)) {
                $payload = http_build_query($payload);
            }
            curl_setopt($curlHandle, CURLOPT_POSTFIELDS, $payload);
            curl_setopt($curlHandle, CURLOPT_POST, true);
        }
        
        curl_setopt($curlHandle, CURLOPT_SSL_VERIFYPEER, false);
        curl_setopt($curlHandle, CURLOPT_SSL_VERIFYHOST, false);
        curl_setopt($curlHandle, CURLOPT_RETURNTRANSFER, true);
        curl_setopt($curlHandle, CURLOPT_CONNECTTIMEOUT, 10);
        curl_setopt($curlHandle, CURLOPT_USERAGENT, 
                   'MiFit6.14.0 (OPD2413; Android 15; Density/2.625)');
        curl_setopt($curlHandle, CURLOPT_HEADER, true);
        
        $response = curl_exec($curlHandle);
        $headerSize = curl_getinfo($curlHandle, CURLINFO_HEADER_SIZE);
        
        $result = [
            'headers' => substr($response, 0, $headerSize),
            'content' => substr($response, $headerSize)
        ];
        
        curl_close($curlHandle);
        return $result;
    }

    /**
     * 获取访问令牌
     * 
     * @param string $username 用户名
     * @param string $password 密码
     * @return array 令牌和认证类型
     * @throws Exception 获取失败时抛出异常
     */
    private function obtainAccessToken($username, $password) {
        // 优先尝试从缓存获取
        $cachedData = $this->fetchCachedAuth();
        if ($cachedData && isset($cachedData['access_token']) && 
            isset($cachedData['auth_method'])) {
            return [$cachedData['access_token'], $cachedData['auth_method']];
        }

        // 确定认证类型
        $authMethod = strpos($username, '@') === false ? 'huami_phone' : 'email';
        
        // 处理手机号格式
        if (!strpos($username, '@')) {
            $username = '+86' . $username;
        }
        
        $tokenUrl = 'https://api-user.zepp.com/v2/registrations/tokens';
        $requestData = [
            'emailOrPhone' => $username,
            'password' => $password,
            'state' => 'REDIRECTION',
            'client_id' => 'HuaMi',
            'country_code' => 'CN',
            'token' => 'access',
            'redirect_uri' => 'https://s3-us-west-2.amazonaws.com/hm-registration/successsignin.html',
        ];
        
        $encryptedData = $this->aesEncrypt(http_build_query($requestData));
        $apiResponse = $this->executeHttpRequest($tokenUrl, $encryptedData, null, true);
        
        if (preg_match("/access=(.*?)&/", $apiResponse['headers'], $accessMatch)) {
            $this->storeAuthCache($accessMatch[1], $authMethod);
            return [$accessMatch[1], $authMethod];
        } elseif (preg_match("/refresh=(.*?)&/", $apiResponse['headers'], $refreshMatch)) {
            $this->storeAuthCache($refreshMatch[1], $authMethod);
            return [$refreshMatch[1], $authMethod];
        } elseif (strpos($apiResponse['headers'], 'error=')) {
            $this->removeExpiredCache();
            throw new Exception('账号或密码验证失败');
        } else {
            throw new Exception('令牌获取接口请求异常');
        }
    }

    /**
     * 执行用户登录
     * 
     * @return array 应用令牌和用户ID
     */
    public function performLogin() {
        try {
            list($accessCode, $authType) = $this->obtainAccessToken($this->account, $this->credential);
            
            $loginUrl = 'https://account.zepp.com/v2/client/login';
            $loginData = [
                'app_name' => 'com.xiaomi.hm.health',
                'country_code' => 'CN',
                'code' => $accessCode,
                'device_id' => 'efd38eeb-160d-44e4-9317-6df2145bcb0a',
                'device_model' => 'android_phone',
                'app_version' => '6.14.0',
                'grant_type' => 'access_token',
                'allow_registration' => 'false',
                'dn' => 'account.zepp.com,api-user.zepp.com,api-mifit.zepp.com,api-watch.zepp.com,app-analytics.zepp.com,api-analytics.huami.com,auth.zepp.com',
                'third_name' => $authType,
                'source' => 'com.xiaomi.hm.health:6.14.0:50818',
                'lang' => 'zh',
            ];
            
            $loginResponse = $this->executeHttpRequest($loginUrl, $loginData);
            $responseData = json_decode($loginResponse['content'], true);
            
            if (!$responseData) {
                throw new Exception('登录接口请求异常');
            } elseif (isset($responseData['result']) && $responseData['result'] === 'ok') {
                $appToken = $responseData['token_info']['app_token'];
                $userId = $responseData['token_info']['user_id'];
                return [$appToken, $userId];
            } else {
                $this->removeExpiredCache();
                throw new Exception('登录验证失败: ' . $loginResponse['content']);
            }
        } catch (Exception $e) {
            return [null, null];
        }
    }

    /**
     * 登录并提交步数数据
     * 
     * @param int $targetSteps 目标步数
     * @return array 执行结果和状态
     */
    public function syncStepCount($targetSteps) {
        if (!$this->isValid) {
            return ["账号信息配置异常", false];
        }
        
        list($authToken, $userId) = $this->performLogin();
        if (!$authToken) {
            return ["用户登录失败", false];
        }

        try {
            $syncUrl = "https://api-mifit-cn.zepp.com/v1/data/band_data.json?&t=" . time();
            
            // 构建步数同步数据
            $syncData = $this->buildStepData($targetSteps, $userId);
            
            $apiResponse = $this->executeHttpRequest($syncUrl, $syncData, $authToken);
            $responseData = json_decode($apiResponse['content'], true);
            
            if (!$responseData) {
                throw new Exception('步数同步接口请求异常');
            } elseif (isset($responseData['code']) && $responseData['code'] == 1) {
                return ["步数已成功同步至 {$targetSteps} 步", true];
            } else {
                $errorMsg = isset($responseData['message']) ? $responseData['message'] : $apiResponse['content'];
                throw new Exception('步数同步失败: ' . $errorMsg);
            }
        } catch (Exception $e) {
            return [$e->getMessage(), false];
        }
    }

    /**
     * 构建步数同步请求数据
     * 
     * @param int $stepCount 步数
     * @param string $userId 用户ID
     * @return array 请求数据
     */
    private function buildStepData($stepCount, $userId) {
        $currentDate = date('Y-m-d');
        
        // 注意：此处为简化示例，实际使用时需要完整的同步数据
        $stepJson = '[{"data_hr":"...","date":"' . $currentDate . '","data":[{"start":0,"stop":1439,"value":"...","tz":32,"did":"DA932FFFFE8816E7","src":24}],"summary":"{\"v\":6,\"stp\":{\"ttl\":' . $stepCount . ',\"dis\":10627,\"cal\":510},\"goal\":8000,\"tz\":\"28800\"}","source":24,"type":0}]';

        return [
            'data_json' => $stepJson,
            'userid' => $userId,
            'device_type' => '0',
            'last_sync_data_time' => time() . '',
            'last_deviceid' => 'C4D2D4FFFE8C5068',
        ];
    }
}

// -------------------- 主程序执行流程 --------------------
$accountName = getRequestParam('user');
$accountPassword = getRequestParam('pwd');
$stepTarget = intval(getRequestParam('step'));

// 参数完整性验证
if (empty($accountName) || empty($accountPassword) || $stepTarget <= 0) {
    echo json_encode([
        "status" => "parameter_error",
        "message" => "请求参数不完整或无效，请确保提供 user、pwd 和有效的 step 参数"
    ], JSON_UNESCAPED_UNICODE | JSON_PRETTY_PRINT);
    exit;
}

// 创建同步器实例并执行步数同步
$stepSyncService = new XiaomiStepSynchronizer($accountName, $accountPassword);
list($resultMessage, $operationStatus) = $stepSyncService->syncStepCount($stepTarget);

// 构建响应数据
$responseData = [
    "timestamp" => date("Y-m-d H:i:s"),
    "account" => maskAccountInfo($accountName),
    "target_steps" => $stepTarget,
    "sync_status" => $operationStatus ? "completed" : "failed",
    "result_info" => $resultMessage
];

// 输出JSON响应
echo json_encode($responseData, JSON_UNESCAPED_UNICODE | JSON_PRETTY_PRINT);
?>
