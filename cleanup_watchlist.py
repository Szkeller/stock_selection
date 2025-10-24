import datetime as dt
import os

from stock_strategy.db import init_db, get_watchlist, delete_from_watchlist
from stock_strategy.data_sources import fetch_hist_k
from stock_strategy.features import compute_technical_features, heuristic_short_term_score
from stock_strategy.deepseek_client import DeepSeekClient
from stock_strategy.logger import get_logger
from stock_strategy.config import config

logger = get_logger('cleanup')


def _clear_proxies():
    for k in ["HTTP_PROXY","HTTPS_PROXY","http_proxy","https_proxy","ALL_PROXY","all_proxy","NO_PROXY","no_proxy"]:
        os.environ.pop(k, None)


def main():
    _clear_proxies()
    init_db()
    wl = get_watchlist()
    if not wl:
        logger.info("watchlist为空，无需清理。")
        return

    today = dt.date.today()
    start_date = (today - dt.timedelta(days=config.start_days)).strftime("%Y%m%d")
    client = DeepSeekClient()

    logger.info(f"开始清理watchlist，当前数量：{len(wl)}，阈值={config.cleanup_threshold}")
    removed = 0
    for item in wl:
        symbol = item["symbol"]
        name = item.get("name", "")
        try:
            hist = fetch_hist_k(symbol, start_date=start_date)
            feats = compute_technical_features(hist)
            if client.is_available():
                scored = client.score_stock(symbol, name, feats)
                prob = float(scored["probability"])
                reason = scored.get("reason", "")
            else:
                prob = heuristic_short_term_score(feats)
                reason = "启发式评分"
            if prob < config.cleanup_threshold:
                delete_from_watchlist(symbol)
                removed += 1
                logger.info(f"移除：{name}({symbol}) 概率={prob:.3f} 理由={reason}")
            else:
                logger.info(f"保留：{name}({symbol}) 概率={prob:.3f}")
        except Exception as e:
            # 数据异常时谨慎移除或保留，这里选择移除以保证清单有效性
            delete_from_watchlist(symbol)
            removed += 1
            logger.error(f"移除（异常）：{name}({symbol}) 错误={e}")

    logger.info(f"清理完成，移除数量：{removed}，剩余：{len(wl) - removed}")


if __name__ == "__main__":
    main()