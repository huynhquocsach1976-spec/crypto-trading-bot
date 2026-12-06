import os
import time
import logging
from datetime import datetime
from dotenv import load_dotenv
from binance.client import Client
from binance.exceptions import BinanceAPIException, BinanceOrderException
import pandas as pd
import numpy as np

# ========== CẤU HÌNH & KẾT NỐI ==========
load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[logging.FileHandler('bot.log'), logging.StreamHandler()]
)
logger = logging.getLogger(__name__)

API_KEY = os.getenv('BINANCE_API_KEY')
API_SECRET = os.getenv('BINANCE_API_SECRET')
SYMBOL = os.getenv('SYMBOL', 'BTCUSDT')
RSI_PERIOD = int(os.getenv('RSI_PERIOD', 14))
RSI_OVERSOLD = int(os.getenv('RSI_OVERSOLD', 30))
RSI_OVERBOUGHT = int(os.getenv('RSI_OVERBOUGHT', 70))
EMA_SHORT = int(os.getenv('TREND_EMA_SHORT', 12))
EMA_LONG = int(os.getenv('TREND_EMA_LONG', 26))
STOP_LOSS_PCT = float(os.getenv('STOP_LOSS_PERCENT', 2.0))
CHECK_INTERVAL = int(os.getenv('CHECK_INTERVAL', 300))  # giây

# Kết nối Binance (dùng testnet trước nhé!)
client = Client(API_KEY, API_SECRET, testnet=True)
logger.info(f"✅ Kết nối thành công! Đang theo dõi: {SYMBOL}")


# ========== HÀM TÍNH CHỈ BÁO ==========
def get_historical_data(symbol, interval=Client.KLINE_INTERVAL_1HOUR, lookback=100):
    """Lấy dữ liệu nến lịch sử"""
    klines = client.get_klines(
        symbol=symbol,
        interval=interval,
        limit=lookback
    )
    df = pd.DataFrame(klines, columns=[
        'timestamp', 'open', 'high', 'low', 'close', 'volume',
        'close_time', 'quote_asset_volume', 'number_of_trades',
        'taker_buy_base', 'taker_buy_quote', 'ignore'
    ])
    df['close'] = df['close'].astype(float)
    df['high'] = df['high'].astype(float)
    df['low'] = df['low'].astype(float)
    df['volume'] = df['volume'].astype(float)
    return df


def calculate_rsi(prices, period=14):
    """Tính Chỉ số Độ mạnh Tương đối (RSI)"""
    delta = prices.diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    rsi = 100 - (100 / (1 + rs))
    return rsi


def calculate_ema(prices, period):
    """Tính Đường trung bình động theo mũ (EMA)"""
    return prices.ewm(span=period, adjust=False).mean()


def determine_trend(df):
    """
    Dự đoán xu hướng giá
    Trả về: 'TĂNG' | 'GIẢM' | 'ĐI NGANG'
    """
    ema_short = calculate_ema(df['close'], EMA_SHORT).iloc[-1]
    ema_long = calculate_ema(df['close'], EMA_LONG).iloc[-1]
    price_now = df['close'].iloc[-1]
    price_prev = df['close'].iloc[-2]

    if ema_short > ema_long and price_now > price_prev:
        trend = "📈 TĂNG"
    elif ema_short < ema_long and price_now < price_prev:
        trend = "📉 GIẢM"
    else:
        trend = "➡️ ĐI NGANG"

    return trend, ema_short, ema_long


# ========== PHÂN TÍCH & TẠO TÍN HIỆU ==========
def analyze_market():
    """Phân tích thị trường và đưa ra quyết định"""
    df = get_historical_data(SYMBOL)
    
    # Tính toán chỉ báo
    df['RSI'] = calculate_rsi(df['close'], RSI_PERIOD)
    trend, ema_short, ema_long = determine_trend(df)
    
    current_price = df['close'].iloc[-1]
    current_rsi = df['RSI'].iloc[-1]
    
    logger.info(f"\n===== PHÂN TÍCH THỊ TRƯỜNG =====")
    logger.info(f"Giá hiện tại: {current_price:.2f} USDT")
    logger.info(f"RSI ({RSI_PERIOD}): {current_rsi:.2f}")
    logger.info(f"EMA Ngắn ({EMA_SHORT}): {ema_short:.2f} | EMA Dài ({EMA_LONG}): {ema_long:.2f}")
    logger.info(f"Xu hướng: {trend}")

    # ========== LOGIC TÍN HIỆU ==========
    # MUA: RSI < 30 + Xu hướng TĂNG hoặc ĐI NGANG
    buy_condition = (current_rsi < RSI_OVERSOLD) and ("TĂNG" in trend or "ĐI NGANG" in trend)
    
    # BÁN: RSI > 70 hoặc đạt mức dừng lỗ
    sell_condition = current_rsi > RSI_OVERBOUGHT

    decision = "CHỜ"
    action = None

    if buy_condition:
        decision = "🟢 MUA"
        action = "BUY"
        logger.info(f"✅ Tín hiệu MUA: RSI = {current_rsi:.2f} (< {RSI_OVERSOLD}) + Xu hướng hỗ trợ")
        
    elif sell_condition:
        decision = "🔴 BÁN"
        action = "SELL"
        logger.info(f"✅ Tín hiệu BÁN: RSI = {current_rsi:.2f} (> {RSI_OVERBOUGHT})")
        
    else:
        logger.info(f"⏸️ Không có tín hiệu rõ ràng — CHỜ")

    logger.info(f"Quyết định: {decision}\n")
    
    return {
        'action': action,
        'price': current_price,
        'rsi': current_rsi,
        'trend': trend,
        'ema_short': ema_short,
        'ema_long': ema_long
    }


def get_account_balance(asset='USDT'):
    """Kiểm tra số dư tài khoản"""
    try:
        balance = client.get_asset_balance(asset=asset)
        return float(balance['free'])
    except BinanceAPIException as e:
        logger.error(f"Lỗi lấy số dư: {e}")
        return 0


# ========== VÒNG LẶP CHÍNH CỦA BOT ==========
def main():
    logger.info("🚀 Bot đang khởi động...")
    logger.info(f"Thông số: RSI({RSI_PERIOD}) | Mua khi RSI < {RSI_OVERSOLD} | Bán khi RSI > {RSI_OVERBOUGHT}")
    logger.info(f"Dừng lỗ: {STOP_LOSS_PCT}% | Chu kỳ kiểm tra: {CHECK_INTERVAL}s")
    
    last_buy_price = None
    position_active = False

    while True:
        try:
            signal = analyze_market()
            
            # Kiểm tra dừng lỗ nếu đang giữ vị thế
            if position_active and last_buy_price:
                current_price = signal['price']
                loss_pct = ((current_price - last_buy_price) / last_buy_price) * 100
                
                if loss_pct <= -STOP_LOSS_PCT:
                    logger.warning(f"⚠️ Kích hoạt DỪNG LỖ: Thua {abs(loss_pct):.2f}%")
                    # Ở đây bạn có thể thêm logic đặt lệnh bán thực
                    position_active = False
                    last_buy_price = None
            
            # Ghi nhận tín hiệu (chưa đặt lệnh tự động — bạn có thể mở rộng)
            if signal['action'] == 'BUY' and not position_active:
                last_buy_price = signal['price']
                position_active = True
                logger.info(f"💡 Ghi nhận điểm MUA tại: {last_buy_price:.2f}")
                
            elif signal['action'] == 'SELL' and position_active:
                profit_pct = ((signal['price'] - last_buy_price) / last_buy_price) * 100
                logger.info(f"💡 Ghi nhận điểm BÁN tại: {signal['price']:.2f} | Lợi nhuận: {profit_pct:.2f}%")
                position_active = False
                last_buy_price = None

            time.sleep(CHECK_INTERVAL)

        except BinanceAPIException as e:
            logger.error(f"Lỗi API Binance: {e}")
            time.sleep(60)
        except Exception as e:
            logger.error(f"Lỗi không xác định: {e}")
            time.sleep(60)


if __name__ == "__main__":
    main()
