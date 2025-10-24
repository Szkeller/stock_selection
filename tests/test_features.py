"""
单元测试模块
"""
import unittest
import pandas as pd
from unittest.mock import patch, MagicMock

from stock_strategy.features import compute_technical_features, heuristic_short_term_score
from stock_strategy.config import StrategyConfig


class TestFeatures(unittest.TestCase):
    """测试技术指标计算"""
    
    def setUp(self):
        """设置测试数据"""
        # 创建模拟的K线数据
        dates = pd.date_range('2023-01-01', periods=100, freq='D')
        self.test_data = pd.DataFrame({
            'date': dates,
            'open': [10 + i * 0.1 for i in range(100)],
            'close': [10.1 + i * 0.1 for i in range(100)],
            'high': [10.2 + i * 0.1 for i in range(100)],
            'low': [9.9 + i * 0.1 for i in range(100)],
            'volume': [1000000 + i * 10000 for i in range(100)]
        })
    
    def test_compute_technical_features(self):
        """测试技术特征计算"""
        features = compute_technical_features(self.test_data)
        
        # 检查关键特征是否存在
        expected_features = [
            'ret_1d', 'ret_2d', 'ret_5d',
            'rsi_5', 'rsi_14',
            'macd', 'macd_signal', 'macd_hist',
            'vol_ratio_5d',
            'dev_ma5', 'dev_ma20', 'dev_ma60',
            'breakout_20d',
            'boll_pos', 'boll_width',
            'kdj_k', 'kdj_d', 'kdj_j'
        ]
        
        for feature in expected_features:
            self.assertIn(feature, features)
            self.assertIsNotNone(features[feature])
    
    def test_heuristic_short_term_score(self):
        """测试启发式评分"""
        features = compute_technical_features(self.test_data)
        score = heuristic_short_term_score(features)
        
        # 检查评分范围
        self.assertIsInstance(score, float)
        self.assertGreaterEqual(score, 0.0)
        self.assertLessEqual(score, 1.0)


class TestConfig(unittest.TestCase):
    """测试配置管理"""
    
    def test_config_defaults(self):
        """测试默认配置"""
        config = StrategyConfig()
        
        self.assertEqual(config.top_n, 20)
        self.assertEqual(config.max_candidates, 200)
        self.assertEqual(config.probability_threshold, 0.55)
    
    @patch.dict('os.environ', {'TOP_N': '30', 'PROBABILITY_THRESHOLD': '0.6'})
    def test_config_from_env(self):
        """测试从环境变量加载配置"""
        config = StrategyConfig.from_env()
        
        self.assertEqual(config.top_n, 30)
        self.assertEqual(config.probability_threshold, 0.6)


class TestDataSource(unittest.TestCase):
    """测试数据源"""
    
    @patch('stock_strategy.data_sources.ak.stock_zh_a_spot_em')
    def test_fetch_spot_list_success(self, mock_spot):
        """测试成功获取现货数据"""
        # 模拟返回数据
        mock_data = pd.DataFrame({
            '代码': ['000001', '000002'],
            '名称': ['平安银行', '万科A'],
            '最新价': [10.0, 15.0],
            '涨跌幅': [1.0, -0.5],
            '成交量': [1000000, 2000000]
        })
        mock_spot.return_value = mock_data
        
        from stock_strategy.data_sources import fetch_spot_list
        
        result = fetch_spot_list()
        
        self.assertIsInstance(result, pd.DataFrame)
        self.assertEqual(len(result), 2)
        self.assertIn('symbol', result.columns)
        self.assertIn('name', result.columns)


if __name__ == '__main__':
    unittest.main()