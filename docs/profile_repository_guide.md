# 多 Profile 配置仓接入指南

这份文档说明如何把 `EnterpriseQueryPreprocessor` 扩展为“多 profile 配置仓 + 插件式 resolver”模式。

它适合这些场景：

- 同一个代码库服务多个系统
- 不同租户/场景需要不同术语表和增强策略
- 运行时根据 `context` 决定命中的 profile
- profile 之间需要继承和覆盖

---

## 1. 推荐使用方式

当你只有一套规则时，继续使用单配置入口：

```python
EnterpriseQueryPreprocessor(
    regex_config_path="configs/regex_config.json",
    term_config_path="configs/term_mapping.json",
    enhance_config_path="configs/enhance_config.json",
)
```

当你有多套规则要按运行时切换时，使用 profile repository：

```python
from enterprise_query_preprocessor import ConfigProfileRepository, EnterpriseQueryPreprocessor

repository = ConfigProfileRepository.from_manifest_path("examples/profile_repository.json")
preprocessor = EnterpriseQueryPreprocessor.from_profile_repository(repository)
```

默认 resolver 行为如下：

- 如果 `context.profile` 或 `context.profile_name` 有值，使用它
- 否则使用 manifest 里的 `default_profile`

这样即使你没有传自定义 resolver，也能获得稳定、可预测的默认行为。

如果你同时传了 `context.profile` 和自定义 resolver，以 resolver 的返回结果为准。  
`context.profile` 只是一种默认提示，不会覆盖 resolver 的显式选择。

### `context.profile_name` 的最小示例

如果你的接入层已经有一个现成的“画像名”字段，可以直接映射到 `profile_name`：

```python
result = preprocessor.process(
    "回单崩了",
    context={
        "profile_name": "finance",
    },
)
```

这时默认 resolver 会优先使用 `finance`，不需要你在业务代码里额外写路由逻辑。

---

## 2. manifest 结构

一个 profile 仓的 manifest 建议长这样：

```json
{
  "schema_version": 1,
  "default_profile": "global",
  "profiles": {
    "global": {
      "scope_chain": ["global", "domain", "profile", "local"],
      "regex_config": { "schema_version": 1, "entity_rules": [] },
      "term_config": { "schema_version": 1, "mapping_list": [] },
      "enhance_config": { "schema_version": 1, "enhance_style": "inline" }
    },
    "customer_service": {
      "extends": "global",
      "scope_chain": ["global", "customer_service"],
      "term_config": {
        "schema_version": 1,
        "mapping_list": [
          { "source": "回单", "target": "客服回单", "scope": "customer_service", "priority": 10, "enabled": true }
        ]
      }
    }
  }
}
```

### 字段说明

- `default_profile`：没有显式指定 profile 时的默认 profile
- `profiles`：所有 profile 定义
- `extends`：可选，表示继承父 profile
- `scope_chain`：当前 profile 使用的作用域优先级链
- `regex_config`：该 profile 的实体规则
- `term_config`：该 profile 的术语词典
- `enhance_config`：该 profile 的增强展示策略
- `prompt_reminder_config`：该 profile 的 LLM prompt reminder 配置，可选

### `prompt_reminder_config` 的用途

如果你们最后还会把结果送给 LLM，可以把“容易混淆但概念不同”的术语提醒也放进 profile 仓。

例如同一个 `回单`：

- 在财务 profile 下更应该提醒成“财务回单”
- 在客服 profile 下更应该提醒成“客服回单”

这类 reminder 不改 `processed_query`，只用于最后一步 prompt 拼接。

---

## 3. resolver 怎么写

如果 `context.profile` 不够用，可以传一个 resolver：

```python
def resolver(context, repository):
    if isinstance(context, dict) and context.get("tenant") == "finance":
        return "finance"
    return repository.default_profile

preprocessor = EnterpriseQueryPreprocessor.from_profile_repository(repository, resolver)
```

resolver 的职责只应该是：

- 根据业务上下文选择 profile
- 不要直接做 query 改写
- 不要在 resolver 里写复杂规则引擎
- `term_records` 与增强后缀的展示逻辑是两回事：前者保留每次出现的替换记录，后者可以为了展示去重

### 自定义 resolver 的建议实现

```python
def resolver(context, repository):
    if not isinstance(context, dict):
        return None
    if context.get("tenant") == "finance":
        return "finance"
    if context.get("system") == "customer_service":
        return "customer_service"
    return None
```

当 resolver 返回 `None` 时，会回退到默认 resolver 逻辑。

### 自定义 resolver 的完整可运行示例

下面这个例子展示了一个最小可用的路由函数：

```python
from enterprise_query_preprocessor import ConfigProfileRepository, EnterpriseQueryPreprocessor

repository = ConfigProfileRepository.from_manifest_path("examples/profile_repository.json")


def resolver(context, repository):
    if not isinstance(context, dict):
        return None
    if context.get("tenant") == "finance":
        return "finance"
    if context.get("system") == "customer_service":
        return "customer_service"
    return None


preprocessor = EnterpriseQueryPreprocessor.from_profile_repository(repository, resolver)
result = preprocessor.process(
    "回单崩了",
    context={
        "tenant": "finance",
        "scope_chain": ["global", "finance"],
    },
)
```

这个示例的要点是：

- resolver 只负责选 profile
- query 改写仍然交给预处理器
- 当 resolver 没有命中时，会自动回退到默认规则

---

## 4. `scope_chain` 怎么理解

`scope_chain` 是当前请求参与选择的作用域优先级链。

推荐顺序：

- `global`
- `domain`
- `profile`
- `local`

调用方如果已经知道当前请求属于哪个业务线或租户，可以把更具体的作用域放在前面或按你们内部规范传入。  
当前实现会优先读取 `context["scope_chain"]`，如果没有，则使用 profile 自带的 `scope_chain`。

---

## 5. profile 继承怎么用

`extends` 用来减少重复配置。

例如：

- `global` 提供基础实体规则和词典
- `customer_service` 在 `global` 上追加客服专属术语
- `finance` 在 `global` 上追加财务专属术语

这样同一个底座可以被多个 profile 共享。

---

## 6. 使用建议

- 只有一套规则时，不要急着上 profile 仓
- 有明显的系统差异或租户差异时，再引入 repository
- 先用 `context.profile` 或 resolver 做路由
- profile 之间尽量以“追加”为主，减少覆盖冲突
