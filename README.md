# A股短线选股（1-2天）——DeepSeek辅助 + SQLite存储

本项目用于在中国A股市场中，选出未来1-2个交易日内更可能上涨的股票。流程：
- 使用 AkShare 获取A股当日行情与历史K线数据。
- 先进行技术面预筛，缩小候选集合。
- 调用 DeepSeek 对候选个股的短线特征进行评分（输出上涨概率与理由）。
- 选出概率最高的前20只股票，写入 SQLite 数据库。
- 每天收市后（15:00后），对当前观察列表（watchlist）重新评估，不具备短期上涨机会的将被删除。

## 环境准备
1. 安装依赖：
```bash
pip install -r requirements.txt
```

2. 设置 DeepSeek API Key（可选，但推荐）：
```bash
export DEEPSEEK_API_KEY="你的API密钥"
```
如果未设置，将使用内置的技术面启发式打分作为回退。

## 运行
- 每日选股（生成Top20并写入数据库）：
```bash
python run_daily_selection.py
```

- 收市后清理（移除不再具备短线机会的股票）：
```bash
python cleanup_watchlist.py
```

## 数据库说明
- 数据库文件：`stock_strategy.db`
- 表：
  - `watchlist`：当前观察列表（Top20），含`symbol`、`name`、`probability`、`reason`、`features_json`、`added_date`等。
  - `predictions`：每次评估的记录，便于回溯与分析。

## 定时任务（可选）
Mac 上可使用 crontab：
```bash
crontab -e
# 每个交易日15:05进行选股，15:10进行清理，每周日进行数据库维护
5 15 * * 1-5 cd "$HOME/Stock monitoring/stock_strategy" && /usr/bin/python3 run_daily_selection.py >> logs/selection.log 2>&1
10 15 * * 1-5 cd "$HOME/Stock monitoring/stock_strategy" && /usr/bin/python3 cleanup_watchlist.py   >> logs/cleanup.log   2>&1
0 2 * * 0 cd "$HOME/Stock monitoring/stock_strategy" && /usr/bin/python3 -m stock_strategy.db_maintenance >> logs/maintenance.log 2>&1
```
请确保目录中存在 `logs/` 文件夹或将输出重定向调整为其它路径。

## 测试
```bash
# 运行单元测试
python -m pytest tests/ -v

# 代码质量检查（可选安装）
pip install flake8 black
flake8 stock_strategy/
black stock_strategy/
```

## 配置说明
项目支持通过环境变量进行配置：
- `TOP_N`: 选股数量（默认20）
- `MAX_CANDIDATES`: 最大候选数量（默认200）
- `PROBABILITY_THRESHOLD`: 概率阈值（默认0.55）
- `CLEANUP_THRESHOLD`: 清理阈值（默认0.55）
- `API_TIMEOUT`: API超时时间（默认25秒）
- `API_RETRIES`: API重试次数（默认3次）

## 改进内容
1. **统一配置管理**: 新增 `config.py` 集中管理所有配置参数
2. **完善日志系统**: 新增 `logger.py` 提供分级日志记录
3. **错误处理增强**: 新增 `utils.py` 提供重试机制和熔断器
4. **数据库维护**: 新增 `db_maintenance.py` 支持数据备份和清理
5. **单元测试**: 新增 `tests/` 目录提供基础测试覆盖
6. **代码质量**: 改进异常处理和日志记录，提高代码健壮性

## 注意事项
- 仅使用公开行情与技术指标，不包含基本面深度分析。
- DeepSeek 的评分受提示词与上下文影响，建议保留回退（启发式打分）用于稳定性。
- AkShare 数据来源可能偶有网络波动，请适当增加重试或在网络环境较好的时间段运行。