
import { useEffect, useState } from "react";
import "./App.css";

const AUCTION_SECONDS = 300;

function formatTime(seconds) {
  const minutes = Math.floor(seconds / 60);
  const remaining = seconds % 60;

  return `${String(minutes).padStart(2, "0")}:${String(
    remaining
  ).padStart(2, "0")}`;
}

function App() {
  const [side, setSide] = useState("BUY");
  const [participant, setParticipant] = useState("");
  const [price, setPrice] = useState("");
  const [orders, setOrders] = useState([]);
  const [trades, setTrades] = useState([]);
  const [timeLeft, setTimeLeft] = useState(AUCTION_SECONDS);
  const [auctionStatus, setAuctionStatus] = useState("OPEN");
  const [message, setMessage] = useState("");

  useEffect(() => {
    if (auctionStatus !== "OPEN") return;

    const timer = setInterval(() => {
      setTimeLeft((current) => {
        if (current <= 1) {
          clearInterval(timer);
          return 0;
        }

        return current - 1;
      });
    }, 1000);

    return () => clearInterval(timer);
  }, [auctionStatus]);

  useEffect(() => {
    if (timeLeft === 0 && auctionStatus === "OPEN") {
      closeAuction();
    }
  }, [timeLeft, auctionStatus]);

  function submitOrder(event) {
    event.preventDefault();
    setMessage("");

    const id = participant.trim();
    const numericPrice = Number(price);

    if (!id) {
      setMessage("Please enter your participant ID.");
      return;
    }

    if (price === "" || !Number.isFinite(numericPrice) || numericPrice < 0) {
      setMessage("Enter a valid price in rupees.");
      return;
    }

    if (orders.some((order) => order.participantId === id)) {
      setMessage("This participant has already submitted an order.");
      return;
    }

    const newOrder = {
      id: crypto.randomUUID(),
      participantId: id,
      side,
      price: numericPrice,
      quantity: 1,
      submittedAt: new Date().toLocaleTimeString(),
    };

    setOrders((current) => [...current, newOrder]);
    setParticipant("");
    setPrice("");
    setMessage("Order submitted successfully.");
  }

  function closeAuction() {
    if (auctionStatus !== "OPEN") return;

    setAuctionStatus("PROCESSING");

    const buyers = orders
      .filter((order) => order.side === "BUY")
      .sort((a, b) => b.price - a.price);

    const sellers = orders
      .filter((order) => order.side === "SELL")
      .sort((a, b) => a.price - b.price);

    const matched = [];
    let buyerIndex = 0;
    let sellerIndex = 0;

    while (
      buyerIndex < buyers.length &&
      sellerIndex < sellers.length
    ) {
      const buyer = buyers[buyerIndex];
      const seller = sellers[sellerIndex];

      if (buyer.price < seller.price) break;

      matched.push({ buyer, seller });
      buyerIndex++;
      sellerIndex++;
    }

    let clearingPrice = null;

    if (matched.length > 0) {
      const marginalPair = matched[matched.length - 1];

      clearingPrice =
        (marginalPair.buyer.price + marginalPair.seller.price) / 2;
    }

    const finalTrades = matched.map(({ buyer, seller }, index) => ({
      id: index + 1,
      buyer: buyer.participantId,
      seller: seller.participantId,
      bid: buyer.price,
      ask: seller.price,
      price: clearingPrice,
    }));

    setTrades(finalTrades);
    setAuctionStatus("COMPLETED");
  }

  function resetDemo() {
    setOrders([]);
    setTrades([]);
    setTimeLeft(AUCTION_SECONDS);
    setAuctionStatus("OPEN");
    setMessage("");
  }

  const buyOrders = orders
    .filter((order) => order.side === "BUY")
    .sort((a, b) => b.price - a.price);

  const sellOrders = orders
    .filter((order) => order.side === "SELL")
    .sort((a, b) => a.price - b.price);

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <div className="brand-mark">T</div>
          <div>
            <h1>TRADEX</h1>
            <span>Batch Exchange</span>
          </div>
        </div>

        <div className="topbar-right">
          <span className="demo-tag">DEMO EXCHANGE</span>
          <div className="user-avatar">U</div>
        </div>
      </header>

      <main className="dashboard">
        <section className="welcome-row">
          <div>
            <p className="eyebrow">EXCHANGE OVERVIEW</p>
            <h2>Trading Dashboard</h2>
            <p className="subtitle">
              Submit your order before the auction closes.
            </p>
          </div>

          <div className={`status-pill ${auctionStatus.toLowerCase()}`}>
            <span className="status-dot" />
            {auctionStatus}
          </div>
        </section>

        <section className="stats-grid">
          <div className="stat-card">
            <span className="stat-label">Auction countdown</span>
            <strong className="timer">
              {formatTime(timeLeft)}
            </strong>
            <span className="stat-foot">5-minute batch auction</span>
          </div>

          <div className="stat-card">
            <span className="stat-label">Orders submitted</span>
            <strong>{orders.length}</strong>
            <span className="stat-foot">One order per participant</span>
          </div>

          <div className="stat-card">
            <span className="stat-label">Matched trades</span>
            <strong>{trades.length}</strong>
            <span className="stat-foot">After auction finalization</span>
          </div>

          <div className="stat-card highlight-card">
            <span className="stat-label">Clearing price</span>
            <strong>
              {trades.length
                ? `₹${trades[0].price.toFixed(2)}`
                : "—"}
            </strong>
            <span className="stat-foot">Uniform midpoint price</span>
          </div>
        </section>

        <section className="main-grid">
          <div className="panel order-panel">
            <div className="panel-heading">
              <div>
                <p className="eyebrow">PLACE AN ORDER</p>
                <h3>Buy or sell</h3>
              </div>
              <span className="unit-badge">1 UNIT</span>
            </div>

            <div className="side-tabs">
              <button
                className={side === "BUY" ? "active buy-active" : ""}
                onClick={() => setSide("BUY")}
                type="button"
              >
                Buy
              </button>
              <button
                className={side === "SELL" ? "active sell-active" : ""}
                onClick={() => setSide("SELL")}
                type="button"
              >
                Sell
              </button>
            </div>

            <form onSubmit={submitOrder}>
              <label htmlFor="participant">Participant ID</label>
              <input
                id="participant"
                value={participant}
                onChange={(event) =>
                  setParticipant(event.target.value)
                }
                placeholder="e.g. B001"
                disabled={auctionStatus !== "OPEN"}
              />

              <label htmlFor="price">
                {side === "BUY" ? "Your bid price" : "Your ask price"}
              </label>

              <div className="price-input">
                <span>₹</span>
                <input
                  id="price"
                  type="number"
                  min="0"
                  step="0.01"
                  value={price}
                  onChange={(event) => setPrice(event.target.value)}
                  placeholder="0.00"
                  disabled={auctionStatus !== "OPEN"}
                />
              </div>

              <div className="order-note">
                <span>Quantity</span>
                <strong>1 unit</strong>
              </div>

              {message && (
                <p className="form-message" role="status">
                  {message}
                </p>
              )}

              <button
                className={`submit-order ${
                  side === "BUY" ? "buy-button" : "sell-button"
                }`}
                type="submit"
                disabled={auctionStatus !== "OPEN"}
              >
                {side === "BUY" ? "Submit bid" : "Submit ask"}
                <span>→</span>
              </button>
            </form>

            <p className="fine-print">
              Orders cannot be edited or cancelled after submission.
            </p>
          </div>

          <div className="panel book-panel">
            <div className="panel-heading">
              <div>
                <p className="eyebrow">MARKET DEPTH</p>
                <h3>Order book</h3>
              </div>
              <span className="live-label">
                <span className="status-dot" />
                Batch
              </span>
            </div>

            <div className="book-columns">
              <div className="book-column">
                <div className="book-title buy-text">
                  <span>BUY / BIDS</span>
                  <span>PRICE</span>
                </div>

                {buyOrders.length === 0 ? (
                  <div className="empty-row">No bids yet</div>
                ) : (
                  buyOrders.map((order) => (
                    <div className="book-row" key={order.id}>
                      <span>{order.participantId}</span>
                      <strong className="buy-text">
                        ₹{order.price.toFixed(2)}
                      </strong>
                    </div>
                  ))
                )}
              </div>

              <div className="book-column">
                <div className="book-title sell-text">
                  <span>SELL / ASKS</span>
                  <span>PRICE</span>
                </div>

                {sellOrders.length === 0 ? (
                  <div className="empty-row">No asks yet</div>
                ) : (
                  sellOrders.map((order) => (
                    <div className="book-row" key={order.id}>
                      <span>{order.participantId}</span>
                      <strong className="sell-text">
                        ₹{order.price.toFixed(2)}
                      </strong>
                    </div>
                  ))
                )}
              </div>
            </div>

            <div className="book-footer">
              <span>Orders are matched at auction close</span>
            </div>
          </div>
        </section>

        <section className="panel results-panel">
          <div className="panel-heading">
            <div>
              <p className="eyebrow">AUCTION OUTPUT</p>
              <h3>Trade results</h3>
            </div>

            <button
              className="reset-button"
              type="button"
              onClick={resetDemo}
            >
              Reset demo
            </button>
          </div>

          {trades.length === 0 ? (
            <div className="results-empty">
              <div className="empty-icon">↔</div>
              <strong>No trades generated yet</strong>
              <p>
                Submit buy and sell orders. Trades will appear
                when the auction closes.
              </p>

              {auctionStatus === "OPEN" && (
                <button
                  className="close-auction-button"
                  onClick={closeAuction}
                  type="button"
                >
                  Close demo auction & match now
                </button>
              )}
            </div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Trade</th>
                    <th>Buyer</th>
                    <th>Seller</th>
                    <th>Bid</th>
                    <th>Ask</th>
                    <th>Transaction price</th>
                  </tr>
                </thead>
                <tbody>
                  {trades.map((trade) => (
                    <tr key={trade.id}>
                      <td>#{trade.id}</td>
                      <td>{trade.buyer}</td>
                      <td>{trade.seller}</td>
                      <td>₹{trade.bid.toFixed(2)}</td>
                      <td>₹{trade.ask.toFixed(2)}</td>
                      <td className="trade-price">
                        ₹{trade.price.toFixed(2)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <footer className="page-footer">
          <span>TRADEX · Double Auction Exchange</span>
          <span>Academic project prototype</span>
        </footer>
      </main>
    </div>
  );
}

export default App;
