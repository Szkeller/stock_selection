#!/bin/bash

# 股票策略每日任务脚本
# 包含选股和数据库维护

# 设置项目路径
PROJECT_PATH="/Users/kellerzhang/Stock monitoring/stock_strategy"
LOG_PATH="$PROJECT_PATH/logs"
DATE_STAMP=$(date +%Y%m%d_%H%M%S)

# 创建日志目录
mkdir -p $LOG_PATH

# 激活虚拟环境并执行每日选股
cd $PROJECT_PATH
source .venv/bin/activate

# 执行每日选股
echo "[$(date)] 开始执行每日选股任务" >> $LOG_PATH/daily_task.log
python run_daily_selection.py >> $LOG_PATH/daily_selection_$DATE_STAMP.log 2>&1
if [ $? -ne 0 ]; then
    echo "[$(date)] 每日选股任务执行失败" >> $LOG_PATH/daily_task.log
    exit 1
fi

# 执行数据库维护
echo "[$(date)] 开始执行数据库维护" >> $LOG_PATH/daily_task.log
python -c "from stock_strategy.db_maintenance import maintain_database; maintain_database()" >> $LOG_PATH/db_maintenance_$DATE_STAMP.log 2>&1
if [ $? -ne 0 ]; then
    echo "[$(date)] 数据库维护任务执行失败" >> $LOG_PATH/daily_task.log
    exit 1
fi

# 清理超过7天的日志文件
find $LOG_PATH -name "*.log" -mtime +7 -delete

echo "[$(date)] 每日任务完成" >> $LOG_PATH/daily_task.log