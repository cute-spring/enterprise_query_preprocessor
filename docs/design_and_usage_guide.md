# EnterpriseQueryPreprocessor 设计思想与使用指南

这份文档的目标是帮助集成方快速理解：

1. 这个库解决什么问题
2. 它为什么这样设计
3. 如何接入到现有系统
4. 怎么用它提升实体召回和术语召回
5. 如果后续要扩展歧义策略，如何先保持轻量

如果你现在只想先接入基础能力，建议先看第 4 节“处理流程说明”和第 5 节“接入方式”。
如果这已经够用，你可以先停在这里，不必继续往后看高级扩展章节。

---

## 1.1 从用户角度先看懂它

如果你是第一次接触这个库，可以先只记住一件事：

> 它不是替检索系统做召回的，它是在检索前先把 query 变得更标准、更稳定。

最常见的三个场景是：

1. 用户输入的是手机号、错误码、产品编码，必须精准命中。
2. 用户说的是口语或内部叫法，需要换成知识库标准术语。
3. 用户同时包含实体和口语，希望两类问题一起解决。

这就是为什么我们把它设计成“前置预处理层”。

---

## 1. 项目定位

`EnterpriseQueryPreprocessor` 是一个**纯规则、可配置、无状态、可复用**的查询预处理库。

它的职责不是直接做召回，而是作为检索前的统一前置层，输出两类关键信号：

- `recognized_entities`：告诉下游哪些内容需要精确匹配
- `processed_query`：把口语、缩写、内部叫法统一成标准术语，提升语义召回
- `ambiguous_terms`：显式返回同一词条的多候选歧义项

### 核心价值

在企业知识问答、工单搜索、客服搜索、内部文档检索中，常见两种召回失败：

- 用户输入带有编码、手机号、错误码、产品编号，但向量检索对这类精准字符串不敏感
- 用户使用口语、缩写、内部叫法，和知识库里的专业术语不一致

这个库的价值在于：**把“哪些词必须精准匹配”这件事标准化，并把语义归一也统一掉。**

如果你想先统一命名，再往下看实现和接入，建议先阅读 [术语体系约定](terminology.md)。
如果你更关心后续怎么把它扩展到多作用域、多上下文、多层级覆盖，请继续看 [多作用域与上下文增强方案](advanced_scope_context_roadmap.md)。
如果你希望把它升级为多 profile 配置仓，请看 [多 Profile 配置仓接入指南](profile_repository_guide.md)。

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

术语词典里的 mapping 现在还可以选配：

- `scope`：作用域名，默认 `global`
- `priority`：同源词条冲突时的优先级
- `enabled`：是否启用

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

补充说明：`term_records` 会保留每一次出现的替换记录；如果后续要拼接增强后缀，展示层可以按 `(source, target)` 去重，但这和 `term_records` 的语义是分开的。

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

### 2.5 轻量扩展优先

对于歧义处理这类更容易演进成“策略系统”的能力，当前建议保持轻量：

- 先稳定 `ambiguous_terms` 的结构化输出
- 默认保持保守，不强行替用户决策
- 如果业务需要，再由外部传入一个可选的函数式 hook

这样既不会把预处理库做重，也不会阻断后续扩展。

### 2.6 先解决什么，再解决什么

如果从接入顺序看，这个库的价值可以分成三层：

1. **最基础层**：实体识别、术语替换、增强输出
2. **常用增强层**：`identify_only`、`context`、`scope_chain`、多 profile
3. **高级扩展层**：`ambiguity_resolver`、`EntityDetectionStrategy`、自定义 loader、自定义 resolver

建议业务方先用最基础层跑通，再决定要不要继续往下看。

### 2.7 什么时候用内置规则，什么时候用策略 hook

建议把职责分开：

- `regex_config.json` 适合表达稳定、明确、可配置的模式，比如手机号、固话、错误码、产品编码
- `EntityDetectionStrategy` 适合表达需要额外上下文判断、跨字段判断、或者不方便直接写进正则的规则
- 两者可以一起用，最终由库统一合并和去重

如果你的规则只是“长什么样”，优先放进 `regex_config.json`。
如果你的规则需要看更多上下文，或者要接入外部系统/特征判断，再考虑写成策略类。

最重要的一点是：**策略 hook 是补充，不是替代**。默认行为仍然是内置规则可直接运行，用户没接策略也不应影响现有流程。

### 2.8 什么时候不该用策略 hook

下面这些情况，优先继续放在 `regex_config.json` 或已有规则层，不要先写策略类：

- 规则只是在匹配固定形态，比如纯手机号、纯错误码、固定前缀编码
- 规则可以通过少量负向关键词或边界条件解决
- 规则不需要访问外部系统、不需要复杂状态
- 规则只是某个业务方临时加的几个例外场景

如果一开始就把这些规则都写成策略类，结果通常是：

- 配置分散
- 调试成本更高
- 维护者很难看出规则本质

更稳妥的顺序是：

1. 先用内置正则和过滤规则解决
2. 再把少量“确实不适合正则”的逻辑放进策略 hook
3. 最后再考虑更复杂的组合策略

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
- 歧义结果输出
- 配置版本校验
- 配置注入和文件注入两种使用方式

### 3.2 不负责的事情

这个库**不直接做召回**，也不直接访问知识库。

真正的召回闭环应该在下游系统里完成：

- 先看 `recognized_entities`
- 对实体做关键词精确匹配
- 对 `processed_query` 做向量检索
- 融合排序后返回结果

歧义处理也遵循同样的边界：

- 库负责暴露歧义候选
- 下游或集成方根据业务上下文做最终决策
- 当前阶段不要把“理解业务”的职责塞进预处理库里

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
  ],
  "ambiguity_decisions": [],
  "ambiguous_terms": []
}
```

这里再次强调一次：`term_records` 记录的是“发生了哪些替换、发生了多少次”，而增强后缀只是“给用户看的展示摘要”，可以为了可读性去重，两者不要混用。
如果启用了 `ambiguity_resolver`，`ambiguity_decisions` 会记录 hook 的决策结果，`ambiguous_terms` 则继续保留没有被消解掉的歧义项。

### 4.1 再看几个最基础的例子

#### 例子 A：手机号

输入：

```text
13812345678是哪个电话
```

输出重点：

- `recognized_entities` 里会有手机号
- `processed_query` 基本不变

完整输出：

```json
{
  "original_query": "13812345678是哪个电话",
  "processed_query": "13812345678是哪个电话",
  "recognized_entities": [
    {
      "text": "13812345678",
      "entity_type": "手机号",
      "start": 0,
      "end": 11,
      "rule_name": "手机号"
    }
  ],
  "term_records": [],
  "ambiguity_decisions": [],
  "ambiguous_terms": []
}
```

#### 例子 B：口语问法

输入：

```text
系统崩了怎么处理
```

输出重点：

- `崩了` 会被换成 `系统异常`
- 增强说明会附在后面

完整输出：

```json
{
  "original_query": "系统崩了怎么处理",
  "processed_query": "系统系统异常怎么处理【术语映射：崩了=系统异常】",
  "recognized_entities": [],
  "term_records": [
    {
      "source": "崩了",
      "target": "系统异常"
    }
  ],
  "ambiguity_decisions": [],
  "ambiguous_terms": []
}
```

#### 例子 C：实体 + 口语

输入：

```text
E005报错，CRM登不上怎么办
```

输出重点：

- `E005` 被识别并保护
- `CRM`、`登不上` 被标准化
- 同时兼顾精准匹配和语义召回

完整输出：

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
    {
      "source": "CRM",
      "target": "客户管理系统"
    },
    {
      "source": "登不上",
      "target": "登录失败"
    }
  ],
  "ambiguity_decisions": [],
  "ambiguous_terms": []
}
```

### 4.2 返回字段说明

为了让接入方一眼看懂结果结构，这里把最常见的返回字段单独列出来：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `original_query` | string | 用户输入的原始 query，原样保留，方便审计和回放 |
| `processed_query` | string | 预处理后的 query，可能包含术语替换和增强后缀 |
| `recognized_entities` | array | 识别出的实体列表，实体是结构化对象，带位置和规则信息 |
| `term_records` | array | 每一次真实发生的术语替换记录，按出现次数保留 |
| `ambiguity_decisions` | array | 如果启用了歧义 hook，这里记录 hook 的决策过程 |
| `ambiguous_terms` | array | 仍然无法唯一决策的歧义候选项 |

如果你只是想先做最基础接入，先看这三个字段就够了：

- `processed_query`
- `recognized_entities`
- `term_records`

如果你要把它接到检索链路里，再继续关心：

- `ambiguity_decisions`
- `ambiguous_terms`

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

### 5.3 只识别不替换

如果某些系统只想识别实体，不想做术语替换和增强，可以使用：

```python
result = preprocessor.process("E005报错，CRM登不上怎么办", mode="identify_only")
```

此时：

- `processed_query` 保持原文
- `recognized_entities` 正常返回
- `term_records` 为空
- `ambiguous_terms` 为空

### 5.4 上下文驱动的作用域选择

`process()` 支持可选 `context` 入参。当前实现会读取 `context["scope_chain"]` 作为该次请求的作用域优先级链。

例如：

```python
context = {
    "system": "customer_service",
    "scenario": "search",
    "profile": "customer_service_default",
    "scope_chain": ["finance", "customer_service"],
}
```

调用方可以在自己的接入层里先把业务语义映射成 `scope_chain`，再交给库处理。

---

## 6. 一个完整的 quickstart

下面这个示例把最常见的接入动作串起来：

- 使用 profile repository 加载多套配置
- 通过 `context.profile_name` 选择目标 profile
- 传入 `scope_chain` 做作用域优先级控制
- 必要时切换到 `mode="identify_only"`

```python
from enterprise_query_preprocessor import ConfigProfileRepository, EnterpriseQueryPreprocessor

repository = ConfigProfileRepository.from_manifest_path("examples/profile_repository.json")
preprocessor = EnterpriseQueryPreprocessor.from_profile_repository(repository)

result = preprocessor.process(
    "E005报错，CRM登不上怎么办",
    context={
        "profile_name": "customer_service",
        "scope_chain": ["global", "customer_service"],
    },
)

identify_only_result = preprocessor.process(
    "E005报错，CRM登不上怎么办",
    context={"profile_name": "customer_service"},
    mode="identify_only",
)
```

这个 quickstart 的设计目标是：

- 让系统先选对 profile
- 再按该 profile 的 scope 规则完成术语标准化
- 如果某条术语存在歧义，就由 `ambiguous_terms` 显式返回
- 如果某个系统只想做实体识别，就用 `identify_only`

### 6.1 推荐的接入顺序

如果你要把它接进现有系统，建议按这个顺序做：

1. 先只接 `process(query)`
2. 再补 `context.profile_name`
3. 再补 `scope_chain`
4. 最后根据业务需要切换 `mode="identify_only"`

这样最容易验证每一层改动带来的效果。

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

### 7.4 歧义先在应用侧试跑

当前库已经支持一个轻量的可选 `ambiguity_resolver` hook。  
如果你想先验证业务策略，也可以先在应用侧用 `ambiguous_terms` 试跑，再决定要不要接库内 hook。

#### 7.4.1 30 秒最小接入

如果你只想先把它跑起来，最小写法可以这么接：

```python
from enterprise_query_preprocessor import EnterpriseQueryPreprocessor


def ambiguity_resolver(ambiguous_term, context):
    for scope in (context or {}).get("scope_chain", []):
        for candidate in ambiguous_term["candidates"]:
            if candidate["scope"] == scope:
                return {
                    "action": "replace",
                    "target": candidate["target"],
                    "reason": f"matched_scope:{scope}",
                }
    return {"action": "keep_original", "reason": "ambiguous"}


preprocessor = EnterpriseQueryPreprocessor.from_config_dicts(
    {
        "schema_version": 1,
        "entity_rules": [],
    },
    {
        "schema_version": 1,
        "mapping_list": [
            {"source": "回单", "target": "财务回单", "scope": "global", "priority": 1, "enabled": True},
            {"source": "回单", "target": "客服回单", "scope": "global", "priority": 1, "enabled": True},
        ],
    },
    {
        "schema_version": 1,
        "enhance_style": "inline",
        "enhance_label": "术语映射",
    },
)

result = preprocessor.process(
    "回单",
    context={"scope_chain": ["global"]},
    ambiguity_resolver=ambiguity_resolver,
)
```

这个最小版本的要点只有三个：

- 你提供一个函数
- 库把歧义项传给你
- 你决定是 `replace` 还是 `keep_original`

下面是一个最小应用侧模板：

```python
def choose_ambiguity(ambiguous_term, context):
    candidates = ambiguous_term["candidates"]
    if not candidates:
        return {"action": "keep_original", "reason": "no_candidates"}

    if len(candidates) == 1:
        return {
            "action": "replace",
            "target": candidates[0]["target"],
            "reason": "single_candidate",
        }

    scope_chain = (context or {}).get("scope_chain", [])
    for scope in scope_chain:
        for candidate in candidates:
            if candidate["scope"] == scope:
                return {
                    "action": "replace",
                    "target": candidate["target"],
                    "reason": f"matched_scope:{scope}",
                }

    return {
        "action": "keep_original",
        "reason": "ambiguous",
        "candidates": candidates,
    }
```

这个模板的意义是：

- 先让业务方验证策略是否有效
- 不把库立即做成重策略引擎
- 保持后续向 `ambiguity_resolver` 或更重策略框架演进的空间

### 7.5 自定义实体检测策略

如果内置正则已经能覆盖大部分场景，但你还需要额外的探测逻辑，可以实现
`EntityDetectionStrategy`，然后通过 `entity_detection_strategies` 注入。

适合它的场景通常是：

- 需要看 query 以外的外部上下文
- 需要做复杂的条件判断，而不是单纯的字符模式匹配
- 需要和多个内部/外部策略一起参与实体抽取

最小示例：

```python
from enterprise_query_preprocessor import EnterpriseQueryPreprocessor


class MyCustomStrategy:
    priority = 10

    def detect(self, query, context=None):
        token = "策略电话"
        if token not in query:
            return []
        start = query.index(token)
        return [
            {
                "text": token,
                "entity_type": "自定义实体",
                "start": start,
                "end": start + len(token),
                "rule_name": "自定义实体",
            }
        ]


preprocessor = EnterpriseQueryPreprocessor.from_config_dicts(
    {"schema_version": 1, "entity_rules": []},
    {"schema_version": 1, "mapping_list": []},
    {"schema_version": 1, "enhance_style": "inline"},
    entity_detection_strategies=[MyCustomStrategy()],
)

print(preprocessor.process("请联系策略电话")["recognized_entities"])
```

建议约定：

- 策略输出仍然遵守 `recognized_entities` 的结构化字段
- 如果策略和内置规则命中了同一片段，仍然由库统一做去重和优先级选择
- 如果没有接入策略，默认行为保持不变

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
