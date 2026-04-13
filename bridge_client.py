#!/usr/bin/env python3
"""
Cliente HTTP para o Bridge MT5 v5.2
"""
import requests
import json
import time
from typing import Dict, List, Optional, Any
from utils.market_cache import MarketCache

class BridgeClient:
    """Cliente para comunicação com o Bridge MT5"""
    
    def __init__(self, url: str = "http://185.249.75.27:8000", timeout: int = 30, use_cache: bool = True):
        self.url = url.rstrip('/')
        self.timeout = timeout
        self.session = requests.Session()
        self.cache = MarketCache() if use_cache else None
    
    def _post(self, command: str, payload: Dict = None) -> Dict:
        """Envia comando POST para o bridge"""
        try:
            response = self.session.post(
                f"{self.url}/v5/command",
                json={"command": command, "payload": payload or {}},
                timeout=self.timeout
            )
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as e:
            return {"ok": False, "error": str(e)}
    
    def health_check(self) -> bool:
        """Verifica se o bridge está online"""
        try:
            response = self.session.get(f"{self.url}/health", timeout=5)
            data = response.json()
            return data.get("ok", False) and data.get("mt5_connected", False)
        except:
            return False
    
    def get_account_info(self) -> Dict:
        """Retorna informações da conta"""
        return self._post("account_info")
    
    def get_positions(self) -> List[Dict]:
        """Retorna todas as posições abertas"""
        result = self._post("positions_get_all")
        if result.get("ok") and "result" in result:
            return result["result"]
        return []
    
    def get_orders(self) -> List[Dict]:
        """Retorna ordens pendentes"""
        result = self._post("get_orders")
        if result.get("ok") and "result" in result:
            return result["result"]
        return []
    
    def get_symbol_tick(self, symbol: str) -> Dict:
        """Retorna tick atual do símbolo"""
        return self._post("symbol_tick", {"symbol": symbol})
    
    def get_candles(self, symbol: str, timeframe: str = "H1", count: int = 100, use_cache: bool = True) -> List[Dict]:
        """Retorna candles históricos (com cache)"""
        
        # 1. Tentar cache primeiro
        if use_cache and self.cache:
            cached = self.cache.get(symbol, timeframe)
            if cached and len(cached) >= count * 0.8:  # Pelo menos 80% dos dados
                return cached[-count:]  # Retorna últimos N candles
        
        # 2. Buscar do bridge
        result = self._post("get_candles", {
            "symbol": symbol,
            "timeframe": timeframe,
            "count": count
        })
        
        if result.get("ok") and "data" in result:
            # Converter formato
            candles = []
            for d in result["data"]:
                candles.append({
                    "timestamp": d.get("time"),
                    "open": float(d.get("open", 0)),
                    "high": float(d.get("high", 0)),
                    "low": float(d.get("low", 0)),
                    "close": float(d.get("close", 0)),
                    "volume": int(d.get("volume", 0))
                })
            
            # 3. Salvar no cache
            if use_cache and self.cache:
                self.cache.set(symbol, timeframe, candles)
            
            return candles
        
        return []
    
    def send_order(self, symbol: str, order_type: str, volume: float,
                   price: float = None, sl: float = None, tp: float = None,
                   comment: str = "Hermes") -> Dict:
        """Envia ordem para o MT5"""
        payload = {
            "symbol": symbol,
            "order_type": order_type,
            "volume": volume,
            "comment": comment
        }
        
        if price is not None:
            payload["price"] = price
        if sl is not None:
            payload["sl"] = sl
        if tp is not None:
            payload["tp"] = tp
        
        return self._post("order_send", payload)
    
    def close_position(self, ticket: int, volume: float = 0.0) -> Dict:
        """Fecha posição aberta"""
        return self._post("position_close", {
            "ticket": ticket,
            "volume": volume
        })
    
    def modify_order(self, ticket: int, sl: float = None, tp: float = None) -> Dict:
        """Modifica SL/TP de ordem ou posição"""
        payload = {"ticket": ticket}
        if sl is not None:
            payload["sl"] = sl
        if tp is not None:
            payload["tp"] = tp
        return self._post("modify_pending_order", payload)
    
    def get_balance(self) -> float:
        """Retorna balance atual"""
        info = self.get_account_info()
        if info.get("ok") and "result" in info:
            return info["result"].get("balance", 0.0)
        return 0.0
    
    def get_equity(self) -> float:
        """Retorna equity atual"""
        info = self.get_account_info()
        if info.get("ok") and "result" in info:
            return info["result"].get("equity", 0.0)
        return 0.0

if __name__ == "__main__":
    # Teste
    client = BridgeClient()
    print("Health:", client.health_check())
    print("Account:", client.get_account_info())
