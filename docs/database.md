# EcomPilot 数据库 ER 图

图中列出核心字段和逻辑关联。连线表示查询关系，数据库并未对每条线建立外键。SQLite 的业务库与身份库分开保存，MySQL 在同一数据库内分表。时间戳在业务和审计中使用毫秒，账号创建和会话过期使用秒。

## 商品、素材和执行记录

~~~mermaid
erDiagram
    docs ||--o{ assets : "project"
    files ||--o{ assets : "digest"
    docs ||--o{ versions : "project"
    docs ||--o{ agent_memory : "project"
    docs o|--o{ jobs : "project"
    jobs ||--o{ stages : "job"
    stages ||--o{ attempts : "job + idx + node"
    stages ||--o{ live_events : "job + idx + node"
    stages o|--o{ meter : "后台调用"
    jobs ||--o| lineage : "job"
    stages ||--o| reused : "复用标记"
    timers o|--o{ lineage : "timer"
    hooks o|--o{ events : "hook"
    jobs ||--o{ events : "job"
    jobs ||--o| case_pairs : "A 版"
    jobs ||--o| case_pairs : "B 版"
    docs {
        string kind PK
        string id PK
        int version
        blob body
    }
    files {
        string digest PK
        string ext
        blob body
    }
    assets {
        int id PK
        string project
        string sku
        string digest
        string kind
    }
    jobs {
        string id PK
        string project
        string status
        blob snapshot
        bigint created
    }
    stages {
        string job PK
        int idx PK
        string node PK
        string status
        blob ins
        blob outs
    }
    attempts {
        string job
        int idx
        string node
        int num
        string err
    }
    lineage {
        string job PK
        string parent
        string timer
        int reused
    }
    agent_memory {
        string project PK
        string sku PK
        string slot PK
        string body
    }
    events {
        string hook PK
        string event PK
        string job
    }
    case_pairs {
        string a PK
        string b UK
    }
~~~

docs 中 kind 为 projects 的记录对应商品或批次，previous 保存先前快照。文件按内容摘要去重，assets 保存业务归属。阶段由任务、商品行序号和节点标识共同定位。meter 也记录没有后台任务的前台调用，prices 配置模型单价。Webhook 事件依靠 hook 与 event 联合主键去重。

## 身份、凭证和操作审计

~~~mermaid
erDiagram
    accounts ||--o{ sessions : "uid"
    accounts o|..o{ audit_events : "用户名快照"
    accounts {
        string id PK
        string username UK
        string role
        int active
        blob salt
        blob verifier
    }
    sessions {
        string jti PK
        string uid FK
        bigint expires
    }
    audit_events {
        bigint id PK
        bigint stamp
        string trace UK
        string actor
        string role
        string action
        string target
        string method
        int status
        bigint elapsed
    }
    vault {
        string id PK
        string name UK
        string site
        blob secret
    }
~~~

审计记录操作发生时的用户名和角色。匿名访问及 Webhook 可没有对应成员。审计不保存密码、JWT、请求正文或异常原文。凭证属于共享工作空间。业务库导出不包含账号、会话和审计表。

[MySQL 表定义](../backend/mysql.sql) · [SQLite 商品与素材表](../storage.py) · [任务表](../jobs.py) · [身份与审计表](../backend/identity.py)
