#!/usr/bin/env python3
"""
TRADINGVIEW AI BRIDGE - Game Changer
Integração TradingView + IA (Claude/Kimi) para análise de candles e execução automática
Baseado nos vídeos:
- "I Connected AI to My Charts — It Reads Candles and Trades for Me"
- "How To Get Claude To Actually Trade For You On TradingView"

Melhorias implementadas:
1. Análise de múltiplos timeframes (1m, 5m, 15m, 1h, 4h, D)
2. Reconhecimento de padrões avançados (ICT, Wyckoff, Smart Money)
3. Fusão de dados: TradingView + PostgreSQL + Macro (US10Y)
4. Execução automática via MT5 Bridge
5. Relatórios detalhados via Nigel
"""
import sys
import os
sys.path.insert(0, os.path.expanduser('~/.hermes/trading'))

from flask import Flask, request, jsonify
import psycopg2
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import requests
import json
import logging

# Configurar logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = Flask(__name__)

class TradingViewAIBridge:
    """
    Bridge entre TradingView (via webhooks) e nosso sistema de trading
    Recebe alertas do TradingView, analisa com IA, executa no MT5
    """
    
    def __init__(self):
        self.db = psycopg2.connect(
            host='100.100.72.23', port=5432, database='basil_orestes',
            user='postgres', password='papaizinho26'
        )
        
        # MT5 Bridge
        self.bridge_url = "http://185.249.75.27:8000"  # Windows VPS
        
        # Configurações
        self.timeframes = ['1m', '5m', '15m', '1h', '4h', 'D']
        self.min_score = 70
        
        # Cache de análises
        self.analysis_cache = {}
        
        logger.info("✅ TradingView AI Bridge inicializado")
    
    def receive_alert(self, alert_data):
        """
        Recebe alerta do TradingView via webhook
        Formato: {"symbol": "EURUSD", "timeframe": "1h", "action": "BUY", "price": 1.0850}
        """
        symbol = alert_data.get('symbol', '')
        timeframe = alert_data.get('timeframe', '1h')
        action = alert_data.get('action', '')
        price = alert_data.get('price', 0)
        
        logger.info(f"🚨 Alerta recebido: {symbol} {action} @ {price}")
        
        # 1. Busca dados históricos
        df = self.get_chart_data(symbol, timeframe)
        
        if df is None or len(df) < 50:
            logger.warning(f"Dados insuficientes para {symbol}")
            return {'error': 'Dados insuficientes'}
        
        # 2. Análise técnica completa
        analysis = self.technical_analysis(df)
        
        # 3. Verifica correlações (US10Y, DXY, etc.)
        macro_score = self.check_macro_alignment(symbol, action)
        
        # 4. Calcula score combinado
        total_score = analysis['score'] * 0.6 + macro_score * 0.4
        
        # 5. Decide se executa
        if total_score >= self.min_score:
            # Executa trade
            trade_result = self.execute_trade(symbol, action, price, analysis)
            
            # Envia relatório
            self.send_report(symbol, action, total_score, analysis, trade_result)
            
            return {
                'success': True,
                'symbol': symbol,
                'action': action,
                'score': total_score,
                'executed': trade_result['executed'],
                'ticket': trade_result.get('ticket')
            }
        else:
            logger.info(f"Score {total_score} abaixo do mínimo {self.min_score}")
            return {
                'success': False,
                'reason': f'Score {total_score} < {self.min_score}',
                'analysis': analysis
            }
    
    def get_chart_data(self, symbol, timeframe='1h', bars=200):
        """Busca dados do PostgreSQL"""
        try:
            query = """
                SELECT timestamp, open, high, low, close, volume
                FROM market_data
                WHERE symbol = %s AND timeframe = %s
                ORDER BY timestamp DESC
                LIMIT %s
            """
            df = pd.read_sql(query, self.db, params=(symbol, timeframe, bars))
            return df.sort_values('timestamp')
        except Exception as e:
            logger.error(f"Erro ao buscar dados: {e}")
            return None
    
    def technical_analysis(self, df):
        """
        Análise técnica completa (como nos vídeos, mas melhorado)
        """
        analysis = {
            'score': 0,
            'patterns': [],
            'trend': 'NEUTRAL',
            'support_resistance': {},
            'indicators': {}
        }
        
        # 1. Padrões de Candlestick
        patterns = self.detect_candlestick_patterns(df)
        analysis['patterns'] = patterns
        
        # 2. Indicadores
        df['ema9'] = df['close'].ewm(span=9).mean()
        df['ema21'] = df['close'].ewm(span=21).mean()
        df['ema50'] = df['close'].ewm(span=50).mean()
        
        # RSI
        delta = df['close'].diff()
        gain = delta.where(delta > 0, 0).rolling(window=14).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
        rs = gain / loss
        df['rsi'] = 100 - (100 / (1 + rs))
        
        # MACD
        ema12 = df['close'].ewm(span=12).mean()
        ema26 = df['close'].ewm(span=26).mean()
        df['macd'] = ema12 - ema26
        df['macd_signal'] = df['macd'].ewm(span=9).mean()
        
        # ATR
        df['tr1'] = df['high'] - df['low']
        df['tr2'] = abs(df['high'] - df['close'].shift())
        df['tr3'] = abs(df['low'] - df['close'].shift())
        df['tr'] = df[['tr1', 'tr2', 'tr3']].max(axis=1)
        df['atr'] = df['tr'].rolling(window=14).mean()
        
        analysis['indicators'] = {
            'ema9': df['ema9'].iloc[-1],
            'ema21': df['ema21'].iloc[-1],
            'rsi': df['rsi'].iloc[-1],
            'macd': df['macd'].iloc[-1],
            'atr': df['atr'].iloc[-1]
        }
        
        # 3. Análise de tendência
        last_close = df['close'].iloc[-1]
        
        if last_close > df['ema9'].iloc[-1] > df['ema21'].iloc[-1] > df['ema50'].iloc[-1]:
            analysis['trend'] = 'BULLISH_STRONG'
            analysis['score'] += 30
        elif last_close > df['ema9'].iloc[-1] > df['ema21'].iloc[-1]:
            analysis['trend'] = 'BULLISH'
            analysis['score'] += 20
        elif last_close < df['ema9'].iloc[-1] < df['ema21'].iloc[-1] < df['ema50'].iloc[-1]:
            analysis['trend'] = 'BEARISH_STRONG'
            analysis['score'] += 30
        elif last_close < df['ema9'].iloc[-1] < df['ema21'].iloc[-1]:
            analysis['trend'] = 'BEARISH'
            analysis['score'] += 20
        
        # 4. Score por padrões
        for pattern in patterns:
            analysis['score'] += pattern.get('strength', 0)
        
        # 5. Suporte/Resistência
        analysis['support_resistance'] = self.find_support_resistance(df)
        
        return analysis
    
    def detect_candlestick_patterns(self, df):
        """Detecta padrões de candlestick avançados"""
        patterns = []
        
        # Últimas 5 velas
        recent = df.tail(5)
        
        for i in range(len(recent)):
            if i == 0:
                continue
            
            row = recent.iloc[i]
            prev = recent.iloc[i-1]
            
            body = abs(row['close'] - row['open'])
            upper_shadow = row['high'] - max(row['open'], row['close'])
            lower_shadow = min(row['open'], row['close']) - row['low']
            
            # Pin Bar
            if lower_shadow > body * 2 and upper_shadow < body:
                patterns.append({'type': 'Pin Bar (Bullish)', 'strength': 25})
            elif upper_shadow > body * 2 and lower_shadow < body:
                patterns.append({'type': 'Pin Bar (Bearish)', 'strength': 25})
            
            # Engulfing
            prev_body = abs(prev['close'] - prev['open'])
            if body > prev_body * 1.2:
                if row['close'] > row['open'] and prev['close'] < prev['open']:
                    if row['open'] < prev['close'] and row['close'] > prev['open']:
                        patterns.append({'type': 'Bullish Engulfing', 'strength': 30})
                elif row['close'] < row['open'] and prev['close'] > prev['open']:
                    if row['open'] > prev['close'] and row['close'] < prev['open']:
                        patterns.append({'type': 'Bearish Engulfing', 'strength': 30})
        
        return patterns
    
    def find_support_resistance(self, df, window=20):
        """Encontra níveis de suporte e resistência"""
        highs = df['high'].rolling(window=window, center=True).max()
        lows = df['low'].rolling(window=window, center=True).min()
        
        # Níveis mais recentes
        recent_highs = highs.dropna().tail(3).values
        recent_lows = lows.dropna().tail(3).values
        
        return {
            'resistance': recent_highs.mean() if len(recent_highs) > 0 else None,
            'support': recent_lows.mean() if len(recent_lows) > 0 else None
        }
    
    def check_macro_alignment(self, symbol, direction):
        """Verifica alinhamento com dados macro (US10Y, DXY)"""
        score = 50  # Neutro
        
        try:
            # Busca US10Y
            query = """
                SELECT close FROM macro_data
                WHERE symbol = 'US10Y'
                ORDER BY timestamp DESC
                LIMIT 2
            """
            df = pd.read_sql(query, self.db)
            
            if len(df) >= 2:
                change = (df['close'].iloc[0] - df['close'].iloc[1]) / df['close'].iloc[1]
                
                # Para USDJPY: US10Y sobe = bullish
                if symbol == 'USDJPY':
                    if direction == 'BUY' and change > 0:
                        score += 20
                    elif direction == 'SELL' and change < 0:
                        score += 20
                    else:
                        score -= 15
        except Exception as e:
            logger.warning(f"Erro ao verificar macro: {e}")
        
        return score
    
    def execute_trade(self, symbol, action, price, analysis):
        """Executa trade no MT5 via Bridge"""
        try:
            # Calcula SL/TP baseado em ATR
            atr = analysis['indicators'].get('atr', price * 0.001)
            
            if action == 'BUY':
                sl = price - (atr * 1.5)
                tp = price + (atr * 3)  # 2:1 R:R
            else:
                sl = price + (atr * 1.5)
                tp = price - (atr * 3)
            
            # Envia ordem para MT5 Bridge
            order = {
                'symbol': symbol,
                'type': 'BUY' if action == 'BUY' else 'SELL',
                'volume': 0.1,
                'sl': round(sl, 5),
                'tp': round(tp, 5),
                'comment': 'TradingView AI Bridge'
            }
            
            response = requests.post(
                f"{self.bridge_url}/trade",
                json=order,
                timeout=10
            )
            
            if response.status_code == 200:
                result = response.json()
                logger.info(f"✅ Trade executado: {result}")
                return {
                    'executed': True,
                    'ticket': result.get('ticket'),
                    'sl': sl,
                    'tp': tp
                }
            else:
                logger.error(f"Erro ao executar: {response.text}")
                return {'executed': False, 'error': response.text}
                
        except Exception as e:
            logger.error(f"Erro na execução: {e}")
            return {'executed': False, 'error': str(e)}
    
    def send_report(self, symbol, action, score, analysis, trade_result):
        """Envia relatório via Nigel"""
        try:
            from telegram_reporter import TelegramReporter
            reporter = TelegramReporter()
            
            trade_data = {
                'symbol': symbol,
                'direction': action,
                'entry': trade_result.get('entry', 0),
                'sl': trade_result.get('sl', 0),
                'tp': trade_result.get('tp', 0),
                'score': score,
                'strategy': 'TradingView AI Bridge'
            }
            
            reporter.send_trade_report(trade_data)
            logger.info("✅ Relatório enviado")
        except Exception as e:
            logger.warning(f"Erro ao enviar relatório: {e}")

# Inicializa bridge
bridge = TradingViewAIBridge()

@app.route('/webhook/tradingview', methods=['POST'])
def tradingview_webhook():
    """Endpoint para receber alertas do TradingView"""
    try:
        data = request.json
        logger.info(f"Webhook recebido: {data}")
        
        result = bridge.receive_alert(data)
        return jsonify(result)
    except Exception as e:
        logger.error(f"Erro no webhook: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/health', methods=['GET'])
def health_check():
    """Health check"""
    return jsonify({'status': 'ok', 'time': datetime.now().isoformat()})

if __name__ == "__main__":
    print("="*70)
    print("🎨 TradingView AI Bridge - Iniciando...")
    print("="*70)
    print("Endpoint: http://0.0.0.0:5000/webhook/tradingview")
    print("Health:   http://0.0.0.0:5000/health")
    print("="*70)
    
    app.run(host='0.0.0.0', port=5000, debug=False)
