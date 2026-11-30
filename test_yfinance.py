import yfinance as yf

def main():
    print("Testing yfinance...")
    try:
        for ticker in ("SBER", "SBER.ME"):
            history = yf.Ticker(ticker).history(period="1mo")
            if history.empty:
                print(f"❌ No data for {ticker}")
            else:
                print(f"✅ {ticker} data: {len(history)} data points")
                print(f"Latest price: {history['Close'].iloc[-1]:.2f}")
    except Exception as e:
        print(f"❌ Error: {e}")


if __name__ == "__main__":
    main()