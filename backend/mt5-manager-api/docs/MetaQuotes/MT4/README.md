# 新 MT4 部署 Checklist

## 基础设施

- [ ] 联系 MetaQuotes 拿到 license 许可
- [ ] 联系 OneZero 准备服务器和部署
- [ ] 确认服务器名字
- [ ] 安装 Test Server 时修改注册表：
  ```
  Computer\HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Cryptography\Wintrust\Config\EnableCertPaddingCheck=0
  ```

## SocialTrading 插件（可选）

- [ ] 联系 Brokeree 取得 license
- [ ] SocialTrading 后台配置
- [ ] 添加跟单 Worker
- [ ] 跨 MT 跟单配置 by Brokeree

## 数据同步

- [ ] 添加 MT4 Report Server / 同步数据到 StarRocks
