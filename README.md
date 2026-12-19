# 人民币四资产组合回测

从 1985 年 1 月末起，回测 55% 国开债、30% 人民币纳指 100、7.5% 黄金和 7.5% 有色金属。以相同起始配置比较月末、季末、年末再平衡和买入后持有。输出包含累计净值、月度收益与权重、回撤修复以及代理和基准的重叠样本对照。

## 回测结果（合成数据演示）

> 下列图表来自确定性合成行情的演示回测，覆盖 1985 年 1 月至 2025 年 12 月共 492 个连续月末，起点归一为 100。真实行情回测待补齐[行情档案](#真实行情接入)后可用同一套程序重跑。完整数字见[演示报告](examples/demo/results/report.md)。

### 绩效指标（合成数据演示）

无风险利率为 0、交易成本为 0。卡玛率 = 年化收益 / |最大回撤|，索提诺率 = 年化超额收益 / 年化下行波动。

| 策略/标的 | 总收益 | 年化收益 | 年化波动 | 夏普率 | 卡玛率 | 索提诺率 | 最大回撤 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 月末再平衡 | 1687.95% | 7.30% | 6.01% | 1.206 | 0.599 | 2.055 | -12.19% |
| 季末再平衡 | 1596.32% | 7.16% | 6.02% | 1.183 | 0.565 | 1.999 | -12.68% |
| 年末再平衡 | 1697.08% | 7.32% | 6.11% | 1.189 | 0.597 | 2.005 | -12.26% |
| 买入后持有 | 3141.27% | 8.87% | 10.54% | 0.864 | 0.394 | 1.316 | -22.52% |
| 国开债 | 545.23% | 4.66% | 4.05% | 1.149 | 0.387 | 2.290 | -12.04% |
| 纳指 100（人民币） | 8860.46% | 11.61% | 15.51% | 0.792 | 0.364 | 1.195 | -31.87% |
| 黄金 | 1719.83% | 7.35% | 7.94% | 0.935 | 0.320 | 1.718 | -22.96% |
| 有色金属 | 723.67% | 5.29% | 12.98% | 0.463 | 0.137 | 0.709 | -38.64% |

> ⚠️ 上表是**合成数据演示**：纳指 100 的 -31.87% 回撤是模拟值，**不是真实回撤**。真实纳指 100 的日级最大回撤为 **-82.90%**、月末口径为 **-81.07%**（见下文「纳指 100 真实回撤核对」）；真实组合的日级回撤见「组合日级最大回撤」。

### 四个标的与年末再平衡

年末再平衡策略与四个标的同绘于一张图，线性刻度，各曲线颜色与图例一致、右端直接标注序列名；最下方色带标注各序列的数据来源（绿色为基准观测、紫色为历史代理、橙色为缺月补值）。

![四个标的与年末再平衡净值](examples/demo/results/nav.png)

### 四种策略与四个标的

四种组合策略与四个标的同绘于一张图，线性刻度，买入后持有用虚线区分。

![四资产组合与标的净值](examples/demo/results/nav_all.png)

### 代理与基准对照

在代理与真实行情重叠的月份，独立计算代理曲线并与基准对比，每组自上而下为累计净值和逐月收益差。

![国开债代理对照](examples/demo/results/validation/bond.png)

![黄金代理对照](examples/demo/results/validation/gold.png)

![有色金属代理对照](examples/demo/results/validation/metals.png)

## 查看与复现

[演示报告](examples/demo/results/report.md) 使用确定性的合成行情，覆盖 1985 年 1 月至 2025 年 12 月共 492 个连续月末。可查看[四个标的与年末再平衡净值图](examples/demo/results/nav.png)、[完整净值图](examples/demo/results/nav_all.png)、[输入快照](examples/demo/snapshot/manifest.json)和[月度结果](examples/demo/results/monthly.csv)。当前环境未能下载完整的真实行情档案，真实历史回测和三组实盘代理检验仍待取得下表所列输入。

在项目目录运行。使用 Python 3.10 或更新版本，绘图依赖 Matplotlib。图表使用随包提供的[中文字体子集](all_weather/fonts/NOTICE.txt)。

```bash
python3 -m pip install .
python3 -m all_weather demo --output out/demo
python3 -m unittest discover -s tests -v
```

复用演示快照或自己的快照时，可以指定截止日和年化无风险利率。默认无风险利率为 0，交易成本为 0。截止参数接受 `YYYY-MM` 或 `YYYY-MM-DD`。指定月中的某日会取上一个月末。程序在截止日、上海时区最近一个完整月末和数据共同覆盖末月中取最早的月份。输出目录需使用新路径。

```bash
python3 -m all_weather run \
  --snapshot examples/demo/snapshot \
  --end 2020-12 \
  --risk-free 0.02 \
  --output out/demo-2020
```

## 纳指 100 真实回撤核对

互联网泡沫期间，纳指 100 按美元日收盘计算的最大回撤为 **82.90%**，从 2000-03-27 的 4,704.73 点跌至 2002-10-07 的 804.64 点。按本项目的人民币月末口径，在 1999 年 12 月至 2002 年 12 月的 37 个连续月末中，最大回撤为 **81.07%**，前高为 2000 年 3 月末，谷底为 2002 年 9 月末。将两个时点的指数和汇率相乘后，以 `(832.52 × 8.2774) / (4397.84 × 8.2787) - 1` 得到有符号回撤。演示报告中的 -31.87% 来自合成行情。 [逐月真实观测](data/reference/ndx_dotcom_monthly.csv) · [FRED 纳指 100 日收盘价](https://fred.stlouisfed.org/data/NASDAQ100) · [FRED 美元兑人民币日汇率](https://fred.stlouisfed.org/data/DEXCHUS) · [Nasdaq 历史研究](https://indexes.nasdaq.com/docs/NDX%20White%20Paper_Tracking%20Innovation%20in%20Large%20Cap%20Growth_2023-06.pdf#page=3)

## 组合日级最大回撤（真实日线，混合日频）

用 FRED 纳指 100 逐日收盘（`NASDAQ100`，1986 年起）和世界银行 Pink Sheet 月均价把组合净值重建到日频：纳指逐日复利，国开债、黄金、有色金属按月末点位在月内保持恒定，月末按各策略再平衡。日级回撤严格不浅于月末口径，能捕捉月内极值。实现见 [all_weather/daily.py](all_weather/daily.py)，接口与测试独立于主月度管线。

当前口径为**真实代理输入**：纳指用真实日线；债券用五年期存款利率代理（[deposit.csv](data/reference/deposit.csv)）；黄金与有色用 Pink Sheet 月均价代理。尚未接入中债指数、Au99.99、IMCI 真实基准，也未取得 FRED 美元兑人民币日线（DEXCHUS）——汇率按 1994–2005 盯住汇率 **8.28** 折算，恰好覆盖最大回撤所在的 2000–2002 窗口，故此处的日级回撤对汇率近似不敏感。

```bash
# 数据放入 data/raw/：ndx_daily.csv（FRED NASDAQ100 日线）、pink_monthly.xlsx（世界银行月度工作簿）
python3 -m all_weather daily --ndx data/raw/ndx_daily.csv --pink data/raw/pink_monthly.xlsx
```

| 策略 | 月末最大回撤 | 日级最大回撤 | 日级峰值 | 日级谷底 |
| --- | ---: | ---: | --- | --- |
| 月末再平衡 | -33.19% | -35.52% | 2000-03-27 | 2002-10-07 |
| 季末再平衡 | -31.27% | -33.80% | 2000-03-27 | 2002-10-07 |
| 年末再平衡 | -31.74% | -33.98% | 2000-03-27 | 2002-10-07 |
| 买入后持有 | -58.81% | -61.51% | 2000-03-27 | 2002-10-07 |

真实日级回撤比合成演示深得多：再平衡策略约 -34%～-36%（合成 -12%～-13%），买入持有约 -61.5%（合成 -22.5%）。三种再平衡策略的日级回撤仍相近，买入后持有的日级回撤接近再平衡的两倍。主要贡献来自纳指在 2000–2002 互联网泡沫的日级 -82.9% 下跌；债券与黄金同期走强部分对冲了组合回撤。

## 真实行情接入

[导入配置](data/historical.inputs.example.json)引用的路径相对于配置文件。把行情导出放入 `data/raw/`，或把配置中的路径改为已有的导出文件。配置中的来源说明会保存在快照和报告中。

| 键 | 输入与覆盖要求 | 来源 |
| --- | --- | --- |
| `ndx` | NDX 美元价格指数收盘，覆盖 1985 年 1 月起的每个月。1985-01-31 的基准点位为 125。FRED 日线从 1986 年 1 月开始，需用 Nasdaq 或有对应授权的数据方补全 1985 年的月末收盘价。 | [Nasdaq 历史查询](https://indexes.nasdaq.com/index/History/NDX) · [Nasdaq 指数基准](https://indexes.nasdaq.com/docs/index_versions_ndx.pdf#page=1) · [FRED 覆盖](https://fred.stlouisfed.org/data/NASDAQ100) |
| `fx` | DEXCHUS 日频，每美元的人民币金额，覆盖 1985 年 1 月起的每个月。 | [FRED DEXCHUS](https://fred.stlouisfed.org/series/DEXCHUS) |
| `deposit` | 五年期存款基准利率生效日和年利率小数。本项目已收录 [整理后的 CSV](data/reference/deposit.csv)。1982 至 1989 年取居民整存整取五年期，1990 年起取人民银行表 2-5 的五年期。 | [世界银行历史利率表](https://documents1.worldbank.org/curated/en/693661468771852682/pdf/multi-page.pdf#page=172) · [人民银行利率表](https://guiyang.pbc.gov.cn/guiyang/113337/114084/3540759/2018051811593716305.pdf#page=45) · [续表及停止公布五年期的说明](https://guiyang.pbc.gov.cn/guiyang/113337/114084/3540759/2018051811593716305.pdf#page=46) |
| `cba02551` | 7–10 年国开行债券财富指数，需 2002 年 1 月至 2016 年 9 月，末月用于交接。 | [中债指数查询](https://indices.chinabond.com.cn/cbweb-mn/indices/single_index_query?locale=zh_CN) |
| `cba05201` | 目标财富指数，至少覆盖 2016 年 9 月起的每个月，建议保留 2016 年前可取得的实际点位供代理对照。 | [中债指数查询](https://indices.chinabond.com.cn/cbweb-mn/indices/single_index_query?locale=zh_CN) |
| `au9999` | 上海黄金交易所 Au99.99 收盘价，人民币/克。需有 2002 年 10 月交接价及之后能取得的全部月末行情。交易所的 2002-10-31 收盘价为 83.91。 | [上金所历史查询](https://www.sge.com.cn/sjzx/quotation_daily_new) · [2002-10-31 行情](https://www.sge.com.cn/sjzx/mrhqsj/509565?top=789398439266459648) |
| `imci` | 上期所有色金属期货价格指数收盘点位，覆盖 2012 年 12 月起的每个月。 | [上期所 IMCI 行情与日交易快讯说明](https://www.shfe.com.cn/eng/insights/Frontier/Index/) |
| `gold`、`copper`、`aluminum`、`lead`、`zinc` | Pink Sheet 月均价。黄金为美元/金衡盎司，有色为美元/公吨。五条可共用一个月度工作簿，覆盖 1985 年起并延伸至对照期。 | [世界银行商品价格数据库](https://datacatalog.worldbank.org/search/dataset/0038238/commodity-prices-history-and-projections) · [月度工作簿](https://thedocs.worldbank.org/en/doc/74e8be41ceb20fa0da750cda2f6b9e4e-0050012026/world-bank-commodities-price-data-the-pink-sheet) |

适配器支持以下格式。

- `csv` 读取 UTF-8 的 `date,value`，并支持 `observation_date`。日线的 `date` 为实际交易日，按升序排列。若输入已标为日历月末，仍应通过 `observation_date` 保留实际收盘日。商品月均价没有对应的单个交易日，观测日期可留空。
- `fred` 读取 FRED 日频的 `observation_date,DEXCHUS` 或 `observation_date,NASDAQ100`，也接受旧式日期表头 `DATE`。休市空值会跳过。
- `nasdaq` 读取 `Trade Date,Index Value`，日期格式为 `MM/DD/YYYY`，支持整体升序或降序。其它 Nasdaq 导出格式可转换为 `csv`。
- `pink-sheet-xlsx` 读取世界银行月度工作簿的 `Monthly Prices` 表。若使用 CSV，`pink-sheet` 格式使用 `Month,Gold,Copper,Aluminum,Lead,Zinc`，例如 `1985M01`。两种输入均采用美元名义月均价。

```bash
python3 -m all_weather snapshot --config data/historical.inputs.example.json --output out/history-snapshot
python3 -m all_weather run --snapshot out/history-snapshot --output out/history
```

快照保留规范化后的原始日期和数据，清单记录来源、原始文件校验和与快照校验和。载入时校验哈希、顺序、重复日期、月份及有效点位。核心市场序列出现缺月时会给出系列名和月份。若某条基准只覆盖到较早的月份，报告会列出实际起止日期和验证样本数。

## 计算口径

- **国开债**按等权配置四只面值为 1 的 7、8、9、10 年期等息债。上月末以当时的五年期基准利率作为票息和到期收益率，在平价上建仓。本月末按当期基准利率折现每笔尚余现金流，折现期限减去一个月。四只债券的平均全价增长作为当月收益，随后再次滚动到目标期限。月末取当时生效的存款利率，使用同一条利率定价所有期限，期限利差设为零。人民银行自 2014 年 11 月起停止公布五年期，之后的独立代理沿用 2012 年 7 月的 4.75% 基准。早期组合回撤和修复时间对这套代理假设敏感。 [人民银行五年期利率表](https://guiyang.pbc.gov.cn/guiyang/113337/114084/3540759/2018051811593716305.pdf#page=46)
- **黄金**以国际月均价乘以同期最后可用的美元兑人民币汇率，再除以 31.1034768。Au99.99 中间缺月时，使用最后实际收盘价乘以缺月代理价与该收盘月代理价的比。实际行情恢复后直接使用当月观测。
- **有色金属**先对四种美元现货的单月价格变动按 66.30%、13.06%、5.00%、15.64% 加权，再乘以月度汇率变化的增长因子。代理使用固定权重，缺少期货换月损益和逐期持仓变化。
- **交接月份**用当月真实值除以旧序列的当月值，缩放历史旧段。交接月的收益因此取自旧段，而交接后的收益来自新基准。国开债的两次缩放连乘以保持 2016 年交接连续，`handoffs.csv` 记录每次单独缩放的局部因子。历史回测截止早于交接月时，组合仅使用截止前的可用点位。
- **绩效与回撤**用连续月收益计算年化波动和夏普，标准差采用样本标准差。夏普为月均超额收益除以月收益标准差乘以 √12，年化无风险收益先换算为等效月收益。年化收益采用复利增长率。卡玛率为年化收益除以最大回撤的绝对值；索提诺率以月均超额收益除以月度下行波动（负向偏离的均方根）再换算为年化。同一水下期内首次回到前高即算修复，未修复事件保留截至样本末的前高和谷底两套时长。
- **代理验证**使用独立代理和实际点位，均从第一个共同观测月归一为 100。累计收益与最大回撤用共同观测月，月收益相关性与跟踪误差用相邻且都有配对数据的月份。跟踪误差为月收益差的样本标准差乘以 √12。常数收益的相关性和样本不足的统计量留空。

`monthly.csv` 的 `*_source`、`*_observation_date`、`*_anchor_date` 和 `*_is_gap_fill` 分别记录使用的序列、实际行情日期、缩放或填补锚点和黄金补值。独立代理、原始输入及其观测日期、月末持仓权重、收益和调仓标记均一同导出。各期月末权重从下一月生效。

## Git 历史

当前工作区的 `.git` 是只读挂载，项目的阶段提交保存在同目录的 `.git-local`。

```bash
git --git-dir=.git-local status --short --branch
git --git-dir=.git-local log --oneline
```

也可以从 [Git bundle](all-weather-history.bundle) 克隆出使用标准 `.git` 的副本。

```bash
git clone all-weather-history.bundle all-weather-copy
```
