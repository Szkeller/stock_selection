from typing import Dict

import numpy as np
import pandas as pd


def _rsi(close: pd.Series, period: int = 14) -> pd.Series:
    delta = close.diff()
    up = np.where(delta > 0, delta, 0.0)
    down = np.where(delta < 0, -delta, 0.0)
    roll_up = pd.Series(up).rolling(period).mean()
    roll_down = pd.Series(down).rolling(period).mean()
    rs = roll_up / (roll_down + 1e-9)
    rsi = 100 - (100 / (1 + rs))
    rsi.index = close.index
    return rsi


def _ema(series: pd.Series, span: int) -> pd.Series:
    return series.ewm(span=span, adjust=False).mean()


def _macd(close: pd.Series):
    ema12 = _ema(close, 12)
    ema26 = _ema(close, 26)
    macd = ema12 - ema26
    signal = _ema(macd, 9)
    hist = macd - signal
    return macd, signal, hist


def _kdj(high: pd.Series, low: pd.Series, close: pd.Series, n: int = 9):
    ll = low.rolling(n).min()
    hh = high.rolling(n).max()
    rsv = (close - ll) / (hh - ll + 1e-9) * 100
    # 迭代法计算K、D
    K = pd.Series(index=close.index, dtype=float)
    D = pd.Series(index=close.index, dtype=float)
    K.iloc[0] = 50.0
    D.iloc[0] = 50.0
    for i in range(1, len(close)):
        rv = rsv.iloc[i]
        if np.isnan(rv):
            rv = K.iloc[i-1]
        K.iloc[i] = (2/3) * K.iloc[i-1] + (1/3) * rv
        D.iloc[i] = (2/3) * D.iloc[i-1] + (1/3) * K.iloc[i]
    J = 3 * K - 2 * D
    return K, D, J


def compute_technical_features(df: pd.DataFrame) -> Dict:
    """
    输入日线数据（包含列：date, open, close, high, low, volume），输出末端（最新日）的短线技术特征。
    """
    if df is None or df.empty:
        return {}
    # 确保类型
    open_ = pd.to_numeric(df["open"], errors="coerce")
    close = pd.to_numeric(df["close"], errors="coerce")
    high = pd.to_numeric(df["high"], errors="coerce")
    low = pd.to_numeric(df["low"], errors="coerce")
    volume = pd.to_numeric(df["volume"], errors="coerce")

    # 基础收益
    ret_1d = close.pct_change(1)
    ret_2d = close.pct_change(2)
    ret_5d = close.pct_change(5)

    # 均线与乖离
    ma5 = close.rolling(5).mean()
    ma20 = close.rolling(20).mean()
    ma60 = close.rolling(60).mean()
    dev_ma5 = (close - ma5) / (ma5 + 1e-9)
    dev_ma20 = (close - ma20) / (ma20 + 1e-9)
    dev_ma60 = (close - ma60) / (ma60 + 1e-9)

    # RSI
    rsi5 = _rsi(close, 5)
    rsi14 = _rsi(close, 14)

    # MACD
    macd, macd_signal, macd_hist = _macd(close)

    # 成交量相关：量比（近5日）
    vol_avg_5 = volume.rolling(5).mean()
    vol_avg_20 = volume.rolling(20).mean()
    vol_ratio_5d = volume / (vol_avg_5 + 1e-9)

    # 近期突破（近20日最高）
    high_20 = high.rolling(20).max()
    breakout_20d = (close > (high_20.shift(1)))

    # 波动率：ATR简化（近14日）
    tr = pd.concat([
        (high - low),
        (high - close.shift(1)).abs(),
        (low - close.shift(1)).abs(),
    ], axis=1).max(axis=1)
    atr14 = tr.rolling(14).mean()
    range_today = (high - low)
    range_vs_atr = range_today / (atr14 + 1e-9)

    # 布林带（20,2）
    std20 = close.rolling(20).std()
    boll_upper = ma20 + 2 * std20
    boll_lower = ma20 - 2 * std20
    boll_width = (boll_upper - boll_lower) / (ma20 + 1e-9)
    boll_pos = (close - boll_lower) / ((boll_upper - boll_lower) + 1e-9)

    # KDJ(9)
    kdj_k, kdj_d, kdj_j = _kdj(high, low, close, n=9)

    # K线形态：上影线/下影线占比
    upper_shadow = high - pd.Series(np.maximum(open_, close))
    lower_shadow = pd.Series(np.minimum(open_, close)) - low
    body = (close - open_).abs()
    upper_shadow_ratio = upper_shadow / (body + 1e-9)
    lower_shadow_ratio = lower_shadow / (body + 1e-9)

    # 跳空缺口
    gap_up = (low > high.shift(1))
    gap_down = (high < low.shift(1))

    # ===== 新增的短期上涨因子 =====
    
    # 1. 价格动量因子 - 近期价格趋势
    # 3日价格趋势
    ret_3d = close.pct_change(3)
    price_trend_3d = (close - close.shift(3)) / (close.shift(3) + 1e-9)
    # 价格加速因子（价格趋势的变化率）
    price_accel = (price_trend_3d - price_trend_3d.shift(3)) / 3
    
    # 2. 成交量趋势因子 - 成交量变化趋势
    # 成交量5日趋势
    vol_trend_5d = (volume - volume.shift(5)) / (volume.shift(5) + 1e-9)
    # 成交量加速因子
    vol_accel = (vol_trend_5d - vol_trend_5d.shift(3)) / 3
    
    # 3. 放量突破因子 - 放量突破关键价位
    # 放量突破20日高点
    vol_breakout_20d = (close > high_20.shift(1)) & (volume > volume.shift(1) * 1.5)
    
    # 4. 支撑位接近因子 - 接近重要支撑位
    # 简单支撑位（近10日最低）
    low_10 = low.rolling(10).min()
    support_distance = (close - low_10) / (low_10 + 1e-9)
    
    # 5. 均线多头排列因子
    ma_alignment = (ma5 > ma20) & (ma20 > ma60)
    
    # 6. 成交量与价格配合因子
    # 价格上涨且成交量增加
    price_vol_bull = (ret_1d > 0) & (volume > volume.shift(1))
    
    # 7. 相对强弱因子（简化版）
    # 5日相对强弱（相对于前5日）
    relative_strength_5d = ret_5d - ret_5d.shift(5)
    
    # 8. 超卖反弹因子
    # RSI5超卖后反弹
    rsi_oversold_bounce = (rsi5.shift(1) < 30) & (rsi5 > rsi5.shift(1))
    
    # 9. 布林带压缩后突破因子
    # 布林带宽度处于历史低位（近20日最小值）
    boll_squeeze = boll_width < boll_width.rolling(20).min().shift(1) * 1.1
    # 布林带突破（收盘价突破上轨）
    boll_breakout = close > boll_upper
    
    # 10. 连续上涨因子
    # 连续3日上涨
    consecutive_up = (ret_1d > 0) & (ret_1d.shift(1) > 0) & (ret_1d.shift(2) > 0)
    
    # 最新一日的特征抓取
    last = len(df) - 1
    def _val(series):
        try:
            v = float(series.iloc[last])
            if np.isnan(v):
                return None
            return v
        except Exception:
            return None

    def _bool(series):
        try:
            v = series.iloc[last]
            return bool(v)
        except Exception:
            return False

    feats = {
        "ret_1d": _val(ret_1d),
        "ret_2d": _val(ret_2d),
        "ret_3d": _val(ret_3d),
        "ret_5d": _val(ret_5d),
        "rsi_5": _val(rsi5),
        "rsi_14": _val(rsi14),
        "macd": _val(macd),
        "macd_signal": _val(macd_signal),
        "macd_hist": _val(macd_hist),
        "vol_ratio_5d": _val(vol_ratio_5d),
        "vol_avg_20": _val(vol_avg_20),
        "dev_ma5": _val(dev_ma5),
        "dev_ma20": _val(dev_ma20),
        "dev_ma60": _val(dev_ma60),
        "breakout_20d": _bool(breakout_20d),
        "range_vs_atr": _val(range_vs_atr),
        "boll_pos": _val(boll_pos),
        "boll_width": _val(boll_width),
        "kdj_k": _val(kdj_k),
        "kdj_d": _val(kdj_d),
        "kdj_j": _val(kdj_j),
        "upper_shadow_ratio": _val(upper_shadow_ratio),
        "lower_shadow_ratio": _val(lower_shadow_ratio),
        "gap_up": _bool(gap_up),
        "gap_down": _bool(gap_down),
        
        # 新增因子
        "price_trend_3d": _val(price_trend_3d),
        "price_accel": _val(price_accel),
        "vol_trend_5d": _val(vol_trend_5d),
        "vol_accel": _val(vol_accel),
        "vol_breakout_20d": _bool(vol_breakout_20d),
        "support_distance": _val(support_distance),
        "ma_alignment": _bool(ma_alignment),
        "price_vol_bull": _bool(price_vol_bull),
        "relative_strength_5d": _val(relative_strength_5d),
        "rsi_oversold_bounce": _bool(rsi_oversold_bounce),
        "boll_squeeze": _bool(boll_squeeze),
        "boll_breakout": _bool(boll_breakout),
        "consecutive_up": _bool(consecutive_up),
    }
    return feats


def features_to_text(feats: Dict) -> str:
    """将特征转换为简洁文本，供LLM评估。"""
    if not feats:
        return "特征不可用"
    def fmt(v, nd=3):
        if v is None:
            return "NA"
        return str(round(v, nd))
    return (
        f"1日涨幅: {fmt(feats.get('ret_1d'))}; 2日涨幅: {fmt(feats.get('ret_2d'))}; 3日涨幅: {fmt(feats.get('ret_3d'))}; 5日涨幅: {fmt(feats.get('ret_5d'))}; "
        f"RSI(5): {fmt(feats.get('rsi_5'))}; RSI(14): {fmt(feats.get('rsi_14'))}; "
        f"MACD: {fmt(feats.get('macd'))}; Signal: {fmt(feats.get('macd_signal'))}; Hist: {fmt(feats.get('macd_hist'))}; "
        f"量比(5日): {fmt(feats.get('vol_ratio_5d'))}; MA5乖离: {fmt(feats.get('dev_ma5'))}; MA20乖离: {fmt(feats.get('dev_ma20'))}; MA60乖离: {fmt(feats.get('dev_ma60'))}; "
        f"20日突破: {feats.get('breakout_20d')}; 日内波动/ATR14: {fmt(feats.get('range_vs_atr'))}; "
        f"BOLL位置(20,2): {fmt(feats.get('boll_pos'))}; BOLL宽度比: {fmt(feats.get('boll_width'))}; "
        f"KDJ(K/D/J): {fmt(feats.get('kdj_k'))}/{fmt(feats.get('kdj_d'))}/{fmt(feats.get('kdj_j'))}; "
        f"上影线比: {fmt(feats.get('upper_shadow_ratio'))}; 下影线比: {fmt(feats.get('lower_shadow_ratio'))}; 跳空向上: {feats.get('gap_up')}; 跳空向下: {feats.get('gap_down')}; "
        f"价格趋势(3日): {fmt(feats.get('price_trend_3d'))}; 价格加速度: {fmt(feats.get('price_accel'))}; "
        f"成交量趋势(5日): {fmt(feats.get('vol_trend_5d'))}; 成交量加速度: {fmt(feats.get('vol_accel'))}; "
        f"放量突破(20日): {feats.get('vol_breakout_20d')}; 支撑位距离: {fmt(feats.get('support_distance'))}; "
        f"均线多头排列: {feats.get('ma_alignment')}; 量价配合: {feats.get('price_vol_bull')}; "
        f"相对强弱(5日): {fmt(feats.get('relative_strength_5d'))}; RSI超卖反弹: {feats.get('rsi_oversold_bounce')}; "
        f"布林带压缩: {feats.get('boll_squeeze')}; 布林带突破: {feats.get('boll_breakout')}; 连续上涨: {feats.get('consecutive_up')}"
    )


def heuristic_short_term_score(feats: Dict) -> float:
    """启发式短线评分（0-1），在无LLM时作为回退。"""
    if not feats:
        return 0.0
    score = 0.0
    
    # 量比提升、突破加分
    vol_ratio = feats.get("vol_ratio_5d") or 0.0
    score += min(max((vol_ratio - 1.0) / 2.0, 0.0), 0.6)  # 量比>1加分，上限0.6
    if feats.get("breakout_20d"):
        score += 0.2
    
    # RSI适中倾向动量
    rsi5 = feats.get("rsi_5") or 50.0
    if 45 <= rsi5 <= 65:
        score += 0.08
    elif rsi5 > 70:
        score -= 0.12
    
    # MACD柱线为正稍加分
    macd_hist = feats.get("macd_hist") or 0.0
    if macd_hist > 0:
        score += 0.1
    
    # KDJ倾向：K>D加分，J极高为过热
    k = feats.get("kdj_k") or 50.0
    d = feats.get("kdj_d") or 50.0
    j = feats.get("kdj_j") or 50.0
    if k > d:
        score += 0.08
    if j > 100:
        score -= 0.12
    
    # BOLL位置与宽度：上轨附近略减分，宽度扩大配合突破加分
    boll_pos = feats.get("boll_pos")
    boll_width = feats.get("boll_width") or 0.0
    if boll_pos is not None:
        if 0.6 <= boll_pos <= 0.9:
            score += 0.08
        elif boll_pos >= 0.95:
            score -= 0.10
    if boll_width > 0.15 and feats.get("breakout_20d"):
        score += 0.05
    
    # MA60乖离：适度正乖离加分，过大减分
    dev60 = feats.get("dev_ma60") or 0.0
    if 0.0 < dev60 <= 0.05:
        score += 0.06
    elif dev60 > 0.10:
        score -= 0.10
    
    # 形态：长上影与跳空
    upper_shadow_ratio = feats.get("upper_shadow_ratio") or 0.0
    if upper_shadow_ratio > 1.5:
        score -= 0.12
    if feats.get("gap_up"):
        score += 0.06
    if feats.get("gap_down"):
        score -= 0.08
    
    # ===== 新增因子的评分逻辑 =====
    
    # 1. 价格趋势因子
    price_trend_3d = feats.get("price_trend_3d") or 0.0
    if price_trend_3d > 0.02:  # 3日涨幅超过2%
        score += 0.1
    elif price_trend_3d < -0.02:  # 3日跌幅超过2%
        score -= 0.1
    
    # 2. 价格加速度因子
    price_accel = feats.get("price_accel") or 0.0
    if price_accel > 0.01:  # 加速度为正
        score += 0.05
    elif price_accel < -0.01:  # 加速度为负
        score -= 0.05
    
    # 3. 成交量趋势因子
    vol_trend_5d = feats.get("vol_trend_5d") or 0.0
    if vol_trend_5d > 0.2:  # 成交量5日趋势上升超过20%
        score += 0.08
    elif vol_trend_5d < -0.2:  # 成交量5日趋势下降超过20%
        score -= 0.08
    
    # 4. 放量突破因子
    if feats.get("vol_breakout_20d"):
        score += 0.15
    
    # 5. 均线多头排列因子
    if feats.get("ma_alignment"):
        score += 0.1
    
    # 6. 量价配合因子
    if feats.get("price_vol_bull"):
        score += 0.05
    
    # 7. RSI超卖反弹因子
    if feats.get("rsi_oversold_bounce"):
        score += 0.1
    
    # 8. 布林带突破因子
    if feats.get("boll_breakout"):
        score += 0.12
    
    # 9. 连续上涨因子
    if feats.get("consecutive_up"):
        score += 0.08
    
    # 10. 相对强弱因子（简化）
    relative_strength_5d = feats.get("relative_strength_5d") or 0.0
    if relative_strength_5d > 0.02:  # 相对强于前5日
        score += 0.06
    elif relative_strength_5d < -0.02:  # 相对弱于前5日
        score -= 0.06

    return float(min(max(score, 0.0), 1.0))