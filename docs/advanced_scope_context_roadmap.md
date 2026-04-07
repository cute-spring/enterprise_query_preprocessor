# 多作用域与上下文增强方案

本文档记录 `EnterpriseQueryPreprocessor` 在大规模、多系统、多场景环境下的进一步演进方案。
其中的核心能力已经在当前版本里按轻量方式落地，文档保留作为设计约定和后续演进参考。

它聚焦 5 个增强点：

1. 词典配置增加 `scope`
2. `process()` 增加 `context` 入参
3. 输出增加歧义信息
4. 引入词典层级覆盖
5. 支持“只识别不替换”

这 5 个增强的共同目标是：

- 让术语体系不绑定组织结构
- 让不同系统、不同场景可以复用同一套底座
- 在保持纯规则和轻量化的前提下，提升可解释性和可扩展性

---

## 1. 为什么需要这组增强

当前版本已经可以解决：

- 实体识别与保护
- 术语映射替换
- 增强后缀拼接
- 结构化输出

但当项目扩展到多个部门、多个业务线、多个租户、多个查询系统时，会出现新的问题：

1. 同一个词在不同场景里的含义不一样。
2. 同一份词典不适合所有系统。
3. 有些请求只想识别实体，不想改写 query。
4. 某些术语可能有歧义，不能强行替换。

因此需要把“规则范围”“请求上下文”“歧义信息”“覆盖顺序”“处理模式”拆开设计。

---

## 2. 总体设计原则

### 2.1 仍然保持纯规则

这组增强不引入大模型，不引入深度学习。
所有选择逻辑仍然基于：

- JSON 配置
- 正则规则
- 字典映射
- 上下文字段

### 2.2 保持轻量

增强后的库仍然只做前置预处理，不直接做召回。

它负责告诉下游：

- 哪些是实体
- 哪些词已经标准化
- 哪些词存在歧义
- 哪套规则生效了
- 是否只识别不替换

### 2.3 配置与代码继续分离

建议把能力拆成三份配置：

- `regex_config.json`：实体规则
- `term_mapping.json`：术语词典
- `enhance_config.json`：增强展示策略

如果后续引入作用域和上下文，可以继续扩展词典 schema，而不必把逻辑写死在代码中。

---

## 3. 增强 1：词典配置增加 `scope`

### 3.1 设计目标

`scope` 用来表达“这条术语或规则适用到哪里”。

它不是组织结构专用名词，也不是部门名，而是一个通用的配置适用边界。

### 3.2 推荐语义

建议将 `scope` 理解为：

- 全局适用
- 领域适用
- 画像适用
- 局部适用

### 3.3 示例配置

```json
{
  "schema_version": 2,
  "mapping_list": [
    {
      "source": "回单",
      "target": "支付回单",
      "scope": "finance",
      "priority": 100,
      "enabled": true
    },
    {
      "source": "回单",
      "target": "客服回单",
      "scope": "customer_service",
      "priority": 90,
      "enabled": true
    },
    {
      "source": "回单",
      "target": "业务回单",
      "scope": "global",
      "priority": 10,
      "enabled": true
    }
  ]
}
```

### 3.4 实现建议

词典加载时，不再把所有 mapping 视为同一层。
而是根据 `scope`、`priority` 和 `enabled` 做预处理：

1. 先按 `enabled` 过滤
2. 再按当前请求命中的 `scope` 过滤
3. 再按 `priority` 排序
4. 同一 `source` 的多条规则按优先级决策

### 3.5 价值

- 同一个词在不同系统里可解释为不同含义
- 规则不再是全局单例视角
- 方便未来做多租户、多场景、多产品线复用

---

## 4. 增强 2：`process()` 增加 `context` 入参

### 4.1 设计目标

`context` 是运行时上下文，表示这次请求来自哪里、属于什么场景、应优先命中哪套规则。

### 4.2 推荐形态

```python
result = preprocessor.process(
    "E005报错，回单查不到",
    context={
        "system": "customer_service",
        "scenario": "search",
        "profile": "customer_service_default",
        "tenant": "finance",
        "locale": "zh-CN",
    },
)
```

### 4.3 `context` 应该怎么用

建议只做三件事：

1. 选择当前 profile 或 scope
2. 消解歧义术语
3. 记录命中的上下文信息，方便审计和排障

### 4.4 谁来提供 context 的映射逻辑

这个逻辑应该由调用方或集成方负责。

原因很简单：

- 不同系统的上下文语义不同
- 不同公司对 system、tenant、scenario 的定义不同
- 底层库不适合硬编码业务路由规则

因此推荐的边界是：

- 库定义 `context` 的字段契约
- 用户或上层系统决定这些字段如何生成

### 4.5 示例

```python
context = {
    "system": "crm",
    "scenario": "query",
    "profile": "crm_query",
    "tenant": "north_region",
    "locale": "zh-CN",
}
```

在这个 context 下：

- `回单` 可能被解释为客服回单
- `工单` 可能被解释为 CRM 工单
- 术语替换和输出增强都可以使用更贴近该系统的规则集

### 4.6 价值

- 让同一套库适配不同系统
- 避免把业务词典做成全局唯一答案
- 提升歧义消解能力

---

## 5. 增强 3：输出增加歧义信息

### 5.1 设计目标

不要把所有可能歧义都强行替换掉。

对于同一个 `source`，如果多个 `scope` 下都有候选 `target`，应把歧义显式返回给调用方。

### 5.2 建议输出结构

```json
{
  "original_query": "查回单怎么办",
  "processed_query": "查回单怎么办",
  "recognized_entities": [],
  "term_records": [],
  "ambiguous_terms": [
    {
      "source": "回单",
      "matched_scope": null,
      "candidates": [
        {
          "target": "支付回单",
          "scope": "finance",
          "priority": 100
        },
        {
          "target": "客服回单",
          "scope": "customer_service",
          "priority": 90
        }
      ]
    }
  ]
}
```

### 5.3 何时产生歧义信息

以下情况可以标记为歧义：

- 同一个 source 命中多个不同 scope 的候选
- context 不足以唯一决定 target
- 规则优先级相同且无上下文约束

### 5.4 下游怎么用

调用方可以根据 `ambiguous_terms` 决定：

- 继续走原始 query 检索
- 选择某个候选 target
- 人工规则兜底
- 做更严格的过滤

### 5.5 价值

- 提升可解释性
- 避免误替换
- 给下游保留决策空间

---

## 6. 增强 4：引入词典层级覆盖

### 6.1 设计目标

让更具体的规则覆盖更通用的规则。

这和 JVM class loader 的层级加载思路类似，但这里不绑定任何具体运行时。

### 6.2 推荐层级

建议采用中性表达：

- `global scope`
- `domain scope`
- `profile scope`
- `local scope`

### 6.3 覆盖规则

推荐优先级如下：

1. `local`
2. `profile`
3. `domain`
4. `global`

如果同一层内还有冲突，再按 `priority` 决策。

### 6.4 示例

```json
[
  {
    "source": "报表",
    "target": "通用报表",
    "scope": "global",
    "priority": 10
  },
  {
    "source": "报表",
    "target": "财务报表",
    "scope": "domain",
    "priority": 50
  },
  {
    "source": "报表",
    "target": "经营报表",
    "scope": "profile",
    "priority": 80
  }
]
```

如果当前 `context.profile = "finance_dashboard"`，那么：

- `profile` 级别优先
- 其次是 `domain`
- 再其次是 `global`

### 6.5 价值

- 能表达企业级规则覆盖关系
- 避免所有词都塞进一个全局词典
- 更容易分域、分场景治理

---

## 7. 增强 5：支持“只识别不替换”

### 7.1 设计目标

有些系统只需要知道 query 里有哪些实体，不需要做任何文本改写。

例如：

- 纯检索系统只要实体过滤
- 审计系统只要识别记录
- 上游已经做好语义标准化，不希望二次改写

### 7.2 推荐模式

增加一个运行模式，例如：

- `mode = "full"`：识别 + 替换 + 增强
- `mode = "identify_only"`：只识别，不替换

或者增加布尔开关：

- `replace_terms = true / false`
- `append_enhancement = true / false`

### 7.3 输出示例

```json
{
  "original_query": "E005报错，CRM登不上怎么办",
  "processed_query": "E005报错，CRM登不上怎么办",
  "recognized_entities": [
    {
      "text": "E005",
      "entity_type": "错误码",
      "start": 0,
      "end": 4,
      "rule_name": "错误码"
    }
  ],
  "term_records": [],
  "ambiguous_terms": []
}
```

这个模式下：

- 实体仍然被识别和保护
- 术语不做替换
- 增强后缀不拼接

### 7.4 适用场景

- 只做实体关键词检索
- 只做日志分析
- 上游系统已经做过 query rewrite
- 某些系统不希望 query 被二次加工

### 7.5 价值

- 提升库的通用性
- 满足不同系统对预处理强度的差异化需求
- 不必为了识别实体而强行接受改写

---

## 8. 推荐的整体处理流程

当这 5 个增强都落地后，推荐处理流程如下：

```mermaid
flowchart TD
    A["输入 query + context"] --> B["选择 profile / scope"]
    B --> C["加载层级词典"]
    C --> D["抽取实体"]
    D --> E["判断是否只识别不替换"]
    E -->|是| F["保留原文，输出识别结果"]
    E -->|否| G["对非实体文本做术语替换"]
    G --> H["判断歧义项"]
    H --> I["生成增强输出"]
    I --> J["返回结构化结果"]
```

---

## 9. 推荐的最小实现边界

如果要保持项目轻量，建议先做到以下最小版本：

1. `context` 只接受普通字典
2. `scope` 只在词典中作为字符串字段
3. `ambiguous_terms` 只输出候选，不强制做复杂推理
4. `identify_only` 作为简单运行模式
5. 词典层级先采用固定优先级，不引入复杂插件系统

这样既能满足大公司多系统复用，又不会让库变得过重。

---

## 10. 推荐的落地顺序

如果按实施优先级排列，建议如下：

1. 先加 `scope`
2. 再加 `context`
3. 再补 `identify_only`
4. 然后输出 `ambiguous_terms`
5. 最后引入层级覆盖

这个顺序的好处是：

- 每一步都可单独验证
- 对现有系统侵入最小
- 可以逐步接入，不需要一次性大改

---

## 11. 一句话总结

这 5 个增强的本质，不是给库加更多“规则”，而是把规则从“全局统一答案”升级成“可按作用域、上下文、层级和模式选择的规则体系”。

它让 `EnterpriseQueryPreprocessor` 更适合作为企业级、跨系统、可长期演进的前置预处理底座。

---

## 12. 实现对照表

下面这张表把“当前是否已经实现”“默认实现在哪里”“用户如何扩展”“后续还缺什么”直接对齐，方便做架构评审和接入确认。

| 能力 | 当前状态 | 默认实现 | 扩展接口 | 备注 |
|---|---|---|---|---|
| 词典配置增加 `scope` | 已实现 | `term_mapping.json` 中每条 mapping 默认 `scope=global`，并支持 `priority` / `enabled` | 通过词典配置字段扩展 | 当前已按 `scope_chain` + `priority` 做选择 |
| `process()` 增加 `context` | 已实现 | `process(query, context=None, mode="full")` 支持普通字典上下文 | 调用方自己生成 `context` 内容 | 当前支持 `scope_chain`、`profile` / `profile_name` |
| 输出增加歧义信息 | 已实现 | `ambiguous_terms` 会显式返回候选项 | 下游系统可根据歧义项自行决策 | 库只负责暴露歧义，不替业务拍板 |
| 引入词典层级覆盖 | 已实现 | 固定优先级为 `local > profile > domain > global` | 通过 `context.scope_chain` 或 profile 级配置调整顺序 | 适合多系统、多场景复用 |
| 只识别不替换 | 已实现 | `mode="identify_only"` 保留原文，仅返回实体识别结果 | 调用方按需选择模式 | 适合纯实体检索、审计、上游已 rewrite 的系统 |
| 多 profile 配置仓 | 已实现 | `default_profile_resolver` 优先读 `context.profile` / `context.profile_name`，再回退默认 profile | `profile_resolver` 可调用函数 | 这是轻量版插件式扩展，不是复杂插件框架 |
| profile 继承 | 已实现 | `extends` 支持父 profile 继承 | profile manifest 配置扩展 | 适合共享底座 + 局部覆盖 |
| 结构化结果输出 | 已实现 | 返回 `recognized_entities` / `term_records` / `ambiguous_terms` | 下游可直接消费结构化结果 | 更利于日志、审计、调试和召回融合 |

### 12.1 当前已经完成但不是“重框架”的部分

当前实现已经把接口预留出来了，但还没有做成更重的企业级策略框架：

- `context` 仍然是普通 `dict`，不是强类型上下文对象
- `profile_resolver` 仍然是函数式扩展点，不是插件注册中心
- `scope_chain` 目前是固定优先级策略，不是可插拔策略树
- 歧义消解目前只负责显式暴露候选，不负责复杂推理或自动决策

### 12.2 适合当前版本的使用方式

如果你想快速接入，推荐直接使用当前版本已经提供的默认实现：

1. 单系统先用 `EnterpriseQueryPreprocessor(...)`
2. 多 profile 场景用 `ConfigProfileRepository.from_manifest_path(...)`
3. 需要业务路由时传 `profile_resolver`
4. 需要只识别时传 `mode="identify_only"`
5. 需要按作用域选词时在 `context` 中传 `scope_chain`

这样可以在不引入复杂插件系统的前提下，满足大多数企业级接入需求。

---

## 13. 轻量歧义扩展方案

如果后续要让用户自定义歧义处理策略，建议先保持轻量，不要一开始就上完整策略框架。
当前版本已经支持一个可选的函数式 `ambiguity_resolver` hook，但默认行为仍然是保守的，不会因为 hook 不存在而改变现有流程。

### 13.1 推荐的最小版本

只保留三件事：

1. 稳定的 `ambiguous_terms` 输出结构
2. 一个可选的函数式 hook
3. 保守默认行为

推荐形态可以先保持为：

```python
def ambiguity_resolver(ambiguous_term, context):
    # 返回 None 表示不接管，走默认逻辑
    return None
```

### 13.2 默认行为

默认策略建议保持为：

- 有歧义就显式返回
- 不强行替用户决策
- 不默认替换歧义词

这样库仍然保持轻量，同时下游系统拥有足够的决策空间。

### 13.3 为什么这个版本足够轻

- 不需要插件注册中心
- 不需要多层策略链
- 不需要复杂决策模型
- 不会把预处理库做成策略引擎

### 13.4 为什么它又不限制未来扩展

因为它只在接口层留了一个很薄的缝：

- 现在可以是单个 callable hook
- 以后可以平滑演化成多个 hook
- 再往后也可以升级成策略对象或注册中心

### 13.5 适合当前阶段的接入建议

如果你现在就要接入，推荐：

1. 继续使用当前的 `ambiguous_terms` 输出
2. 如果有特殊场景，传一个可选 `ambiguity_resolver`
3. 如果暂时不想接库内 hook，也可以先用应用侧模板试跑策略
4. 默认不传 resolver，让库维持保守行为

这和 `profile_resolver` 的思路类似，都是“默认可用、需要时再扩展”。
