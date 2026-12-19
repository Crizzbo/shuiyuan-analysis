# 水源智能投研系统 · 质量工程、密码学账本与全息测试验收标准 (SPEC-12)

> **设计典籍代号**：`SPEC_12_QUALITY_ENGINEERING_LEDGER_AND_TEST_ACCEPTANCE`  
> **所属业务分类**：系统质量保障、密码学防伪对账、架构防劣变与全量测试套件  
> **专责系统职能**：定义系统防劣变四大硬门禁、SHA-256 密码学不可篡改预测账本、金融数学边界防御机制、测试用例中文规范与全息回归验收准则。  
> **权威单一事实来源 (SSOT)**：`scripts/verify_architecture_integrity.py`、`financial_core/engines/prediction_ledger.py` 与 `scripts/test_*.py`。

---

## 一、 质量工程哲学与买方防伪底线

在严肃买方金融量化系统中，任何代码重构或功能增补都绝不能牺牲底层架构的稳定性和计算结果的客观性：
1. **密码学时间链条存证**：
   任何研报中的个股预测价格、止损点与战术建议，生成时即刻通过 SHA-256 哈希计算形成不可逆的防伪链条存入轻量账本；杜绝任何人后验篡改历史预测以粉饰业绩；
2. **严密的架构防劣变安全网**：
   每次代码改修后，必须强制运行架构完整性巡检；严禁为了局部便利破坏核心层解耦原则，严禁引入任何反向依赖；
3. **金融数学边界防御**：
   所有金融估值与折现模型必须内置除零保护、除负保护、资产有限责任下界约束（股票价格不能为负）与极值收敛保护，确保在极端市场行情下系统绝不崩溃。

---

## 二、 SHA-256 密码学不可篡改预测账本 (PredictionLedger)

系统在 `financial_core/engines/prediction_ledger.py` 中实现了基于 SQLite 与 SHA-256 的只追加事件账（2026-12-19 起）：
1. **只追加的事件账 (ledger_events)**：
   预测、对账结果、复盘每写入一次，就追加一条事件，记下该行除行号与结案状态外全部字段的规范化文本，签名由“上一条事件的签名 + 本条全部内容”算出。
   预测、对账结果、复盘三张表只是方便读取的当前状态。
2. **写入规则**：
   - 对账结果：同样内容重复登记不新增；已有不同结果时必须写明改写原因（如“到期对账取代此前的一日对账结果”），改写前的原结果与原因都留在事件账里。
   - 复盘：只追加，同一复盘编号内容不同即拒绝。
   - 每次写入在同一个跨进程写锁（`BEGIN IMMEDIATE`）事务里读链尾并追加，两个进程同时写不会分叉。
3. **启用前的旧记录**：一字不改。第一次写入时逐行算摘要，作为事件账的第一条（封存）记下；之后再改旧记录同样能查出（包括启用对账结果签名前写入、签名为空的 9 条旧结果）。
4. **验签 (ledger.verify_integrity())**：
   - 事件逐条验链；
   - 三张表的每一行必须与它最新的一条事件（或封存摘要）一致，所以改动、删除、绕过账本直接插入都会失败；
   - 结案状态必须与有没有复盘一致；
   - 事件账整张表被删也会失败（账本文件头 `user_version` 记着已启用）。
   - 尚未启用事件账的旧账本，只能按旧规则核对预测表自带的签名链与对账结果签名；只读打开、验签、重复登记相同内容都不会改动账本文件。
5. **加列须知**：以后给三张表加列时，旧行的签名文本会随之变化，必须同时调整签名口径或追加一次封存。
6. **回归测试**：`scripts/test_ledger_event_log.py` 逐条复现审查发现的漏洞（结果被覆盖、签名为空放过、部分字段不在签名里、删除查不出、两个进程同时写分叉）。

---

## 三、 代码交付四大硬验收门禁 (The Four Hard Gates)

任何代码修改或功能上线前，必须依次通过以下四道硬门禁方可交付：

| 门禁序号 | 门禁名称与执行命令 | 验收合格标准 (Pass Criteria) |
|---|---|---|
| **门禁 1** | **架构完整性全息巡检**<br>`python scripts/verify_architecture_integrity.py` | 断言底层 `financial_core` 零外部污染、全量模块导入零循环依赖、门面与底账就绪。 |
| **门禁 2** | **全量单元测试零失败**<br>`python -m unittest discover -s scripts -p "test_*.py"` | 所有测试用例 100% PASS，测试数量只增不减，断言全部通过。 |
| **门禁 3** | **四大数据治理回归全绿**<br>`python scripts/test_data_store.py`<br>`python scripts/validate_knowledge_structure.py`<br>`python scripts/test_research_contract.py`<br>`python scripts/test_industry_mapping.py` | 全量数据主账、行业分类映射、研究契约与知识图谱 100% 通过验证。 |
| **门禁 4** | **密码学账本防伪验签通过**<br>`python -c "import sys; from financial_core.engines.prediction_ledger import PredictionLedger; sys.exit(not PredictionLedger().verify_integrity().is_valid)"` | 账本 SHA-256 哈希链条 100% 自洽无篡改。 |

---

## 四、 单元测试用例规范与中文业务场景说明

所有测试文件（`scripts/test_*.py`）必须具备规范的编号与中文业务场景说明，杜绝含糊不清的断言：
- **用例编号标准**：采用 `【UT-模块-序号】`（单元测试）与 `【IT-模块-序号】`（集成测试）；
- **Docstring 结构规范**：
  明确写明“测试点功能”、“输入参数的正常边界”以及“模拟何种极端商业或市场情景”。


## 五、干净克隆与 PR 便携检查

PR 验证环境固定为 Python 3.10，依赖及其传递依赖全部记录在 requirements-ci.lock.txt。在工程根目录运行 python scripts/bootstrap_ci.py，生成独立的 .venv-ci，安装仅来自公开 PyPI 的固定验证依赖，并执行 pip check。安装器禁用外部 pip 配置，缓存保存在项目 .cache/pip。

Windows 运行 .venv-ci/Scripts/python.exe -X utf8 scripts/run_ci.py，Linux 运行 .venv-ci/bin/python -X utf8 scripts/run_ci.py。入口在独立进程核验核心层依赖及模块导入，再执行不依赖行情、原始财报或正式账本的合成回归。SOTP 测试使用独立的项目内临时原文、档案及 SQLite。

.github/workflows/pull_request_checks.yml 在 PR 与 main 推送时执行 Windows、Linux 两个检查任务。任务权限仅为 contents 只读，不读取业务数据或云端凭据。便携检查通过后，代码交付仍须按本文四道项目门禁执行完整本地验收，真实部署场景另行取证。原 requirements-finance.lock.txt 保留为历史完整依赖记录，当前 PR 验证使用新锁定文件。

每日云端工作流复用同一个 bootstrap_ci.py 和 requirements-ci.lock.txt，使用 .venv-ci/bin/python 执行业务流水线与回归，依赖不再按运行当天解析新版本。实际浏览器、数据接入和云端交付仍需部署验收。
