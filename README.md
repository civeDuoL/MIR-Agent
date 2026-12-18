# MIR-Agent

用中文提出音乐信息检索（MIR）课题，在自己的 PDF 文献库中找到相关论文、原文片段和页码。结果保存为本地 HTML，点击链接即可打开对应 PDF。

例如，研究音源分离时可追查 SDR 评测，研究实时跟谱时可核查延迟，研究音乐生成时可寻找听觉实验。每条结果都保留本地出处，方便核对推荐理由。

**v0.4 本地混合检索。** 关键词查术语，多语言向量查意思。两路各自找论文，合并后展示排名、原文、页码和补查线索。无需密钥即可使用混合检索。首次使用建议先看[结构图与一次完整查询](教学/音乐文献库与Agent.md)。

[教学与实操手册](教学/音乐文献库与Agent.md) · [数据库结构](sql/schema.sql) · [自动化测试](tests/test_agent.py)

## 快速开始

以下命令适用于 Windows PowerShell。项目使用 Python 3.10 开发。请先激活合适的 Python 环境，以下命令都使用该环境的 python。仓库不包含论文或预建索引，离线检索无需 MySQL 和 API Key。

### 1. 克隆项目并安装依赖

~~~powershell
git clone https://github.com/civeDuoL/MIR-Agent.git
cd MIR-Agent
python -m pip install -r requirements.txt
~~~

### 2. 准备自己的 PDF

仅在首次配置时复制模板。将至少一篇带文字层的论文放进 papers 文件夹，建议先用一篇与测试课题相关的英文论文。

~~~powershell
Copy-Item config/sources.example.json config/sources.json
Copy-Item config/categories.example.json config/categories.json
New-Item -ItemType Directory -Path papers
~~~

已有文献目录时，也可以直接修改 config/sources.json 中的 folders 数组，例如 ["D:/Research/Papers", "papers"]。相对路径以项目根目录为准。请将原始资料与生成的文献库分开存放。

### 3. 建立索引并试搜

~~~powershell
python -X utf8 agent.py --build
python -X utf8 agent.py --prepare-index
python -X utf8 agent.py --snapshot --offline --question "歌曲中鼓声和贝斯怎样单独提取出来"
~~~

第一条扫描 PDF、去重、提取文字并生成分类副本。第二条对应菜单 7，首次从 [ModelScope](https://modelscope.cn/models/intfloat/multilingual-e5-small) 下载约 135 MB 的 [E5 模型](https://huggingface.co/intfloat/multilingual-e5-small)和分词器并校验，在 CPU 上编码本地片段。第三条对应菜单 2，换用与你的文献相关的课题即可。已有模型时可用 --prepare-index --offline 完全断网重建。

跳过第二条仍可查关键词。默认 --retrieval auto 优先混合检索，索引缺失、失效时提示并回退。强制对照时使用 --retrieval keyword、semantic 或 hybrid。后两者要求索引可用。检索不会自动下载模型，文献变更后请重新准备索引。只使用关键词时可跳过 requirements.txt 中最后三项。

| 本地生成的内容 | 位置 |
|---|---|
| 逐页文字、来源与解析记录 | data/library.json、data/catalog.md、data/extraction.log |
| 分类目录与可搜索的 HTML | 文献库/打开文献库.html |
| 文件指纹及原始路径 | 文献库/来源清单.md |
| 每次检索的独立报告 | data/检索报告/ |
| 本机模型与向量索引 | data/e5/ |

新文件默认进入“待分类”。在 config/categories.json 中将来源清单里的 SHA-256 指纹映射到分类名称（如“自动转录/离线方法”），重新运行 --build。以“附录”开头的类别只在目录展示。修改分类或移动来源后不会自动删除旧副本和历史地址。

## 使用模型分析候选文献

从[硅基流动](https://cloud.siliconflow.cn/account/ak)创建密钥。使用弹窗输入，或由环境变量 SILICONFLOW_API_KEY 提供。请勿将密钥写入代码或提交到 Git。

~~~powershell
python -X utf8 agent.py --check-key --key-window
python -X utf8 agent.py --snapshot --key-window
~~~

第一条用固定短消息检查模型连接。第二条使用本地快照和 Qwen/Qwen2.5-7B-Instruct。进入交互模式后可连续提问，输入 q 退出。模型价格与限流以[平台目录](https://cloud.siliconflow.cn/open/models?types=chat)为准。

| 模式 | 发送到硅基流动的内容 | 返回结果 |
|---|---|---|
| --offline | 无 | 本地检索候选，可用语义与关键词 |
| --question-only | 研究问题 | 模型扩展检索词，本地筛选 |
| 默认联网，已输入密钥 | 问题、候选编号、资料名和短摘录 | 分组推荐与理由 |

每次最多两次模型调用，最多发送 10 份候选，每份最多 2 段，每段最多 450 个字符。程序从本机取回对应的页码和链接。接口失败时会在报告中注明并展示本地候选。

## 可选的 MySQL 工作流

1. 在本机 MySQL 8.4 的 Workbench 中执行 [schema.sql](sql/schema.sql)，初始化 music_agent 库和四张表。
2. 完成 --build 后运行下方同步命令，按提示在本机输入数据库账户和密码。用 [verify.sql](sql/verify.sql) 检查数量与文献首页。
3. 检索时省略 --snapshot，程序将从本机 127.0.0.1 的 3306 端口读取资料。若改读快照，终端会提示数据来源。

~~~powershell
python -X utf8 agent.py --sync
python -X utf8 agent.py --key-window
~~~

## 开发与验证

运行 python -X utf8 agent.py --menu 可打开统一菜单。Windows 用户也可以双击 [打开音乐文献助手.cmd](打开音乐文献助手.cmd)，启动器优先使用项目已有的 .venv，否则调用当前环境的 python。

~~~powershell
python -B -X utf8 -m unittest discover -v
~~~

测试使用模拟响应，不需要账户或外网。

| 模块 | 职责 |
|---|---|
| [agent.py](agent.py) | 命令入口、问题拆解与证据编号核对 |
| [library.py](musicagent/library.py) · [organize.py](musicagent/organize.py) | PDF 读取、去重、分类和目录生成 |
| [sync_mysql.py](musicagent/sync_mysql.py) | 批量同步、逐页回读校验和事务回滚 |
| [retrieval.py](musicagent/retrieval.py) | 双语词表、标题与段落规则排序 |
| [embedding.py](musicagent/embedding.py) · [hybrid.py](musicagent/hybrid.py) | 本地编码、向量检索、按论文融合排名 |
| [followup.py](musicagent/followup.py) | 根据模型建议或本地规则在同篇文献补查一次 |
| [siliconflow.py](musicagent/siliconflow.py) · [report.py](musicagent/report.py) | 模型请求和本地报告 |

建好向量索引后运行 python -X utf8 -m tests.evaluate_snapshot 比较关键词、语义和混合检索。加 --baseline 可单独复现旧版关键词与隐藏分类实验。题目按开发库分类设计，换库后请调整预期类别。

当前版本只允许在同篇论文内补查一次。检索依赖文字层，扫描页需要另行识别。语义相近的内容可能属于不同研究任务。报告标题来自文件名，模型理由需对照原页核实。不同版本的同一论文可能有不同指纹。
