import json
import os
from typing import Dict, Optional

import requests

from .features import heuristic_short_term_score, features_to_text
from .logger import get_logger
from .utils import retry, CircuitBreaker
from .config import config

logger = get_logger('deepseek')


class DeepSeekClient:
    def __init__(self, api_key: Optional[str] = None, model: str = "deepseek-chat"):
        self.api_key = api_key or os.getenv("DEEPSEEK_API_KEY")
        # 尝试从项目根目录的 .env 读取 DEEPSEEK_API_KEY
        if not self.api_key:
            try:
                import os as _os
                path_env = _os.path.join(_os.path.dirname(_os.path.dirname(__file__)), ".env")
                if _os.path.exists(path_env):
                    with open(path_env, "r") as f:
                        for line in f:
                            line = line.strip()
                            if not line or line.startswith("#"):
                                continue
                            if line.startswith("DEEPSEEK_API_KEY"):
                                if "=" in line:
                                    _, val = line.split("=", 1)
                                elif ":" in line:
                                    _, val = line.split(":", 1)
                                else:
                                    val = ""
                                self.api_key = val.strip().strip('"').strip("'")
                                break
            except Exception:
                pass
        self.model = model
        self.url = "https://api.deepseek.com/v1/chat/completions"
        
        # 设置熔断器
        self.circuit_breaker = CircuitBreaker(
            failure_threshold=5,
            recovery_timeout=60.0,
            expected_exception=Exception
        )

    def is_available(self) -> bool:
        return bool(self.api_key)

    def _headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    def score_stock(self, symbol: str, name: str, features: Dict) -> Dict:
        """
        返回：{"probability": float(0-1), "reason": str}
        若API不可用或解析失败，则回退启发式评分。
        """
        feature_text = features_to_text(features)
        if not self.is_available():
            return {
                "probability": heuristic_short_term_score(features),
                "reason": "回退启发式评分（未设置DEEPSEEK_API_KEY）",
            }

        prompt = (
            "你是一名量化交易的短线助手。基于下列A股个股的最新日线技术特征，判断未来1-2个交易日内上涨的概率。"
            "只输出严格JSON：{\"probability\": 小数, \"verdict\": \"buy|hold|avoid\", \"reason\": \"...\"}.\n"
            "请使用加权评分并避免概率集中：\n"
            "- 强看涨（0.75-0.90）：满足≥3项强信号：20日突破=true；MACD柱线>0且MACD>Signal；RSI(5)在45-65；量比(5日)在1.1-2.5；MA5乖离为正且不超过+4%；KDJ中K>D且J不过热(<100)；BOLL位置在0.6-0.9。\n"
            "- 温和看涨（0.58-0.75）：满足≥2项正信号且负信号不明显。\n"
            "- 中性（0.42-0.58）：信号互相抵消或不明确。\n"
            "- 看跌（0.20-0.42）：满足≥2项：RSI(5)>70或J>100；MACD柱线<0；MA60乖离过大(>+10%)；BOLL位置>0.95伴随长上影；跌破MA20或跳空向下。\n"
            "加权示例（可按组合调整）：量比(+0~+0.6)、突破(+0.2)、RSI适中(+0.08)、MACD柱线>0(+0.10)、K>D(+0.08)、J>100(-0.12)、BOLL位置0.6-0.9(+0.08)/>0.95(-0.10)、MA60乖离适度(+0.06)/过大(-0.10)、长上影>1.5(-0.12)、跳空向上(+0.06)/向下(-0.08)。\n"
            "禁止使用单一固定值（如0.42）；根据指标数量与强弱给出差异化概率，保留3位小数。\n"
            f"股票: {name}({symbol})\n特征: {feature_text}\n"
        )

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": "你是严谨的量化短线交易助手，输出必须为JSON，遵循区间与加权规则，严禁使用固定概率锚点。"},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.2,
            "top_p": 0.9,
        }

        try:
            resp = requests.post(self.url, headers=self._headers(), data=json.dumps(payload), timeout=config.api_timeout)
            resp.raise_for_status()
            data = resp.json()
            content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
            logger.debug(f"DeepSeek API 响应: {content}")
            
            parsed = None
            try:
                parsed = json.loads(content)
            except Exception:
                start = content.find("{")
                end = content.rfind("}")
                if start != -1 and end != -1 and end > start:
                    try:
                        parsed = json.loads(content[start : end + 1])
                    except Exception:
                        parsed = None
            
            if parsed and isinstance(parsed, dict):
                prob = parsed.get("probability")
                reason = parsed.get("reason") or ""
                if isinstance(prob, (int, float)):
                    prob = float(max(0.0, min(1.0, prob)))
                    logger.debug(f"解析成功: {symbol} 概率={prob:.3f}")
                    return {"probability": prob, "reason": reason}
                else:
                    logger.warning(f"概率值格式错误: {prob}")
            else:
                logger.warning(f"JSON解析失败: {content}")
        except Exception as e:
            logger.error(f"DeepSeek API 请求失败: {e}")
            raise

        return {
            "probability": heuristic_short_term_score(features),
            "reason": "DeepSeek请求或解析失败，回退启发式评分",
        }