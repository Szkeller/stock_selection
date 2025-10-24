import datetime as dt
import time
from typing import List, Optional

import pandas as pd

from .logger import get_logger
from .utils import retry, safe_execute
from .config import config

logger = get_logger('data')

try:
    import akshare as ak
except Exception as e:
    raise RuntimeError("请先安装 akshare：pip install akshare") from e

try:
    import baostock as bs
    bs.login()  # 登录baostock
except Exception as e:
    logger.warning(f"无法初始化baostock: {e}，部分功能可能不可用")
    bs = None


@retry(max_attempts=config.data_retries, delay=config.data_retry_delay)
def _try_provider(func) -> Optional[pd.DataFrame]:
    """调用数据源函数，带重试与简单校验。"""
    try:
        df = func()
        # 基本校验：非空且行数合理
        if isinstance(df, pd.DataFrame) and not df.empty and len(df) > 100:
            logger.info(f"成功获取数据，行数: {len(df)}")
            return df
        else:
            logger.warning(f"获取的数据不符合要求: empty={df.empty}, rows={len(df) if not df.empty else 0}")
            return None
    except Exception as e:
        logger.error(f"获取数据时发生错误: {e}")
        raise


def _fetch_spot_baostock() -> Optional[pd.DataFrame]:
    """使用baostock获取A股当日行情"""
    if bs is None:
        return None
    
    try:
        # 获取当前交易日
        rs = bs.query_trade_dates(start_date=dt.date.today().strftime("%Y-%m-%d"), 
                                  end_date=dt.date.today().strftime("%Y-%m-%d"))
        data_list = []
        while (rs.error_code == '0') & rs.next():
            data_list.append(rs.get_row_data())
        
        if not data_list or data_list[0][1] != '1':  # 1表示是交易日
            logger.warning("今天不是交易日")
            return None
            
        # 获取股票信息（只获取基本信息，不获取实时行情以避免超时）
        rs = bs.query_all_stock(day=dt.date.today().strftime("%Y-%m-%d"))
        data_list = []
        while (rs.error_code == '0') & rs.next():
            data_list.append(rs.get_row_data())
            
        if not data_list:
            return None
            
        # 转换为DataFrame
        df = pd.DataFrame(data_list, columns=rs.fields)
        
        # 只包含基本信息的股票列表
        # baostock的字段是code和code_name，需要映射为通用字段
        result_df = df.rename(columns={'code': 'symbol', 'code_name': 'name'})
        
        # 添加一些空列以便与其他数据源保持一致
        for col in ['price', 'pct_chg', 'chg', 'volume', 'amount', 'high', 'low', 'open', 'prev_close', 'vol_ratio', 'turnover', 'limit_up_price', 'limit_down_price']:
            if col not in result_df.columns:
                result_df[col] = None
        
        return result_df
    except Exception as e:
        logger.error(f"使用baostock获取数据时发生错误: {e}")
        return None


def fetch_spot_list() -> pd.DataFrame:
    """获取A股当日行情，自动选择最稳定源（EastMoney优先，失败则回退Sina）。"""
    logger.info("开始获取A股当日行情")
    providers = [
        ("eastmoney", getattr(ak, "stock_zh_a_spot_em", None)),
        ("sina", getattr(ak, "stock_zh_a_spot", None)),
    ]
    
    # 如果baostock可用，也添加为数据源选项
    if bs is not None:
        providers.append(("baostock", _fetch_spot_baostock))
    
    candidates: List[tuple[str, pd.DataFrame]] = []
    for name, func in providers:
        if name == "baostock":
            # baostock是特殊函数，直接调用
            try:
                df = _try_provider(func)
                if df is not None:
                    candidates.append((name, df))
                    logger.info(f"成功从 {name} 获取数据，行数: {len(df)}")
            except Exception as e:
                logger.warning(f"从 {name} 获取数据失败: {e}")
        elif callable(func):
            try:
                df = _try_provider(func)
                if df is not None:
                    candidates.append((name, df))
                    logger.info(f"成功从 {name} 获取数据，行数: {len(df)}")
            except Exception as e:
                logger.warning(f"从 {name} 获取数据失败: {e}")
    
    if not candidates:
        raise RuntimeError("无法获取当日行情：所有数据源失败（EastMoney/Sina/baostock）。")
    
    # 选择行数最多的作为稳定源（通常EastMoney行数更多），并做列统一
    provider_name, df = sorted(candidates, key=lambda x: len(x[1]), reverse=True)[0]
    logger.info(f"选择数据源: {provider_name}")

    # 根据数据源进行列名映射
    if provider_name == "baostock":
        # baostock列名映射
        col_map = {
            "symbol": "symbol",
            "name": "name",
            "close": "price",
            "pctChg": "pct_chg",
            "volume": "volume",
            "amount": "amount",
            "high": "high",
            "low": "low",
            "open": "open",
            "preclose": "prev_close",
            "turn": "turnover",
        }
    else:
        # akshare列名映射
        col_map = {
            "代码": "symbol",
            "名称": "name",
            "最新价": "price",
            "涨跌幅": "pct_chg",
            "涨跌额": "chg",
            "成交量": "volume",
            "成交额": "amount",
            "最高": "high",
            "最低": "low",
            "今开": "open",
            "昨收": "prev_close",
            "量比": "vol_ratio",
            "换手率": "turnover",
            "涨停价": "limit_up_price",
            "跌停价": "limit_down_price",
        }
    
    for c_cn, c_en in col_map.items():
        if c_cn in df.columns:
            df.rename(columns={c_cn: c_en}, inplace=True)
            
    # 补充必备列
    if "symbol" not in df.columns:
        raise ValueError(f"{provider_name} spot数据缺少symbol列，请检查数据源接口返回。")
    if "name" not in df.columns:
        df["name"] = ""
        
    # 只保留常用字段
    keep_cols = [
        "symbol", "name", "price", "pct_chg", "chg", "volume", "amount",
        "high", "low", "open", "prev_close", "vol_ratio", "turnover",
        "limit_up_price", "limit_down_price",
    ]
    df = df[[c for c in keep_cols if c in df.columns]].copy()

    # 类型转换
    for num_col in ["price", "pct_chg", "chg", "volume", "amount", "high", "low", "open", "prev_close", "vol_ratio", "turnover", "limit_up_price", "limit_down_price"]:
        if num_col in df.columns:
            df[num_col] = pd.to_numeric(df[num_col], errors="coerce")

    # 标记过滤条件
    name_series = df["name"].astype(str)
    df["is_st"] = name_series.str.contains("ST", case=False) | name_series.str.contains(r"\*ST", case=False)
    vol = df.get("volume", pd.Series([None] * len(df)))
    amt = df.get("amount", pd.Series([None] * len(df)))
    df["is_suspended"] = (vol.fillna(0) <= 0) | (amt.fillna(0) <= 0)

    # 涨跌停判断：优先使用涨跌停价列，否则用涨跌幅阈值近似
    if "limit_up_price" in df.columns:
        df["is_limit_up"] = (df["price"].round(4) == df["limit_up_price"].round(4))
    else:
        df["is_limit_up"] = (df["pct_chg"] >= 9.5)
    if "limit_down_price" in df.columns:
        df["is_limit_down"] = (df["price"].round(4) == df["limit_down_price"].round(4))
    else:
        df["is_limit_down"] = (df["pct_chg"] <= -9.5)

    return df


@retry(max_attempts=config.data_retries, delay=0.5, backoff=2.0)
def _fetch_hist_k_once(symbol: str, start_date: str, end_date: str, adjust: str) -> pd.DataFrame:
    """单次获取历史K线数据"""
    # 首先尝试使用akshare获取
    try:
        raw = ak.stock_zh_a_hist(symbol=symbol, period="daily", start_date=start_date, end_date=end_date, adjust=adjust)
        if isinstance(raw, pd.DataFrame) and not raw.empty and len(raw) >= 60:
            return raw
    except Exception as e:
        logger.warning(f"使用akshare获取历史数据失败: {e}")
    
    # 如果akshare失败，尝试使用baostock获取
    if bs is not None:
        try:
            # baostock需要将股票代码转换为特定格式
            bs_symbol = _convert_symbol_for_baostock(symbol)
            rs = bs.query_history_k_data_plus(
                bs_symbol,
                "date,code,open,high,low,close,volume,pctChg",
                start_date=start_date,
                end_date=end_date,
                frequency="d",
                adjustflag="3" if adjust == "qfq" else "0"  # 3为前复权，0为不复权
            )
            
            data_list = []
            while (rs.error_code == '0') & rs.next():
                data_list.append(rs.get_row_data())
                
            if data_list:
                raw = pd.DataFrame(data_list, columns=rs.fields)
                if isinstance(raw, pd.DataFrame) and not raw.empty and len(raw) >= 60:
                    return raw
        except Exception as e:
            logger.warning(f"使用baostock获取历史数据失败: {e}")
    
    raise RuntimeError("历史数据不足或为空")


def _convert_symbol_for_baostock(symbol: str) -> str:
    """将股票代码转换为baostock格式"""
    if symbol.startswith('6'):
        return f"sh.{symbol}"
    elif symbol.startswith(('0', '3')):
        return f"sz.{symbol}"
    else:
        # 默认使用sh前缀
        return f"sh.{symbol}"


def fetch_hist_k(symbol: str, start_date: str, end_date: Optional[str] = None, adjust: str = "qfq") -> pd.DataFrame:
    """
    获取单个股票历史K线（日线）。
    - symbol: 如 "000001"、"600519" 等。
    - start_date: "YYYYMMDD" 格式。
    - end_date: 默认为今天("YYYYMMDD")。
    - adjust: 复权方式，默认前复权("qfq")。
    返回列统一为：date, open, close, high, low, volume, pct_chg
    """
    if end_date is None:
        end_date = dt.date.today().strftime("%Y%m%d")

    logger.debug(f"获取股票 {symbol} 历史数据，日期范围: {start_date} - {end_date}")
    
    try:
        # 首先尝试前复权
        raw = _fetch_hist_k_once(symbol, start_date, end_date, adjust)
        logger.debug(f"成功获取股票 {symbol} 前复权数据，行数: {len(raw)}")
    except Exception as e:
        logger.warning(f"获取股票 {symbol} 前复权数据失败: {e}，尝试不复权")
        try:
            # 尝试不复权作为兜底
            raw = _fetch_hist_k_once(symbol, start_date, end_date, None)
            logger.debug(f"成功获取股票 {symbol} 不复权数据，行数: {len(raw)}")
        except Exception as e2:
            logger.error(f"获取股票 {symbol} 历史数据完全失败: {e2}")
            raise RuntimeError(f"获取历史K线失败：{e2}")

    # 常见列名映射
    col_map = {
        "日期": "date",
        "开盘": "open",
        "收盘": "close",
        "最高": "high",
        "最低": "low",
        "成交量": "volume",
        "涨跌幅": "pct_chg",
    }
    for c_cn, c_en in col_map.items():
        if c_cn in raw.columns:
            raw.rename(columns={c_cn: c_en}, inplace=True)
    # 选择必要列
    need = ["date", "open", "close", "high", "low", "volume", "pct_chg"]
    df = raw[[c for c in need if c in raw.columns]].copy()
    # 类型与排序处理
    df["date"] = pd.to_datetime(df["date"]).dt.date
    df.sort_values("date", inplace=True)
    df.reset_index(drop=True, inplace=True)

    # 最小限流（避免接口频繁调用触发限制）
    time.sleep(config.rate_limit_delay)
    return df


def get_all_symbols(limit: Optional[int] = None) -> List[str]:
    """获取全部A股代码（可选限制数量）。"""
    spot = fetch_spot_list()
    codes = spot["symbol"].astype(str).tolist()
    if limit:
        codes = codes[:limit]
    return codes