# MT5 Kafka 直推 — AWS MSK 搭建指南

> 基于 [MetaQuotes 官方文档](https://support.metaquotes.net/en/docs/mt5/platform/administration/integration/integration_streaming/kafka_install_amazon) 记录的 MSK 创建和配置过程。

---

## 目录

1. [创建 KMS 密钥](#1-创建-kms-密钥)
2. [创建 MSK 集群配置](#2-创建-msk-集群配置)
3. [创建 MSK 集群](#3-创建-msk-集群)
4. [创建 SCRAM 认证用户](#4-创建-scram-认证用户)
5. [关联 SCRAM 用户密钥与 MSK 集群](#5-关联-scram-用户密钥与-msk-集群)
6. [EC2 连接 MSK 准备工作](#6-ec2-连接-msk-准备工作)
7. [在 EC2 中对 MSK 集群执行 ACL 配置](#7-在-ec2-中对-msk-集群执行-acl-配置)
8. [更换集群配置 & 开启公网访问](#8-更换集群配置--开启公网访问)

---

## 1. 创建 KMS 密钥

进入 AWS KMS 控制台，创建密钥：

| 配置项       | 值                                    |
| ------------ | ------------------------------------- |
| 密钥类型     | Symmetric（MSK SCRAM 仅支持对称 CMK） |
| 密钥用途     | Encrypt and decrypt（默认）           |
| 别名         | `msk-mt5_key`                         |
| 密钥管理员   | 选择需要授权的 IAM 用户               |

在密钥策略 JSON 的 `Statement` 数组中追加以下条目，授权 MSK 服务使用该密钥：

```json
{
  "Sid": "AllowMSKServiceToUseKey",
  "Effect": "Allow",
  "Principal": {
    "Service": "kafka.amazonaws.com"
  },
  "Action": [
    "kms:Encrypt",
    "kms:Decrypt",
    "kms:ReEncrypt*",
    "kms:GenerateDataKey*",
    "kms:DescribeKey"
  ],
  "Resource": "*"
}
```

---

## 2. 创建 MSK 集群配置

创建一个初始化 MSK 用的集群配置，命名为 `mt5-msk-config`。

- 代理类型：Standard
- Kafka 版本：4.0.x

关键配置项：

```properties
auto.create.topics.enable=true
allow.everyone.if.no.acl.found=true
```

完整配置参考：

```properties
default.replication.factor=2
min.insync.replicas=2
num.io.threads=8
num.network.threads=5
num.partitions=1
num.replica.fetchers=2
replica.lag.time.max.ms=30000
socket.receive.buffer.bytes=102400
socket.request.max.bytes=104857600
socket.send.buffer.bytes=102400
unclean.leader.election.enable=false
auto.create.topics.enable=true
allow.everyone.if.no.acl.found=true
```

---

## 3. 创建 MSK 集群

选择 **自定义创建**，设置集群名称为 `mt5-kafka-cluster`。

### 3.1 集群配置

- 可用区数量选择 **2**，存储按需选择
- 配置选择 **自定义**，使用第 2 步创建的 `mt5-msk-config`

![MSK 集群配置选择](msk-cluster-config.png)

### 3.2 VPC & 子网

> **重要**：子网必须选择 **public**，因为后续要开启公网节点，private 子网无法开启公网访问。

![VPC 子网选择 — 选用 public subnet](msk-vpc-subnet.png)

### 3.3 安全设置

- 选择一个安全组（建议自定义一个专用安全组 `mt5-msk-sg`）
- **仅勾选 SASL/SCRAM**（MT5 仅支持 SCRAM-SHA-512，不要勾选 IAM / MTLS）

![安全设置 — 仅勾选 SASL/SCRAM](msk-sasl-scram.png)

- 加密密钥选择第 1 步创建的 `msk-mt5_key`
- 监控保持默认或按需调整

---

## 4. 创建 SCRAM 认证用户

在 **AWS Secrets Manager** 中依次创建 3 个密钥：

| 密钥名称                        | username           | 用途             |
| ------------------------------- | ------------------ | ---------------- |
| `AmazonMSK_kafka_admin`        | `kafka_admin`      | 集群管理 & ACL   |
| `AmazonMSK_kafka_producer`     | `kafka_producer`   | MT5 写入端       |
| `AmazonMSK_kafka_consumer`     | `kafka_consumer`   | 下游消费端       |

创建步骤：

1. Secrets Manager → 新建密钥 → **其他类型密钥**
2. 键值对设置 `username` / `password`（密码建议生成复杂字符串）
3. 加密密钥选择 `msk-mt5_key`
4. 密钥名称以 `AmazonMSK_` 前缀（MSK 要求）
5. 无需轮换

![Secrets Manager 创建 kafka_admin 用户](msk-secrets-manager-create.png)

---

## 5. 关联 SCRAM 用户密钥与 MSK 集群

进入 MSK 集群 `mt5-kafka-msk` → 属性 → 安全性设置 → **关联密钥**，将第 4 步创建的 3 个 SCRAM 用户全部关联。

![MSK 安全设置 — 已关联 3 个 SCRAM 密钥](msk-scram-secrets-associated.png)

完成配置后等待生效。

---

## 6. EC2 连接 MSK 准备工作

使用跳板机或任意 Linux 实例（需确保 MSK 安全组放行该机器，端口 **9092–9096**）。

```bash
# 网络连通性测试
telnet <MSK-broker-endpoint> 9096

# 安装 Java（如未安装）
sudo yum install -y java-17-openjdk

# 下载 & 解压 Kafka 工具
wget https://archive.apache.org/dist/kafka/4.0.0/kafka_2.13-4.0.0.tgz
tar xzf kafka_2.13-4.0.0.tgz
cd kafka_2.13-4.0.0
```

在 `config/` 目录下创建 `kafka_admin.properties`：

```properties
security.protocol=SASL_SSL
sasl.mechanism=SCRAM-SHA-512
sasl.jaas.config=org.apache.kafka.common.security.scram.ScramLoginModule required \
    username="kafka_admin" \
    password="<你的 kafka_admin 密码>";
```

---

## 7. 在 EC2 中对 MSK 集群执行 ACL 配置

> 以下命令中 `<MSK-broker>` 替换为 MSK 私有端点地址。

### 7.1 授权 kafka_admin（全权限）

```bash
bin/kafka-acls.sh \
    --bootstrap-server <MSK-broker>:9096 \
    --command-config config/kafka_admin.properties \
    --add \
    --allow-principal User:kafka_admin \
    --operation All \
    --topic '*' \
    --group '*' \
    --cluster
```

### 7.2 授权 kafka_producer（MT5 主题读写）

```bash
bin/kafka-acls.sh \
    --bootstrap-server <MSK-broker>:9096 \
    --command-config config/kafka_admin.properties \
    --add \
    --allow-principal "User:kafka_producer" \
    --operation DESCRIBE --operation READ --operation WRITE --operation CREATE --operation DELETE \
    --topic mt5- \
    --resource-pattern-type prefixed
```

### 7.3 授权 kafka_consumer（MT5 主题 & 消费组只读）

```bash
# 主题权限
bin/kafka-acls.sh \
    --bootstrap-server <MSK-broker>:9096 \
    --command-config config/kafka_admin.properties \
    --add \
    --allow-principal "User:kafka_consumer" \
    --operation DESCRIBE --operation READ \
    --topic mt5- \
    --resource-pattern-type prefixed

# 消费组权限
bin/kafka-acls.sh \
    --bootstrap-server <MSK-broker>:9096 \
    --command-config config/kafka_admin.properties \
    --add \
    --allow-principal "User:kafka_consumer" \
    --operation READ \
    --group mt5- \
    --resource-pattern-type prefixed
```

### 7.4 验证 ACL 配置

```bash
bin/kafka-acls.sh \
    --bootstrap-server <MSK-broker>:9096 \
    --command-config config/kafka_admin.properties \
    --list
```

输出中应包含：

| 用户               | 权限                                       | 资源                              |
| ------------------ | ------------------------------------------ | --------------------------------- |
| `kafka_admin`      | All                                        | `topic:*`, `group:*`, `cluster`   |
| `kafka_producer`   | Create / Read / Write / Describe / Delete  | `topic:mt5-` (prefixed)           |
| `kafka_consumer`   | Read / Describe                            | `topic:mt5-` (prefixed)           |
| `kafka_consumer`   | Read                                       | `group:mt5-` (prefixed)           |

---

## 8. 更换集群配置 & 开启公网访问

### 8.1 创建生产配置

创建新配置 `mt5-msk-release`（方式与第 2 步相同），使用以下配置：

```properties
auto.create.topics.enable=true
default.replication.factor=2    # 必须与代理数量匹配
min.insync.replicas=1
num.io.threads=8
num.network.threads=5
num.partitions=3
num.replica.fetchers=2
replica.lag.time.max.ms=30000
socket.receive.buffer.bytes=102400
socket.request.max.bytes=10485760
socket.send.buffer.bytes=102400
unclean.leader.election.enable=false
allow.everyone.if.no.acl.found=false
```

> **注意**：`allow.everyone.if.no.acl.found` 改为 `false`，确保 ACL 生效后收紧权限。

### 8.2 应用配置

进入 `mt5-kafka-cluster` → 属性 → 修改集群配置为 `mt5-msk-release`，等待生效。

![修改集群配置为 mt5-msk-release](msk-cluster-config-edit.png)

### 8.3 开启公网访问

- `mt5-kafka-cluster` → 属性 → 联网设置 → **编辑公共网络权限** → 开启，等待生效
- 修改 MSK 安全组，添加 MT5 服务器公网 IP，端口范围 **9192–9196**

---

## 完成

至此 MSK 创建和配置完成。MT5 端 Kafka Streaming 配置请参考：

- [MetaQuotes Kafka Streaming 配置文档](https://support.metaquotes.net/zh/docs/mt5/platform/administration/integration/integration_streaming/kafka_streaming)

MT5 配置时需下载 **AWS 根证书**：

1. 访问 <https://www.amazontrust.com/repository/>
2. 下载 **Starfield Services Root Certificate Authority — G2** 的 PEM 文件

![Starfield CA-G2 根证书下载](msk-starfield-ca-cert.png)
