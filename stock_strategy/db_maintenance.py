"""
数据库管理和维护工具
"""
import os
import sqlite3
import datetime as dt
from typing import List, Dict, Optional

from .logger import get_logger
from .config import config

logger = get_logger('database_maintenance')

# 数据库路径：项目根目录下
DB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "stock_strategy.db")


def backup_database(backup_path: Optional[str] = None) -> str:
    """
    备份数据库
    
    Args:
        backup_path: 备份文件路径，如果为None则自动生成
    
    Returns:
        备份文件路径
    """
    if backup_path is None:
        timestamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = os.path.join(
            os.path.dirname(DB_PATH),
            f"stock_strategy_backup_{timestamp}.db"
        )
    
    try:
        # 连接源数据库
        source_conn = sqlite3.connect(DB_PATH)
        backup_conn = sqlite3.connect(backup_path)
        
        # 执行备份
        source_conn.backup(backup_conn)
        
        source_conn.close()
        backup_conn.close()
        
        logger.info(f"数据库备份成功: {backup_path}")
        return backup_path
        
    except Exception as e:
        logger.error(f"数据库备份失败: {e}")
        raise


def cleanup_old_predictions(days_to_keep: int = 30) -> int:
    """
    清理旧的预测记录
    
    Args:
        days_to_keep: 保留天数
    
    Returns:
        删除的记录数
    """
    try:
        conn = sqlite3.connect(DB_PATH)
        cur = conn.cursor()
        
        cutoff_date = (dt.date.today() - dt.timedelta(days=days_to_keep)).isoformat()
        
        cur.execute("DELETE FROM predictions WHERE date < ?", (cutoff_date,))
        deleted_count = cur.rowcount
        
        conn.commit()
        conn.close()
        
        logger.info(f"清理了 {deleted_count} 条旧预测记录")
        return deleted_count
        
    except Exception as e:
        logger.error(f"清理旧预测记录失败: {e}")
        raise


def vacuum_database():
    """清理数据库碎片"""
    try:
        conn = sqlite3.connect(DB_PATH)
        cur = conn.cursor()
        
        cur.execute("VACUUM")
        
        conn.commit()
        conn.close()
        
        logger.info("数据库碎片清理完成")
        
    except Exception as e:
        logger.error(f"数据库碎片清理失败: {e}")
        raise


def get_database_stats() -> Dict:
    """获取数据库统计信息"""
    try:
        conn = sqlite3.connect(DB_PATH)
        cur = conn.cursor()
        
        stats = {}
        
        # 获取表大小
        for table in ['watchlist', 'predictions']:
            cur.execute(f"SELECT COUNT(*) FROM {table}")
            stats[f"{table}_count"] = cur.fetchone()[0]
        
        # 获取数据库文件大小
        stats["db_size_mb"] = os.path.getsize(DB_PATH) / (1024 * 1024)
        
        # 获取最早和最新的预测日期
        cur.execute("SELECT MIN(date), MAX(date) FROM predictions")
        result = cur.fetchone()
        if result[0]:
            stats["predictions_date_range"] = f"{result[0]} ~ {result[1]}"
        
        conn.close()
        
        return stats
        
    except Exception as e:
        logger.error(f"获取数据库统计信息失败: {e}")
        raise


def maintain_database():
    """执行数据库维护任务"""
    logger.info("开始数据库维护")
    
    try:
        # 获取维护前统计
        stats_before = get_database_stats()
        logger.info(f"维护前统计: {stats_before}")
        
        # 清理旧记录
        deleted_count = cleanup_old_predictions(days_to_keep=30)
        
        # 清理碎片
        vacuum_database()
        
        # 获取维护后统计
        stats_after = get_database_stats()
        logger.info(f"维护后统计: {stats_after}")
        
        logger.info("数据库维护完成")
        
    except Exception as e:
        logger.error(f"数据库维护失败: {e}")
        raise


if __name__ == "__main__":
    maintain_database()