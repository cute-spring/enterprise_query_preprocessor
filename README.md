# EnterpriseQueryPreprocessor

`EnterpriseQueryPreprocessor` 是一个独立、可复用、可配置的企业级查询预处理工具库。
它采用纯规则实现，不依赖大模型或深度学习，只使用 Python 内置能力、正则和 JSON 配置文件。

配置会在初始化时做结构校验，解析错误会抛出 `ConfigurationError`，方便快速定位问题。
实体输出也已经结构化，返回 `text`、`entity_type`、`start`、`end`、`rule_name`，更适合日志、调试和下游检索。
增强展示策略现在独立放在 `enhance_config.json`，不同系统可以单独配置标题、单行/多行展示方式，以及每条映射的渲染模板。

如果你想快速了解“怎么接入、怎么用、怎么给系统带来价值”，请先看：

- [设计思想与使用指南](docs/design_and_usage_guide.md)
- [配置示例目录](examples/README.md)

## 它解决什么问题

企业内部知识问答在召回阶段常见两类失效：

1. 用户输入里包含手机号、错误码、产品编码等实体，但向量检索对这类精确字符串不敏感。
2. 用户使用口语、缩写、内部叫法，与知识库里的专业术语不一致。

这个工具库的作用不是直接“替代检索”，而是作为统一前置预处理层，输出两类关键结果：

- `recognized_entities`：告诉下游哪些词必须走精准匹配
- `processed_query`：把口语/缩写统一成标准术语，提升语义召回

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

result = preprocessor.process("E005报错，CRM登不上怎么办")
print(result)
```

如果你想在测试或集成里直接注入已加载配置，也可以使用：

```python
preprocessor = EnterpriseQueryPreprocessor.from_config_dicts(regex_config, term_config, enhance_config)
```

返回结构：

```json
{
  "original_query": "E005报错，CRM登不上怎么办",
  "processed_query": "E005报错，客户管理系统登录失败怎么办【术语映射：CRM=客户管理系统，登不上=登录失败】",
  "recognized_entities": ["E005"],
  "term_records": [
    {"source": "CRM", "target": "客户管理系统"},
    {"source": "登不上", "target": "登录失败"}
  ]
}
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

负责术语映射，采用 `source -> target` 形式。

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
