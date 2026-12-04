const BASE_URL = (import.meta.env.VITE_API_BASE_URL || "http://localhost:8000").replace(/\/+$/, "");

async function apiRequest(path, { method = "GET", idToken, body } = {}) {
  const headers = { "Content-Type": "application/json" };
  if (idToken) headers.Authorization = `Bearer ${idToken}`;
  let response;
  try {
    response = await fetch(`${BASE_URL}${path}`, {
      method, headers, body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new Error("Cannot reach the local API. Start the Python backend on port 8000.");
  }
  let data = {};
  try { data = await response.json(); } catch { data = {}; }
  if (!response.ok) {
    const error = new Error(data.error || data.message || `Request failed (${response.status})`);
    error.status = response.status;
    throw error;
  }
  return data;
}
export function getCurrentAuction(idToken) { return apiRequest("/auction/current", { idToken }); }
export function startAuction(idToken, durationSeconds = 300) {
  return apiRequest("/auction/start", { method: "POST", idToken, body: { duration_seconds: durationSeconds } });
}
export function submitOrder(idToken, { side, priceRupees, auctionId }) {
  return apiRequest("/auction/submit-order", { method: "POST", idToken, body: {
    side, price_rupees: priceRupees, ...(auctionId ? { auction_id: auctionId } : {}),
  }});
}
export function getOrderBook(idToken, auctionId) {
  const query = auctionId ? `?auction_id=${encodeURIComponent(auctionId)}` : "";
  return apiRequest(`/auction/order-book${query}`, { idToken });
}
export function getResults(idToken, auctionId) {
  const query = auctionId ? `?auction_id=${encodeURIComponent(auctionId)}` : "";
  return apiRequest(`/auction/results${query}`, { idToken });
}
export function getHistory(idToken) { return apiRequest("/auction/history", { idToken }); }
