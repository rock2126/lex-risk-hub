# MT4/MT5 Daily & Monthly Report 邮件

## SMTP 配置

MT4/MT5 发送报表邮件使用 **Mandrill (mandrillapp)** 作为 SMTP 服务。

配置位置：MT4 Manager → Group 设置 → **Reports** 页签

| 配置项 | 示例值 |
|--------|--------|
| SMTP server | `smtp.mandrillapp.com:587` |
| SMTP login | `admin@forexfs.com.au` |
| SMTP password | *(Mandrill API Key)* |
| Support email | `cs@decodefx.com` |
| Signature | Decode Global Limited |

![Group Reports SMTP 配置](smtp-group-config.png)

> 确保 **Enable** 已勾选，否则该 Group 下的用户不会收到报表邮件。

---

## 排查：用户未收到报表邮件

### Step 1：检查 Mandrill 后台

登录 Mandrill Activity 页面查看投递记录：

<https://mandrillapp.com/login/?referrer=%2Factivity>

![Mandrill Activity 投递记录](mandrill-activity.png)

根据投递状态判断原因：

| 状态 | 原因 | 处理方式 |
|------|------|----------|
| **Soft Bounce** | 用户邮箱软退信，地址被加入 Mandrill 黑名单 | 在 Mandrill 后台移除该地址的黑名单记录，然后 **Resend** |
| **Deferred / Rejected** | Mandrill 有记录但用户未收到，无法直接重试 | 进入 Step 2，通过服务器手动重发 |
| **无记录** | MT 服务器侧未成功提交到 Mandrill | 进入 Step 2，通过服务器手动重发 |

### Step 2：服务器手动重发（需 TeamViewer）

联系 OZ 通过 TeamViewer 登录 MT4 服务器。

#### 2.1 找到发信记录

```
D:\MetaTrader4\Server\confirms\<日期.daily>
```

解压目录内的压缩文件到当前目录，打开 `mail.cfg`。

#### 2.2 查找并修改状态

通过 Login 找到目标用户的发信记录，格式如下：

```
201000001   2   Updated Test User   tony.w@decode-group.com
```

状态码含义：

| 状态码 | 含义 |
|--------|------|
| `0` | 未发信 |
| `1` | 已发信 |
| `2` | 发信异常 |

将状态码 `2`（异常）改为 `0`（未发信），保存文件。

#### 2.3 执行重发

在 PowerShell 中运行：

```powershell
D:\MetaTrader4\Server\mtsendmail.exe D:\MetaTrader4\Server\confirms\<日期.daily>
```

> **安全说明**：`mtsendmail.exe` 会自动跳过状态为 `1` 的用户，不会重复发信给已收到的用户。只会对状态为 `0` 的记录重新发送。
