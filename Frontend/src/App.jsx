import { useCallback, useEffect, useState } from "react";
import {
  getCurrentAuction,
  getHistory,
  getOrderBook,
  getResults,
  startAuction,
  submitOrder,
} from "./api";
import {
  confirmSignUp,
  getCurrentSession,
  signIn,
  signOut,
  signUp,
} from "./auth";
import "./App.css";

function formatTime(seconds) {
  const clamped = Math.max(0, Math.floor(seconds));
  const minutes = Math.floor(clamped / 60);
  const remaining = clamped % 60;
  return `${String(minutes).padStart(2, "0")}:${String(remaining).padStart(2, "0")}`;
}

function formatRupees(value) {
  if (value === null || value === undefined) return "—";
  return `₹${Number(value).toFixed(2)}`;
}

function AuthScreen({ onAuthenticated }) {
  const [mode, setMode] = useState("signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState("");
  const [error, setError] = useState("");

  async function handleSubmit(event) {
    event.preventDefault();
    setError("");
    setFeedback("");
    setBusy(true);

    try {
      if (mode === "signin") {
        const sessionUser = await signIn(email, password);
        onAuthenticated(sessionUser);
      } else if (mode === "signup") {
        const res = await signUp(email, password);
        if (res.userConfirmed) {
          setFeedback("Account created. You can sign in now.");
          setMode("signin");
        } else {
          setFeedback("Verification code sent to your email.");
          setMode("confirm");
        }
      } else {
        await confirmSignUp(email, code);
        setFeedback("Email verified. Please sign in.");
        setMode("signin");
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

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
          <span className="demo-tag">AWS COGNITO AUTH</span>
        </div>
      </header>

      <main className="auth-wrap">
        <section className="panel auth-card">
          <p className="eyebrow">DOUBLE AUCTION ACCESS</p>
          <h2>
            {mode === "signin"
              ? "Sign in to trade"
              : mode === "signup"
                ? "Create participant account"
                : "Verify your email"}
          </h2>
          <p className="subtitle">
            Authenticated via Amazon Cognito for one-order-per-participant enforcement.
          </p>

          <div className="auth-tabs">
            <button
              type="button"
              className={mode === "signin" ? "active" : ""}
              onClick={() => {
                setMode("signin");
                setError("");
              }}
            >
              Sign in
            </button>
            <button
              type="button"
              className={mode === "signup" ? "active" : ""}
              onClick={() => {
                setMode("signup");
                setError("");
              }}
            >
              Register
            </button>
          </div>

          <form onSubmit={handleSubmit} className="auth-form">
            <label htmlFor="auth-email">Email</label>
            <input
              id="auth-email"
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="buyer1@tradex.test"
              required
              disabled={busy}
            />

            {mode !== "confirm" ? (
              <>
                <label htmlFor="auth-password">Password</label>
                <input
                  id="auth-password"
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                  required
                  disabled={busy}
                />
              </>
            ) : (
              <>
                <label htmlFor="auth-code">Verification Code</label>
                <input
                  id="auth-code"
                  type="text"
                  value={code}
                  onChange={(e) => setCode(e.target.value)}
                  placeholder="6-digit code"
                  required
                  disabled={busy}
                />
              </>
            )}

            {feedback && <p className="form-message">{feedback}</p>}
            {error && <p className="error-message">{error}</p>}

            <button className="submit-order buy-button" type="submit" disabled={busy}>
              {busy
                ? "Please wait..."
                : mode === "signin"
                  ? "Sign in"
                  : mode === "signup"
                    ? "Create account"
                    : "Confirm account"}
              <span>→</span>
            </button>
          </form>
        </section>
      </main>
    </div>
  );
}

function App() {
  const [user, setUser] = useState(null);
  const [checkingAuth, setCheckingAuth] = useState(true);

  const [auction, setAuction] = useState(null);
  const [isOrganizer, setIsOrganizer] = useState(false);
  const [myOrder, setMyOrder] = useState(null);
  const [orderBook, setOrderBook] = useState(null);
  const [results, setResults] = useState(null);
  const [history, setHistory] = useState([]);
  const [clockOffsetMs, setClockOffsetMs] = useState(0);
  const [nowMs, setNowMs] = useState(() => Date.now());

  const [side, setSide] = useState("BUY");
  const [price, setPrice] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [startingRound, setStartingRound] = useState(false);
  const [message, setMessage] = useState("");
  const [errorMsg, setErrorMsg] = useState("");

  useEffect(() => {
    getCurrentSession().then((sessionUser) => {
      setUser(sessionUser);
      setCheckingAuth(false);
    });
  }, []);

  const handleAuthError = useCallback(async (err) => {
    if (err?.status === 401) {
      const refreshed = await getCurrentSession();
      if (refreshed) {
        setUser(refreshed);
        return refreshed;
      }
      signOut();
      setUser(null);
    }
    return null;
  }, []);

  const refreshExchange = useCallback(
    async (activeUser) => {
      const targetUser = activeUser || user;
      if (!targetUser) return;

      try {
        const currentData = await getCurrentAuction(targetUser.idToken);
        const serverNowMs = Date.parse(currentData.server_now);
        if (!Number.isNaN(serverNowMs)) {
          setClockOffsetMs(serverNowMs - Date.now());
        }

        const currentAuction = currentData.auction;
        setAuction(currentAuction);
        setIsOrganizer(
          Boolean(currentData.is_organizer) ||
            targetUser.groups.includes("Organizers")
        );
        setMyOrder(currentData.my_order || null);

        if (currentAuction) {
          const bookData = await getOrderBook(
            targetUser.idToken,
            currentAuction.auction_id
          );
          setOrderBook(bookData);

          if (currentAuction.status === "COMPLETED") {
            const resData = await getResults(
              targetUser.idToken,
              currentAuction.auction_id
            );
            setResults(resData);
          } else {
            setResults(null);
          }
        } else {
          setOrderBook(null);
          setResults(null);
        }

        const histData = await getHistory(targetUser.idToken);
        setHistory(histData.auctions || []);
      } catch (err) {
        const refreshed = await handleAuthError(err);
        if (!refreshed) {
          setErrorMsg(err.message);
        }
      }
    },
    [user, handleAuthError]
  );

  const timeLeft =
    auction?.status === "OPEN"
      ? Math.max(
          0,
          Math.ceil(
            (Date.parse(auction.end_time) - (nowMs + clockOffsetMs)) / 1000
          )
        )
      : 0;

  useEffect(() => {
    if (!auction || auction.status !== "OPEN") return;
    const tick = setInterval(() => {
      setNowMs(Date.now());
    }, 1000);
    return () => clearInterval(tick);
  }, [auction]);

  useEffect(() => {
    if (!user) return;
    const isFinalizing =
      auction &&
      (auction.status === "PROCESSING" ||
        (auction.status === "OPEN" && timeLeft === 0));
    const intervalMs = isFinalizing ? 1500 : 3500;

    const initial = setTimeout(() => {
      refreshExchange(user);
    }, 0);
    const poller = setInterval(() => {
      refreshExchange(user);
    }, intervalMs);

    return () => {
      clearTimeout(initial);
      clearInterval(poller);
    };
  }, [user, auction, timeLeft, refreshExchange]);

  async function handleStartAuction(durationSeconds) {
    if (!user) return;
    setErrorMsg("");
    setMessage("");
    setStartingRound(true);

    try {
      await startAuction(user.idToken, durationSeconds);
      setMessage(`Auction started (${durationSeconds}s window).`);
      await refreshExchange(user);
    } catch (err) {
      await handleAuthError(err);
      setErrorMsg(err.message);
    } finally {
      setStartingRound(false);
    }
  }

  async function handleSubmitOrder(event) {
    event.preventDefault();
    if (!user || !auction) return;
    setErrorMsg("");
    setMessage("");

    const numericPrice = Number(price);
    if (price === "" || !Number.isFinite(numericPrice) || numericPrice <= 0) {
      setErrorMsg("Enter a valid positive price in rupees.");
      return;
    }

    setSubmitting(true);
    try {
      const res = await submitOrder(user.idToken, {
        side,
        priceRupees: price,
        auctionId: auction.auction_id,
      });
      setMyOrder(res.order);
      setPrice("");
      setMessage("Order locked in AWS DynamoDB. It cannot be modified.");
      await refreshExchange(user);
    } catch (err) {
      await handleAuthError(err);
      setErrorMsg(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  function handleLogout() {
    signOut();
    setUser(null);
    setAuction(null);
    setMyOrder(null);
    setOrderBook(null);
    setResults(null);
    setHistory([]);
    setMessage("");
    setErrorMsg("");
  }

  if (checkingAuth) {
    return (
      <div className="app-shell loading-shell">
        <p className="subtitle">Checking Cognito session...</p>
      </div>
    );
  }

  if (!user) {
    return <AuthScreen onAuthenticated={setUser} />;
  }

  const auctionStatus = auction ? auction.status : "IDLE";
  const canOrder =
    auctionStatus === "OPEN" && timeLeft > 0 && !myOrder && !submitting;
  const buyOrders = orderBook?.buy_orders || [];
  const sellOrders = orderBook?.sell_orders || [];
  const trades = results?.trades || [];
  const unmatchedBuyers = results?.unmatched_buyers || [];
  const unmatchedSellers = results?.unmatched_sellers || [];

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
          <span className="demo-tag">
            {isOrganizer ? "ORGANIZER" : "PARTICIPANT"} · {user.email}
          </span>
          <button
            type="button"
            className="reset-button"
            onClick={handleLogout}
          >
            Sign out
          </button>
        </div>
      </header>

      <main className="dashboard">
        <section className="welcome-row">
          <div>
            <p className="eyebrow">
              {auction ? `ROUND ${auction.auction_id}` : "EXCHANGE OVERVIEW"}
            </p>
            <h2>Trading Dashboard</h2>
            <p className="subtitle">
              {auctionStatus === "OPEN"
                ? "Submit one sealed order before the server deadline closes."
                : auctionStatus === "PROCESSING"
                  ? "Auction closed — matching engine is finalizing trades on AWS."
                  : auctionStatus === "COMPLETED"
                    ? "Auction finalized. Clearing price and matched trades are below."
                    : "No active round right now. An Organizer can start a new round."}
            </p>
          </div>

          <div className={`status-pill ${auctionStatus.toLowerCase()}`}>
            <span className="status-dot" />
            {auctionStatus}
          </div>
        </section>

        {isOrganizer && auctionStatus !== "OPEN" && auctionStatus !== "PROCESSING" && (
          <section className="panel organizer-bar">
            <div>
              <p className="eyebrow">ORGANIZER CONTROLS</p>
              <strong>Start a new batch double-auction round</strong>
            </div>
            <div className="organizer-actions">
              <button
                type="button"
                className="close-auction-button"
                disabled={startingRound}
                onClick={() => handleStartAuction(300)}
              >
                {startingRound ? "Starting..." : "Start 5-Min Auction (300s)"}
              </button>
              <button
                type="button"
                className="reset-button"
                disabled={startingRound}
                onClick={() => handleStartAuction(30)}
              >
                Start 30s Demo Round
              </button>
            </div>
          </section>
        )}

        <section className="stats-grid">
          <div className="stat-card">
            <span className="stat-label">Auction countdown</span>
            <strong className="timer">{formatTime(timeLeft)}</strong>
            <span className="stat-foot">
              {auction
                ? `${auction.duration_seconds}s server-enforced window`
                : "Waiting for organizer"}
            </span>
          </div>

          <div className="stat-card">
            <span className="stat-label">Orders submitted</span>
            <strong>{auction?.order_count ?? 0}</strong>
            <span className="stat-foot">One immutable order per user</span>
          </div>

          <div className="stat-card">
            <span className="stat-label">Matched trades</span>
            <strong>{auction?.trade_count ?? trades.length}</strong>
            <span className="stat-foot">Auto-matched via SQS + Lambda</span>
          </div>

          <div className="stat-card highlight-card">
            <span className="stat-label">Clearing price</span>
            <strong>
              {formatRupees(
                results?.clearing_price_rupees ?? auction?.clearing_price_rupees
              )}
            </strong>
            <span className="stat-foot">Uniform marginal midpoint</span>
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

            {myOrder ? (
              <div className="locked-order-card">
                <p className="eyebrow">YOUR SUBMITTED ORDER</p>
                <strong>
                  {myOrder.side} 1 unit @ {formatRupees(myOrder.price_rupees)}
                </strong>
                <p className="fine-print">
                  Locked in DynamoDB at{" "}
                  {new Date(myOrder.timestamp).toLocaleTimeString()}. Participants
                  cannot submit a second order or modify this order.
                </p>
              </div>
            ) : (
              <>
                <div className="side-tabs">
                  <button
                    className={side === "BUY" ? "active buy-active" : ""}
                    onClick={() => setSide("BUY")}
                    type="button"
                    disabled={!canOrder}
                  >
                    Buy
                  </button>
                  <button
                    className={side === "SELL" ? "active sell-active" : ""}
                    onClick={() => setSide("SELL")}
                    type="button"
                    disabled={!canOrder}
                  >
                    Sell
                  </button>
                </div>

                <form onSubmit={handleSubmitOrder}>
                  <label>Signed-in Participant</label>
                  <input value={user.email} disabled />

                  <label htmlFor="price">
                    {side === "BUY" ? "Your bid price" : "Your ask price"}
                  </label>

                  <div className="price-input">
                    <span>₹</span>
                    <input
                      id="price"
                      type="number"
                      min="0.01"
                      step="0.01"
                      value={price}
                      onChange={(e) => setPrice(e.target.value)}
                      placeholder="0.00"
                      disabled={!canOrder}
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
                  {errorMsg && (
                    <p className="error-message" role="alert">
                      {errorMsg}
                    </p>
                  )}

                  <button
                    className={`submit-order ${
                      side === "BUY" ? "buy-button" : "sell-button"
                    }`}
                    type="submit"
                    disabled={!canOrder}
                  >
                    {submitting
                      ? "Submitting..."
                      : side === "BUY"
                        ? "Submit bid"
                        : "Submit ask"}
                    <span>→</span>
                  </button>
                </form>
              </>
            )}

            <p className="fine-print">
              Identity is verified from your Cognito JWT. Orders cannot be edited
              or cancelled after submission.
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
                {orderBook?.sealed ? "Sealed" : "Batch"}
              </span>
            </div>

            {orderBook?.sealed ? (
              <div className="sealed-box">
                <strong>Sealed Order Book (Active Round)</strong>
                <p>
                  Individual bid and ask prices stay hidden until the auction
                  closes to keep submissions sealed.
                </p>
                <div className="sealed-counts">
                  <div>
                    <span className="buy-text">Buy bids</span>
                    <strong>{orderBook.buy_count}</strong>
                  </div>
                  <div>
                    <span className="sell-text">Sell asks</span>
                    <strong>{orderBook.sell_count}</strong>
                  </div>
                  <div>
                    <span>Total orders</span>
                    <strong>{orderBook.total_orders}</strong>
                  </div>
                </div>
              </div>
            ) : (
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
                      <div className="book-row" key={order.participant_id}>
                        <span>{order.participant_label}</span>
                        <strong className="buy-text">
                          {formatRupees(order.price_rupees)}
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
                      <div className="book-row" key={order.participant_id}>
                        <span>{order.participant_label}</span>
                        <strong className="sell-text">
                          {formatRupees(order.price_rupees)}
                        </strong>
                      </div>
                    ))
                  )}
                </div>
              </div>
            )}

            <div className="book-footer">
              <span>Orders are matched automatically when the SQS timer expires</span>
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
              type="button"
              className="reset-button"
              onClick={() => refreshExchange(user)}
            >
              Refresh
            </button>
          </div>

          {auctionStatus !== "COMPLETED" ? (
            <div className="results-empty">
              <div className="empty-icon">↔</div>
              <strong>
                {auctionStatus === "PROCESSING" ||
                (auctionStatus === "OPEN" && timeLeft === 0)
                  ? "Finalizing auction on AWS..."
                  : "No finalized trades yet"}
              </strong>
              <p>
                {auction
                  ? "AWS SQS will automatically invoke the matching engine once the round ends."
                  : "Start an auction round to begin collecting bids and asks."}
              </p>
            </div>
          ) : trades.length === 0 ? (
            <div className="results-empty">
              <div className="empty-icon">0</div>
              <strong>Auction completed with 0 matched trades</strong>
              <p>No buyer bid met or exceeded a seller ask in this round.</p>
            </div>
          ) : (
            <>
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
                      <tr key={trade.trade_id}>
                        <td>{trade.trade_id}</td>
                        <td>{trade.buyer_label}</td>
                        <td>{trade.seller_label}</td>
                        <td>{formatRupees(trade.bid_price_rupees)}</td>
                        <td>{formatRupees(trade.ask_price_rupees)}</td>
                        <td className="trade-price">
                          {formatRupees(trade.transaction_price_rupees)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {(unmatchedBuyers.length > 0 || unmatchedSellers.length > 0) && (
                <div className="unmatched-grid">
                  <div>
                    <p className="eyebrow">UNMATCHED BUYERS</p>
                    {unmatchedBuyers.length === 0 ? (
                      <span className="stat-foot">None</span>
                    ) : (
                      unmatchedBuyers.map((u) => (
                        <div className="book-row" key={u.participant_id}>
                          <span>{u.participant_label}</span>
                          <span>{formatRupees(u.price_rupees)}</span>
                        </div>
                      ))
                    )}
                  </div>
                  <div>
                    <p className="eyebrow">UNMATCHED SELLERS</p>
                    {unmatchedSellers.length === 0 ? (
                      <span className="stat-foot">None</span>
                    ) : (
                      unmatchedSellers.map((u) => (
                        <div className="book-row" key={u.participant_id}>
                          <span>{u.participant_label}</span>
                          <span>{formatRupees(u.price_rupees)}</span>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              )}
            </>
          )}
        </section>

        {history.length > 0 && (
          <section className="panel results-panel">
            <div className="panel-heading">
              <div>
                <p className="eyebrow">ROUND ARCHIVE</p>
                <h3>Recent auctions</h3>
              </div>
            </div>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Auction ID</th>
                    <th>Status</th>
                    <th>Trades</th>
                    <th>Clearing price</th>
                  </tr>
                </thead>
                <tbody>
                  {history.slice(0, 5).map((item) => (
                    <tr key={item.auction_id}>
                      <td>{item.auction_id}</td>
                      <td>{item.status}</td>
                      <td>{item.trade_count}</td>
                      <td className="trade-price">
                        {formatRupees(item.clearing_price_rupees)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        )}

        <footer className="page-footer">
          <span>TRADEX · Double Auction Exchange</span>
          <span>AWS Serverless Academic Deployment (us-east-1)</span>
        </footer>
      </main>
    </div>
  );
}

export default App;
