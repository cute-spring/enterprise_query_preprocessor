# 自定义配置加载器集成指南

这份指南面向需要把 `EnterpriseQueryPreprocessor` 接入自有配置中心、数据库、YAML/JSON 仓库或任意内部规则平台的集成方。

它解决的不是“库内部怎么读配置”，而是“你的系统如何把配置加载好，再交给这个库的标准入口处理”。

## 1. 先明确边界

当前版本**没有**把 `ConfigLoader` 做成库内可插拔接口。  
推荐做法是：

1. 你的系统自己实现配置加载器
2. 你的加载器把配置整理成 `dict` 或 `manifest dict`
3. 再交给库现有的标准入口

可用入口有两个：

- [EnterpriseQueryPreprocessor.from_config_dicts(...) ](../enterprise_query_preprocessor/preprocessor.py)
- [ConfigProfileRepository.from_manifest_dict(...) ](../enterprise_query_preprocessor/profile_repository.py)

这套边界的好处是：

- 库保持轻量
- 你可以自由接入任何配置源
- 库不用理解你的配置中心协议

---

## 2. 什么时候用哪种入口

### 2.1 单配置模式

如果你的系统只需要一套规则，最简单的方式是把加载后的三份配置字典直接传入：

- `regex_config`
- `term_config`
- `enhance_config`

```python
from enterprise_query_preprocessor import EnterpriseQueryPreprocessor

regex_config = loader.load_regex_config()
term_config = loader.load_term_config()
enhance_config = loader.load_enhance_config()

preprocessor = EnterpriseQueryPreprocessor.from_config_dicts(
    regex_config,
    term_config,
    enhance_config,
)
```

适合场景：

- 单系统接入
- 单租户接入
- 只有一套词典和增强策略

---

### 2.2 多 profile / 分层覆盖模式

如果你需要：

- 多系统共用一个代码库
- 不同租户或场景加载不同 profile
- 使用 `extends` 做 profile 继承
- 使用 `scope_chain` 做分层覆盖

那就把 loader 产出的内容整理成一个 manifest，再交给：

- [ConfigProfileRepository.from_manifest_dict(...) ](../enterprise_query_preprocessor/profile_repository.py)

```python
from enterprise_query_preprocessor import ConfigProfileRepository, EnterpriseQueryPreprocessor

manifest = loader.load_profile_manifest()

repository = ConfigProfileRepository.from_manifest_dict(manifest)
preprocessor = EnterpriseQueryPreprocessor.from_profile_repository(repository)
```

适合场景：

- 多部门共用一套底座
- 多产品线共用一套底座
- 不同系统需要不同 `scope_chain`
- 需要通过 resolver 做运行时路由

---

## 3. 推荐的自定义 loader 形态

### 3.1 直接从 JSON / YAML / 配置中心读取

你的 loader 可以是一个很简单的类：

```python
import json
from pathlib import Path


class ConfigLoader:
    def __init__(self, base_dir: str):
        self.base_dir = Path(base_dir)

    def load_regex_config(self) -> dict:
        return self._load_json(self.base_dir / "regex_config.json")

    def load_term_config(self) -> dict:
        return self._load_json(self.base_dir / "term_mapping.json")

    def load_enhance_config(self) -> dict:
        return self._load_json(self.base_dir / "enhance_config.json")

    def load_profile_manifest(self) -> dict:
        return self._load_json(self.base_dir / "profile_repository.json")

    @staticmethod
    def _load_json(path: Path) -> dict:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
```

如果你们内部是 YAML、数据库、配置中心，思路也一样：

- 先读取
- 再转换成 `dict`
- 最后交给库的标准入口

也就是说，loader 的数据源可以是：

- 本地文件
- 数据库
- 远程配置中心
- 内部规则平台

只要最终产出的仍然是 `dict`，就能接入当前库的标准入口。

---

### 3.2 单配置加载示例

```python
from enterprise_query_preprocessor import EnterpriseQueryPreprocessor


loader = ConfigLoader("/etc/myapp/preprocess")

preprocessor = EnterpriseQueryPreprocessor.from_config_dicts(
    loader.load_regex_config(),
    loader.load_term_config(),
    loader.load_enhance_config(),
)

result = preprocessor.process(
    "E005报错，CRM登不上怎么办",
    mode="full",
)
```

这个模式下：

- 库负责校验、处理和输出
- 你的 loader 负责取配置
- 两边职责清楚

---

### 3.3 多 profile 加载示例

```python
from enterprise_query_preprocessor import ConfigProfileRepository, EnterpriseQueryPreprocessor


loader = ConfigLoader("/etc/myapp/preprocess")

repository = ConfigProfileRepository.from_manifest_dict(
    loader.load_profile_manifest()
)

preprocessor = EnterpriseQueryPreprocessor.from_profile_repository(repository)
```

如果你们的配置中心支持“基础配置 + 租户覆盖”的模式，建议在 loader 里先合并，再返回最终 manifest。

---

## 4. 如何在 loader 中做层级覆盖

如果你的目标是“增强 4：引入词典层级覆盖”，推荐让 loader 输出一份已经结构化好的 profile manifest，而不是在库外手工拼接成最终文本。

### 4.1 推荐的 manifest 结构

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
    "finance": {
      "extends": "global",
      "scope_chain": ["global", "finance"],
      "term_config": {
        "schema_version": 1,
        "mapping_list": [
          {
            "source": "回单",
            "target": "财务回单",
            "scope": "finance",
            "priority": 100,
            "enabled": true
          }
        ]
      }
    }
  }
}
```

### 4.2 loader 的职责

loader 不要自己重复实现 profile 继承逻辑。  
只要把原始 manifest 交给：

- `ConfigProfileRepository.from_manifest_dict(...)`

库内部已经支持：

- `extends`
- `scope_chain`
- `default_profile`
- resolver fallback

### 4.3 组合式加载示例

如果你的配置不是一次性拿到的，而是由多个来源叠加出来的，可以先在库外合并，再交给 profile repository：

```python
def merge_manifests(base_manifest: dict, override_manifest: dict) -> dict:
    merged = dict(base_manifest)
    merged_profiles = dict(base_manifest.get("profiles", {}))
    for profile_name, profile_definition in override_manifest.get("profiles", {}).items():
        merged_profiles[profile_name] = profile_definition
    merged["profiles"] = merged_profiles

    if "default_profile" in override_manifest:
        merged["default_profile"] = override_manifest["default_profile"]

    return merged


base_manifest = loader.load_base_manifest()
tenant_override = loader.load_tenant_override()

final_manifest = merge_manifests(base_manifest, tenant_override)

repository = ConfigProfileRepository.from_manifest_dict(final_manifest)
preprocessor = EnterpriseQueryPreprocessor.from_profile_repository(repository)
```

这个模式适合：

- 基础词典来自公共仓库
- 业务线配置来自独立仓库
- 环境变量或租户配置最后覆盖

这样“层级覆盖”由数据表达，库只负责解释最终 manifest。

---

## 5. 如何把 `context` 交给你的 loader 或上层系统

`context` 不应该由库来“猜”。  
推荐做法是由你的业务网关、服务层或 adapter 层来生成：

```python
context = {
    "system": "customer_service",
    "scenario": "search",
    "profile_name": "customer_service",
    "scope_chain": ["global", "customer_service"],
}
```

### 推荐约定

- `profile` / `profile_name`：用于 profile 路由
- `scope_chain`：用于当前请求的层级覆盖顺序
- 其余字段如 `tenant`、`system`、`scenario` 可以用于你自己的 resolver

如果你用自定义 resolver，它可以是一个普通函数：

```python
def resolver(context, repository):
    if not isinstance(context, dict):
        return None
    if context.get("tenant") == "finance":
        return "finance"
    return None
```

---

## 6. `identify_only` 在集成里的典型用法

有些系统不想做二次改写，只想做实体识别。

例如：

- 实体关键词检索
- 审计日志
- 上游已经 rewrite 过 query

```python
result = preprocessor.process(
    "E005报错，CRM登不上怎么办",
    context={
        "profile_name": "customer_service",
        "scope_chain": ["global", "customer_service"],
    },
    mode="identify_only",
)
```

此时：

- `processed_query` 保持原文
- `recognized_entities` 正常返回
- `term_records` 为空
- `ambiguous_terms` 为空

---

## 7. 可直接复制的端到端样例

### 7.1 单配置 + 自定义 loader

```python
from enterprise_query_preprocessor import EnterpriseQueryPreprocessor


loader = ConfigLoader("/etc/myapp/preprocess")
preprocessor = EnterpriseQueryPreprocessor.from_config_dicts(
    loader.load_regex_config(),
    loader.load_term_config(),
    loader.load_enhance_config(),
)

result = preprocessor.process(
    "E005报错，CRM登不上怎么办",
    context={
        "system": "crm",
        "scenario": "search",
        "scope_chain": ["global", "domain", "profile", "local"],
    },
)
```

### 7.2 多 profile + 自定义 resolver

```python
from enterprise_query_preprocessor import ConfigProfileRepository, EnterpriseQueryPreprocessor


loader = ConfigLoader("/etc/myapp/preprocess")
repository = ConfigProfileRepository.from_manifest_dict(loader.load_profile_manifest())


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

---

## 8. 这份指南对应的默认实现在哪里

- 单配置入口：
  - [enterprise_query_preprocessor/preprocessor.py](../enterprise_query_preprocessor/preprocessor.py)
- 多 profile 仓：
  - [enterprise_query_preprocessor/profile_repository.py](../enterprise_query_preprocessor/profile_repository.py)
- profile 路由默认实现：
  - [default_profile_resolver](../enterprise_query_preprocessor/profile_repository.py)
- `scope_chain` / 歧义输出 / `identify_only`：
  - [enterprise_query_preprocessor/preprocessor.py](../enterprise_query_preprocessor/preprocessor.py)

---

## 9. 接入建议

如果你现在就要落地，推荐顺序是：

1. 先用单配置模式接通
2. 再把 loader 抽到你的系统里
3. 再上 profile repository
4. 最后按需接 resolver 和 `scope_chain`

这样可以把“配置读取”与“query 预处理”分开，既清晰又好维护。
