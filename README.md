用的群辉，所以是直接把index.php用File Station丢进docker/xiaomi_step_api文件夹里，相对路径是DS设备型号/docker/xiaomi_step_api，绝对路径是/volume1/docker/xiaomi_step_api，同时创建cache文件夹，/docker/xiaomi_step_api/cache。

群辉是直接ssh连接上去切换root安装
docker安装命令是
# 使用ARM优化的PHP镜像
docker run -d \
  --name xiaomi-step-api \
  -p 8080:80 \
  -v /volume1/docker/xiaomi_step_api:/var/www/html \
  --restart unless-stopped \
  arm64v8/php:8.2-apache
  
注意架构版本，否则可能安装不成功，uname -m来查询，我是aarch64所以用这个版本。

可能遇到文件夹权限不足
# 进入您的项目目录
cd /volume1/docker/xiaomi_step_api

# 设置cache目录权限为777（可读可写可执行）
chmod 777 cache

# 如果上面不行，尝试递归设置权限
chmod -R 777 cache

理论上来说安装好后可以直接通过http://局域网IP:8080/index.php?user=13800138000&pwd=123456&step=20000&token=114514来测试
