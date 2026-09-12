import yfinance as yf

# Test basic yfinance functionality
print("Testing yfinance...")

try:
    # Test with simple ticker
    stock = yf.Ticker('SBER')
    hist = stock.history(period='1mo')
    
    if not hist.empty:
        print(f"✅ SBER data: {len(hist)} data points")
        print(f"Latest price: {hist['Close'].iloc[-1]:.2f}")
    else:
        print("❌ No data for SBER")
        
    # Test with .ME suffix
    stock_me = yf.Ticker('SBER.ME')
    hist_me = stock_me.history(period='1mo')
    
    if not hist_me.empty:
        print(f"✅ SBER.ME data: {len(hist_me)} data points")
        print(f"Latest price: {hist_me['Close'].iloc[-1]:.2f}")
    else:
        print("❌ No data for SBER.ME")
        
except Exception as e:
    print(f"❌ Error: {e}")