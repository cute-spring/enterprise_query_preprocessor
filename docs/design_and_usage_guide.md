# EnterpriseQueryPreprocessor 设计思想与使用指南

这份文档的目标是帮助集成方快速理解：

1. 这个库解决什么问题
2. 它为什么这样设计
3. 如何接入到现有系统
4. 怎么用它提升实体召回和术语召回

---

## 1. 项目定位

`EnterpriseQueryPreprocessor` 是一个**纯规则、可配置、无状态、可复用**的查询预处理库。

它的职责不是直接做召回，而是作为检索前的统一前置层，输出两类关键信号：

- `recognized_entities`：告诉下游哪些内容需要精确匹配
- `processed_query`：把口语、缩写、内部叫法统一成标准术语，提升语义召回

### 核心价值

在企业知识问答、工单搜索、客服搜索、内部文档检索中，常见两种召回失败：

- 用户输入带有编码、手机号、错误码、产品编号，但向量检索对这类精准字符串不敏感
- 用户使用口语、缩写、内部叫法，和知识库里的专业术语不一致

这个库的价值在于：**把“哪些词必须精准匹配”这件事标准化，并把语义归一也统一掉。**

---

## 2. 设计思想

### 2.1 只做规则，不引入模型

我们刻意不用大模型或深度学习，原因很简单：

- 成本低
- 延迟低
- 可解释
- 可控
- 易于跨系统复用

实体识别、术语替换这类任务，本质上非常适合正则和字典规则。

### 2.2 配置与代码分离

所有实体规则和术语映射都放在 JSON 配置中：

- `configs/regex_config.json`
- `configs/term_mapping.json`
- `configs/enhance_config.json`

这样业务方修改词典时，不需要改代码，只需要改配置。

### 2.3 结构化输出优先

库不只返回“处理后的句子”，还返回结构化结果：

- 实体文本
- 实体类型
- 位置区间
- 替换记录

这样做的好处是：

- 方便下游检索系统根据实体做强制精准召回
- 方便日志和审计
- 方便做高亮和命中分析
- 方便单测和回归验证

### 2.4 流水线式处理

处理顺序是固定且可解释的：

1. 加载并校验配置
2. 抽取实体
3. 保护实体片段
4. 替换非实体部分的术语
5. 拼接增强说明
6. 输出结构化结果

这样可以保证：

- 实体不会被术语替换误改
- 非实体文本又能完成标准化

---

## 3. 当前能力边界

### 3.1 已支持

- 手机号识别
- 固话识别
- 企业错误码识别
- 产品编码识别
- 术语映射替换
- 术语增强后缀拼接
- 结构化结果输出
- 配置版本校验
- 配置注入和文件注入两种使用方式

### 3.2 不负责的事情

这个库**不直接做召回**，也不直接访问知识库。

真正的召回闭环应该在下游系统里完成：

- 先看 `recognized_entities`
- 对实体做关键词精确匹配
- 对 `processed_query` 做向量检索
- 融合排序后返回结果

---

## 4. 处理流程说明

输入：

```text
E005报错，CRM登不上怎么办
```

处理过程：

1. 识别实体 `E005`
2. 保护实体，不让它参与术语替换
3. 将 `CRM` 替换成 `客户管理系统`
4. 将 `登不上` 替换成 `登录失败`
5. 拼接增强后缀

输出：

```json
{
  "original_query": "E005报错，CRM登不上怎么办",
  "processed_query": "E005报错，客户管理系统登录失败怎么办【术语映射：CRM=客户管理系统，登不上=登录失败】",
  "recognized_entities": [
    {
      "text": "E005",
      "entity_type": "错误码",
      "start": 0,
      "end": 4,
      "rule_name": "错误码"
    }
  ],
  "term_records": [
    {"source": "CRM", "target": "客户管理系统"},
    {"source": "登不上", "target": "登录失败"}
  ]
}
```

---

## 5. 接入方式

### 5.1 文件配置方式

适合生产环境、服务启动加载、固定词典管理。

```python
from enterprise_query_preprocessor import EnterpriseQueryPreprocessor

preprocessor = EnterpriseQueryPreprocessor(
    regex_config_path="configs/regex_config.json",
    term_config_path="configs/term_mapping.json",
    enhance_config_path="configs/enhance_config.json",
)

result = preprocessor.process("E005报错，CRM登不上怎么办")
```

### 5.2 直接注入配置字典

适合单测、临时调试、动态配置场景。

```python
from enterprise_query_preprocessor import EnterpriseQueryPreprocessor

regex_config = {
    "schema_version": 1,
    "entity_rules": [
        {"name": "手机号", "regex": "1[3-9]\\d{9}", "enabled": True},
    ],
}

term_config = {
    "schema_version": 1,
    "mapping_list": [
        {"source": "登不上", "target": "登录失败", "remark": ""}
    ]
}

enhance_config = {
    "schema_version": 1,
    "enhance_style": "inline",
    "enhance_label": "术语映射",
    "enhance_prefix": "【",
    "enhance_suffix": "】",
    "enhance_label_separator": "：",
    "enhance_item_separator": "，",
    "enhance_item_template": "{source}={target}",
}

preprocessor = EnterpriseQueryPreprocessor.from_config_dicts(regex_config, term_config, enhance_config)
```

---

## 6. 典型使用场景

### 场景 A：只有实体

输入：

```text
13812345678是哪个电话
```

输出特征：

- `recognized_entities` 返回手机号
- `processed_query` 保持原文
- `term_records` 为空

业务价值：

- 下游可以直接对手机号做精确命中
- 不会被语义检索稀释

### 场景 B：只有口语/缩写

输入：

```text
系统崩了怎么处理
```

输出特征：

- 术语 `崩了` 会替换为 `系统异常`
- 自动追加术语映射说明

业务价值：

- 让口语问法对齐专业知识库术语
- 提升语义召回命中率

### 场景 C：实体 + 口语混合

输入：

```text
E005报错，CRM登不上怎么办
```

输出特征：

- `E005` 被识别为实体
- `CRM` 和 `登不上` 会标准化

业务价值：

- 实体走精准匹配
- 口语走语义召回
- 两者同时提升

### 场景 D：标准表达

输入：

```text
客户管理系统登录失败如何处理
```

输出特征：

- 保持不变
- 不会产生额外噪音

业务价值：

- 不破坏正常查询
- 保持系统稳定性

---

## 7. 推荐接入架构

### 7.1 最推荐的做法

```mermaid
flowchart LR
    A[用户 Query] --> B[EnterpriseQueryPreprocessor]
    B --> C1[recognized_entities]
    B --> C2[processed_query]
    C1 --> D1[实体精确检索]
    C2 --> D2[向量语义检索]
    D1 --> E[结果融合与重排]
    D2 --> E
    E --> F[最终答案]
```

### 7.2 为什么这样接

- `recognized_entities` 决定“必须命中什么”
- `processed_query` 决定“该怎么理解用户的语义”
- 组合起来比单纯向量检索更稳

### 7.3 建议的检索策略

1. 先从 `recognized_entities` 提取实体
2. 对实体做关键词过滤或加权
3. 对 `processed_query` 做向量召回
4. 对结果进行融合排序
5. 返回最终 chunk

---

## 8. 配置设计说明

### 8.1 `regex_config.json`

示例：

```json
{
  "schema_version": 1,
  "entity_rules": [
    {"name": "手机号", "regex": "1[3-9]\\d{9}", "enabled": true},
    {"name": "固话", "regex": "0\\d{2,3}-\\d{7,8}", "enabled": true},
    {"name": "错误码", "regex": "[A-Za-z]{1,4}\\d{1,5}|ERR-\\d+", "enabled": true},
    {"name": "产品编码", "regex": "[A-Z]{2,6}\\d{2,4}|[A-Z]+-\\d+", "enabled": true}
  ]
}
```

建议：

- 规则名尽量业务化、可读
- 一个规则只负责一类实体
- 新增规则前先补测试

### 8.2 `term_mapping.json`

示例：

```json
{
  "schema_version": 1,
  "mapping_list": [
    {"source": "登不上", "target": "登录失败", "remark": ""},
    {"source": "崩了", "target": "系统异常", "remark": ""},
    {"source": "CRM", "target": "客户管理系统", "remark": ""},
    {"source": "查不到", "target": "数据未返回", "remark": ""}
  ]
}
```

建议：

- `source` 用用户常用说法
- `target` 用知识库标准术语
- 映射尽量短，避免过度扩写

### 8.3 `enhance_config.json`

示例：

```json
{
  "schema_version": 1,
  "enhance_style": "bullet_list",
  "enhance_label": "同义归一",
  "enhance_before_items_newline": true,
  "enhance_item_template": "- {source} => {target}"
}
```

增强输出可以按系统单独配置，建议放在独立的 `enhance_config.json`：

- `enhance_label`：例如 `术语映射`、`同义归一`、`查询增强`
- `enhance_style`：`inline`、`single_line`、`multiline`、`bullet_list`、`compact`
- `enhance_item_template`：每条映射的渲染格式，例如 `{source}->{target}`
- `enhance_item_separator`：多个术语如何分隔，单行可用 `；`，多行可用 `\n`
- `enhance_before_items_newline`：多行时是否在标题后换行

几个常用预设的适用场景：

- `inline`：默认单行后缀，最适合线上检索
- `single_line`：同样是单行，但更适合显式区分“单行展示”策略
- `multiline`：逐条展开，适合调试、日志、人工查看
- `bullet_list`：和 `multiline` 类似，但默认用 `-` 作为列表项，更直观
- `compact`：只保留映射内容，不展示标题，适合想把增强信息压缩到最短的系统

这意味着不同系统可以使用同一套库，但输出形式可以不同：

- 检索系统可以偏向简洁的 inline 方式
- 诊断/调试系统可以偏向 multiline 方式
- 某些业务可以把标题从“术语映射”改成“同义归一”或“查询增强”

如果你想直接复制可用配置，请看 [examples/README.md](../examples/README.md) 里的 JSON 示例文件。

---

## 9. 常见集成模式

### 9.1 问答机器人

适合在 query 进入检索前调用。

伪代码：

```python
result = preprocessor.process(user_query)
entities = result["recognized_entities"]
query = result["processed_query"]

retrieval_candidates = search(query=query, entities=entities)
```

### 9.2 工单检索

适合对错误码、工单号、产品编码做精准定位。

建议策略：

- `recognized_entities` 进入精确过滤器
- `processed_query` 进入语义检索

### 9.3 客服搜索

适合口语化问法到标准术语的转换。

例如：

- `登不上` -> `登录失败`
- `查不到` -> `数据未返回`

### 9.4 多系统复用

如果多个系统共享同一套预处理能力，推荐：

- 保持同一份库代码
- 各系统使用自己的配置文件
- 按系统加载不同词典和规则集

---

## 10. 示例：如何在你的系统中产生价值

### 示例 1：错误码类问题

输入：

```text
E005报错怎么办
```

系统价值：

- 通过 `recognized_entities` 告诉检索系统 `E005` 必须精准匹配
- 避免向量召回忽略错误码本身

### 示例 2：手机号类问题

输入：

```text
13812345678没人接
```

系统价值：

- 识别手机号
- 下游可以直接命中包含该手机号的 chunk 或工单记录

### 示例 3：术语归一类问题

输入：

```text
CRM登不上
```

系统价值：

- `CRM` -> `客户管理系统`
- `登不上` -> `登录失败`
- 让用户口语和知识库专业术语对齐

### 示例 4：混合场景

输入：

```text
E001和CRM都登不上
```

系统价值：

- `E001` 保留给精准匹配
- `CRM` 和 `登不上` 做标准化
- 同时兼顾实体命中和语义召回

---

## 11. 如何扩展这套规则

### 11.1 增加新实体类型

只需要在 `regex_config.json` 里新增一条规则，例如：

```json
{"name": "订单号", "regex": "ORD-\\d+", "enabled": true}
```

### 11.2 增加新术语映射

在 `term_mapping.json` 里新增一条映射即可，例如：

```json
{"source": "卡住了", "target": "系统无响应", "remark": ""}
```

### 11.3 做系统级差异化

不同系统可以使用不同配置文件：

- 客服系统一套词典
- 工单系统一套词典
- 搜索平台一套词典

但底层代码保持不变。

---

## 12. 建议的使用约定

1. `recognized_entities` 作为下游精准检索的输入
2. `processed_query` 作为语义检索输入
3. 不要在下游再次随意修改实体原文
4. 配置修改后务必跑测试
5. 新增规则前先确认不会和已有规则冲突

---

## 13. 开发和验证

### 运行测试

```bash
python run_tests.py
```

### 查看结果结构

```python
result = preprocessor.process("E005报错，CRM登不上怎么办")
print(result["recognized_entities"])
print(result["processed_query"])
```

### 推荐验证方式

- 先用实体类输入测识别
- 再用口语类输入测归一
- 最后用混合场景测整体闭环

---

## 14. 总结

这个库的真正价值，不是“改写一句话”，而是把企业搜索里最关键的两件事统一下来：

1. **实体该怎么精准抓**
2. **口语该怎么标准化**

它是一个前置判断中心，也是检索系统的稳定接口层。
接入后，你的系统会更容易做到：

- 更高召回率
- 更少规则重复建设
- 更好的可解释性
- 更低的维护成本
