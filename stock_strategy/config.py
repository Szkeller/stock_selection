"""
统一的配置管理模块
"""
import os
from typing import Dict, Any
from dataclasses import dataclass


@dataclass
class StrategyConfig:
    """策略配置类"""
    # 选股参数
    top_n: int = 20
    max_candidates: int = 200
    start_days: int = 120
    
    # 阈值设置
    probability_threshold: float = 0.55
    cleanup_threshold: float = 0.55
    
    # 技术指标参数
    rsi_period: int = 14
    macd_fast: int = 12
    macd_slow: int = 26
    macd_signal: int = 9
    
    # 预选条件
    min_vol_ratio: float = 1.1
    max_vol_ratio: float = 2.5
    min_pct_chg: float = -2.0
    max_pct_chg: float = 3.0
    
    # API设置
    api_timeout: int = 25
    api_retries: int = 3
    rate_limit_delay: float = 0.05
    
    # 数据源设置
    data_retries: int = 3
    data_retry_delay: float = 1.0
    
    @classmethod
    def from_env(cls) -> 'StrategyConfig':
        """从环境变量加载配置"""
        config = cls()
        
        # 从环境变量覆盖配置
        env_mappings = {
            'TOP_N': ('top_n', int),
            'MAX_CANDIDATES': ('max_candidates', int),
            'PROBABILITY_THRESHOLD': ('probability_threshold', float),
            'CLEANUP_THRESHOLD': ('cleanup_threshold', float),
            'API_TIMEOUT': ('api_timeout', int),
            'API_RETRIES': ('api_retries', int),
        }
        
        for env_key, (attr_name, attr_type) in env_mappings.items():
            env_value = os.getenv(env_key)
            if env_value is not None:
                try:
                    setattr(config, attr_name, attr_type(env_value))
                except (ValueError, TypeError):
                    pass
        
        return config
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典格式"""
        return {
            field.name: getattr(self, field.name)
            for field in self.__dataclass_fields__.values()
        }


# 全局配置实例
config = StrategyConfig.from_env()