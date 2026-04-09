# EnterpriseQueryPreprocessor

`EnterpriseQueryPreprocessor` 是一个独立、可复用、可配置的企业级查询预处理工具库。
它采用纯规则实现，不依赖大模型或深度学习，只使用 Python 内置能力、正则和 JSON 配置文件。

配置会在初始化时做结构校验，解析错误会抛出 `ConfigurationError`，方便快速定位问题。
实体输出也已经结构化，返回 `text`、`entity_type`、`start`、`end`、`rule_name`，更适合日志、调试和下游检索。
增强展示策略现在独立放在 `enhance_config.json`，不同系统可以单独配置标题、单行/多行展示方式，以及每条映射的渲染模板。
我们已经把这套项目术语统一为中性命名：

- `scope`：配置适用边界
- `profile`：一组可复用的配置方案
- `context`：运行时上下文
- `mode`：处理模式，例如 `full` 或 `identify_only`

详细定义见 [术语体系约定](docs/terminology.md)。

## 为什么需要它

在企业内部搜索、问答和工单系统里，用户常常会同时遇到两类问题：

1. **实体类问题**：手机号、错误码、产品编码、订单号这类词，必须精准命中。
2. **口语类问题**：用户说“登不上”“崩了”“查不到”，但知识库里写的是“登录失败”“系统异常”“数据未返回”。

如果只靠向量检索，第一类问题不稳；如果只靠关键词规则，第二类问题又不自然。

`EnterpriseQueryPreprocessor` 的作用就是先做一层统一预处理，把这两个问题都前置解决掉：

- 先识别实体并保护实体原文
- 再把口语/缩写统一成标准术语
- 最后输出给下游检索系统一个更干净、更稳定的 query

你可以把它理解成：**给检索系统提供一个更标准的入口**，而不是直接替检索系统做召回。

## 快速开始

如果你只想先判断“够不够用”，先看这一段就够了。

```python
from enterprise_query_preprocessor import EnterpriseQueryPreprocessor

preprocessor = EnterpriseQueryPreprocessor(
    regex_config_path="configs/regex_config.json",
    term_config_path="configs/term_mapping.json",
    enhance_config_path="configs/enhance_config.json",
)

result = preprocessor.process("E005报错，CRM登不上怎么办")
print(result["processed_query"])
print(result["recognized_entities"])
```

默认行为已经可以直接覆盖大多数基础场景：

- 实体会被识别并保护
- 口语/缩写会被标准化
- 结果会自动附带增强后缀
- 如果你只想识别实体，可以传 `mode="identify_only"`

如果这已经够用，你就可以先停在这里，不用继续往下看。

## 最基础功能

如果你只关心“这个库最基础能做什么”，答案很简单：

- **实体识别**：把手机号、错误码、产品编码识别出来
- **实体保护**：识别出来的实体不会被术语替换改坏
- **术语归一**：把“登不上”“崩了”“查不到”这类口语替换成标准说法
- **增强输出**：自动拼接一段术语映射说明，便于调试和审计
- **只识别不替换**：如果你只想拿实体，不想改写 query，也可以

这五件事，已经覆盖了很多系统的第一阶段需求。

## 最基础例子

### 例子 1：只有实体

输入：

```text
13812345678是哪个电话
```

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

这适合直接做精确匹配。

### 例子 2：只有口语

输入：

```text
系统崩了怎么处理
```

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

这适合把口语问法对齐到知识库标准术语。

### 例子 3：实体 + 口语

输入：

```text
E005报错，CRM登不上怎么办
```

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

这适合实体精确匹配和语义召回一起用。

## 返回字段说明

基础接口返回的是一个结构化 JSON 对象，常见字段含义如下：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `original_query` | string | 用户输入的原始 query，原样保留 |
| `processed_query` | string | 预处理后的 query，可能包含术语替换和增强后缀 |
| `recognized_entities` | array | 识别出的实体列表，每个实体都带位置和规则信息 |
| `term_records` | array | 实际发生过的术语替换记录，保留每次出现 |
| `ambiguity_decisions` | array | 如果启用了歧义 hook，这里记录 hook 的决策结果 |
| `ambiguous_terms` | array | 仍然没有被唯一消歧的歧义候选项 |

如果你只想看最基础的调用结果，通常重点关注这三个字段就够了：

- `processed_query`
- `recognized_entities`
- `term_records`

如果你要把它接到 Google Cloud Discovery Engine 上，可以直接用
[`enterprise_query_preprocessor/discoveryengine_adapter.py`](/Users/gavinzhang/ws-ai-recharge-2026/enterprise_query_preprocess/enterprise_query_preprocessor/discoveryengine_adapter.py)
把结果拆成三层：

- `recognized_entities` -> `filter` / `boost`
- `term_records` -> `synonym controls`
- `processed_query` -> `SearchRequest.query`

对应示例在 [`examples/discoveryengine_integration_example.py`](/Users/gavinzhang/ws-ai-recharge-2026/enterprise_query_preprocess/examples/discoveryengine_integration_example.py)。

如果你想继续了解“怎么接入、怎么用、怎么给系统带来价值”，再看下面这些进阶章节。

## 进阶功能（按需查看）

- [设计思想与使用指南](docs/design_and_usage_guide.md)
- [术语体系约定](docs/terminology.md)
- [多作用域与上下文增强方案](docs/advanced_scope_context_roadmap.md)
- [多 Profile 配置仓接入指南](docs/profile_repository_guide.md)
- [自定义配置加载器集成指南](docs/custom_config_loader_integration_guide.md)
- [配置示例目录](examples/README.md)

如果你想快速判断“当前能力有没有默认实现、有没有扩展接口、还有哪些只是轻量版落地”，也可以直接看 [多作用域与上下文增强方案](docs/advanced_scope_context_roadmap.md) 末尾的实现对照表。

一句话概括当前状态：

- `scope`、`context`、`ambiguous_terms`、`identify_only`、层级覆盖、多 profile 仓都已经有了默认实现
- `ambiguity_resolver` 这个轻量 hook 也已经支持，可以让调用方按需处理歧义项
- `EntityDetectionStrategy` 这个轻量策略接口也已经支持，可以让调用方插拔自定义实体检测逻辑
- `context` 和 `profile_resolver` 也都预留了扩展接口
- 还没有做成更重的插件化策略框架，当前版本保持的是轻量 callable hook 和普通 `dict` 上下文

建议优先级也很简单：

- 只要规则能稳定写成正则或少量边界过滤，就优先放在 `regex_config.json`
- 只有当规则需要外部上下文、额外系统判断、或者明显不适合正则时，再挂 `EntityDetectionStrategy`
- 策略 hook 是补充，不是替代，默认不接策略也应保持现有行为不变

## 它解决什么问题

企业内部知识问答在召回阶段常见两类失效：

1. 用户输入里包含手机号、错误码、产品编码等实体，但向量检索对这类精确字符串不敏感。
2. 用户使用口语、缩写、内部叫法，与知识库里的专业术语不一致。

这个工具库的作用不是直接“替代检索”，而是作为统一前置预处理层，输出两类关键结果：

- `recognized_entities`：告诉下游哪些词必须走精准匹配
- `processed_query`：把口语/缩写统一成标准术语，提升语义召回
- `ambiguous_terms`：显式返回同一词条的多候选歧义项

## 它不解决什么

它本身不负责召回，也不直接访问知识库。

对于实体类问题，真正的闭环是：

1. 工具库识别实体
2. 下游检索层对实体做关键词精确匹配
3. 向量检索负责语义部分
4. 两类结果融合重排

也就是说，这个库负责“告诉系统该精准抓谁”，而不是替检索引擎完成召回。

## 核心接口

```python
from enterprise_query_preprocessor import EnterpriseQueryPreprocessor

preprocessor = EnterpriseQueryPreprocessor(
    regex_config_path="configs/regex_config.json",
    term_config_path="configs/term_mapping.json",
    enhance_config_path="configs/enhance_config.json",
)

result = preprocessor.process(
    "E005报错，CRM登不上怎么办",
    context={
        "system": "crm",
        "scenario": "search",
        "profile": "crm_search",
        "scope_chain": ["global", "domain", "profile", "local"],
    },
)
print(result)
```

如果你想在测试或集成里直接注入已加载配置，也可以使用：

```python
preprocessor = EnterpriseQueryPreprocessor.from_config_dicts(regex_config, term_config, enhance_config)
```

如果你需要多 profile 配置仓和运行时路由，可以使用：

```python
from enterprise_query_preprocessor import ConfigProfileRepository, EnterpriseQueryPreprocessor

repository = ConfigProfileRepository.from_manifest_path("examples/profile_repository.json")
preprocessor = EnterpriseQueryPreprocessor.from_profile_repository(repository)
```

如果你想直接从三份配置字典构造一个“单 profile 仓”，可以使用：

```python
preprocessor = EnterpriseQueryPreprocessor.from_profile_configs(
    regex_config,
    term_config,
    enhance_config,
)
```

默认 resolver 会先读取 `context.profile` 或 `context.profile_name`，没有时回退到 `default_profile`。如果你需要自定义路由逻辑，可以传入 resolver 函数，详见 [多 Profile 配置仓接入指南](docs/profile_repository_guide.md)。

返回结构：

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

如果你不想改 `processed_query`，只想为最后一步 LLM prompt 拼接补充提醒信息，可以在 `process(...)` 之后额外构建 `prompt_reminders`：

```python
from enterprise_query_preprocessor import (
    EnterpriseQueryPreprocessor,
    attach_prompt_reminders,
    load_prompt_reminder_config,
    render_prompt_reminders,
)

preprocessor = EnterpriseQueryPreprocessor(
    regex_config_path="configs/regex_config.json",
    term_config_path="configs/term_mapping.json",
    enhance_config_path="configs/enhance_config.json",
)

result = preprocessor.process("E005报错，CRM登不上怎么办", context={"profile_name": "default"})
reminder_config = load_prompt_reminder_config("configs/prompt_reminder_config.json")
enriched = attach_prompt_reminders(result, reminder_config, context={"profile_name": "default"})

print(enriched["prompt_reminders"])
print(render_prompt_reminders(enriched["prompt_reminders"]))
```

示例输出：

```json
[
  {
    "type": "concept_disambiguation",
    "term": "CRM",
    "canonical_name": "客户管理系统",
    "message": "CRM 指客户管理系统，不要与 SRM 混淆。",
    "confusable_with": ["SRM"]
  }
]
```

这里的 `prompt_reminders` 只服务最后一步 prompt 拼接，不参与 query 改写，也不会改变基础 `process(...)` 的返回语义。
如果同一轮命中了多条 reminder，可以通过 `priority` 控制注入顺序，并用 `max_prompt_reminders` 做上限截断，避免 prompt 过长。

如果你已经在用 multi-profile repository，也可以把 `prompt_reminder_config` 放进 profile manifest，让不同 profile 自动加载不同 reminder 规则：

```python
from enterprise_query_preprocessor import ConfigProfileRepository, EnterpriseQueryPreprocessor

repository = ConfigProfileRepository.from_manifest_path("examples/profile_repository.json")
preprocessor = EnterpriseQueryPreprocessor.from_profile_repository(repository)

context = {"profile_name": "finance"}
result = preprocessor.process("回单崩了", context=context)
enriched = preprocessor.attach_prompt_reminders(result, context=context)
```

这样 reminder 会跟随 profile 一起切换，不需要调用方手动再挑选 reminder 配置。
如果你显式传了 `reminder_config`，它会优先于 profile 里的默认 reminder 配置。

如果你希望一步拿到带 reminder 的结果，也可以直接在 `process(...)` 打开开关：

```python
result = preprocessor.process(
    "回单崩了",
    context={"profile_name": "finance"},
    include_prompt_reminders=True,
)
print(result["prompt_reminders"])
```

```python
result = preprocessor.process(
    "CRM和回单都要看",
    context={"profile_name": "finance"},
    include_prompt_reminders=True,
    max_prompt_reminders=1,
)
```

在单配置模式下，开启开关时需要显式传 `reminder_config`：

```python
result = preprocessor.process(
    "E005报错，CRM登不上怎么办",
    include_prompt_reminders=True,
    reminder_config=load_prompt_reminder_config("configs/prompt_reminder_config.json"),
)
```

`term_records` 会按出现次数保留每一条替换记录；如果后续要拼接增强后缀，展示层可以按 `(source, target)` 做去重，但不要把它和 `term_records` 混为同一个语义。
如果启用了 `ambiguity_resolver`，`ambiguity_decisions` 会记录 hook 的决策结果，`ambiguous_terms` 则仍保留未被处理的歧义项。

如果你只想识别实体、不做替换，可以使用：

```python
result = preprocessor.process("E005报错，CRM登不上怎么办", mode="identify_only")
```

如果你需要在内置规则之外再挂一层自己的实体检测逻辑，可以实现
`EntityDetectionStrategy`，再通过 `entity_detection_strategies` 注入：

```python
from enterprise_query_preprocessor import EnterpriseQueryPreprocessor


class MyCustomStrategy:
    priority = 10

    def detect(self, query, context=None):
        if "策略电话" not in query:
            return []
        start = query.index("策略电话")
        return [
            {
                "text": "策略电话",
                "entity_type": "自定义实体",
                "start": start,
                "end": start + len("策略电话"),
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

## 配置文件

### `configs/regex_config.json`

负责实体识别规则，支持：

- 手机号
- 固话
- 企业错误码
- 产品编码

你可以按需增删规则，只要保持 JSON 结构即可。
所有配置文件都需要 `schema_version`，当前版本是 `1`。

### `configs/term_mapping.json`

负责术语映射，采用 `source -> target` 形式，并可选携带：

- `scope`: 作用域名，默认 `global`
- `priority`: 同词冲突时的优先级
- `enabled`: 是否启用

示例：

- `登不上` -> `登录失败`
- `崩了` -> `系统异常`
- `CRM` -> `客户管理系统`
- `查不到` -> `数据未返回`

### `configs/enhance_config.json`

负责增强展示策略，支持：

- `enhance_label`: 显示标题，比如 `术语映射`、`同义归一`、`查询增强`
- `enhance_style`: `inline`、`single_line`、`multiline`、`bullet_list`、`compact`
- `enhance_item_template`: 每条映射的渲染格式，比如 `{source}->{target}`
- `enhance_item_separator`: 单行逗号/分号分隔或多行换行分隔

推荐理解方式：

- `inline`: 常规单行展示
- `single_line`: 更明确的单行展示，常用于简洁查询后缀
- `multiline`: 标题后换行，逐条展开
- `bullet_list`: 适合调试和人工查看
- `compact`: 保留框架但不显示标题，输出最短

### `configs/prompt_reminder_config.json`

负责生成最终 LLM prompt 的提醒信息，不改写 query。每条 reminder 只保留：

- `type`
- `term`
- `canonical_name`
- `message`
- `confusable_with`

推荐把这类配置用于“名字相近但概念不同”的内部产品、系统或业务对象。

### `process(query, context, mode)`

处理器默认使用全量模式 `full`。如果某些系统只想做实体识别，可以传入 `mode="identify_only"`。

`context` 是运行时上下文，当前实现支持一个可选的 `scope_chain`，用于指定当前请求参与决策的作用域优先级，例如：

```python
context = {
    "system": "crm",
    "scenario": "search",
    "profile": "crm_search",
    "scope_chain": ["global", "domain", "profile", "local"],
}
```

如果你在自己的接入层已经做了系统到作用域的映射，也可以把该映射结果预先放进 `scope_chain`。

## 典型场景

### 1. 仅实体

输入：

```text
13812345678是哪个电话
```

输出：

- `recognized_entities`: `["13812345678"]`
- `processed_query`: 原文保持不变

适合下游做手机号或编码的精确匹配。

### 2. 仅口语/缩写

输入：

```text
系统崩了怎么处理
```

输出：

- 术语替换为标准表达
- 自动拼接术语映射说明

适合增强语义召回。

### 3. 实体 + 口语混合

输入：

```text
E005报错，CRM登不上怎么办
```

输出：

- `E005` 被识别为实体并保留
- `CRM`、`登不上` 被标准化
- 兼顾精准匹配和语义召回

## 推荐检索接入方式

对于实体类问题，建议下游检索层使用混合策略：

1. 先读 `recognized_entities`
2. 对实体做精确关键词检索
3. 对 `processed_query` 做向量检索
4. 融合结果后重排

这比单纯依赖向量检索更稳，尤其适合错误码、产品编码、手机号、工单号这类场景。

## 本地运行

### 安装为本地包

```bash
pip install -e .
```

### 运行测试

```bash
python run_tests.py
```

或者：

```bash
python -m unittest discover -s tests -v
```

### 代码结构

- `enterprise_query_preprocessor/preprocessor.py`：核心实现
- `configs/regex_config.json`：实体规则
- `configs/term_mapping.json`：术语映射
- `configs/enhance_config.json`：增强展示策略
- `tests/test_enterprise_query_preprocessor.py`：单元测试

## 设计原则

- 纯规则，不依赖模型
- 配置与代码分离
- 无状态、可单例
- 适合多系统复用
- 毫秒级处理
- 返回结构化结果，便于单测和集成

## 适合谁用

- 企业知识库问答
- 工单检索
- 运营/客服搜索
- 内部文档召回
- 任何需要“实体精确匹配 + 术语标准化”的系统
