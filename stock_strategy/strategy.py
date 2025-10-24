import datetime as dt
import time
from typing import Dict, List, Tuple

import pandas as pd
from tqdm import tqdm

from .data_sources import fetch_spot_list, fetch_hist_k
from .features import compute_technical_features, heuristic_short_term_score
from .deepseek_client import DeepSeekClient
from .logger import get_logger
from .config import config

logger = get_logger('strategy')


def _preselect_candidates(spot: pd.DataFrame, max_candidates: int = None) -> pd.DataFrame:
    """基于当日行情做初步预筛，减少后续历史抓取与LLM调用量。"""
    if max_candidates is None:
        max_candidates = config.max_candidates
        
    logger.info(f"开始预选候选股票，目标数量: {max_candidates}")
    df = spot.copy()
    df["vol_ratio"] = pd.to_numeric(df.get("vol_ratio"), errors="coerce")
    df["pct_chg"] = pd.to_numeric(df.get("pct_chg"), errors="coerce")

    # 剔除 ST、停牌、涨跌停
    original_count = len(df)
    for flag in ["is_st", "is_suspended", "is_limit_up", "is_limit_down"]:
        if flag in df.columns:
            df = df[~df[flag].fillna(False)]
    filtered_count = len(df)
    logger.info(f"过滤ST、停牌、涨跌停后剩余: {filtered_count}/{original_count}")

    # 剔除北交所代码，避免历史数据接口兼容性问题
    df = df[~df["symbol"].astype(str).str.startswith("bj")]
    bj_filtered_count = len(df)
    logger.info(f"过滤北交所代码后剩余: {bj_filtered_count}/{filtered_count}")
    
    # 剔除科创板股票（688开头的代码）
    df = df[~df["symbol"].astype(str).str.startswith("688")]
    sci_tech_filtered_count = len(df)
    logger.info(f"过滤科创板代码后剩余: {sci_tech_filtered_count}/{bj_filtered_count}")

    # 优先选择量比与涨跌幅适中区间，避免极端超买导致统一偏低概率
    moderate = df[
        (df["vol_ratio"] >= config.min_vol_ratio) & 
        (df["vol_ratio"] <= config.max_vol_ratio) & 
        (df["pct_chg"] >= config.min_pct_chg) & 
        (df["pct_chg"] <= config.max_pct_chg)
    ]
    moderate = moderate.sort_values(["vol_ratio", "pct_chg"], ascending=[False, False]).head(max_candidates)
    logger.info(f"适中区间候选数量: {len(moderate)}")

    # 若不够，再补充高量比与动量强者作为补集
    remain = max_candidates - len(moderate)
    if remain > 0:
        df_v = df.sort_values("vol_ratio", ascending=False).head(max(100, remain))
        df_p = df.sort_values("pct_chg", ascending=False).head(max(100, remain))
        merged = pd.concat([moderate, df_v, df_p], ignore_index=True).drop_duplicates(subset=["symbol"])  
        merged = merged.head(max_candidates)
        logger.info(f"补充后最终候选数量: {len(merged)}")
        return merged.reset_index(drop=True)
    else:
        return moderate.reset_index(drop=True)


def select_top_n(n: int = None, max_candidates: int = None, start_days: int = None) -> List[Dict]:
    """完整流程：spot预筛 -> 特征评估 -> 选出Top N（含概率阈值回填）。"""
    if n is None:
        n = config.top_n
    if max_candidates is None:
        max_candidates = config.max_candidates
    if start_days is None:
        start_days = config.start_days
        
    logger.info(f"开始选股流程: Top{n}, 候选{max_candidates}, 历史天数{start_days}")
    
    spot = fetch_spot_list()
    cands = _preselect_candidates(spot, max_candidates=max_candidates)
    evals = evaluate_candidates(cands, start_days=start_days, use_llm=True)
    evals_sorted = sorted(evals, key=lambda x: x["probability"], reverse=True)

    # 先取概率>=阈值的，若不足N则用剩余最高概率回填
    positives = [e for e in evals_sorted if e["probability"] >= config.probability_threshold]
    if len(positives) >= n:
        result = positives[:n]
        logger.info(f"选出{n}只高概率股票，最低概率: {result[-1]['probability']:.3f}")
    else:
        fill = [e for e in evals_sorted if e not in positives]
        result = (positives + fill)[:n]
        if result:
            logger.info(f"高概率股票不足{n}只，补充后最低概率: {result[-1]['probability']:.3f}")
        else:
            logger.warning("未选出任何股票")
    
    return result


def evaluate_candidates(cands: pd.DataFrame, start_days: int = 120, use_llm: bool = True) -> List[Dict]:
    """
    对候选集合计算特征，并用DeepSeek或启发式进行评分。
    返回列表项包含：symbol, name, probability, reason, features
    """
    today = dt.date.today()
    start_date = (today - dt.timedelta(days=start_days)).strftime("%Y%m%d")
    client = DeepSeekClient()
    results = []

    for _, row in tqdm(cands.iterrows(), total=len(cands), desc="评估候选"):
        symbol = str(row["symbol"])
        name = str(row.get("name", ""))
        try:
            hist = fetch_hist_k(symbol, start_date=start_date)
            feats = compute_technical_features(hist)
            if use_llm:
                scored = client.score_stock(symbol, name, feats)
            else:
                scored = {"probability": heuristic_short_term_score(feats), "reason": "启发式评分"}
            results.append({
                "symbol": symbol,
                "name": name,
                "probability": float(scored["probability"]),
                "reason": scored.get("reason", ""),
                "features": feats,
            })
        except Exception as e:
            results.append({
                "symbol": symbol,
                "name": name,
                "probability": 0.0,
                "reason": f"数据或评估错误: {e}",
                "features": {},
            })
        # 微限流，降低源站压力
        time.sleep(config.rate_limit_delay)
    return results