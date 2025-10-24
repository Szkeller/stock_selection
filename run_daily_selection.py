import sys
import json
import time
from typing import List, Dict

from stock_strategy.db import init_db, insert_prediction, replace_watchlist, get_watchlist
from stock_strategy.strategy import select_top_n
from stock_strategy.logger import get_logger
from stock_strategy.config import config
from stock_strategy.utils import retry

import os

logger = get_logger('daily_selection')

def _clear_proxies():
    for k in ["HTTP_PROXY","HTTPS_PROXY","http_proxy","https_proxy","ALL_PROXY","all_proxy","NO_PROXY","no_proxy"]:
        os.environ.pop(k, None)


@retry(max_attempts=3, delay=5.0, backoff=2.0)
def _select_top_n_with_retry(n: int, max_candidates: int, start_days: int = None):
    """带重试机制的选股函数"""
    return select_top_n(n=n, max_candidates=max_candidates, start_days=start_days)


def main(topn: int = None, max_candidates: int = None):
    if topn is None:
        topn = config.top_n
    if max_candidates is None:
        max_candidates = config.max_candidates
        
    _clear_proxies()
    init_db()
    logger.info(f"开始每日选股：Top{topn}（候选最多{max_candidates}）")
    
    try:
        # 先尝试使用较小的历史天数来减少数据请求量
        top_list: List[Dict] = _select_top_n_with_retry(
            n=topn, 
            max_candidates=max_candidates, 
            start_days=60  # 减少历史天数以降低数据请求量
        )
        
        if not top_list:
            logger.warning("未选出任何股票，尝试使用上一次的结果")
            # 如果选股失败，使用上一次的结果
            previous_list = get_watchlist()
            if previous_list:
                top_list = previous_list
                logger.info(f"使用上一次的选股结果，共{len(top_list)}只股票")
            else:
                logger.warning("无上一次选股结果可用")
                return

        # 写入预测记录
        for rec in top_list:
            insert_prediction(rec)

        # 刷新watchlist
        replace_watchlist(top_list)

        # 打印结果
        logger.info(f"选股完成，共选出{len(top_list)}只股票")
        print("今日选股结果：")
        for i, e in enumerate(top_list, start=1):
            print(f"{i:02d}. {e['name']}({e['symbol']}) 概率={e['probability']:.3f} 理由={e.get('reason','')}")
            # 可选：详细特征
            # print(json.dumps(e.get('features', {}), ensure_ascii=False))
            
    except Exception as e:
        logger.error(f"选股过程中发生错误: {e}")
        # 添加更详细的错误信息
        import traceback
        logger.error(f"详细错误信息: {traceback.format_exc()}")
        
        # 即使出错也尝试使用上一次的结果
        try:
            logger.info("尝试使用上一次的选股结果...")
            previous_list = get_watchlist()
            if previous_list:
                top_list = previous_list
                logger.info(f"使用上一次的选股结果，共{len(top_list)}只股票")
                print("今日选股结果（使用上一次数据）：")
                for i, e in enumerate(top_list, start=1):
                    print(f"{i:02d}. {e['name']}({e['symbol']}) 概率={e['probability']:.3f} 理由={e.get('reason','')}")
            else:
                logger.error("无上一次选股结果可用，程序退出")
                raise
        except Exception as fallback_error:
            logger.error(f"降级方案也失败了: {fallback_error}")
            raise


if __name__ == "__main__":
    # 可支持命令行参数调整TopN与候选数量
    t = 20
    c = 200
    if len(sys.argv) >= 2:
        try:
            t = int(sys.argv[1])
        except Exception:
            pass
    if len(sys.argv) >= 3:
        try:
            c = int(sys.argv[2])
        except Exception:
            pass
    main(topn=t, max_candidates=c)